begin;
create table if not exists private.feedback_admins (
  account uuid primary key references auth.users(id) on delete cascade
);
create table if not exists private.feedback (
  id uuid primary key, created_at timestamptz not null default now(),
  sender uuid references auth.users(id) on delete set null,
  message text not null check(length(message) between 1 and 2000),
  section text not null check(length(section)<=200),
  version text not null check(length(version)<=32),
  browser text not null check(length(browser)<=200),
  status text not null default 'new' check(status in ('new','read','archive')),
  note text not null default '' check(length(note)<=2000),
  reply text not null default '' check(length(reply)<=2000)
);
create index if not exists feedback_time on private.feedback(created_at desc);
alter table private.feedback_admins enable row level security;
alter table private.feedback enable row level security;
revoke all on private.feedback_admins,private.feedback from public,anon,authenticated;

create or replace function public.send_feedback(ticket uuid, message text, section text, version text, browser text)
returns boolean language plpgsql security definer set search_path='' as $$
begin
  if $2 is null or $2 !~ '[^[:space:]]' then return false; end if;
  perform pg_advisory_xact_lock(723095);
  if exists(select from private.feedback f where f.id=$1) then return true; end if;
  if (select count(*) from private.feedback f where f.created_at>now()-interval '1 minute'
      and f.sender is not distinct from auth.uid()) >= (case when auth.uid() is null then 30 else 6 end)
    then return false; end if;
  insert into private.feedback(id,sender,message,section,version,browser)
  values($1,auth.uid(),trim($2),$3,$4,$5);
  return true;
end $$;

create or replace function public.feedback_inbox()
returns jsonb language sql stable security definer set search_path='' as $$
  select case when exists(select from private.feedback_admins where account=auth.uid())
  then (select coalesce(jsonb_agg(to_jsonb(items) order by created_at desc),'[]'::jsonb) from (
    select f.id,f.created_at,f.message,f.section,f.version,f.browser,f.status,f.note,f.reply,
      f.sender is not null as can_reply,
      coalesce(private.public_label(p.nick),private.public_label(p.name),'Аноним') as author
    from private.feedback f left join public.profiles p on f.sender=p.id
  ) items) end
$$;

create or replace function public.manage_feedback(ticket uuid, action text, content text default '')
returns boolean language plpgsql security definer set search_path='' as $$
begin
  if not exists(select from private.feedback_admins where account=auth.uid()) then return false; end if;
  if $2='delete' then delete from private.feedback where id=$1;
  elsif $2 in ('read','archive','new') then update private.feedback set status=$2 where id=$1;
  elsif $2='note' then update private.feedback set note=$3 where id=$1;
  elsif $2='reply' and $3 ~ '[^[:space:]]' then
    update private.feedback set reply=trim($3),status=case when status='new' then 'read' else status end
      where id=$1 and sender is not null;
  else return false; end if;
  return found;
end $$;

create or replace function public.feedback_replies()
returns table(message text,reply text) language sql stable security definer set search_path='' as $$
  select f.message,f.reply from private.feedback f where f.sender=auth.uid() and f.reply<>''
  order by f.created_at desc limit 50
$$;
revoke all on function public.send_feedback(uuid,text,text,text,text) from public;
grant execute on function public.send_feedback(uuid,text,text,text,text) to anon,authenticated;
revoke all on function public.feedback_inbox(),public.manage_feedback(uuid,text,text),public.feedback_replies() from public,anon;
grant execute on function public.feedback_inbox(),public.manage_feedback(uuid,text,text),public.feedback_replies() to authenticated;
notify pgrst,'reload schema';
commit;
