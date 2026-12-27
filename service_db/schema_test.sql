-- 서비스 DB 구조 검증. run_test.sh가 빈 임시 DB에서 실행한다. 모든 데이터는 가상이다.
\set ON_ERROR_STOP on
\set QUIET on
\pset format unaligned
\pset tuples_only on
set client_min_messages = notice;

create schema t;
grant usage on schema t to app_user, publisher;
create function t.eq(name text, actual bigint, expected bigint) returns void language plpgsql as $$
begin
  if actual is distinct from expected then raise exception '실패: % (실제 %, 기대 %)', name, actual, expected; end if;
  raise notice '통과: % = %', name, actual;
end $$;
-- 실패해야 하는 문장이 정해진 오류 코드로 실패하는지 확인한다.
create function t.fails(name text, stmt text, code text) returns void language plpgsql as $$
begin
  begin execute stmt;
  exception when others then
    if sqlstate = code then raise notice '통과: % (%)', name, sqlstate; return; end if;
    raise exception '실패: % (다른 오류 % %)', name, sqlstate, sqlerrm;
  end;
  raise exception '실패: % (거부되지 않음)', name;
end $$;
create function t.ctx(univ int, uid int, role text, person uuid default null) returns void language sql as $$
  select set_config('app.university_id', coalesce(univ::text, ''), true), set_config('app.user_id', coalesce(uid::text, ''), true),
         set_config('app.role', coalesce(role, ''), true), set_config('app.person_key', coalesce(person::text, ''), true) $$;
create function t.k(kind text, univ int, n int) returns uuid language sql immutable as $$ select md5(kind||univ||'-'||n)::uuid $$;

insert into svc.university values (1,'GAON','가온대학교','KR-26'), (2,'NURI','누리대학교','KR-48');
insert into svc.sso_config values ('https://idp.example/gaon',1,'web'), ('https://idp.example/nuri',2,'web'), ('https://idp.example/platform',null,'web');
insert into svc.sso_config values ('demo:GAON',1,'demo');
insert into svc.user_account(university_id, issuer, subject, role, person_key) values
  (1,'https://idp.example/gaon','stu','STUDENT', t.k('s',1,10)), (1,'https://idp.example/gaon','prof','PROFESSOR', t.k('p',1,3)),
  (1,'https://idp.example/gaon','career','CAREER_STAFF', null),  (1,'https://idp.example/gaon','proj','PROJECT_STAFF', null),
  (1,'https://idp.example/gaon','admin','UNIV_ADMIN', null),     (2,'https://idp.example/nuri','admin','UNIV_ADMIN', null),
  (null,'https://idp.example/platform','plat','PLATFORM_ADMIN', null), (null,'https://idp.example/platform','ops','DATA_OPERATOR', null);
insert into svc.user_account(university_id, issuer, subject, role, is_active) values (1,'https://idp.example/gaon','left','CAREER_STAFF', false);
select t.fails('대학 발급자로 플랫폼 계정 생성 거부(외래키)', $q$insert into svc.user_account(issuer,subject,role) values ('https://idp.example/gaon','x','PLATFORM_ADMIN')$q$, '23503');
select t.fails('플랫폼 발급자로 대학 계정 생성 거부(외래키)', $q$insert into svc.user_account(university_id,issuer,subject,role) values (1,'https://idp.example/platform','x','UNIV_ADMIN')$q$, '23503');

-- 설계 규모로 한 슬롯을 채운다: 학생 8,600 / 성적 10만 / LMS 5만 / 비교과 1만 / 실습 2,400 / 취업 3,600
create procedure t.load(target text) language plpgsql as $$
declare u int; ns int; ng int;
begin
  for u in 1..2 loop
    perform t.ctx(u, null, null);
    ns := case u when 1 then 5160 else 3440 end; ng := case u when 1 then 2160 else 1440 end;   -- 앞쪽 ng명이 졸업자
    insert into svc.department select target, u, 'D'||d, '학과'||d, '단과대' from generate_series(1,8) d;
    insert into svc.professor select target, u, t.k('p',u,n), 'D'||(n%8+1) from generate_series(0,100) n;   -- 100번은 현재 담당 학생이 없음
    insert into svc.student select target, u, t.k('s',u,n), 'D'||(n%8+1), case when n<=ng then 'GRADUATED' else 'ENROLLED' end,
      case when n<=ng then null else n%4+1 end, 2020+n%6, case when n<=ng then make_date(2024+n%3,2,20) end from generate_series(1,ns) n;
    insert into svc.student_scope select target, u, t.k('s',u,n), n<=ng or n%4+1=4, n%6=0 from generate_series(1,ns) n;
    insert into svc.student_pii select target, u, t.k('s',u,n), 'S'||u||lpad(n::text,8,'0'), '가상'||n, '000-0000-'||lpad((n%10000)::text,4,'0'), 's'||n||'@example.invalid' from generate_series(1,ns) n;
    insert into svc.advisor_assignment select target, u, t.k('s',u,n), t.k('p',u,n%100), '2024-03-01', null from generate_series(ng+1,ns) n;
    insert into svc.advisor_assignment select target, u, t.k('s',u,n), t.k('p',u,100), '2023-03-01', '2024-02-29' from generate_series(ng+1,ng+50) n;   -- 100번은 지난 담당만 있음
    insert into svc.grade_record select target, u, g, t.k('s',u,(g%ns)+1), '교과목 '||g%400, 2021+g%5, '1', 3, g%20<>0 from generate_series(1, ns*12) g;
    insert into svc.grade_score select target, u, g, t.k('s',u,(g%ns)+1), 60+g%41, 'B+' from generate_series(1, ns*12) g;
    insert into svc.lms_enrollment select target, u, g, t.k('s',u,(g%ns)+1), '온라인 교육 '||g%100, 'COMPLETED', 100, now() from generate_series(1, ns*6) g;
    insert into svc.employment select target, u, t.k('s',u,n), 2024+n%3, 'EMP_HEALTH_INS', '가상기업'||n%150, 'KR-26', '2025-03-02' from generate_series(1,ng) n;
    insert into svc.company select target, u, 'C'||c, '가상기업'||c, 'KR-26', '2024-01-01', '2026-12-31' from generate_series(1,75) c;
    insert into svc.internship select target, u, 'I'||n, t.k('s',u,n*6), 'C'||(n%75+1), 2024, '2024-07-01', '2024-08-01', 'COMPLETED' from generate_series(1,ns/6) n;
    insert into svc.program_participation select target, u, g, t.k('s',u,(g%ns)+1), '비교과 '||g%60, 2025, 'COMPLETED' from generate_series(1, ns*7/6) g;
  end loop;
end $$;
grant execute on all functions in schema t to app_user, publisher;
grant execute on all procedures in schema t to app_user, publisher;

