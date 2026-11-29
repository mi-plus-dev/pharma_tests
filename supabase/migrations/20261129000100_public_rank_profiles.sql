begin;

create function private.public_label(label text) returns text
language sql immutable set search_path = '' as $$
  select case when label !~ '[^[:space:]@]+@[^[:space:]@]+' then nullif(trim(label),'') end;
$$;
revoke all on function private.public_label(text) from public, anon, authenticated;

create function public.study_leaderboard_members(metric text, start_at integer default 0)
returns table(member_id uuid, display_name text, score bigint, mine boolean)
language sql stable security definer set search_path = '' as $$
  select p.id,coalesce(private.public_label(p.nick), private.public_label(p.name),'Участник'),v.score,coalesce(t.owner=auth.uid(),false)
  from private.study_totals t join public.profiles p on p.id=t.owner
  cross join lateral (select case metric when 'recipes' then t.recipes when 'streak' then t.streak when 'mistakes' then t.mistakes end as score) v
  where v.score>0 or metric='mistakes'
  order by case when metric='mistakes' then v.score else -v.score end,t.attempts desc,t.owner
  limit 21 offset greatest(start_at,0);
$$;

create or replace function public.study_leaderboard(metric text, start_at integer default 0)
returns table(display_name text, score bigint, mine boolean)
language sql stable security definer set search_path = '' as $$
  select m.display_name,m.score,m.mine from public.study_leaderboard_members(metric,start_at) m;
$$;

create function public.study_member_profile(member uuid)
returns table(name text, nick text, avatar text, recipes bigint, streak bigint, mistakes bigint)
language sql stable security definer set search_path = '' as $$
  select coalesce(private.public_label(p.name),'Участник'), private.public_label(p.nick), p.avatar,
         t.recipes,t.streak,t.mistakes
  from private.study_totals t join public.profiles p on p.id=t.owner
  where t.owner=member;
$$;

revoke all on function public.study_leaderboard_members(text,integer), public.study_member_profile(uuid)
  from public, anon, authenticated;
grant execute on function public.study_leaderboard_members(text,integer), public.study_member_profile(uuid)
  to anon, authenticated;
notify pgrst, 'reload schema';
commit;
