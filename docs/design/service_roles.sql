-- 역할 생성. DB 소유자가 SQL로 실행한다(Neon 화면에서 만들지 않는다).
-- 비밀번호는 저장소에 적지 않고 환경 변수로 넘긴다. 값이 없으면 문법 오류로 멈춘다.
-- psql의 \password는 미리 암호화한 값을 보내므로 Neon에서 쓸 수 없다(neondatabase/neon#12984).
\getenv publisher_password PUBLISHER_PASSWORD
\getenv app_user_password APP_USER_PASSWORD
create role publisher login password :'publisher_password' nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
create role app_user  login password :'app_user_password' nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
alter role app_user set statement_timeout = '10s';
alter role app_user set idle_in_transaction_session_timeout = '10s';
-- 슬롯 비우기의 60초 간격은 앱 트랜잭션이 30초를 넘지 않는다는 조건에서 안전하다(PostgreSQL 17부터 지원).
select current_setting('server_version_num')::int >= 170000 as pg17 \gset
\if :pg17
alter role app_user set transaction_timeout = '30s';
\endif
