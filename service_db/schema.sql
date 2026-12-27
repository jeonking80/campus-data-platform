-- 서비스 DB 구조. 설명은 docs/01_data-design.md 10장. psql과 pipeline/service_db.py가 함께 쓰므로 표준 SQL만 적는다.
-- 실행 계정: migrator. publisher와 app_user는 roles.sql로 먼저 만든다.

create schema svc;
grant usage on schema svc to app_user, publisher;

-- ── 1. 사용자 문맥 ─────────────────────────────────────────────
-- 트랜잭션이 끝난 연결에서는 값이 NULL이 아니라 ''로 남으므로 NULLIF가 필요하다.
create function svc.ctx_university() returns int  language sql stable as $$ select nullif(current_setting('app.university_id', true), '')::int $$;
create function svc.ctx_user()       returns int  language sql stable as $$ select nullif(current_setting('app.user_id', true), '')::int $$;
create function svc.ctx_role()       returns text language sql stable as $$ select nullif(current_setting('app.role', true), '') $$;
create function svc.ctx_ip()         returns inet language sql stable as $$ select nullif(current_setting('app.client_ip', true), '')::inet $$;
create function svc.ctx_person()     returns uuid language sql stable as $$ select nullif(current_setting('app.person_key', true), '')::uuid $$;

-- ── 2. 공용·관리 테이블 ─────────────────────────────────────────
-- 전체에 1행만 있는 게시 상태. 대학 정보가 없으므로 RLS 예외 목록에 둔다.
create table svc.published_state (
  only_row    boolean primary key default true check (only_row),
  active_slot text not null check (active_slot in ('a','b')),
  switched_at timestamptz not null default '-infinity',
  min_gap     interval not null default '60 seconds'
);
insert into svc.published_state(active_slot) values ('a');

create table svc.university (
  university_id int primary key,
  code      text not null unique,
  name      text not null,
  sido_code text not null
);
create table svc.sso_config (
  issuer        text primary key,
  university_id int references svc.university,      -- NULL: 플랫폼 소속
  client_id     text not null,
  is_platform   boolean generated always as (university_id is null) stored,
  unique (issuer, university_id),
  unique (issuer, is_platform)
);
create table svc.user_account (
  user_id       int generated always as identity primary key,
  university_id int references svc.university,      -- NULL: 플랫폼 소속
  issuer        text not null references svc.sso_config,
  subject       text not null,
  role          text not null,
  person_key    uuid,                               -- 학생 또는 교수의 가명 키
  display_name  text not null default '' check (length(display_name) <= 50),      -- 관리자가 알아보려고 적는 이름. 권한과 관계없다
  is_active     boolean not null default true,
  is_platform   boolean generated always as (university_id is null) stored,
  unique (issuer, subject),
  foreign key (issuer, university_id) references svc.sso_config (issuer, university_id),
  -- 위 외래키는 university_id가 NULL이면 검사하지 않으므로, 플랫폼 계정과 대학 발급자의 조합을 따로 막는다.
  foreign key (issuer, is_platform) references svc.sso_config (issuer, is_platform),
  check (role in ('STUDENT','PROFESSOR','CAREER_STAFF','PROJECT_STAFF','UNIV_ADMIN','PLATFORM_ADMIN','DATA_OPERATOR')),
  check ((role in ('PLATFORM_ADMIN','DATA_OPERATOR')) = (university_id is null)),
  check ((role in ('STUDENT','PROFESSOR')) = (person_key is not null))
);
-- 로그인 세션. 앱과 게시 계정에는 권한이 없고 6절의 함수로만 다룬다. 토큰은 쿠키에만 있고 여기에는 해시만 둔다.
create table svc.login_session (
  token_hash    bytea primary key check (octet_length(token_hash) = 32),
  user_id       int not null references svc.user_account on delete cascade,
  created_at    timestamptz not null default now(),
  expires_at    timestamptz not null default now() + interval '8 hours'
);
create index on svc.login_session (user_id);
create index on svc.login_session (expires_at);
create table svc.access_log (
  log_id        bigint generated always as identity primary key,
  accessed_at   timestamptz not null default now(),
  university_id int not null references svc.university,
  user_id       int not null references svc.user_account,
  role          text not null,
  student_key   uuid not null,
  resource      text not null,
  client_ip     inet default svc.ctx_ip()           -- 체험 계정은 남기지 않는다. 공개 데모를 찾은 실제 사람의 주소이기 때문이다
);
create index on svc.access_log (accessed_at);
-- 대학, SSO 설정, 계정을 누가 어떻게 바꿨는지. 트리거만 쓰며 앱에는 쓰기 권한이 없다. 대상이 지워져도 남도록 외래키를 두지 않는다.
create table svc.change_log (
  change_id     bigint generated always as identity primary key,
  changed_at    timestamptz not null default now(),
  university_id int,                                -- 바뀐 대상의 대학. NULL: 플랫폼
  for_platform  boolean not null,                   -- 플랫폼 관리자가 볼 것: 대학, SSO 설정, 관리자와 운영자의 계정
  user_id       int,                                -- 바꾼 사람. NULL: 화면이 아니라 migrator의 설치 작업
  role          text,
  client_ip     inet,
  target        text not null check (target in ('university','sso_config','user_account')),
  target_key    text not null,
  action        text not null check (action in ('INSERT','UPDATE','DELETE')),
  before        jsonb,                              -- 바뀐 열만
  after         jsonb
);
-- AI가 찾는 규정과 지표 정의. service_db/regulations.toml을 설치할 때마다 새로 넣으며 앱은 읽기만 한다.
create table svc.regulation_doc (
  university_id int references svc.university,      -- NULL: 모든 대학이 함께 보는 문서
  title    text not null,
  location text not null,                           -- 장이나 조항. 답변의 근거로 보인다
  keywords text not null,                           -- 본문과 다른 말로 물어도 찾도록 적어 둔 같은 뜻의 말
  body     text not null check (length(body) <= 3000),
  unique nulls not distinct (university_id, title, location)
);
-- 한 사람이 하루에 AI에 물은 횟수. 한도는 여기에만 있고, 앱은 0에서 시작하거나 줄일 수 없다.
create table svc.ai_usage (
  user_id       int not null references svc.user_account on delete cascade,
  university_id int not null references svc.university,
  day           date not null default (now() at time zone 'Asia/Seoul')::date,
  questions     int not null default 1 check (questions <= 30),
  primary key (user_id, day)
);
create function svc.count_question() returns trigger language plpgsql as $$
begin
  new.questions := old.questions + 1;
  return new;
