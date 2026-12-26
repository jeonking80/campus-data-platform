<?php

namespace Tests;

use App\Models\User;
use Illuminate\Foundation\Testing\DatabaseMigrations;
use Illuminate\Foundation\Testing\TestCase as BaseTestCase;
use Illuminate\Support\Facades\DB;

abstract class TestCase extends BaseTestCase
{
    use DatabaseMigrations;

    protected const INPUT = ['student_no' => '2020010001', 'survey_year' => '2026', 'outcome_code' => 'E01', 'company_name' => '가상산업0001', 'work_sido' => '부산', 'employed_on' => '2026-03-02'];

    protected function staff(string $university = 'GAON'): User
    {
        return User::firstOrCreate(['login_id' => "staff-$university"], ['university_code' => $university, 'password' => 'virtual-password']);
    }

    /** 저장된 행. 번호와 시각은 뺀다 */
    protected function saved(): array
    {
        return DB::table('employments')->orderBy('id')->get(['university_code', ...array_keys(self::INPUT)])->map(fn ($row) => (array) $row)->all();
    }
}