\echo '── 게시 계정'
set role publisher;
select t.eq('첫 게시는 비활성 슬롯 b를 비운다', (svc.reset_inactive_slot() = 'b')::int, 1);
begin; call t.load('b'); commit;
select svc.analyze_inactive_slot();
begin; select t.ctx(1,null,null) \g /dev/null
  select t.fails('활성 슬롯에 쓰기 거부', $q$insert into svc.department values ('a',1,'X','x','x')$q$, '42501');
  select t.fails('문맥과 다른 대학에 쓰기 거부', $q$insert into svc.department values ('b',2,'X','x','x')$q$, '42501');
  select t.fails('원천 코드 UNKNOWN을 그대로 게시 거부', $q$insert into svc.employment(slot,university_id,student_key,survey_year,outcome_code) values ('b',1,t.k('s',1,3000),2026,'UNKNOWN')$q$, '23514');
  select t.fails('취업이 아닌 졸업자의 직장 정보 거부', $q$insert into svc.employment(slot,university_id,student_key,survey_year,outcome_code,company_name) values ('b',1,t.k('s',1,3000),2026,'UNKNOWN_QUARANTINED','x')$q$, '23514');
  select t.fails('한 졸업자에게 상태 2행 거부', $q$insert into svc.employment(slot,university_id,student_key,survey_year,outcome_code) values ('b',1,t.k('s',1,1),2020,'NOT_EMPLOYED')$q$, '23505');
  select t.fails('없는 학생의 성적 거부(외래키)', $q$insert into svc.grade_record values ('b',1,-1,gen_random_uuid(),'x',2025,'1',3,true)$q$, '23503');
  select t.fails('게시 계정의 직접 TRUNCATE 거부', 'truncate svc.student_a', '42501');
commit;
begin; select t.ctx(1,null,null) \g /dev/null
create temp table stage (like svc.department);
copy stage from stdin with (format csv);
b,1,D9,학과9,단과대
\.
insert into svc.department select * from stage;
select t.eq('임시 테이블 경유 적재', (select count(*) from svc.department where department_key='D9'), 1);
rollback;
\set ON_ERROR_STOP off
\set VERBOSITY sqlstate
\echo '아래 0A000은 기대한 오류(RLS 테이블에 직접 COPY 불가)'
copy svc.department from stdin with (format csv);
b,1,D9,학과9,단과대
\.
\set VERBOSITY default
\set ON_ERROR_STOP on
select t.eq('직접 COPY가 0A000으로 거부됨', (:'LAST_ERROR_SQLSTATE' = '0A000')::int, 1);

\echo '── 전환 전: 앱에는 아직 보이지 않는다'
set role app_user;
begin; select t.ctx(1,3,'CAREER_STAFF') \g /dev/null
select t.eq('전환 전 비활성 슬롯은 앱에 0행', (select count(*) from svc.student), 0); commit;