end $$;
create trigger count_question before update on svc.ai_usage for each row execute function svc.count_question();

-- ── 3. 슬롯 테이블 (학생 상세) ──────────────────────────────────
create table svc.department (
  slot text not null, university_id int not null, department_key text not null,
  name text not null, college text not null,
  primary key (slot, university_id, department_key)
) partition by list (slot);
create table svc.student (
  slot text not null, university_id int not null, student_key uuid not null,
  department_key text not null, status_code text not null, grade_level smallint,
  admission_year smallint not null, graduated_on date,
  primary key (slot, university_id, student_key)
) partition by list (slot);
create table svc.student_scope (                    -- 역할별 조회 범위를 한 곳에서 판단
  slot text not null, university_id int not null, student_key uuid not null,
  career_scope boolean not null, project_scope boolean not null,
  primary key (slot, university_id, student_key)
) partition by list (slot);
create table svc.professor (
  slot text not null, university_id int not null, professor_key uuid not null, department_key text not null,
  primary key (slot, university_id, professor_key)
) partition by list (slot);
create table svc.advisor_assignment (
  slot text not null, university_id int not null, student_key uuid not null, professor_key uuid not null,
  started_on date not null, ended_on date,
  primary key (slot, university_id, student_key, professor_key, started_on)
) partition by list (slot);
create index on svc.advisor_assignment (university_id, professor_key);
create table svc.student_pii (
  slot text not null, university_id int not null, student_key uuid not null,
  student_no text not null, full_name text not null, phone text, email text,
  primary key (slot, university_id, student_key)
) partition by list (slot);
create table svc.grade_record (                     -- 교과목 이수 사실
  slot text not null, university_id int not null, grade_id bigint not null, student_key uuid not null,
  course_name text not null, year smallint not null, term text not null, credits numeric(3,1) not null, is_passed boolean not null,
  primary key (slot, university_id, grade_id)
) partition by list (slot);
create index on svc.grade_record (university_id, student_key);
create table svc.grade_score (                      -- 원점수와 등급
  slot text not null, university_id int not null, grade_id bigint not null, student_key uuid not null,
  raw_score numeric(5,2), letter_grade text,
  primary key (slot, university_id, grade_id)
) partition by list (slot);
create index on svc.grade_score (university_id, student_key);
create table svc.lms_enrollment (
  slot text not null, university_id int not null, enrollment_id bigint not null, student_key uuid not null,
  course_name text not null, status_code text not null, progress_pct numeric(5,2) not null, completed_at timestamptz,
  primary key (slot, university_id, enrollment_id)
) partition by list (slot);
create index on svc.lms_enrollment (university_id, student_key);
create table svc.employment (                       -- 졸업자마다 최종 판정 1행. 등록이 없어도 1행이 있다
  slot text not null, university_id int not null, student_key uuid not null, survey_year smallint not null,
  outcome_code text not null check (outcome_code in (
    'EMP_HEALTH_INS','EMP_OVERSEAS','EMP_AGRICULTURE','EMP_ARTIST','EMP_FOUNDER','EMP_FREELANCER',
    'EXC_FURTHER_STUDY','EXC_MILITARY','EXC_UNABLE','EXC_FOREIGN','EXC_APPROVED',
    'NOT_EMPLOYED','UNKNOWN_UNREGISTERED','UNKNOWN_QUARANTINED')),
  company_name text, work_sido_code text, employed_on date,
  -- 직장 정보는 최종 상태가 취업인 졸업자에게만 채운다
  check (outcome_code like 'EMP\_%' or (company_name is null and work_sido_code is null and employed_on is null)),
  primary key (slot, university_id, student_key)
) partition by list (slot);
create table svc.company (
  slot text not null, university_id int not null, company_key text not null,
  name text not null, sido_code text, agreement_from date, agreement_to date,
  primary key (slot, university_id, company_key)
) partition by list (slot);
create table svc.internship (
  slot text not null, university_id int not null, internship_id text not null, student_key uuid not null,
  company_key text not null, year smallint not null, started_on date not null, ended_on date not null, status_code text not null,
  check (ended_on >= started_on),
  primary key (slot, university_id, internship_id)
) partition by list (slot);
create index on svc.internship (university_id, student_key);
create table svc.program_participation (
  slot text not null, university_id int not null, participation_id bigint not null, student_key uuid not null,
  program_name text not null, year smallint not null, status_code text not null,
  primary key (slot, university_id, participation_id)
) partition by list (slot);
create index on svc.program_participation (university_id, student_key);

