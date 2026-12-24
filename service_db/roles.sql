-- 역할 생성. DB 소유자가 SQL로 실행한다(Neon 화면에서 만들지 않는다). 다시 실행해도 된다.
-- 비밀번호는 여기에 적지 않는다. pipeline/service_db.py가 따로 정하고, 정하기 전에는 비밀번호로 로그인할 수 없다.
do $$
declare r text;
begin
  foreach r in array array['publisher', 'app_user'] loop
    if not exists (select 1 from pg_roles where rolname = r) then
      execute format('create role %I login nosuperuser nocreatedb nocreaterole noreplication nobypassrls', r);
    end if;
    if exists (select 1 from pg_roles where rolname = r and (rolsuper or rolcreatedb or rolcreaterole or rolreplication or rolbypassrls)) then
      raise exception '% 역할에 허용하지 않은 권한이 있습니다', r;      -- 관리 화면에서 만들면 RLS를 우회할 수 있다
    end if;
  end loop;
  alter role app_user set statement_timeout = '10s';
  alter role app_user set idle_in_transaction_session_timeout = '10s';
  -- 슬롯 비우기의 60초 간격은 앱 트랜잭션이 30초를 넘지 않는다는 조건에서 안전하다(PostgreSQL 17부터 지원).
  if current_setting('server_version_num')::int >= 170000 then alter role app_user set transaction_timeout = '30s'; end if;
end $$;