set role publisher;
begin;
  select svc.switch_active_slot('b') \g /dev/null
  select t.ctx(1,null,null) \g /dev/null
  insert into svc.release values ('r1-gaon',1,'2026-12-23');
  insert into svc.published_university values (1,'r1-gaon','2026-12-23','SUCCEEDED');
  insert into svc.metric_value(release_id,university_id,metric_code,formula_version,ref_year,period_state,department_key,status,numerator,denominator,value)
    values ('r1-gaon',1,'EMP_RATE',1,2026,'PROVISIONAL','*','OK',60,100,60), ('r1-gaon',1,'EMP_RATE',1,2026,'PROVISIONAL','D1','OK',30,50,60), ('r1-gaon',1,'EMP_RATE',1,2026,'PROVISIONAL','D2','SUPPRESSED',null,null,null);
  -- 달성률·증가율 뷰 확인용. 뒤의 조회 건수에 섞이지 않도록 되돌린다
  savepoint progress;
  insert into svc.metric_value(release_id,university_id,metric_code,formula_version,ref_year,period_state,status,value,target_state,target_value,base_year,base_value) values
    ('r1-gaon',1,'M1',1,2026,'PROVISIONAL','OK',92.0,'SET',90,2025,60), ('r1-gaon',1,'M2',1,2026,'PROVISIONAL','OK',54.0,'SET',60,2025,60), ('r1-gaon',1,'M3',1,2026,'PROVISIONAL','OK',179.9,'SET',0,2025,200),
    ('r1-gaon',1,'M4',1,2026,'PROVISIONAL','SUPPRESSED',null,'SET',90,2025,60), ('r1-gaon',1,'M5',1,2026,'PROVISIONAL','NOT_COMPUTABLE',null,'SET',90,2025,60), ('r1-gaon',1,'M6',1,2026,'PROVISIONAL','OK',1,'VERSION_MISMATCH',null,null,null),
    ('r1-gaon',1,'M7',1,2026,'PROVISIONAL','OK',1,'NONE',null,null,null), ('r1-gaon',1,'M8',1,2026,'PROVISIONAL','SUPPRESSED',null,'NONE',null,null,null);
  set local role app_user;
  select t.ctx(1,5,'UNIV_ADMIN') \g /dev/null
  select t.eq('달성률·증가율이 참조 계산과 다른 행', (select count(*) from (values
      ('M1','OK',102.2,'ACHIEVED','OK',53.3,32.0), ('M2','OK',90.0,'IN_PROGRESS','OK',-10.0,-6.0), ('M3','NOT_COMPUTABLE',null,null,'OK',-10.1,-20.1),
      ('M4','SUPPRESSED',null,null,'SUPPRESSED',null,null), ('M5','NOT_COMPUTABLE',null,null,'NOT_COMPUTABLE',null,null),
      ('M6','NOT_COMPUTABLE',null,null,'NOT_COMPUTABLE',null,null), ('M7','NOT_APPLICABLE',null,null,'NOT_APPLICABLE',null,null),
      ('M8','NOT_APPLICABLE',null,null,'NOT_APPLICABLE',null,null)) e(metric_code, a, b, c, d, f, g)
    left join svc.metric_progress p using (metric_code)
    where (p.achievement_status, p.achievement_pct, p.achievement_level, p.growth_status, p.growth_pct, p.growth_diff) is distinct from (e.a, e.b, e.c, e.d, e.f, e.g)), 0);
  set local role publisher; select t.ctx(1,null,null) \g /dev/null
  insert into svc.metric_value(release_id,university_id,metric_code,formula_version,ref_year,period_state,department_key,status,value) values
    ('r1-gaon',1,'Y1',1,2025,'FINAL','*','OK',62.5), ('r1-gaon',1,'Y1',1,2026,'PROVISIONAL','*','OK',60.0), ('r1-gaon',1,'Y1',1,2026,'PROVISIONAL','D1','OK',70.0),
    ('r1-gaon',1,'Y2',1,2025,'FINAL','*','SUPPRESSED',null), ('r1-gaon',1,'Y2',1,2026,'PROVISIONAL','*','OK',60.0),
    ('r1-gaon',1,'Y3',1,2025,'FINAL','*','OK',60.0), ('r1-gaon',1,'Y3',1,2026,'PROVISIONAL','*','SUPPRESSED',null),
    ('r1-gaon',1,'Y4',1,2025,'FINAL','*','NOT_COMPUTABLE',null), ('r1-gaon',1,'Y4',1,2026,'PROVISIONAL','*','OK',60.0),
    ('r1-gaon',1,'Y5',1,2025,'FINAL','*','OK',60.0), ('r1-gaon',1,'Y5',2,2026,'PROVISIONAL','*','OK',60.0),
    ('r1-gaon',1,'Y6',1,2025,'FINAL','*','SUPPRESSED',null), ('r1-gaon',1,'Y6',1,2026,'PROVISIONAL','*','NOT_COMPUTABLE',null), ('r1-gaon',1,'Y7',1,0,null,'*','OK',3);
  set local role app_user; select t.ctx(1,5,'UNIV_ADMIN') \g /dev/null
  select t.eq('전년 비교가 정의서와 다른 행 (Y5는 산식 버전이 다름)', (select count(*) from (values ('Y1','*','OK',-2.5), ('Y1','D1','NOT_COMPUTABLE',null), ('Y2','*','SUPPRESSED',null),
      ('Y3','*','SUPPRESSED',null), ('Y4','*','NOT_COMPUTABLE',null), ('Y5','*','NOT_COMPUTABLE',null), ('Y6','*','SUPPRESSED',null), ('Y7','*','NOT_APPLICABLE',null)) e(metric_code, department_key, a, b)
    left join svc.metric_progress p on p.metric_code = e.metric_code and p.department_key = e.department_key and p.ref_year <> 2025
    where (p.yoy_status, p.yoy_diff) is distinct from (e.a, e.b)), 0);
  select t.ctx(2,6,'UNIV_ADMIN') \g /dev/null
  select t.eq('다른 대학 관리자에게 달성률 뷰도 보이지 않음', (select count(*) from svc.metric_progress where university_id = 1), 0);
  select t.ctx(1,1,'STUDENT', t.k('s',1,10)) \g /dev/null
  select t.eq('학생에게 달성률 뷰도 보이지 않음', (select count(*) from svc.metric_progress), 0);
  rollback to savepoint progress;
  select t.fails('시트에 없는 지표에 목표값 저장 거부', $q$insert into svc.metric_value(release_id,university_id,metric_code,formula_version,ref_year,period_state,status,value,target_value) values ('r1-gaon',1,'M9',1,2026,'PROVISIONAL','OK',1,90)$q$, '23514');
  select t.fails('연도가 있는데 상태가 없는 지표 거부', $q$insert into svc.metric_value(release_id,university_id,metric_code,formula_version,ref_year,status,value) values ('r1-gaon',1,'M9',1,2026,'OK',1)$q$, '23514');
  select t.fails('값이 없는 정상 지표 거부', $q$insert into svc.metric_value(release_id,university_id,metric_code,formula_version,ref_year,period_state,status) values ('r1-gaon',1,'M9',1,2026,'PROVISIONAL','OK')$q$, '23514');
  select t.fails('숨긴 지표에 숫자 저장 거부', $q$insert into svc.metric_value(release_id,university_id,metric_code,formula_version,ref_year,period_state,department_key,status,denominator) values ('r1-gaon',1,'EMP_RATE',1,2026,'PROVISIONAL','D3','SUPPRESSED',3)$q$, '23514');
  insert into svc.pipeline_run values ('run1',1,'EMPLOYMENT','2026-12-23','ACCEPTED',725,720,5,0,now(),now(),null);
  insert into svc.pipeline_year_count values ('run1',1,2026,723,720,3,0), ('run1',1,null,2,0,2,0);
  select t.fails('대조가 맞지 않는 연도별 건수 거부', $q$insert into svc.pipeline_year_count values ('run1',1,2025,723,720,2,0)$q$, '23514');
  select t.fails('같은 연도의 건수를 두 번 저장 거부', $q$insert into svc.pipeline_year_count values ('run1',1,2026,0,0,0,0)$q$, '23505');
  select t.fails('연도를 알 수 없는 건수를 두 번 저장 거부', $q$insert into svc.pipeline_year_count values ('run1',1,null,0,0,0,0)$q$, '23505');
  select t.fails('대조가 맞지 않는 승인 거부', $q$insert into svc.pipeline_run values ('run2',1,'EMPLOYMENT','2026-12-23','ACCEPTED',725,720,4,0,now(),now(),null)$q$, '23514');
  -- 건수가 하나라도 비면 비교 결과가 NULL이 되어 제약을 통과할 수 있으므로 열마다 확인한다
  select t.fails('건수가 빈 승인 거부: ' || c.name, format($q$insert into svc.pipeline_run values ('run3',1,'EMPLOYMENT','2026-12-23','ACCEPTED',%s,now(),now(),null)$q$, c.counts), '23514')
    from (values ('입력','null,720,5,0'), ('적재','725,null,5,0'), ('격리','725,720,null,0'), ('다시 읽은 중복','725,720,5,null')) c(name, counts);
  select t.fails('정해지지 않은 실행 상태 거부', $q$insert into svc.pipeline_run values ('run3',1,'EMPLOYMENT','2026-12-23','DONE',725,720,5,0,now(),now(),null)$q$, '23514');
  savepoint running;
  insert into svc.pipeline_run (run_id, university_id, source_code, as_of_date, status, started_at) values ('run3',1,'LMS','2026-12-23','RUNNING',now()), ('run4',1,'LMS','2026-12-23','FAILED',now());
  select t.eq('건수가 아직 없는 실행 중·실패 기록은 저장', (select count(*) from svc.pipeline_run where read_count is null), 2);
  rollback to savepoint running;
  select t.ctx(2,null,null) \g /dev/null
  insert into svc.release values ('r1-nuri',2,'2026-12-23');
  insert into svc.published_university values (2,'r1-nuri','2026-12-23','SUCCEEDED');
  insert into svc.metric_value(release_id,university_id,metric_code,formula_version,ref_year,period_state,status,numerator,denominator,value) values ('r1-nuri',2,'EMP_RATE',1,2026,'PROVISIONAL','OK',1,2,50);
commit;
select t.fails('게시 계정이 전환 시각을 직접 수정 거부', 'update svc.published_state set switched_at = ''-infinity''', '42501');
select t.fails('비어 있는 슬롯으로 전환 거부', $q$select svc.switch_active_slot('a')$q$, 'P0001');
select t.fails('같은 슬롯으로 전환 거부', $q$select svc.switch_active_slot('b')$q$, 'P0001');
begin; select t.ctx(1,null,null) \g /dev/null
  insert into svc.quarantine_item values ('run1',1,'EMPLOYMENT','run0',7,'5501',null,'DUPLICATE_EXACT'), ('run1',1,'EMPLOYMENT','run1',7,'5502',null,'DUPLICATE_EXACT'), ('run1',1,'STUDENT','run1',7,null,'STATUS','CODE_UNMAPPED');
  select t.fails('격리 목록에 학번을 키로 저장 거부', $q$insert into svc.quarantine_item values ('run1',1,'STUDENT','run1',8,'2022010123',null,'CODE_UNMAPPED')$q$, '23514');
  select t.ctx(2,null,null) \g /dev/null
  select t.fails('다른 대학의 게시 참조 거부(외래키)', $q$update svc.published_university set release_id='r1-gaon'$q$, '23503');
  select t.fails('다른 대학의 실행에 격리 기록 거부(외래키)', $q$insert into svc.quarantine_item values ('run1',2,'EMPLOYMENT','run1',9,null,null,'X')$q$, '23503');
  select t.fails('다른 대학의 실행에 연도별 건수 기록 거부(외래키)', $q$insert into svc.pipeline_year_count values ('run1',2,2025,0,0,0,0)$q$, '23503');
  select t.fails('실패 원천 없는 실패 상태 거부', $q$update svc.published_university set last_attempt_status='FAILED'$q$, '23514');