-- 파티션과 외래키. 부모끼리 외래키를 걸면 비활성 슬롯을 비울 수 없으므로 같은 슬롯끼리만 건다.
do $$
declare t text; s text; child text;
begin
  for t in select c.relname from pg_class c where c.relnamespace = 'svc'::regnamespace and c.relkind = 'p' loop
    foreach s in array array['a','b'] loop
      execute format('create table svc.%I partition of svc.%I for values in (%L)', t||'_'||s, t, s);
    end loop;
  end loop;
  foreach s in array array['a','b'] loop
    execute format('alter table svc.%I add foreign key (slot, university_id, department_key) references svc.%I', 'student_'||s, 'department_'||s);
    execute format('alter table svc.%I add foreign key (slot, university_id, department_key) references svc.%I', 'professor_'||s, 'department_'||s);
    execute format('alter table svc.%I add foreign key (slot, university_id, professor_key) references svc.%I', 'advisor_assignment_'||s, 'professor_'||s);
    execute format('alter table svc.%I add foreign key (slot, university_id, company_key) references svc.%I', 'internship_'||s, 'company_'||s);
    execute format('alter table svc.%I add foreign key (slot, university_id, grade_id) references svc.%I', 'grade_score_'||s, 'grade_record_'||s);
    foreach child in array array['student_scope','advisor_assignment','student_pii','grade_record','lms_enrollment','employment','internship','program_participation'] loop
      execute format('alter table svc.%I add foreign key (slot, university_id, student_key) references svc.%I', child||'_'||s, 'student_'||s);
    end loop;
  end loop;
end $$;

