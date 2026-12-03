begin;
create or replace function public.study_ranking_version(metric text)
returns text language sql stable security definer set search_path = '' as $$
  select md5(coalesce(jsonb_agg(jsonb_build_array(m.member_id, m.display_name,
    m.score, m.mine, p.xmin::text) order by m.ordinality)::text, '[]'))
  from public.study_leaderboard_members(metric, 0) with ordinality m
  join public.profiles p on p.id = m.member_id;
$$;
revoke all on function public.study_ranking_version(text) from public;
grant execute on function public.study_ranking_version(text) to anon, authenticated;
notify pgrst, 'reload schema';
commit;