commit;

\echo '── 같은 기준일 다시 게시'
begin; select t.ctx(1,null,null) \g /dev/null
  insert into svc.release values ('r2-gaon',1,'2026-12-23');
  insert into svc.metric_value(release_id,university_id,metric_code,formula_version,ref_year,period_state,department_key,status,numerator,denominator,value)
    values ('r2-gaon',1,'EMP_RATE',1,2026,'PROVISIONAL','*','OK',61,100,61), ('r2-gaon',1,'EMP_RATE',1,2026,'PROVISIONAL','D1','OK',31,50,62), ('r2-gaon',1,'EMP_RATE',1,2026,'PROVISIONAL','D2','SUPPRESSED',null,null,null);
  update svc.published_university set release_id='r2-gaon', last_attempt_at=now();
  delete from svc.release where release_id='r1-gaon';
commit;
begin; select t.ctx(1,null,null) \g /dev/null
  select t.eq('다시 게시한 뒤 게시 1건', (select count(*) from svc.release), 1), t.eq('이전 지표가 함께 정리됨', (select count(*) from svc.metric_value where release_id='r1-gaon'), 0),
         t.eq('현재 지표는 새 값', (select value::bigint from svc.metric_value m join svc.published_university p using (release_id) where department_key='*'), 61) \g /dev/null
commit;
\set ON_ERROR_STOP off
\set VERBOSITY sqlstate
\echo '아래 23505는 기대한 오류(옛 게시를 지우지 않으면 커밋 거부)'
begin; select t.ctx(1,null,null) \g /dev/null
insert into svc.release values ('r3-gaon',1,'2026-12-23');
commit;
\set VERBOSITY default
\set ON_ERROR_STOP on
select t.eq('옛 게시를 남긴 중복 게시는 23505', (:'LAST_ERROR_SQLSTATE' = '23505')::int, 1);
select t.fails('전환 직후 슬롯 비우기 거부', 'select svc.reset_inactive_slot()', 'P0001');

\echo '── 문맥이 없을 때'
reset role;
insert into svc.regulation_doc values (null,'공통 정의','1장','진학','공통'), (1,'가온 규정','1조','실습','가온'), (2,'누리 규정','1조','실습','누리');
insert into svc.ai_usage(user_id,university_id) values (4,1), (6,2);
set role app_user;
do $$ declare n text; c bigint; begin
  foreach n in array array['department','professor','student','student_scope','advisor_assignment','student_pii','grade_record','grade_score','lms_enrollment','employment','company','internship','program_participation',
    'release','published_university','metric_value','pipeline_run','pipeline_year_count','quarantine_item','university','sso_config','user_account','access_log','change_log','regulation_doc','ai_usage'] loop
    execute format('select count(*) from svc.%I', n) into c;
    if c <> 0 then raise exception '실패: 문맥 없이 %에서 % 행 노출', n, c; end if;
  end loop; raise notice '통과: 문맥 없이 26개 테이블 모두 0행';
end $$;
select t.eq('계정이 있으면 세션 시작', (select svc.start_session('https://idp.example/gaon','stu',sha256('one')))::int, 1);
select t.eq('세션으로 찾은 사용자는 정확히 1명', (select count(*) from svc.session_lookup(sha256('one')) where role='STUDENT' and university_id=1 and issuer='https://idp.example/gaon'), 1);
select t.eq('등록한 발급자는 찾고 체험 발급자는 찾지 못함', (select count(*) from svc.sso_lookup('https://idp.example/gaon')) * 10 + (select count(*) from svc.sso_lookup('demo:GAON')), 10);
select t.eq('다른 토큰은 0명', (select count(*) from svc.session_lookup(sha256('two'))), 0);
select t.eq('다른 발급자의 같은 subject는 세션 없음', (select svc.start_session('https://idp.example/nuri','stu',sha256('two')))::int, 0);
select t.eq('비활성 계정은 세션 없음', (select svc.start_session('https://idp.example/gaon','left',sha256('two')))::int, 0);
select t.fails('해시가 아닌 값은 세션으로 저장하지 않음', $q$select svc.start_session('https://idp.example/gaon','stu','one')$q$, '23514');
select t.fails('앱의 세션 테이블 조회 거부', 'select count(*) from svc.login_session', '42501');
select t.fails('앱의 세션 테이블 쓰기 거부', $q$insert into svc.login_session(token_hash,user_id) values (sha256('x'),1)$q$, '42501');
reset role;
update svc.user_account set is_active=false where subject='stu';
set role app_user; select t.eq('막은 계정의 세션은 0명', (select count(*) from svc.session_lookup(sha256('one'))), 0); reset role;
update svc.user_account set is_active=true where subject='stu';
update svc.login_session set expires_at=now()-interval '1 second';
set role app_user; select t.eq('끝난 세션은 0명', (select count(*) from svc.session_lookup(sha256('one'))), 0);
select t.eq('다른 사람의 로그인', (select svc.start_session('https://idp.example/gaon','prof',sha256('two')))::int, 1);
reset role; select t.eq('끝난 세션은 다음 로그인 때 지움', (select count(*) from svc.login_session), 1); set role app_user;
reset role;
update svc.user_account set display_name='교수' where subject='prof';
select t.eq('이름만 바꾸면 세션 유지', (select count(*) from svc.login_session), 1);
update svc.user_account set is_active=false where subject='prof';
select t.eq('계정을 막으면 세션 삭제', (select count(*) from svc.login_session), 0);
update svc.user_account set is_active=true where subject='prof';
set role app_user;
select t.eq('다시 풀어도 예전 세션은 0명', (select count(*) from svc.session_lookup(sha256('two'))), 0);
select t.eq('다시 로그인', (select svc.start_session('https://idp.example/gaon','prof',sha256('two')))::int, 1);
select t.eq('로그아웃하면 발급자를 돌려줌', (select svc.end_session(sha256('two')) = 'https://idp.example/gaon')::int, 1);
select t.eq('로그아웃한 세션은 0명', (select count(*) from svc.session_lookup(sha256('two'))), 0);
select t.eq('없는 세션의 로그아웃은 아무 일도 없음', (select svc.end_session(sha256('two')) is null)::int, 1);
select t.eq('로그인 화면에서 고르는 발급자', (select count(*) from svc.sso_choices()), 3);
select t.eq('로그인 전 SSO 설정은 요청한 발급자 1건', (select count(*) from svc.sso_lookup('https://idp.example/gaon') where university_id=1), 1);
select t.eq('등록되지 않은 발급자는 0건', (select count(*) from svc.sso_lookup('https://evil.example')), 0);
select t.fails('앱의 슬롯 전환 거부', $q$select svc.switch_active_slot('a')$q$, '42501');
select t.fails('자식 파티션 직접 조회 거부', 'select count(*) from svc.student_b', '42501');
select t.fails('앱의 슬롯 비우기 거부', 'select svc.reset_inactive_slot()', '42501');
select t.fails('앱의 상세 데이터 쓰기 거부', $q$insert into svc.department values ('a',1,'X','x','x')$q$, '42501');