-- ── 4. 지표·운영 이력 테이블 ─────────────────────────────────────
create table svc.release (
  release_id    text primary key,
  university_id int not null references svc.university,
  as_of_date    date not null,
  published_at  timestamptz not null default now(),
  run_ids       text[] not null default '{}',            -- 이 게시에 쓴 파이프라인 실행
  industry_received_at timestamptz,                      -- 이 게시에 쓴 산학협력 엑셀을 받은 시각. NULL: 승인된 파일이 없음
  -- 같은 기준일을 다시 게시할 때 새 행을 넣고 옛 행을 지울 수 있도록 커밋 시점에 검사한다.
  unique (university_id, as_of_date) deferrable initially deferred,
  unique (release_id, university_id)
);
create table svc.published_university (
  university_id       int primary key references svc.university,
  release_id          text,                            -- 현재 화면에 보이는 게시. NULL: 아직 없음
  last_attempt_as_of  date not null,
  last_attempt_status text not null check (last_attempt_status in ('SUCCEEDED','FAILED')),
  last_attempt_at     timestamptz not null default now(),
  last_failed_sources text[] not null default '{}',    -- 모든 역할의 화면에 표시할 실패 원천
  foreign key (release_id, university_id) references svc.release (release_id, university_id),
  check ((last_attempt_status = 'FAILED') = (cardinality(last_failed_sources) > 0)),
  check (last_failed_sources <@ array['HAKSA','HAKSA_GRADE','LMS','LMS_ENROLL','EMPLOYMENT','INDUSTRY','PUBLISH'])
);
create table svc.metric_value (
  release_id text not null, university_id int not null,
  metric_code text not null, formula_version smallint not null,
  ref_year smallint not null,       -- 0: 연도 구분 없음 (GRAD_QUARANTINED_COUNT)
  department_key text not null default '*',            -- '*': 대학 전체
  department_name text,
  segment text not null default '*',                   -- 현장실습 참여 INTERN, 미참여 NO_INTERN
  status text not null check (status in ('OK','SUPPRESSED','NOT_COMPUTABLE')),
  numerator numeric, denominator numeric, value numeric,
  target_value numeric, base_year smallint, base_value numeric,      -- 산학협력 엑셀의 '사업목표' 시트에서만 온다
  target_state text not null default 'NONE' check (target_state in ('NONE','SET','VERSION_MISMATCH')),   -- NONE: 시트에 없는 지표
  period_state text check (period_state in ('PROVISIONAL','IN_PROGRESS','FINAL')),                       -- 잠정, 진행 중. 지표 정의서 2장
  check ((ref_year = 0) = (period_state is null)),
  check (target_state = 'SET' or (target_value is null and base_year is null and base_value is null)),
  primary key (release_id, metric_code, formula_version, ref_year, department_key, segment),
  foreign key (release_id, university_id) references svc.release (release_id, university_id) on delete cascade,
  -- 숨긴 값은 서비스 DB에 숫자 자체를 저장하지 않는다.
  check (status = 'OK' or (numerator is null and denominator is null and value is null)),
  check (status <> 'OK' or value is not null)
);
create table svc.pipeline_run (
  run_id text primary key, university_id int not null references svc.university, source_code text not null, as_of_date date not null,
  status text not null check (status in ('RUNNING','FAILED','BLOCKED','ACCEPTED')),
  read_count int, valid_count int, quarantined_count int, reread_count int,
  started_at timestamptz not null, ended_at timestamptz, error_code text,
  quarantine_listed boolean not null default false,    -- quarantine_item에 이 실행의 격리 목록을 올렸는지. 올린 목록이 0행일 수도 있다
  unique (run_id, university_id),
  -- 건수가 비어 있으면 비교 결과가 NULL이 되어 제약을 통과하므로 먼저 확인한다
  check (status <> 'ACCEPTED' or (
    read_count is not null and valid_count is not null and quarantined_count is not null and reread_count is not null
    and read_count = valid_count + quarantined_count + reread_count))
);
create table svc.pipeline_year_count (                 -- 취업 등록의 조사연도별 건수. 합하면 pipeline_run의 건수와 같다
  run_id text not null, university_id int not null, survey_year smallint,       -- NULL: 연도가 비었거나 잘못된 행
  read_count int not null, valid_count int not null, quarantined_count int not null, reread_count int not null,
  unique nulls not distinct (run_id, survey_year),
  foreign key (run_id, university_id) references svc.pipeline_run (run_id, university_id) on delete cascade,
  check (read_count = valid_count + quarantined_count + reread_count)
);
create table svc.quarantine_item (                     -- 원본 값은 저장하지 않는다
  run_id text not null, university_id int not null, source_table text not null,
  raw_run_id text not null, row_no int not null,       -- 행을 읽은 실행과 원본의 행 번호. 어제부터 격리 중인 행은 읽은 실행이 run_id보다 앞선다
  source_record_id text, column_name text, reason_code text not null, is_derived boolean not null default false,
  primary key (run_id, source_table, raw_run_id, row_no),
  foreign key (run_id, university_id) references svc.pipeline_run (run_id, university_id) on delete cascade,
  -- 원천 키가 학번이나 교번인 테이블은 키를 남기지 않는다. 개인과 무관한 번호를 쓰는 테이블만 허용한다.
  check (source_record_id is null or source_table in ('DEPT','COURSE','GRADE','LMS_COURSE','LMS_ENROLLMENT','PROGRAM',
         'PROGRAM_PARTICIPATION','EMPLOYMENT','COMPANY','COMPANY_ACTIVITY','INTERNSHIP','KPI_TARGET'))
);

