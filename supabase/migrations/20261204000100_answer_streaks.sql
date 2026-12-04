begin;

alter table private.study_answers add column if not exists answered_at_ms bigint
  check (answered_at_ms between 0 and 9007199254740991);

create or replace function public.submit_study_answers(account uuid, answers jsonb) returns integer
language plpgsql security definer set search_path = '' as $$
declare written_count integer;
begin
  if auth.uid() is null or auth.uid() is distinct from account then
    raise insufficient_privilege;
  end if;
  if jsonb_typeof(answers) is distinct from 'array' or jsonb_array_length(answers) > 100 then
    raise exception 'Invalid batch';
  end if;
  insert into private.study_answers as saved (owner, run_id, question, study_day, written, correct, answered_at_ms)
    select distinct on (a.run_id, a.question)
      account, a.run_id, a.question, a.study_day, a.written, a.correct, a.answered_at_ms
    from jsonb_array_elements(answers) with ordinality as item(value, position)
    cross join lateral jsonb_to_record(item.value)
      as a(run_id uuid, question integer, study_day date, written boolean, correct boolean, answered_at_ms bigint)
    order by a.run_id, a.question, item.position
    on conflict (owner, run_id, question) do update set answered_at_ms = excluded.answered_at_ms
    where saved.answered_at_ms is null and excluded.answered_at_ms is not null
      and (saved.study_day, saved.written, saved.correct) = (excluded.study_day, excluded.written, excluded.correct);
  get diagnostics written_count = row_count;
  return written_count;
end;
$$;

create or replace view private.study_totals as
with ordered as (
  select a.*,
    case when answered_at_ms is null then run_id end as legacy_run,
    lag(question) over answer_order as previous_question
  from private.study_answers a
  window answer_order as (
    partition by owner, case when answered_at_ms is null then run_id end
    order by answered_at_ms, run_id, question
  )
), marked as (
  select ordered.*,
    count(*) filter (
      where not correct or (legacy_run is not null and previous_question is distinct from question - 1)
    ) over (partition by owner, legacy_run order by answered_at_ms, run_id, question) as chain
  from ordered
), chains as (
  select owner, count(*) as attempts, count(*) filter (where correct and written) as recipes,
    count(*) filter (where not correct) as mistakes, count(*) filter (where correct) as streak
  from marked
  group by owner, legacy_run, chain
)
select owner, sum(attempts)::bigint as attempts, sum(recipes)::bigint as recipes,
  sum(mistakes)::bigint as mistakes, max(streak) as streak
from chains group by owner;

create or replace function public.study_answer_streak_version() returns integer
language sql immutable set search_path = '' as $$ select 2 $$;
revoke all on function public.study_answer_streak_version() from public, anon, authenticated;
grant execute on function public.study_answer_streak_version() to anon, authenticated;

notify pgrst, 'reload schema';
commit;