\echo '── 역할별 조회 건수 (가온대, 기대값은 생성 규칙에서 따로 계산)'
begin; select t.ctx(1,1,'STUDENT', t.k('s',1,10)) \g /dev/null
  select t.eq('학생: 학생', (select count(*) from svc.student), 1), t.eq('학생: 개인정보', (select count(*) from svc.student_pii), 1),
         t.eq('학생: 원점수', (select count(*) from svc.grade_score), 12), t.eq('학생: 지표', (select count(*) from svc.metric_value), 0) \g /dev/null
commit;
begin; select t.ctx(1,2,'PROFESSOR', t.k('p',1,3)) \g /dev/null
  select t.eq('교수: 담당 학생', (select count(*) from svc.student), 30), t.eq('교수: 원점수', (select count(*) from svc.grade_score), 360),
         t.eq('교수: LMS', (select count(*) from svc.lms_enrollment), 180), t.eq('교수: 대학 전체 지표', (select count(*) from svc.metric_value where department_key='*'), 0) \g /dev/null
commit;
begin; select t.ctx(1,2,'PROFESSOR', t.k('p',1,96)) \g /dev/null
  select t.eq('교수: 소속 학과 지표', (select count(*) from svc.metric_value where department_key='D1'), 1), t.eq('교수: 다른 학과 지표', (select count(*) from svc.metric_value where department_key<>'D1'), 0) \g /dev/null
commit;
begin; select t.ctx(1,2,'PROFESSOR', t.k('p',1,100)) \g /dev/null
  select t.eq('담당이 모두 끝난 교수: 이전 담당 학생', (select count(*) from svc.student), 0), t.eq('담당이 모두 끝난 교수: 소속 학과 행', (select count(*) from svc.professor), 1) \g /dev/null
commit;
begin; select t.ctx(1,3,'CAREER_STAFF') \g /dev/null
  select t.eq('취업지원: 졸업자와 4학년', (select count(*) from svc.student), 2160+750), t.eq('취업지원: 취업', (select count(*) from svc.employment), 2160),
         t.eq('취업지원: 원점수', (select count(*) from svc.grade_score), 0), t.eq('취업지원: LMS', (select count(*) from svc.lms_enrollment), 0),
         t.eq('취업지원: 지표', (select count(*) from svc.metric_value), 3) \g /dev/null
commit;
begin; select t.ctx(1,4,'PROJECT_STAFF') \g /dev/null
  select t.eq('사업단: 실습 참여 학생', (select count(*) from svc.student), 860), t.eq('사업단: 실습', (select count(*) from svc.internship), 860),
         t.eq('사업단: 교과목', (select count(*) from svc.grade_record), 0), t.eq('사업단: 원점수', (select count(*) from svc.grade_score), 0),
         t.eq('사업단: 실행 이력', (select count(*) from svc.pipeline_run), 1),
         t.eq('사업단: 조사연도별 건수', (select count(*) from svc.pipeline_year_count), 0), t.eq('사업단: 격리 사유', (select count(*) from svc.quarantine_item), 0) \g /dev/null
commit;
begin; select t.ctx(1,5,'UNIV_ADMIN') \g /dev/null
  select t.eq('대학 관리자: 학생', (select count(*) from svc.student), 0), t.eq('대학 관리자: 개인정보', (select count(*) from svc.student_pii), 0),
         t.eq('대학 관리자: 지표', (select count(*) from svc.metric_value), 3), t.eq('대학 관리자: 소속 사용자', (select count(*) from svc.user_account), 6), t.eq('대학 관리자: 다른 대학 사용자', (select count(*) from svc.user_account where university_id is distinct from 1), 0),
         t.eq('대학 관리자: 실패 원천 등 게시 상태', (select count(*) from svc.published_university), 1),
         t.eq('대학 관리자: 다른 대학 지표를 조건으로 요청', (select count(*) from svc.metric_value where university_id=2), 0) \g /dev/null
  select t.fails('대학 관리자의 플랫폼 관리자 생성 거부', $q$insert into svc.user_account(university_id,issuer,subject,role) values (null,'https://idp.example/platform','x','PLATFORM_ADMIN')$q$, '42501');
  select t.fails('대학 관리자의 다른 대학 사용자 생성 거부', $q$insert into svc.user_account(university_id,issuer,subject,role) values (2,'https://idp.example/nuri','x','UNIV_ADMIN')$q$, '42501');
  select t.fails('기존 사용자를 플랫폼 관리자로 변경 거부', $q$update svc.user_account set role='PLATFORM_ADMIN' where user_id=3$q$, '42501');
  select t.fails('기존 사용자를 다른 대학으로 변경 거부', $q$update svc.user_account set university_id=2 where user_id=3$q$, '42501');
  select t.fails('기존 사용자의 대학을 비우기 거부', $q$update svc.user_account set university_id=null, role='DATA_OPERATOR' where user_id=3$q$, '42501');
  with u as (update svc.user_account set role='CAREER_STAFF' where user_id=5 returning 1) select t.eq('본인 역할 변경은 0행', (select count(*) from u), 0);
  with u as (update svc.user_account set is_active=false where user_id=4 returning 1) select t.eq('소속 사용자 비활성화는 허용', (select count(*) from u), 1);
  select t.fails('발급자와 대학이 어긋난 사용자 거부(외래키)', $q$insert into svc.user_account(university_id,issuer,subject,role) values (1,'https://idp.example/nuri','x','UNIV_ADMIN')$q$, '23503');
commit;
begin; select t.ctx(null,7,'PLATFORM_ADMIN') \g /dev/null
  select t.eq('플랫폼 관리자: 대학', (select count(*) from svc.university), 2), t.eq('플랫폼 관리자: SSO', (select count(*) from svc.sso_config), 4),
         t.eq('플랫폼 관리자: 학생', (select count(*) from svc.student), 0), t.eq('플랫폼 관리자: 지표', (select count(*) from svc.metric_value), 0), t.eq('플랫폼 관리자: 개인정보', (select count(*) from svc.student_pii), 0),
         t.eq('플랫폼 관리자: 열람 기록', (select count(*) from svc.access_log), 0) \g /dev/null
  with u as (insert into svc.user_account(university_id,issuer,subject,role) values (2,'https://idp.example/nuri','first','UNIV_ADMIN') returning 1) select t.eq('플랫폼 관리자의 첫 대학 관리자 등록', (select count(*) from u), 1);
  select t.fails('플랫폼 관리자의 교수 계정 생성 거부', $q$insert into svc.user_account(university_id,issuer,subject,role,person_key) values (2,'https://idp.example/nuri','x','PROFESSOR',gen_random_uuid())$q$, '42501');
  select t.fails('플랫폼 관리자의 플랫폼 관리자 생성 거부', $q$insert into svc.user_account(issuer,subject,role) values ('https://idp.example/platform','x','PLATFORM_ADMIN')$q$, '42501');
