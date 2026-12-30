-- Run with psql -X -v ON_ERROR_STOP=1 -f tests/sql/backup_rls.sql
-- against a disposable empty PostgreSQL database as its administrator.
begin;
create role anon nologin;
create role authenticated nologin;
create schema auth;
create table auth.users (id uuid primary key);
create function auth.uid() returns uuid language sql stable as
$$ select (current_setting('request.jwt.claims', true)::jsonb ->> 'sub')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as
$$ select current_setting('request.jwt.claims', true)::jsonb $$;
grant usage on schema auth to authenticated;
insert into auth.users values ('00000000-0000-4000-8000-000000000011'),
                              ('00000000-0000-4000-8000-000000000022');
\ir ../../supabase/migrations/20261217000000_devmate_backups.sql

set local role authenticated;
set local request.jwt.claims = '{"sub":"00000000-0000-4000-8000-000000000011"}';
insert into public.devmate_backups values (auth.uid(), 1, '{"schema_version":"2.0","records":[]}');
update public.devmate_backups set revision = 2 where owner = auth.uid() and revision = 1;
do $$
begin
    if (select revision from public.devmate_backups) <> 2 then
        raise exception 'Owner write or read did not work';
    end if;
    begin
        update public.devmate_backups set owner = '00000000-0000-4000-8000-000000000022';
        raise exception 'Owner reassignment succeeded';
    exception when insufficient_privilege then null;
    end;
    begin
        update public.devmate_backups set revision = 4;
        raise exception 'Revision jump succeeded';
    exception when check_violation then null;
    end;
    begin
        update public.devmate_backups set revision = 3, backup =
          '{"schema_version":"2.0","records":[{"portable":false}]}';
        raise exception 'Nonportable record was accepted';
    exception when check_violation then null;
    end;
end $$;

set local request.jwt.claims = '{"sub":"00000000-0000-4000-8000-000000000022"}';
do $$
begin
    if exists (select from public.devmate_backups) then
        raise exception 'Another account can read the backup';
    end if;
    update public.devmate_backups set revision = 3;
    if found then raise exception 'Another account can update the backup'; end if;
    begin
        insert into public.devmate_backups values ('00000000-0000-4000-8000-000000000011', 1,
                                                 '{"schema_version":"2.0","records":[]}');
        raise exception 'Another account was able to claim ownership';
    exception when insufficient_privilege then null;
    end;
end $$;

set local request.jwt.claims = '{"sub":"00000000-0000-4000-8000-000000000011","is_anonymous":true}';
do $$
begin
    if exists (select from public.devmate_backups) then
        raise exception 'Anonymous identity can read an account backup';
    end if;
end $$;
set local role anon;
do $$
begin
    begin
        perform * from public.devmate_backups;
        raise exception 'Anonymous role can read accounts';
    exception when insufficient_privilege then null;
    end;
end $$;
rollback;
