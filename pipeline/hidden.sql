-- 숨길 지표의 목록 (지표 정의서 8장). facts.sql 뒤에 붙여 산식 버전마다 한 번 실행한다. 인원은 모두 중복을 제거한 학생 수이다.
-- n1~n4는 확인하는 인원. 항목이 넷보다 적거나 지난 학년도라 재학생 명부가 없으면 0으로 두어 확인하지 않는다

fixed as (                  -- 다른 칸을 더 숨기는 고정 순서
  select department_key, row_number() over (order by admission_quota nulls last, department_key) as turn from department
),
-- ── 나누는 기준이 있는 묶음 ──
cell(grp, ref_year, department_key, segment, turn, n1, n2, n3, n4) as (
  select 'EMPLOYMENT', ref_year, department_key, '*', turn, graduates, known, target, employed from employment_total join fixed using (department_key)
  union all select 'EMPLOYMENT_SEGMENT', ref_year, '*', segment, case segment when 'INTERN' then 1 else 2 end, graduates, known, target, employed from employment_total where segment <> '*'
  union all select 'COURSE', ref_year, department_key, '*', turn, students, completed_students, 0, 0 from course_count join fixed using (department_key)
  union all select 'PROGRAM', y.ref_year, f.department_key, '*', f.turn, case when y.ref_year = this_year then coalesce(e.students, 0) else 0 end, coalesce(c.students, 0),
      case when y.ref_year = this_year then coalesce(c.enrolled_students, 0) else 0 end, coalesce(c.completed_students, 0)
    from program_year y cross join fixed f cross join setting left join program_count c on c.ref_year = y.ref_year and c.department_key = f.department_key
    left join enrolled e on e.department_key = f.department_key
),
judged as (                 -- 규칙 1: 1~4명인 항목이 있는 칸
  select *, n1 between 1 and 4 or n2 between 1 and 4 or n3 between 1 and 4 or n4 between 1 and 4 as small, n1 + n2 + n3 + n4 > 0 as used from cell
),
group_total as (
  select grp, ref_year, count(case when small then 1 end) as k, sum(n1) as t1, sum(n2) as t2, sum(n3) as t3, sum(n4) as t4,
    sum(case when small then n1 else 0 end) as h1, sum(case when small then n2 else 0 end) as h2, sum(case when small then n3 else 0 end) as h3, sum(case when small then n4 else 0 end) as h4
  from judged group by grp, ref_year
),
extra as (                  -- 규칙 2: 순서대로 m칸을 더 숨겼을 때 더해지는 인원
  select grp, ref_year, department_key, segment, row_number() over w as m, sum(n1) over w as c1, sum(n2) over w as c2, sum(n3) over w as c3, sum(n4) over w as c4
  from judged where used and not small window w as (partition by grp, ref_year order by turn rows unbounded preceding)
),
stopped as (                -- 규칙 3: 숨긴 합계가 모든 항목에서 충분해지는 첫 칸
  select grp, ref_year, min(m) as stop from extra join group_total using (grp, ref_year)
  where (t1 = 0 or h1 + c1 >= 4 * k + 5 * m) and (t2 = 0 or h2 + c2 >= 4 * k + 5 * m) and (t3 = 0 or h3 + c3 >= 4 * k + 5 * m) and (t4 = 0 or h4 + c4 >= 4 * k + 5 * m)
  group by grp, ref_year
),
hidden_cell as (            -- 규칙 4: 끝까지 모자라면(stop이 NULL) 합계와 모든 칸을 숨긴다
  select j.grp, j.ref_year, j.department_key, j.segment, s.stop is null as total_hidden
  from judged j join group_total g on g.grp = j.grp and g.ref_year = j.ref_year left join stopped s on s.grp = j.grp and s.ref_year = j.ref_year
    left join extra x on x.grp = j.grp and x.ref_year = j.ref_year and x.department_key = j.department_key and x.segment = j.segment
  where g.k > 0 and (j.small or x.m <= s.stop or s.stop is null)
),
-- ── 대학 전체의 묶음 ──
whole(family, grp, ref_year, n1, n2, n3, n4) as (
  select 'EMPLOYMENT', 'EMPLOYMENT', ref_year, graduates, known, target, employed from employment_total where department_key = '*' and segment = '*'
  union all select 'EMPLOYMENT', 'LOCAL', ref_year, target, employed, local, outside from employment_total where department_key = '*' and segment = '*'
  union all select 'COURSE', 'COURSE', ref_year, students, completed_students, 0, 0 from course_count where department_key = '*'
  union all select 'ENROLLED', 'PROGRAM', y.ref_year, case when y.ref_year = this_year then coalesce(e.students, 0) else 0 end, coalesce(c.students, 0),
      case when y.ref_year = this_year then coalesce(c.enrolled_students, 0) else 0 end, coalesce(c.completed_students, 0)
    from program_year y cross join setting left join program_count c on c.ref_year = y.ref_year and c.department_key = '*' left join enrolled e on e.department_key = '*'
  union all select 'ENROLLED', 'INTERNSHIP', y.ref_year, case when y.ref_year = this_year then coalesce(e.students, 0) else 0 end, coalesce(c.students, 0),
      coalesce(c.completed_people, 0), case when y.ref_year = this_year then coalesce(c.completed_students, 0) else 0 end
    from industry_year y cross join setting left join internship_count c on c.ref_year = y.ref_year left join enrolled e on e.department_key = '*'
  union all select 'ENROLLED', 'WEIGHTED', this_year, coalesce((select sum(students) from enrolled where department_key in (select unnest($departments))), 0), w.students, 0, 0
    from setting cross join weighted_count w where $has_industry and len($departments) > 0
),
hidden_family as (          -- 묶음 사이의 전파 1: 합계를 숨기면 같은 계열을 모두 숨긴다
  select distinct case grp when 'EMPLOYMENT_SEGMENT' then 'EMPLOYMENT' when 'PROGRAM' then 'ENROLLED' else grp end as family, ref_year from hidden_cell where total_hidden
),
hidden_place as (
  select grp, ref_year, department_key, segment from hidden_cell
  union select 'EMPLOYMENT', y.ref_year, f.department_key, '*' from hidden_family y cross join fixed f where family = 'EMPLOYMENT'
  union select 'EMPLOYMENT_SEGMENT', ref_year, '*', segment from hidden_family cross join (values ('INTERN'), ('NO_INTERN')) v(segment) where family = 'EMPLOYMENT' and $has_industry
  union select 'COURSE', y.ref_year, f.department_key, '*' from hidden_family y cross join fixed f where family = 'COURSE'
  union select w.grp, w.ref_year, '*', '*' from whole w left join hidden_family f on f.family = w.family and f.ref_year = w.ref_year
    where f.family is not null or n1 between 1 and 4 or n2 between 1 and 4 or n3 between 1 and 4 or n4 between 1 and 4
  -- 전파 2: 비교과에서 숨긴 학과가 가중 이수학생 비율의 대상 학과이다
  union select 'WEIGHTED', c.ref_year, '*', '*' from hidden_cell c cross join setting
    where c.grp = 'PROGRAM' and c.ref_year = this_year and $has_industry and c.department_key in (select unnest($departments))
),
metric(grp, metric_code, needs_roster) as (values      -- needs_roster: 지난 학년도에는 사람 수와 관계없이 계산 불가
  ('EMPLOYMENT', 'EMP_RATE', false), ('EMPLOYMENT', 'EMP_INFO_RATE', false), ('EMPLOYMENT_SEGMENT', 'EMP_RATE', false),
  ('LOCAL', 'LOCAL_EMP_COUNT', false), ('LOCAL', 'LOCAL_SETTLE_RATE', false), ('LOCAL', 'LOCAL_EMP_RATE', false), ('LOCAL', 'OUTSIDE_EMP_RATE', false), ('LOCAL', 'WEIGHTED_EMP_RATE', false),
  ('COURSE', 'LMS_COMPLETION_RATE', false), ('PROGRAM', 'PROGRAM_PART_RATE', true), ('PROGRAM', 'PROGRAM_COMPLETION_RATE', false),
  ('INTERNSHIP', 'INTERN_STUDENTS', false), ('INTERNSHIP', 'INTERN_COMPLETION_RATE', false), ('INTERNSHIP', 'INTERN_STUDENT_RATE', true), ('WEIGHTED', 'INTERN_WEIGHTED_RATE', true)
)
select metric_code, ref_year, department_key, segment from hidden_place join metric using (grp) cross join setting where ref_year = this_year or not needs_roster
