begin;

create table if not exists private.study_completions (
  owner uuid not null references public.profiles(id) on delete cascade,
  run_id uuid not null,
  study_day date not null,
  questions integer not null check (questions between 2 and 10001),
  primary key (owner, run_id)
);
revoke all on private.study_completions from public, anon, authenticated;

create or replace function public.submit_study_completions(account uuid, runs jsonb)
returns integer language plpgsql security definer set search_path = '' as $$
declare inserted integer;
begin
  if auth.uid() is null or auth.uid() is distinct from account then
    raise insufficient_privilege;
  end if;
  if jsonb_typeof(runs) is distinct from 'array' or jsonb_array_length(runs) > 100 then
    raise exception 'Invalid batch';
  end if;
  insert into private.study_completions (owner, run_id, study_day, questions)
  select account, r.run_id, r.study_day, r.questions
  from jsonb_to_recordset(runs) as r(run_id uuid, study_day date, questions integer)
  on conflict do nothing;
  get diagnostics inserted = row_count;
  return inserted;
end;
$$;
revoke all on function public.submit_study_completions(uuid, jsonb) from public, anon, authenticated;
grant execute on function public.submit_study_completions(uuid, jsonb) to authenticated;

create or replace view private.study_totals as
with daily as (
  select owner, study_day, count(*) as attempts,
    count(*) filter (where written and correct) as recipes,
    count(*) filter (where not correct) as mistakes
  from private.study_answers group by owner, study_day
), completed_days as (
  select distinct c.owner, c.study_day
  from private.study_completions c
  join private.study_answers a using (owner, run_id)
  group by c.owner, c.run_id, c.study_day, c.questions
  having count(*) = c.questions and bool_and(a.correct)
), clean_days as (
  select c.owner, c.study_day - (row_number() over (partition by c.owner order by c.study_day))::int as period
  from completed_days c
  left join daily d using (owner, study_day)
  where coalesce(d.mistakes, 0) = 0
), streaks as (
  select owner, count(*) as days from clean_days group by owner, period
)
select owner, sum(attempts)::bigint as attempts, sum(recipes)::bigint as recipes,
  sum(mistakes)::bigint as mistakes,
  coalesce((select max(days) from streaks where streaks.owner = daily.owner), 0) as streak
from daily group by owner;

notify pgrst, 'reload schema';
commit;
