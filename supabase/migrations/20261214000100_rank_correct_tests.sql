begin;

-- Каждый проверенный ответ либо ошибочный, либо верный письменный,
-- либо верный с выбором варианта. Учитываются и прежние прохождения.
create or replace function public.study_leaderboard_members(metric text, start_at integer default 0)
returns table(member_id uuid, display_name text, score bigint, mine boolean)
language sql stable security definer set search_path = '' as $$
  select p.id, coalesce(private.public_label(p.nick), private.public_label(p.name), 'Участник'),
         v.score, coalesce(t.owner = auth.uid(), false)
  from private.study_totals t join public.profiles p on p.id = t.owner
  cross join lateral (
    select case metric
      when 'recipes' then t.recipes
      when 'streak' then t.streak
      when 'tests' then t.attempts - t.mistakes - t.recipes
      when 'mistakes' then t.mistakes  -- для старых версий приложения
    end as score
  ) v
  where v.score > 0 or metric = 'mistakes'
  order by case when metric = 'mistakes' then v.score else -v.score end, t.attempts desc, t.owner
  limit 21 offset greatest(start_at, 0);
$$;

revoke all on function public.study_leaderboard_members(text, integer) from public;
grant execute on function public.study_leaderboard_members(text, integer) to anon, authenticated;
notify pgrst, 'reload schema';
commit;
