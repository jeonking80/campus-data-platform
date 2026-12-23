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
create index if not exists pipeline_run_accepted_seq on pipeline_run (university_id, source, as_of desc, seq desc) where status = 'ACCEPTED';
