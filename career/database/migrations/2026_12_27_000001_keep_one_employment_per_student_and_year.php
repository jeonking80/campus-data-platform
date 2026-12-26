<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Support\Facades\DB;

/** 대학·학생·조사연도마다 한 건만 남기고 나머지는 이력으로 옮긴 뒤 유일 조건을 건다. 전체가 한 트랜잭션이다 */
return new class extends Migration
{
    private const COLUMNS = 'university_code, student_no, survey_year, outcome_code, company_name, work_sido, employed_on, created_at, updated_at';

    public function up(): void
    {
        DB::statement('lock table employments in share row exclusive mode');        // 정리하는 동안 새 중복이 들어오지 않게 한다
        // 데이터 플랫폼과 같은 기준으로 가장 늦게 고친 것을, 같으면 번호가 작은 것을 남긴다
        DB::statement('
            with ranked as (
                select id, row_number() over (partition by university_code, student_no, survey_year order by updated_at desc nulls last, id) as n from employments
            ), moved as (
                delete from employments using ranked where ranked.id = employments.id and n > 1 returning employments.*
            )
            insert into employment_histories (employment_id, '.self::COLUMNS.', reason) select id, '.self::COLUMNS.", 'DUPLICATE' from moved");
        DB::statement('alter table employments add constraint employments_one_per_year unique (university_code, student_no, survey_year)');
    }

    /**
     * 옮긴 중복을 원래 번호와 값으로 되돌린다. 그동안 쌓인 정정 이력은 남긴다.
     * migrate:rollback만 실행하면 함께 적용한 이력 표까지 지워지므로 --path로 이 파일만 지정한다
     */
    public function down(): void
    {
        DB::statement('alter table employments drop constraint employments_one_per_year');
        DB::statement("
            with moved as (delete from employment_histories where reason = 'DUPLICATE' returning *)
            insert into employments (id, ".self::COLUMNS.') select employment_id, '.self::COLUMNS.' from moved');
    }
};
