-- 지표 집계 (지표 정의서 2~7장). 정제 영역의 표를 읽어 숨기기 전의 값을 계산한다. metrics.py가 산식 버전마다 한 번 실행한다.
-- 분자는 가중치 0.7, 0.5를 실수로 다루지 않으려고 모두 10배한 정수(numerator10)로 센다.
-- Athena로 옮길 때 바꿀 곳: 매개변수($이름)와 unnest, 정수 나눗셈 //
with setting as (
  select cast($as_of as date) as as_of, year(cast($as_of as date)) - case when month(cast($as_of as date)) <= 2 then 1 else 0 end as this_year
),
place as (      -- 대학 전체와 모든 학과
  select '*' as department_key, cast(null as varchar) as department_name
  union all select department_key, name from department
),
enrolled as (
  select coalesce(department_key, '*') as department_key, count(*) as students
  from student where status_code = 'ENROLLED' group by grouping sets ((), (department_key))
),

-- ── 취업 ──
graduate as (
  select g.graduation_year as ref_year, g.department_key, g.outcome_code,
    case when exists (select 1 from internship i, setting where i.student_key = g.student_key and i.started_on <= s.graduated_on and i.started_on <= as_of)
      then 'INTERN' else 'NO_INTERN' end as segment,
    substr(g.outcome_code, 1, 4) = 'EMP_' as employed,
    case when substr(g.outcome_code, 1, 4) <> 'EMP_' then null when g.outcome_code = 'EMP_OVERSEAS' then 'OUTSIDE'
      when g.work_sido_code is null then 'UNKNOWN' when g.work_sido_code = $home then 'LOCAL' else 'OUTSIDE' end as area
  from graduate_outcome g join student s on s.student_key = g.student_key, setting where g.graduation_year <= this_year
),
employment_year as (select ref_year from graduate union select this_year from setting),
employment_cell as (
  select ref_year, department_key, '*' as segment from employment_year, place
  union all select ref_year, '*', segment from employment_year, (values ('INTERN'), ('NO_INTERN')) v(segment) where $has_industry
),
employment_count as (
  select ref_year, coalesce(department_key, '*') as department_key, coalesce(segment, '*') as segment, count(*) as graduates,
    count(case when substr(outcome_code, 1, 4) <> 'EXC_' then 1 end) as target,
    count(case when outcome_code not in ('UNKNOWN_UNREGISTERED', 'UNKNOWN_QUARANTINED') then 1 end) as known,
    count(case when employed then 1 end) as employed, count(case when area = 'LOCAL' then 1 end) as local,
    count(case when area = 'OUTSIDE' then 1 end) as outside, count(case when area = 'UNKNOWN' then 1 end) as sido_unknown,
    count(case when outcome_code = 'UNKNOWN_UNREGISTERED' then 1 end) as unregistered, count(case when outcome_code = 'UNKNOWN_QUARANTINED' then 1 end) as quarantined
  from graduate group by grouping sets ((ref_year), (ref_year, department_key), (ref_year, segment))
),
employment_total as (       -- 졸업자가 없는 칸도 0명으로 둔다
  select ref_year, department_key, segment, coalesce(graduates, 0) as graduates, coalesce(target, 0) as target, coalesce(known, 0) as known,
    coalesce(employed, 0) as employed, coalesce(local, 0) as local, coalesce(outside, 0) as outside, coalesce(sido_unknown, 0) as sido_unknown,
    coalesce(unregistered, 0) as unregistered, coalesce(quarantined, 0) as quarantined
  from employment_cell left join employment_count using (ref_year, department_key, segment)
),

