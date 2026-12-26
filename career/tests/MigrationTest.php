<?php

namespace Tests;

use Illuminate\Support\Facades\DB;

/** 중복 정리 마이그레이션과 되돌리기. 정정 이력 */
class MigrationTest extends TestCase
{
    private const FILE = '2026_12_27_000001_keep_one_employment_per_student_and_year.php';

    private function rows(string $table = 'employments'): array
    {
        return DB::table($table)->orderBy('id')->get()->map(fn ($row) => (array) $row)->all();
    }

    private function insert(int $id, string $updated, array $change = []): void
    {
        DB::table('employments')->insert($change + ['id' => $id, 'university_code' => 'GAON', 'created_at' => '2026-01-01 09:00:00+09', 'updated_at' => $updated, 'company_name' => "가상산업$id"] + self::INPUT);
    }

    public function test_PHP_04_05_중복을_이력으로_옮기고_되돌리면_원래대로다(): void
    {
        $path = ['--path' => 'database/migrations/'.self::FILE];
        $this->artisan('migrate:rollback', $path)->assertSuccessful();
        $this->insert(1, '2026-01-02 09:00:00+09');
        $this->insert(2, '2026-01-04 09:00:00+09');                                 // 가장 늦게 고친 것
        $this->insert(3, '2026-01-03 09:00:00+09');
        $this->insert(4, '2026-01-02 09:00:00+09', ['survey_year' => 2025]);        // 고친 시각이 같으면 번호가 작은 것
        $this->insert(5, '2026-01-02 09:00:00+09', ['survey_year' => 2025]);
        $this->insert(6, '2026-01-02 09:00:00+09', ['university_code' => 'NURI', 'outcome_code' => 'EMP-HI']);
        $this->insert(7, '2026-01-02 09:00:00+09', ['student_no' => '2020010002', 'company_name' => null, 'employed_on' => null]);
        $before = $this->rows();

        $this->artisan('migrate', $path)->assertSuccessful();
        $this->assertSame([2, 4, 6, 7], array_column($this->rows(), 'id'));
        $moved = array_column($this->rows('employment_histories'), null, 'employment_id');
        ksort($moved);
        $this->assertSame([1, 3, 5], array_keys($moved));
        $this->assertSame(['DUPLICATE'], array_values(array_unique(array_column($moved, 'reason'))));

        $this->artisan('migrate:rollback', $path)->assertSuccessful();
        $this->assertSame($before, $this->rows());
        $this->assertSame([], $this->rows('employment_histories'));
    }

    public function test_고치기_전의_값을_이력에_남기고_되돌려도_지우지_않는다(): void
    {
        $this->actingAs($this->staff())->post('/employments', self::INPUT);
        [$first] = $this->rows();
        $url = "/employments/{$first['id']}";
        $this->put($url, self::INPUT);                                              // 바뀐 것이 없으면 남기지 않는다
        $this->put($url, ['company_name' => '가상산업0002'] + self::INPUT);
        $this->get("$url/edit")->assertSee('고치기 전의 값')->assertSee('가상산업0001');

        [$history] = $all = $this->rows('employment_histories');
        $this->assertCount(1, $all);
        $this->assertSame(['CORRECTED', $first['id']], [$history['reason'], $history['employment_id']]);
        unset($history['id'], $history['employment_id'], $history['reason'], $history['moved_at'], $first['id']);
        $this->assertSame($first, $history);

        $this->artisan('migrate:rollback', ['--path' => 'database/migrations/'.self::FILE])->assertSuccessful();
        $this->assertCount(1, $this->rows('employment_histories'));
    }
}
