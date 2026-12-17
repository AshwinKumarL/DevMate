create table public.devmate_backups (
    owner uuid primary key references auth.users(id) on delete cascade,
    revision integer not null check (revision > 0),
    backup jsonb not null check (
        octet_length(backup::text) <= 2000000
        and jsonb_typeof(backup) = 'object'
        and (backup - 'schema_version' - 'records') = '{}'::jsonb
        and backup @> '{"schema_version":"2.0"}'::jsonb
        and case when jsonb_typeof(backup -> 'records') = 'array'
                 then jsonb_array_length(backup -> 'records') <= 256
                 else false end
        and not jsonb_path_exists(backup, '$.records[*] ? (@.portable != true || !(exists(@.portable)))')
    )
);

alter table public.devmate_backups enable row level security;
revoke all on public.devmate_backups from public, anon, authenticated;
grant select, insert on public.devmate_backups to authenticated;
grant update (backup, revision) on public.devmate_backups to authenticated;

create policy own_backup_read on public.devmate_backups for select to authenticated
using (owner = (select auth.uid()) and not coalesce((select auth.jwt()) ->> 'is_anonymous', 'false') = 'true');
create policy own_backup_insert on public.devmate_backups for insert to authenticated
with check (owner = (select auth.uid()) and revision = 1
            and not coalesce((select auth.jwt()) ->> 'is_anonymous', 'false') = 'true');
create policy own_backup_update on public.devmate_backups for update to authenticated
using (owner = (select auth.uid()) and not coalesce((select auth.jwt()) ->> 'is_anonymous', 'false') = 'true')
with check (owner = (select auth.uid()) and not coalesce((select auth.jwt()) ->> 'is_anonymous', 'false') = 'true');

create function public.devmate_check_backup_revision() returns trigger
language plpgsql set search_path = ''
as $$
begin
    if new.owner <> old.owner or new.revision <> old.revision + 1 then
        raise check_violation using message = 'invalid backup revision';
    end if;
    return new;
end;
$$;

create trigger check_devmate_backup_revision before update on public.devmate_backups
for each row execute function public.devmate_check_backup_revision();
