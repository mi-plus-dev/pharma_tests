begin;
create or replace function public.study_member_avatars(members uuid[])
returns table(member_id uuid, avatar text)
language sql stable security definer set search_path = '' as $$
  select p.id, p.avatar
  from public.profiles p
  where array_ndims(members) = 1 and p.id = any(members[1:10])
    and exists (select 1 from private.study_answers a where a.owner = p.id);
$$;
revoke all on function public.study_member_avatars(uuid[]) from public, anon, authenticated;
grant execute on function public.study_member_avatars(uuid[]) to anon, authenticated;
notify pgrst, 'reload schema';
commit;