-- ── 5. RLS ─────────────────────────────────────────────────────
do $$
declare r record;
begin
  for r in select c.oid::regclass as t from pg_class c
           where c.relnamespace = 'svc'::regnamespace and c.relkind in ('r','p') and c.relname <> 'published_state' loop
    execute format('alter table %s enable row level security', r.t);
    execute format('alter table %s force row level security', r.t);
  end loop;
  -- 게시 계정: 문맥에 설정한 대학만 읽고, 비활성 슬롯에만 쓴다.
  for r in select c.oid::regclass as t from pg_class c where c.relnamespace = 'svc'::regnamespace and c.relkind = 'p' loop
    execute format('create policy pub_read on %s for select to publisher using (university_id = (select svc.ctx_university()))', r.t);
    execute format('create policy pub_write on %s for insert to publisher with check (university_id = (select svc.ctx_university())
                    and slot <> (select active_slot from svc.published_state))', r.t);
  end loop;
  for r in select ('svc.'||n)::regclass as t from unnest(array['release','published_university','metric_value','pipeline_run','pipeline_year_count','quarantine_item']) n loop
    execute format('create policy pub_all on %s for all to publisher using (university_id = (select svc.ctx_university()))
                    with check (university_id = (select svc.ctx_university()))', r.t);
  end loop;
  -- 앱 계정: 소속 대학의 활성 슬롯만. 학과·기업은 대학 소속이면 조회 가능.
  for r in select ('svc.'||n)::regclass as t from unnest(array['department','company']) n loop
    execute format('create policy app_read on %s for select to app_user using (university_id = (select svc.ctx_university())
                    and slot = (select active_slot from svc.published_state))', r.t);
  end loop;
  -- 학생 단위 테이블: 볼 수 있는 학생은 student_scope 정책 하나가 결정하고, 열람 가능한 역할만 여기서 좁힌다.
  for r in select ('svc.'||n)::regclass as t, roles from (values
      ('student',               array['STUDENT','PROFESSOR','CAREER_STAFF','PROJECT_STAFF']),
      ('student_pii',           array['STUDENT','PROFESSOR','CAREER_STAFF','PROJECT_STAFF']),
      ('employment',            array['STUDENT','PROFESSOR','CAREER_STAFF','PROJECT_STAFF']),
      ('internship',            array['STUDENT','PROFESSOR','CAREER_STAFF','PROJECT_STAFF']),
      ('program_participation', array['STUDENT','PROFESSOR','CAREER_STAFF','PROJECT_STAFF']),
      ('grade_record',          array['STUDENT','PROFESSOR','CAREER_STAFF']),
      ('grade_score',           array['STUDENT','PROFESSOR']),
      ('lms_enrollment',        array['STUDENT','PROFESSOR'])) v(n, roles) loop
    execute format('create policy app_read on %s for select to app_user using (university_id = (select svc.ctx_university())
                    and slot = (select active_slot from svc.published_state)
                    and (select svc.ctx_role()) = any (%L::text[])
                    and student_key in (select s.student_key from svc.student_scope s))', r.t, r.roles);
  end loop;
end $$;

create policy app_read on svc.professor for select to app_user using (
  university_id = (select svc.ctx_university()) and slot = (select active_slot from svc.published_state)
  and (select svc.ctx_role()) = 'PROFESSOR' and professor_key = (select svc.ctx_person()));
create policy app_read on svc.advisor_assignment for select to app_user using (
  university_id = (select svc.ctx_university()) and slot = (select active_slot from svc.published_state)
  and (select svc.ctx_role()) = 'PROFESSOR' and professor_key = (select svc.ctx_person()) and ended_on is null);
create policy app_read on svc.student_scope for select to app_user using (
  university_id = (select svc.ctx_university()) and slot = (select active_slot from svc.published_state)
  and case (select svc.ctx_role())
        when 'STUDENT'       then student_key = (select svc.ctx_person())
        when 'PROFESSOR'     then student_key in (select a.student_key from svc.advisor_assignment a)
        when 'CAREER_STAFF'  then career_scope
        when 'PROJECT_STAFF' then project_scope
        else false end);

create policy app_read on svc.metric_value for select to app_user using (
  university_id = (select svc.ctx_university())
  and ((select svc.ctx_role()) in ('CAREER_STAFF','PROJECT_STAFF','UNIV_ADMIN')
    or ((select svc.ctx_role()) = 'PROFESSOR' and department_key in (select p.department_key from svc.professor p))));
create policy app_read on svc.release for select to app_user using (
  university_id = (select svc.ctx_university()) or (select svc.ctx_role()) = 'DATA_OPERATOR');
create policy app_read on svc.published_university for select to app_user using (
  university_id = (select svc.ctx_university()) or (select svc.ctx_role()) = 'DATA_OPERATOR');
-- 사업단 담당자는 지표를 만든 실행의 건수까지 따라간다. 격리 사유와 취업 등록의 연도별 건수는 보지 않는다
create policy app_read on svc.pipeline_run for select to app_user using ((select svc.ctx_role()) = 'DATA_OPERATOR'
  or ((select svc.ctx_role()) in ('UNIV_ADMIN','PROJECT_STAFF') and university_id = (select svc.ctx_university())));
create policy app_read on svc.pipeline_year_count for select to app_user using ((select svc.ctx_role()) = 'DATA_OPERATOR'
  or ((select svc.ctx_role()) = 'UNIV_ADMIN' and university_id = (select svc.ctx_university())));
create policy app_read on svc.quarantine_item for select to app_user using ((select svc.ctx_role()) = 'DATA_OPERATOR'
  or ((select svc.ctx_role()) = 'UNIV_ADMIN' and university_id = (select svc.ctx_university())));

create policy app_read on svc.university for select to app_user using (
  university_id = (select svc.ctx_university()) or (select svc.ctx_role()) in ('PLATFORM_ADMIN','DATA_OPERATOR'));
create policy app_write on svc.university for all to app_user
  using ((select svc.ctx_role()) = 'PLATFORM_ADMIN') with check ((select svc.ctx_role()) = 'PLATFORM_ADMIN');
create policy app_write on svc.sso_config for all to app_user
  using ((select svc.ctx_role()) = 'PLATFORM_ADMIN') with check ((select svc.ctx_role()) = 'PLATFORM_ADMIN');
-- 사용자 관리. 본인 계정은 아무도 수정할 수 없다.
--   대학 관리자: 소속 대학의 대학 역할만.  플랫폼 관리자: 대학 관리자와 데이터 운영자만.
--   PLATFORM_ADMIN 계정은 앱에서 만들 수 없고 migrator가 설치할 때 등록한다.
create function svc.can_manage_account(p_university int, p_role text) returns boolean language sql stable as $$
  select coalesce(case svc.ctx_role()
    when 'UNIV_ADMIN'     then p_university = svc.ctx_university() and p_role in ('STUDENT','PROFESSOR','CAREER_STAFF','PROJECT_STAFF','UNIV_ADMIN')
    when 'PLATFORM_ADMIN' then p_role in ('UNIV_ADMIN','DATA_OPERATOR')
  end, false) $$;
create policy app_read on svc.user_account for select to app_user
  using (user_id = (select svc.ctx_user()) or svc.can_manage_account(university_id, role));
create policy app_insert on svc.user_account for insert to app_user with check (svc.can_manage_account(university_id, role));
create policy app_update on svc.user_account for update to app_user
  using (svc.can_manage_account(university_id, role) and user_id <> (select svc.ctx_user()))
  with check (svc.can_manage_account(university_id, role) and user_id <> (select svc.ctx_user()));
create policy app_insert on svc.access_log for insert to app_user with check (
  university_id = (select svc.ctx_university()) and user_id = (select svc.ctx_user()) and role = (select svc.ctx_role()));
create policy app_read on svc.access_log for select to app_user using (
  (select svc.ctx_role()) = 'UNIV_ADMIN' and university_id = (select svc.ctx_university()));
create policy app_read on svc.change_log for select to app_user using (
  (select svc.ctx_role()) = 'UNIV_ADMIN' and university_id = (select svc.ctx_university()) or (select svc.ctx_role()) = 'PLATFORM_ADMIN' and for_platform);
create policy app_read on svc.regulation_doc for select to app_user using (
  (select svc.ctx_university()) is not null and (university_id is null or university_id = (select svc.ctx_university())));
create policy app_own on svc.ai_usage for all to app_user
  using (user_id = (select svc.ctx_user()) and university_id = (select svc.ctx_university()))
  with check (user_id = (select svc.ctx_user()) and university_id = (select svc.ctx_university()));

-- ── 6. 허용된 SECURITY DEFINER 함수 12개 ─────────────────────────
-- 로그인 전에는 문맥이 없어 관리 테이블이 0행이므로, 로그인에 필요한 것만 함수로 내준다.
-- 토큰의 서명과 대상을 검증하려면 발급자 설정이 필요하다. 발급자가 정확히 맞는 1건만 돌려준다.
create function svc.sso_lookup(p_issuer text)
returns table (issuer text, university_id int, client_id text)
language sql stable security definer set search_path = '' as $$
  select c.issuer, c.university_id, c.client_id from svc.sso_config c where c.issuer = p_issuer and c.issuer not like 'demo:%' $$;

-- 로그인 화면에서 고르는 대학. 이름이 NULL이면 플랫폼. 체험 로그인의 발급자는 로그인 서버가 없으므로 뺀다.
create function svc.sso_choices()
returns table (issuer text, university_name text)
language sql stable security definer set search_path = '' as $$
  select c.issuer, u.name from svc.sso_config c left join svc.university u using (university_id)
  where c.issuer not like 'demo:%' order by c.university_id nulls last, c.issuer $$;

-- 발급자와 subject가 정확히 맞는 활성 계정이 있을 때만 세션을 만들고 true. 끝난 세션은 이때 지운다.
create function svc.start_session(p_issuer text, p_subject text, p_token_hash bytea) returns boolean
language plpgsql security definer set search_path = '' as $$
begin
  delete from svc.login_session s where s.expires_at <= now();
  insert into svc.login_session (token_hash, user_id)
    select p_token_hash, u.user_id from svc.user_account u where u.issuer = p_issuer and u.subject = p_subject and u.is_active;
  return found;
end $$;

-- 요청마다 부른다. 계정을 막거나 역할을 바꾸면 다음 요청부터 적용된다.
create function svc.session_lookup(p_token_hash bytea)
returns table (user_id int, university_id int, role text, person_key uuid, issuer text)
language sql stable security definer set search_path = '' as $$
  select u.user_id, u.university_id, u.role, u.person_key, u.issuer from svc.login_session s join svc.user_account u using (user_id)
  where s.token_hash = p_token_hash and s.expires_at > now() and u.is_active $$;

-- 로그아웃. 로그인 서버에서도 로그아웃할 수 있게 발급자를 돌려준다. 없는 세션이면 NULL.
create function svc.end_session(p_token_hash bytea) returns text
language sql security definer set search_path = '' as $$
  with ended as (delete from svc.login_session s where s.token_hash = p_token_hash returning s.user_id)
  select u.issuer from ended join svc.user_account u using (user_id) $$;

-- 계정을 막으면 그 사람의 세션을 지운다. 다시 풀어도 예전 쿠키로는 들어올 수 없다.
create function svc.end_sessions() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  delete from svc.login_session s where s.user_id = new.user_id;
  return null;
end $$;
create trigger end_sessions after update on svc.user_account for each row when (old.is_active and not new.is_active) execute function svc.end_sessions();

-- 변경 이력. 바꾼 것과 한 트랜잭션이므로 이력 없이 바뀌는 일이 없다. 인자는 대상을 가리키는 열이다.
create function svc.log_change() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  o jsonb := case when tg_op <> 'INSERT' then to_jsonb(old) - 'is_platform' end;
  n jsonb := case when tg_op <> 'DELETE' then to_jsonb(new) - 'is_platform' end;
  admins constant text[] := array['UNIV_ADMIN','PLATFORM_ADMIN','DATA_OPERATOR'];
begin
  if o = n then return null; end if;
  insert into svc.change_log (university_id, for_platform, user_id, role, client_ip, target, target_key, action, before, after) values (
    (coalesce(n, o)->>'university_id')::int,
    tg_table_name <> 'user_account' or coalesce(o->>'role' = any (admins), false) or coalesce(n->>'role' = any (admins), false),
    svc.ctx_user(), svc.ctx_role(), svc.ctx_ip(), tg_table_name, coalesce(o, n)->>tg_argv[0], tg_op,
    (select jsonb_object_agg(key, value) from jsonb_each(o) where n is null or value <> n->key),
    (select jsonb_object_agg(key, value) from jsonb_each(n) where o is null or value <> o->key));
  return null;
end $$;
create trigger log_change after insert or update or delete on svc.university for each row execute function svc.log_change('university_id');
create trigger log_change after insert or update or delete on svc.sso_config for each row execute function svc.log_change('issuer');
create trigger log_change after insert or update or delete on svc.user_account for each row execute function svc.log_change('user_id');

-- 공개 데모는 누구나 내려받을 수 있다. 무료 DB의 용량과 전송량을 지키려고, 체험 계정만 내려받기를 한 시간에 5만 명분으로 제한하고 기록은 최근 것만 남긴다.
-- 한도는 최근 한 시간의 기록을 시각으로 센다. 지울 때만 번호를 함께 보아 최근 10만 번은 남긴다.
create function svc.limit_demo_log() returns trigger
language plpgsql security definer set search_path = '' as $$
declare last_id bigint; keep constant int := 100000; per_hour constant int := 50000;
begin
  if not exists (select 1 from svc.user_account u where u.user_id = svc.ctx_user() and u.issuer like 'demo:%') then return null; end if;
  select max(a.log_id) into last_id from added a;
  if last_id is null then return null; end if;
  -- 거절된 기록은 되돌아가도 log_id는 되돌아가지 않는다. 그래서 한도는 시각으로만 센다
  if exists (select 1 from added a where a.resource = 'STUDENT_DOWNLOAD') and per_hour < (
    select count(*) from svc.access_log l join svc.user_account u using (user_id)
    where l.accessed_at > now() - interval '1 hour' and l.resource = 'STUDENT_DOWNLOAD' and u.issuer like 'demo:%') then
    raise exception '체험 계정의 내려받기 한도를 넘었습니다' using errcode = 'DL001';
  end if;
  begin
    delete from svc.access_log l where l.log_id in (
      select o.log_id from svc.access_log o join svc.user_account u using (user_id)
      where o.log_id <= last_id - keep and o.accessed_at <= now() - interval '1 hour' and u.issuer like 'demo:%' for update of o skip locked);
  exception when serialization_failure then null;      -- 다른 요청이 먼저 지웠다. 남은 것은 다음 기록 때 지운다
  end;
  return null;
end $$;
create trigger limit_demo_log after insert on svc.access_log referencing new table as added for each statement execute function svc.limit_demo_log();

-- 보관 기간이 지난 기록을 지운다. 게시할 때마다 부른다. 기간은 여기에만 있어 게시 계정이 줄일 수 없다.
create function svc.purge_logs() returns void
language sql security definer set search_path = '' as $$
  delete from svc.access_log where accessed_at < now() - interval '2 years';
  delete from svc.change_log where changed_at < now() - interval '3 years' $$;

-- 게시 계정에는 TRUNCATE 권한을 주지 않는다. 활성 슬롯을 비울 방법 자체를 없앤다.
-- 앱의 조회는 RLS 조건 때문에 두 슬롯의 파티션을 모두 잠근다. 여러 표를 쥔 채 기다리면 조회와 서로 기다리는 교착이 생겨 조회가 오류로 끝날 수 있다.
-- 그래서 한 표라도 쓰는 중이면 쥔 것을 모두 놓고 다시 시도하며, 2초 안에 얻지 못하면 포기한다(55P03).
-- 시도마다 하위 트랜잭션을 하나씩 쓴다. 한 트랜잭션에서 64개를 넘으면 다른 조회가 느려지므로 0.05초씩 쉰다(최대 약 40번).
create function svc.reset_inactive_slot() returns text
language plpgsql security definer set search_path = '' set lock_timeout = '2s' as $$
declare st svc.published_state; target text; list text; deadline timestamptz := clock_timestamp() + interval '2 seconds';
begin
  select * into strict st from svc.published_state for update;
  if clock_timestamp() < st.switched_at + st.min_gap then
    raise exception '전환 후 % 이 지나지 않아 슬롯을 비울 수 없습니다', st.min_gap;
  end if;
  target := case st.active_slot when 'a' then 'b' else 'a' end;
  select string_agg(format('only svc.%I', c.relname||'_'||target), ', ' order by c.relname) into list
    from pg_catalog.pg_class c where c.relnamespace = 'svc'::regnamespace and c.relkind = 'p';
  loop
    begin
      execute 'lock table ' || list || ' in access exclusive mode nowait';
      exit;
    exception when lock_not_available then
      if clock_timestamp() > deadline then raise; end if;
    end;
    perform pg_sleep(0.05);
  end loop;
  execute 'truncate ' || list;
  return target;
end $$;

-- 슬롯 전환. 전환 시각을 게시 계정이 직접 고치면 60초 규칙을 피할 수 있으므로 함수로만 바꾼다.
create function svc.switch_active_slot(p_target text) returns void
language plpgsql security definer set search_path = '' as $$
declare st svc.published_state;
begin
  select * into strict st from svc.published_state for update;
  if p_target = st.active_slot then raise exception '이미 활성 슬롯입니다: %', p_target; end if;
  if not exists (select 1 from svc.student where slot = p_target) then raise exception '비어 있는 슬롯으로 전환할 수 없습니다: %', p_target; end if;
  update svc.published_state set active_slot = p_target, switched_at = clock_timestamp();
end $$;

create function svc.analyze_inactive_slot() returns void
language plpgsql security definer set search_path = '' as $$
declare target text; n text;
begin
  select case active_slot when 'a' then 'b' else 'a' end into strict target from svc.published_state;
  for n in select c.relname from pg_catalog.pg_class c where c.relnamespace = 'svc'::regnamespace and c.relkind = 'p' loop
    execute format('analyze svc.%I', n||'_'||target);
  end loop;
end $$;

-- ── 7. 달성률·증가율·전년 비교 뷰 ─────────────────────────────────────────
-- 산식은 지표 정의서 6장. 화면, 보고서, AI가 모두 이 뷰를 쓴다. security_invoker가 없으면 RLS를 우회한다.
create view svc.metric_progress with (security_invoker = true) as
select m.*,
  case when m.target_state = 'NONE' then 'NOT_APPLICABLE' when m.status <> 'OK' then m.status when m.target_value > 0 then 'OK' else 'NOT_COMPUTABLE' end as achievement_status,
  a.achievement_pct,
  case when a.achievement_pct >= 100 then 'ACHIEVED' when a.achievement_pct >= 80 then 'IN_PROGRESS' when a.achievement_pct < 80 then 'AT_RISK' end as achievement_level,
  case when m.target_state = 'NONE' then 'NOT_APPLICABLE' when m.status <> 'OK' then m.status when m.base_value > 0 then 'OK' else 'NOT_COMPUTABLE' end as growth_status,
  case when m.status = 'OK' and m.base_value > 0 then round((m.value - m.base_value) * 100 / m.base_value, 1) end as growth_pct,
  case when m.status = 'OK' and m.base_value > 0 then m.value - m.base_value end as growth_diff,
  -- 전년 비교는 같은 산식 버전끼리만 한다. 두 해 중 하나라도 비공개이면 비공개
  case when m.ref_year = 0 then 'NOT_APPLICABLE' when 'SUPPRESSED' in (m.status, y.status) then 'SUPPRESSED'
    when m.status = 'OK' and y.status = 'OK' then 'OK' else 'NOT_COMPUTABLE' end as yoy_status,
  m.value - y.value as yoy_diff
from svc.metric_value m
cross join lateral (select case when m.status = 'OK' and m.target_value > 0 then round(m.value * 100 / m.target_value, 1) end) a(achievement_pct)
left join svc.metric_value y on y.release_id = m.release_id and y.metric_code = m.metric_code and y.formula_version = m.formula_version
  and y.ref_year = m.ref_year - 1 and y.department_key = m.department_key and y.segment = m.segment;

-- ── 8. 권한 ────────────────────────────────────────────────────
revoke all on all functions in schema svc from public;
grant execute on function svc.ctx_university(), svc.ctx_user(), svc.ctx_role(), svc.ctx_person(), svc.ctx_ip() to app_user, publisher;
grant execute on function svc.can_manage_account(int, text) to app_user;
grant execute on function svc.sso_lookup(text), svc.sso_choices(), svc.start_session(text, text, bytea), svc.session_lookup(bytea), svc.end_session(bytea) to app_user;
grant execute on function svc.reset_inactive_slot(), svc.analyze_inactive_slot(), svc.switch_active_slot(text), svc.purge_logs() to publisher;
do $$
declare r record;
begin   -- 부모 테이블에만 권한을 준다. 자식 파티션은 직접 조회할 수 없다.
  for r in select c.oid::regclass as t from pg_class c where c.relnamespace = 'svc'::regnamespace and c.relkind = 'p' loop
    execute format('grant select on %s to app_user', r.t);
    execute format('grant select, insert on %s to publisher', r.t);
  end loop;
end $$;
grant select on svc.published_state to app_user, publisher;
grant select on svc.release, svc.published_university, svc.metric_value, svc.metric_progress, svc.pipeline_run, svc.pipeline_year_count, svc.quarantine_item to app_user;
grant select, insert, update, delete on svc.release, svc.published_university, svc.metric_value, svc.pipeline_run, svc.pipeline_year_count, svc.quarantine_item to publisher;
grant select, insert, update on svc.university, svc.sso_config, svc.user_account to app_user;
grant select, insert on svc.access_log to app_user;
grant select on svc.change_log to app_user;
grant select on svc.regulation_doc to app_user;
-- 날짜와 횟수는 앱이 정하지 않는다. 횟수를 고치면 무엇을 적든 트리거가 1을 더한다
grant select, insert (user_id, university_id), update (questions) on svc.ai_usage to app_user;
