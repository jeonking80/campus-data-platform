-- 지표와 비공개 처리가 함께 쓰는 사실: 졸업자, 수강, 참여, 실습을 연도와 학과별로 센 것 (지표 정의서 2~5장).
-- 혼자서는 실행되지 않는다. metrics.py가 이 뒤에 metrics.sql이나 hidden.sql을 붙여 실행한다.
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
  select year(enrolled_on) - case when month(enrolled_on) <= 2 then 1 else 0 end as ref_year, s.department_key, s.student_key, e.status_code
  from lms_enrollment e join student s on s.student_key = e.student_key, setting where e.enrolled_on <= as_of
),
course_count as (
  select ref_year, coalesce(department_key, '*') as department_key, count(*) as total, count(case when status_code = 'COMPLETED' then 1 end) as completed,
    count(distinct student_key) as students, count(distinct case when status_code = 'COMPLETED' then student_key end) as completed_students
  from course_row group by grouping sets ((ref_year), (ref_year, department_key))
),
course_year as (select ref_year from course_row union select this_year from setting),
program_row as (
  select p.year as ref_year, s.department_key, s.student_key, s.status_code as student_status, a.status_code
  from program_participation a join program p on p.program_id = a.program_id join student s on s.student_key = a.student_key, setting where p.year <= this_year
),
program_count as (
  select ref_year, coalesce(department_key, '*') as department_key, count(*) as total, count(case when status_code = 'COMPLETED' then 1 end) as completed,
    count(distinct case when student_status = 'ENROLLED' then student_key end) as enrolled_students,
    count(distinct student_key) as students, count(distinct case when status_code = 'COMPLETED' then student_key end) as completed_students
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
    count(distinct case when status_code = 'COMPLETED' and student_status = 'ENROLLED' then student_key end) as completed_students,
    count(distinct case when status_code = 'COMPLETED' then student_key end) as completed_people
  from internship_row group by ref_year
),
weighted_count as (         -- 학생마다 가중치가 가장 큰 1건
  select sum(weight) as weight10, count(case when weight > 0 then 1 end) as students from (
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