-- ── 교육과 비교과 ──
course_row as (
  select year(enrolled_on) - case when month(enrolled_on) <= 2 then 1 else 0 end as ref_year, s.department_key, e.status_code
  from lms_enrollment e join student s on s.student_key = e.student_key, setting where e.enrolled_on <= as_of
),
course_count as (
  select ref_year, coalesce(department_key, '*') as department_key, count(*) as total, count(case when status_code = 'COMPLETED' then 1 end) as completed
  from course_row group by grouping sets ((ref_year), (ref_year, department_key))
),
course_year as (select ref_year from course_row union select this_year from setting),
program_row as (
  select p.year as ref_year, s.department_key, s.student_key, s.status_code as student_status, a.status_code
  from program_participation a join program p on p.program_id = a.program_id join student s on s.student_key = a.student_key, setting where p.year <= this_year
),
program_count as (
  select ref_year, coalesce(department_key, '*') as department_key, count(*) as total, count(case when status_code = 'COMPLETED' then 1 end) as completed,
    count(distinct case when student_status = 'ENROLLED' then student_key end) as enrolled_students
  from program_row group by grouping sets ((ref_year), (ref_year, department_key))
),
program_year as (select ref_year from program_row union select this_year from setting),

-- ── 산학협력 ── 학생 명단에 없는 학생의 실습은 조인에서 빠진다
internship_row as (
  select year(started_on) - case when month(started_on) <= 2 then 1 else 0 end as ref_year, i.student_key, i.company_key, i.started_on, i.status_code, i.is_standard,
    s.department_key, s.status_code as student_status, date_diff('day', started_on, ended_on) + 1 as days
  from internship i join student s on s.student_key = i.student_key, setting where i.started_on <= as_of
),
internship_count as (
  select ref_year, count(*) as total, count(case when status_code = 'COMPLETED' then 1 end) as completed, count(distinct student_key) as students,
    count(distinct case when status_code = 'COMPLETED' and student_status = 'ENROLLED' then student_key end) as completed_students
  from internship_row group by ref_year
),
weighted_count as (         -- 학생마다 가중치가 가장 큰 1건
  select sum(weight) as weight10 from (
    select max(w.weight) as weight from internship_row i join (select unnest($days) as min_days, unnest($weights) as weight) w on i.days >= w.min_days, setting
    where i.ref_year = this_year and i.status_code = 'COMPLETED' and i.is_standard and i.student_status = 'ENROLLED'
      and i.department_key in (select unnest($departments)) group by i.student_key) best
),
contact as (                -- 기업과 만난 날: 활동일과 실습 시작일
  select company_key, held_on as day, year(held_on) - case when month(held_on) <= 2 then 1 else 0 end as ref_year from company_activity, setting where held_on <= as_of
  union all select company_key, started_on, ref_year from internship_row
),
company_count as (
  select t.ref_year, count(distinct t.company_key) as companies from contact t join company c on c.company_key = t.company_key
  where t.day >= c.agreement_from and (c.agreement_to is null or t.day <= c.agreement_to) group by t.ref_year
),
industry_year as (select ref_year from contact where $has_industry union select this_year from setting where $has_industry),