rollback;
begin; select t.ctx(null,8,'DATA_OPERATOR') \g /dev/null
  select t.eq('데이터 운영자: 실행 이력', (select count(*) from svc.pipeline_run), 1), t.eq('데이터 운영자: 조사연도별 건수', (select count(*) from svc.pipeline_year_count), 2), t.eq('데이터 운영자: 개인정보', (select count(*) from svc.student_pii), 0),
         t.eq('데이터 운영자: 학생', (select count(*) from svc.student), 0) \g /dev/null
commit;
begin; select t.ctx(2,4,'PROJECT_STAFF') \g /dev/null
  select t.eq('다른 대학 사업단에게 실행 이력은 0건', (select count(*) from svc.pipeline_run), 0); commit;
begin; select t.ctx(2,3,'CAREER_STAFF') \g /dev/null
  select t.eq('취업지원에게 조사연도별 건수는 0건', (select count(*) from svc.pipeline_year_count), 0);
  select t.eq('누리대 취업지원: 졸업자와 4학년', (select count(*) from svc.student), 1440+500), t.eq('누리대에서 가온대 학생', (select count(*) from svc.student where university_id=1), 0) \g /dev/null
commit;
select t.eq('연결 재사용 후 문맥 없음', (select count(*) from svc.student), 0);

\echo '── 열람 기록'
begin; select t.ctx(1,3,'CAREER_STAFF') \g /dev/null
  insert into svc.access_log(university_id,user_id,role,student_key,resource) values (1,3,'CAREER_STAFF',t.k('s',1,10),'student_detail');
  select t.fails('다른 사용자 이름으로 기록 거부', $q$insert into svc.access_log(university_id,user_id,role,student_key,resource) values (1,4,'CAREER_STAFF',gen_random_uuid(),'x')$q$, '42501');
  select t.fails('열람 기록 수정 거부', 'update svc.access_log set resource=''x''', '42501');
  select t.fails('열람 기록 삭제 거부', 'delete from svc.access_log', '42501');
commit;
begin; select t.ctx(1,5,'UNIV_ADMIN') \g /dev/null
  select t.eq('대학 관리자는 조사연도별 건수 조회', (select count(*) from svc.pipeline_year_count), 2);
  select t.eq('대학 관리자는 열람 기록 조회', (select count(*) from svc.access_log), 1); commit;
begin; select t.ctx(2,6,'UNIV_ADMIN') \g /dev/null
  select t.eq('다른 대학 관리자에게 조사연도별 건수는 0건', (select count(*) from svc.pipeline_year_count), 0);
  select t.eq('다른 대학 관리자의 열람 기록 조회', (select count(*) from svc.access_log), 0); commit;
begin; select t.ctx(null,8,'DATA_OPERATOR') \g /dev/null
  select t.eq('데이터 운영자의 열람 기록 조회', (select count(*) from svc.access_log), 0); commit;

\echo '── 체험 계정의 내려받기 한도'
begin; reset role;
  insert into svc.user_account(user_id, university_id, issuer, subject, role) overriding system value values (900,1,'demo:GAON','visitor','CAREER_STAFF');
  insert into svc.access_log(university_id,user_id,role,student_key,resource) values (1,3,'CAREER_STAFF',gen_random_uuid(),'REAL');
  create function t.look(uid int, what text, n int) returns void language sql as $$
    insert into svc.access_log(university_id,user_id,role,student_key,resource) select 1, uid, 'CAREER_STAFF', gen_random_uuid(), what from generate_series(1, n) $$;
  grant execute on function t.look to app_user;
  set local role app_user;
  select t.ctx(1,900,'CAREER_STAFF'), t.look(900,'STUDENT_DOWNLOAD',49999), t.look(900,'STUDENT_DOWNLOAD',1) \g /dev/null
  select t.fails('한 시간에 5만 명분을 넘는 내려받기 거부', $q$select t.look(900,'STUDENT_DOWNLOAD',1)$q$, 'DL001');
  select t.look(900,'STUDENT_DETAIL',1) \g /dev/null
  -- 이미 한도를 넘긴 상태
  reset role; select t.ctx(1,null,null), t.look(900,'STUDENT_DOWNLOAD',1) \g /dev/null
  set local role app_user;
  select t.ctx(1,3,'CAREER_STAFF'), t.look(3,'STUDENT_DOWNLOAD',3) \g /dev/null
  reset role;
  select t.eq('한도를 넘어도 상세는 열리고, 체험이 아닌 계정은 제한 없음', (select count(*) from svc.access_log where resource='STUDENT_DETAIL' and user_id=900) * 10 + (select count(*) from svc.access_log where resource='STUDENT_DOWNLOAD' and user_id=3), 13);
  -- 거절된 내려받기의 기록은 되돌아가도 번호는 되돌아가지 않는다
  select setval(pg_get_serial_sequence('svc.access_log','log_id'), (select max(log_id) from svc.access_log) + 250000) \g /dev/null
  set local role app_user;
  select t.ctx(1,900,'CAREER_STAFF') \g /dev/null
  select t.fails('거절이 쌓여 번호가 커져도 계속 거부', $q$select t.look(900,'STUDENT_DOWNLOAD',1)$q$, 'DL001');
  select t.look(900,'STUDENT_DETAIL',1) \g /dev/null
  reset role;
  select t.eq('번호가 커져도 최근 한 시간의 기록은 지우지 않음', (select count(*) from svc.access_log where user_id=900 and resource='STUDENT_DOWNLOAD'), 50001);
  update svc.access_log set accessed_at = now() - interval '61 minutes' where user_id = 900;
  set local role app_user;
  select t.look(900,'STUDENT_DOWNLOAD',1) \g /dev/null
  reset role;
  select t.eq('한 시간이 지나면 다시 받을 수 있음', (select count(*) from svc.access_log where user_id=900 and resource='STUDENT_DOWNLOAD' and accessed_at = now()), 1);
  select t.eq('체험 계정의 지난 기록은 최근 10만 번 안의 것만 남음', (select count(*) from svc.access_log where user_id=900), 2);
  select t.eq('체험이 아닌 계정의 기록은 지우지 않음', (select count(*) from svc.access_log where user_id=3 and resource in ('REAL','STUDENT_DOWNLOAD')), 4);
rollback;

