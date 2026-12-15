begin;

-- Фраза принадлежит рейтингу и сохраняется при смене лидера.
create table if not exists private.victory_recipes (
  metric text primary key check (metric in ('recipes','streak','tests')),
  phrase text not null check (char_length(phrase) between 1 and 80 and phrase !~ '[[:cntrl:]]')
);
revoke all on private.victory_recipes from public, anon, authenticated;
alter table private.victory_recipes enable row level security;

-- Отдаём фразу вместе с версией, чтобы не перезагружать все места при её изменении.
create or replace function public.study_ranking_state(metric text)
returns jsonb language sql stable security definer set search_path = '' as $$
  select jsonb_build_object(
    'version', public.study_ranking_version($1),
    'phrase', coalesce((select phrase from private.victory_recipes r where r.metric = $1), '')
  );
$$;

create or replace function public.save_victory_recipe(metric text, phrase text)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  if auth.uid() is null or $1 is null or $1 not in ('recipes','streak','tests')
     or $2 is null or char_length($2) > 80 or $2 !~ '[^[:space:]]' or $2 ~ '[[:cntrl:]]'
  then return false; end if;
  -- Тот же порядок, включая равные баллы, что и на пьедестале.
  insert into private.victory_recipes(metric, phrase)
    select $1, btrim($2)
    where auth.uid() = (select member_id from public.study_leaderboard_members($1, 0) limit 1)
  on conflict on constraint victory_recipes_pkey do update set phrase = excluded.phrase;
  return found;
end;
$$;
revoke all on function public.study_ranking_state(text) from public;
revoke all on function public.save_victory_recipe(text,text) from public, anon;
grant execute on function public.study_ranking_state(text) to anon, authenticated;
grant execute on function public.save_victory_recipe(text,text) to authenticated;
notify pgrst, 'reload schema';
commit;