-- ── 지표 ── 분모가 NULL이면 계산 불가. 건수 지표는 is_count로 구분한다
-- 0.1은 DuckDB에서 십진수라 곱해도 정확하다. /는 실수 나눗셈이라 쓰지 않는다
measure(metric_code, ref_year, department_key, segment, numerator10, denominator, is_count) as (
  select 'EMP_RATE', ref_year, department_key, segment, employed * 10, target, false from employment_total
  union all select 'EMP_INFO_RATE', ref_year, department_key, segment, known * 10, graduates, false from employment_total where segment = '*'
  union all select code, ref_year, department_key, segment, n10, d, code in ('LOCAL_EMP_COUNT', 'UNREGISTERED_COUNT', 'QUARANTINED_COUNT', 'SIDO_UNKNOWN_COUNT')
    from employment_total cross join lateral (values ('LOCAL_EMP_COUNT', local * 10, null), ('LOCAL_SETTLE_RATE', local * 10, employed), ('LOCAL_EMP_RATE', local * 10, target),
      ('OUTSIDE_EMP_RATE', outside * 10, target), ('WEIGHTED_EMP_RATE', $local * local + $outside * outside, target),
      ('UNREGISTERED_COUNT', unregistered * 10, null), ('QUARANTINED_COUNT', quarantined * 10, null), ('SIDO_UNKNOWN_COUNT', sido_unknown * 10, null)) v(code, n10, d)
    where department_key = '*' and segment = '*'
  union all select 'LMS_COMPLETION_RATE', y.ref_year, p.department_key, '*', c.completed * 10, c.total, false
    from course_year y cross join place p left join course_count c on c.ref_year = y.ref_year and c.department_key = p.department_key
  union all select 'PROGRAM_COMPLETION_RATE', y.ref_year, p.department_key, '*', c.completed * 10, c.total, false
    from program_year y cross join place p left join program_count c on c.ref_year = y.ref_year and c.department_key = p.department_key
  union all select 'PROGRAM_PART_RATE', y.ref_year, p.department_key, '*', coalesce(c.enrolled_students, 0) * 10, case when y.ref_year = this_year then e.students end, false
    from program_year y cross join place p cross join setting left join program_count c on c.ref_year = y.ref_year and c.department_key = p.department_key
    left join enrolled e on e.department_key = p.department_key
  union all select 'COMPANY_COUNT', y.ref_year, '*', '*', coalesce(c.companies, 0) * 10, null, true from industry_year y left join company_count c on c.ref_year = y.ref_year
  union all select 'INTERN_STUDENTS', y.ref_year, '*', '*', coalesce(c.students, 0) * 10, null, true from industry_year y left join internship_count c on c.ref_year = y.ref_year
  union all select 'INTERN_COMPLETION_RATE', y.ref_year, '*', '*', c.completed * 10, c.total, false from industry_year y left join internship_count c on c.ref_year = y.ref_year
  union all select 'INTERN_STUDENT_RATE', y.ref_year, '*', '*', coalesce(c.completed_students, 0) * 10, case when y.ref_year = this_year then e.students end, false
    from industry_year y cross join setting left join internship_count c on c.ref_year = y.ref_year left join enrolled e on e.department_key = '*'
  union all select 'INTERN_WEIGHTED_RATE', y.ref_year, '*', '*', coalesce(w.weight10, 0), case when y.ref_year = this_year then
      (select sum(students) from enrolled where department_key in (select unnest($departments))) end, false
    from industry_year y cross join setting cross join weighted_count w
  union all select 'GRAD_QUARANTINED_COUNT', 0, '*', '*', $graduate_quarantined * 10, null, true
),
goal as (                   -- 산식 버전이 다른 목표는 상태만 남긴다
  select year, metric_code, case when formula_version = $version then 'SET' else 'VERSION_MISMATCH' end as target_state,
    case when formula_version = $version then target_value end as target_value, case when formula_version = $version then base_year end as base_year,
    case when formula_version = $version then base_value end as base_value from kpi_target
),
result as (
  select *, case when is_count or denominator > 0 then 'OK' else 'NOT_COMPUTABLE' end as status from measure
)
select r.metric_code, $version as formula_version, r.ref_year, r.department_key, p.department_name, r.segment, r.status,
  case when r.status = 'OK' then r.numerator10 * 0.1 end as numerator, case when r.status = 'OK' then r.denominator end as denominator,
  case when r.status <> 'OK' then null when r.is_count then r.numerator10 * 0.1 else ((200 * r.numerator10 + r.denominator) // (2 * r.denominator)) * 0.1 end as value,
  coalesce(t.target_state, 'NONE') as target_state, t.target_value, t.base_year, t.base_value,
  case when r.ref_year = 0 then null when r.metric_code in ('EMP_RATE', 'EMP_INFO_RATE', 'LOCAL_EMP_COUNT', 'LOCAL_SETTLE_RATE', 'LOCAL_EMP_RATE', 'OUTSIDE_EMP_RATE',
      'WEIGHTED_EMP_RATE', 'UNREGISTERED_COUNT', 'QUARANTINED_COUNT', 'SIDO_UNKNOWN_COUNT') then case when as_of <= make_date(r.ref_year, 12, 31) then 'PROVISIONAL' else 'FINAL' end
    when r.ref_year = this_year then 'IN_PROGRESS' else 'FINAL' end as period_state
from result r cross join setting join place p on p.department_key = r.department_key
  left join goal t on t.year = r.ref_year and t.metric_code = r.metric_code and r.department_key = '*' and r.segment = '*'