\echo '── 변경 이력'
begin; select t.ctx(1,5,'UNIV_ADMIN'), set_config('app.client_ip', '192.0.2.7', true) \g /dev/null
  update svc.user_account set role='PROJECT_STAFF' where user_id=3;
  update svc.user_account set role='PROJECT_STAFF' where user_id=3;   -- 바뀐 것이 없으면 남기지 않는다
  select t.eq('바꾼 사람, 주소, 바뀐 열만 남음', (select count(*) from svc.change_log where user_id=5 and role='UNIV_ADMIN' and client_ip='192.0.2.7' and target='user_account' and target_key='3' and action='UPDATE'
    and before='{"role":"CAREER_STAFF"}' and after='{"role":"PROJECT_STAFF"}'), 1);
  select t.eq('화면에서 바꾼 것은 모두 1건', (select count(*) from svc.change_log where user_id=5 and target_key='3'), 1);
  select t.eq('대학 관리자에게 다른 대학의 이력은 0건', (select count(*) from svc.change_log where university_id is distinct from 1), 0);
  select t.fails('변경 이력 추가 거부', $q$insert into svc.change_log(for_platform,target,target_key,action) values (true,'university','1','UPDATE')$q$, '42501');
  select t.fails('변경 이력 수정 거부', 'update svc.change_log set user_id=1', '42501');
  select t.fails('변경 이력 삭제 거부', 'delete from svc.change_log', '42501');
  select t.fails('앱의 보관 기간 정리 거부', 'select svc.purge_logs()', '42501');
rollback;
begin; select t.ctx(null,7,'PLATFORM_ADMIN') \g /dev/null
  update svc.university set name='새 이름' where university_id=2;
  select t.eq('플랫폼 관리자: 대학의 변경 이력', (select count(*) from svc.change_log where target='university' and user_id=7 and before='{"name":"누리대학교"}' and after='{"name":"새 이름"}'), 1);
  select t.eq('플랫폼 관리자: 학생과 직원 계정의 이력은 0건', (select count(*) from svc.change_log where target='user_account' and coalesce(after->>'role', 'UNIV_ADMIN') not in ('UNIV_ADMIN','PLATFORM_ADMIN','DATA_OPERATOR')), 0);
rollback;
reset role;
begin;
  insert into svc.access_log(accessed_at,university_id,user_id,role,student_key,resource) select now()-i, 1,3,'CAREER_STAFF',gen_random_uuid(),'OLD' from unnest(array[interval '2 years 1 day', interval '2 years -1 day']) i;
  insert into svc.change_log(changed_at,for_platform,target,target_key,action) select now()-i, true,'university','OLD','UPDATE' from unnest(array[interval '3 years 1 day', interval '3 years -1 day']) i;
  set role publisher; select svc.purge_logs() \g /dev/null
  reset role;
  select t.eq('2년이 지난 열람 기록만 지움', (select count(*) from svc.access_log where resource='OLD'), 1), t.eq('3년이 지난 변경 이력만 지움', (select count(*) from svc.change_log where target_key='OLD'), 1) \g /dev/null
rollback;
set role app_user;

\echo '── 다음 게시: 누리대 실패, 직전 데이터를 옮겨 유지'
reset role; update svc.published_state set min_gap = '0'; set role publisher;
select t.eq('이번에는 슬롯 a를 비운다', (svc.reset_inactive_slot() = 'a')::int, 1);
begin; select t.ctx(2,null,null) \g /dev/null
  do $c$ declare n text; cols text; c1 bigint; c2 bigint; total bigint := 0; begin   -- 외래키 순서대로 모든 슬롯 테이블을 옮기고 대조
    foreach n in array array['department','professor','company','student','student_scope','advisor_assignment','student_pii','grade_record','grade_score','lms_enrollment','employment','internship','program_participation'] loop
      select string_agg(quote_ident(column_name), ',' order by ordinal_position) into cols from information_schema.columns where table_schema='svc' and table_name=n and column_name<>'slot';
      execute format('insert into svc.%I (slot,%s) select ''a'',%s from svc.%I where slot=''b''', n, cols, cols, n);
      execute format('select count(*) filter (where slot=''a''), count(*) filter (where slot=''b'') from svc.%I', n) into c1, c2;
      if c1 <> c2 or c1 = 0 then raise exception '실패: % 옮기기 대조 (% / %)', n, c1, c2; end if; total := total + c1;
    end loop; raise notice '통과: 슬롯 테이블 13개를 모두 옮기고 건수 일치 (%행)', total;
  end $c$;
  update svc.published_university set last_attempt_as_of='2026-12-24', last_attempt_status='FAILED', last_failed_sources='{LMS}';
  select svc.switch_active_slot('a') \g /dev/null
commit;
set role app_user;
begin; select t.ctx(2,3,'CAREER_STAFF') \g /dev/null
  select t.eq('옮긴 누리대 데이터 조회', (select count(*) from svc.student), 1940);
  select t.eq('기준일은 직전 성공, 시도는 실패로 표시', (select count(*) from svc.published_university p join svc.release r using (release_id) where r.as_of_date='2026-12-23' and p.last_attempt_status='FAILED' and p.last_failed_sources='{LMS}'), 1);
commit;
set role publisher;
select t.eq('슬롯 b를 비워도 활성 슬롯 a는 유지', (svc.reset_inactive_slot() = 'b')::int, 1);
begin; select t.ctx(2,null,null) \g /dev/null
  select t.eq('활성 슬롯 행 수', (select count(*) from svc.student where slot='a'), 3440), t.eq('비운 슬롯 행 수', (select count(*) from svc.student where slot='b'), 0) \g /dev/null
commit;

\echo '── AI가 찾는 문서와 하루 한도'
set role app_user;
begin; select t.ctx(1,3,'CAREER_STAFF') \g /dev/null
  select t.eq('공통 문서와 소속 대학의 문서만', (select count(*) * 10 + count(*) filter (where university_id = 2) from svc.regulation_doc), 20);
  select t.fails('앱의 문서 수정 거부', 'update svc.regulation_doc set body=''x''', '42501');
  select t.fails('앱의 문서 추가 거부', $q$insert into svc.regulation_doc values (1,'x','x','x','x')$q$, '42501');
  select t.fails('다른 사용자의 횟수 추가 거부', 'insert into svc.ai_usage(user_id,university_id) values (5,1)', '42501');
  select t.fails('다른 대학의 횟수로 추가 거부', 'insert into svc.ai_usage(user_id,university_id) values (3,2)', '42501');
  select t.fails('횟수를 정해서 추가 거부', 'insert into svc.ai_usage(user_id,university_id,questions) values (3,1,-100)', '42501');
  select t.fails('날짜를 정해서 추가 거부', $q$insert into svc.ai_usage(user_id,university_id,day) values (3,1,'2020-01-01')$q$, '42501');
  select t.fails('횟수 삭제 거부', 'delete from svc.ai_usage', '42501');
  select t.eq('다른 사람의 횟수는 0행', (select count(*) from svc.ai_usage), 0);
  do $q$ begin for i in 1..30 loop
    insert into svc.ai_usage(user_id,university_id) values (3,1) on conflict (user_id,day) do update set questions = 0;
  end loop; end $q$;
  select t.eq('0으로 고쳐도 1씩 늘어남', (select questions from svc.ai_usage), 30);
  select t.fails('하루 한도를 넘으면 거부', 'insert into svc.ai_usage(user_id,university_id) values (3,1) on conflict (user_id,day) do update set questions = 0', '23514');
  select t.eq('오늘의 날짜는 한국 시각', (select count(*) from svc.ai_usage where day = (now() at time zone 'Asia/Seoul')::date), 1);
