begin;

alter table public.profiles add column bio text not null default ''
  check (char_length(bio) <= 500);
grant update (bio) on public.profiles to authenticated;

drop function if exists public.study_member_profile(uuid);
create function public.study_member_profile(member uuid)
returns table(name text, nick text, avatar text, bio text,
              recipes bigint, streak bigint, mistakes bigint)
language sql stable security definer set search_path = '' as $$
  select coalesce(private.public_label(p.name), 'Участник'), private.public_label(p.nick),
         p.avatar, p.bio, t.recipes, t.streak, t.mistakes
  from private.study_totals t join public.profiles p on p.id = t.owner
  where t.owner = member;
$$;

revoke all on function public.study_member_profile(uuid) from public, anon, authenticated;
grant execute on function public.study_member_profile(uuid) to anon, authenticated;
notify pgrst, 'reload schema';
commit;
