-- 지표 집계 (지표 정의서 2~7장). 숨기기 전의 값을 계산한다. facts.sql 뒤에 붙여 산식 버전마다 한 번 실행한다.
-- 분자는 가중치 0.7, 0.5를 실수로 다루지 않으려고 모두 10배한 정수(numerator10)로 센다.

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
