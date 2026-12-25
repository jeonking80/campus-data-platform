-- 파이프라인 실행 기록 (운영 DB pipeline_ops). 원래 값과 학번은 저장하지 않는다
create table if not exists pipeline_run (
  run_id text primary key,
  university_id smallint not null,
  source text not null check (source in ('HAKSA','HAKSA_GRADE','LMS','LMS_ENROLL','EMPLOYMENT','INDUSTRY')),
  as_of date not null,
  status text not null default 'RUNNING' check (status in ('RUNNING','FAILED','BLOCKED','ACCEPTED')),
  range_from timestamptz,                     -- 증분 시작 시각. 최초 실행과 전체 수집은 비어 있다
  key_check boolean not null default false,   -- 전체 키 대조를 했는지. 했으면 원본에 {표}_KEYS.parquet이 있다
  retries smallint not null default 0,
  file_sha256 text,                           -- 파일 원천만
  file_received_at timestamptz,
  failure text check (failure in ('SOURCE_UNAVAILABLE','FILE_REJECTED','ERROR','INTERRUPTED')),
  failure_detail text,
  started_at timestamptz not null,
  collected_at timestamptz,                   -- 원본을 모두 저장한 시각
  finished_at timestamptz,
  check ((status = 'RUNNING') = (finished_at is null)),
  check ((status = 'FAILED') = (failure is not null)),
  check (status not in ('ACCEPTED','BLOCKED') or collected_at is not null)
);
-- 실행한 순서. 시각은 같거나 거꾸로 갈 수 있어 순서를 따질 때 쓰지 않는다
alter table pipeline_run add column if not exists seq bigint generated always as identity;
-- 실행 중인 것은 대학과 원천마다 하나뿐이다
create unique index if not exists pipeline_run_running on pipeline_run (university_id, source) where status = 'RUNNING';
-- 다른 실행이 저장한 원본을 다시 정제한 실행이면 그 원본을 수집한 실행. 원본의 범위와 파일 정보도 함께 옮겨 적는다
alter table pipeline_run add column if not exists raw_run_id text references pipeline_run;
-- 검증 결과. 처음 만든 표에도 더할 수 있게 따로 적는다
alter table pipeline_run add column if not exists previous_run_id text references pipeline_run;   -- 상태를 이어받은 직전 승인 실행. 최초 실행은 비어 있다
alter table pipeline_run add column if not exists graduate_quarantined int;                       -- 졸업 상태인데 격리된 학생. HAKSA만
alter table pipeline_run add column if not exists blocked_reason text;
alter table pipeline_run add column if not exists approved_by text;                               -- 중단된 실행을 승인한 운영자
alter table pipeline_run add column if not exists approved_reason text;
alter table pipeline_run add column if not exists approved_at timestamptz;
alter table pipeline_run drop constraint if exists pipeline_run_failure_check;
alter table pipeline_run add constraint pipeline_run_failure_check check (failure in ('SOURCE_UNAVAILABLE','FILE_REJECTED','ERROR','INTERRUPTED','MISMATCH'));
alter table pipeline_run drop constraint if exists pipeline_run_approval_check;
alter table pipeline_run add constraint pipeline_run_approval_check check (
  (approved_by is null and approved_reason is null and approved_at is null)
  or (status = 'ACCEPTED' and blocked_reason is not null and btrim(approved_by) <> '' and btrim(approved_reason) <> '' and approved_at is not null
      and approved_by is not null and approved_reason is not null));
alter table pipeline_run drop constraint if exists pipeline_run_blocked_check;
alter table pipeline_run add constraint pipeline_run_blocked_check check (status <> 'ACCEPTED' or blocked_reason is null or approved_by is not null);
create index if not exists pipeline_run_accepted_seq on pipeline_run (university_id, source, as_of desc, seq desc) where status = 'ACCEPTED';
-- 표마다 센 건수. 대조가 맞지 않는 결과는 저장할 수 없다. 수집은 행으로, 나머지는 업무 키로 센다
create table if not exists pipeline_table_count (
  run_id text not null references pipeline_run on delete cascade,
  table_name text not null,
  read int not null, loaded int not null, cause int not null, derived int not null, reread int not null,
  valid int not null, quarantined int not null, previous_valid int not null, previous_quarantined int not null,
  new_valid int not null, new_quarantined int not null, deleted_valid int not null, deleted_quarantined int not null,
  valid_to_quarantined int not null, quarantined_to_valid int not null, warnings int not null,
  primary key (run_id, table_name),
  check (read = loaded + cause + derived + reread),
  check (valid = previous_valid + new_valid - deleted_valid - valid_to_quarantined + quarantined_to_valid),
  check (quarantined = previous_quarantined + new_quarantined + valid_to_quarantined - quarantined_to_valid - deleted_quarantined)
);
-- 격리된 행과 사유의 요약. 승인을 이어받을 때 건수뿐 아니라 같은 행이 같은 사유로 격리됐는지 비교한다
alter table pipeline_table_count add column if not exists quarantine_digest text;
-- 취업 등록 파일에는 여러 조사연도가 함께 들어 있어 연도별로도 센다. 연도를 알 수 없는 행은 연도를 비운 한 행에 모은다
create table if not exists pipeline_year_count (
  run_id text not null references pipeline_run on delete cascade,
  survey_year int,
  read int not null, loaded int not null, cause int not null, derived int not null, reread int not null,
  unique nulls not distinct (run_id, survey_year),
  check (read = loaded + cause + derived + reread)
);