rollback;
begin; select t.ctx(null,7,'PLATFORM_ADMIN') \g /dev/null
  select t.eq('대학이 없는 사용자에게 문서와 횟수는 0행', (select (select count(*) from svc.regulation_doc) + (select count(*) from svc.ai_usage)), 0);
  select t.fails('대학이 없는 사용자의 횟수 추가 거부', 'insert into svc.ai_usage(user_id,university_id) values (7,1)', '42501');
commit;

\echo '── CI 구조 검사'
reset role;
create view t.no_rls as select relname from pg_class where relnamespace='svc'::regnamespace and relkind in ('r','p') and relname<>'published_state' and not (relrowsecurity and relforcerowsecurity);
create view t.no_policy as select relname, c.command from pg_class t, (values ('select','r'), ('insert','a'), ('update','w'), ('delete','d')) c(command, code), unnest(array['app_user','publisher']) a
  where relnamespace='svc'::regnamespace and relkind in ('r','p') and not relispartition and relname<>'published_state' and has_table_privilege(a, t.oid, c.command)
  and not exists (select 1 from pg_policy p where p.polrelid=t.oid and (select oid from pg_roles where rolname=a) = any (p.polroles) and p.polcmd::text in (c.code,'*'));
select t.eq('RLS 강제가 빠진 테이블(파티션 포함, 예외 1개)', (select count(*) from t.no_rls), 0);
select t.eq('앱과 게시 계정에 읽거나 쓸 권한은 있는데 정책이 없는 테이블', (select count(*) from t.no_policy), 0);
begin;   -- 새 테이블에서 빠뜨리면 위의 두 검사가 찾는다
  create table svc.memo (university_id int); grant select, insert on svc.memo to app_user;
  select t.eq('RLS를 빠뜨린 새 테이블을 찾음', (select count(*) from t.no_rls where relname='memo'), 1), t.eq('읽기와 쓰기 정책을 빠뜨린 새 테이블을 찾음', (select count(*) from t.no_policy where relname='memo'), 2) \g /dev/null
  create policy app_read on svc.memo for select to app_user using (false);
  select t.eq('쓰기 정책만 빠뜨린 것도 찾음', (select count(*) from t.no_policy where relname='memo' and command='insert'), 1);
  alter table svc.memo enable row level security;
  select t.eq('RLS를 켜기만 하고 강제하지 않은 테이블을 찾음', (select count(*) from t.no_rls where relname='memo'), 1);
rollback;
select t.eq('앱·게시 계정에 직접 권한이 있는 파티션', (select count(*) from pg_class c, unnest(array['app_user','publisher']) r where relnamespace='svc'::regnamespace and relispartition and relkind='r' and has_table_privilege(r, c.oid, 'select,insert,update,delete,truncate')), 0);
select t.eq('security_invoker가 없는 뷰와 Materialized View', (select count(*) from pg_class where relnamespace='svc'::regnamespace and (relkind='m' or relkind='v' and not coalesce(reloptions::text ~ 'security_invoker=(true|on|1)', false))), 0);
select t.eq('허용 목록 밖의 SECURITY DEFINER', (select count(*) from pg_proc where pronamespace='svc'::regnamespace and prosecdef and proname not in ('sso_lookup','sso_choices','start_session','session_lookup','end_session','reset_inactive_slot','analyze_inactive_slot','switch_active_slot','end_sessions','log_change','purge_logs','limit_demo_log')), 0);
select t.eq('부모 파티션 테이블의 외래키', (select count(*) from pg_constraint k join pg_class c on c.oid=k.conrelid where c.relnamespace='svc'::regnamespace and c.relkind='p' and k.contype='f'), 0);
select t.eq('외래키가 없는 슬롯 파티션(학과·기업 제외)', (select count(*) from pg_class c where relnamespace='svc'::regnamespace and relispartition and relkind='r' and relname !~ '^(department|company)_[ab]$' and not exists (select 1 from pg_constraint k where k.conrelid=c.oid and k.contype='f')), 0);
select t.eq('반대 슬롯을 가리키는 외래키', (select count(*) from pg_constraint k join pg_class c on c.oid=k.conrelid join pg_class f on f.oid=k.confrelid where c.relnamespace='svc'::regnamespace and k.contype='f' and c.relispartition and f.relispartition and right(c.relname,2) <> right(f.relname,2)), 0);
select t.eq('슬롯 파티션에서 부모 파티션 테이블로 가는 외래키', (select count(*) from pg_constraint k join pg_class c on c.oid=k.conrelid join pg_class f on f.oid=k.confrelid where c.relnamespace='svc'::regnamespace and k.contype='f' and c.relispartition and f.relkind='p'), 0);
select t.eq('슬롯이 없는 테이블에서 슬롯 테이블로 가는 외래키', (select count(*) from pg_constraint k join pg_class c on c.oid=k.conrelid join pg_class f on f.oid=k.confrelid where c.relnamespace='svc'::regnamespace and k.contype='f' and not c.relispartition and (f.relispartition or f.relkind='p')), 0);
select t.eq('게시 계정에 권한이 있는 관리 테이블', (select count(*) from unnest(array['university','sso_config','user_account','access_log','change_log','login_session','regulation_doc','ai_usage']) n where has_table_privilege('publisher', 'svc.'||n, 'select,insert,update,delete,truncate') or has_any_column_privilege('publisher', 'svc.'||n, 'select,insert,update')), 0);
select t.eq('RLS 우회 권한이 있는 런타임 계정', (select count(*) from pg_roles where rolname in ('app_user','publisher') and (rolsuper or rolbypassrls)), 0);

\echo '── 실측: 두 슬롯을 모두 채운 크기와 조회 시간'
set role publisher;
begin; call t.load('b'); commit;
select svc.analyze_inactive_slot();
reset role;
select '슬롯 1개 크기: '||pg_size_pretty(sum(pg_total_relation_size(oid))) from pg_class where relnamespace='svc'::regnamespace and relispartition and relkind='r' and relname like '%\_b';
select '  '||relname||': '||pg_size_pretty(pg_total_relation_size(oid)) from pg_class where relnamespace='svc'::regnamespace and relispartition and relkind='r' and relname like '%\_b' order by pg_total_relation_size(oid) desc limit 4;
set role publisher; select svc.switch_active_slot('b') \g /dev/null
set role app_user;
begin; select t.ctx(1,2,'PROFESSOR', t.k('p',1,3)) \g /dev/null
\timing on
select '교수 담당 학생 원점수: '||count(*) from svc.grade_score;
select t.ctx(1,3,'CAREER_STAFF') \g /dev/null
select '취업지원 학생+개인정보+취업 조인: '||count(*) from svc.student s join svc.student_pii p using (university_id, student_key) join svc.employment e using (university_id, student_key);
\timing off
commit;
