<?php

namespace Tests;

use Illuminate\Support\Facades\DB;

/** PHP-01. 최초 버전의 동작을 고정한다. 이후 모든 버전에서 그대로 통과해야 한다 */
class RegressionTest extends TestCase
{
    private function stored(array $change = []): array
    {
        return ['university_code' => 'GAON', ...self::INPUT, 'survey_year' => 2026, ...$change];
    }

    public function test_로그인해야_쓸_수_있다(): void
    {
        $this->get('/employments')->assertRedirect('/login');
        $this->post('/employments', self::INPUT)->assertRedirect('/login');
        $this->assertSame([], $this->saved());

        $this->staff();
        $this->post('/login', ['login_id' => 'staff-GAON', 'password' => 'wrong'])->assertSessionHasErrors('login_id');
        $this->assertGuest();
        $this->post('/login', ['login_id' => 'staff-GAON', 'password' => 'virtual-password'])->assertRedirect('/employments');
        $this->assertAuthenticated();
        $this->post('/logout')->assertRedirect('/login');
        $this->assertGuest();
    }

    public function test_등록하고_찾아_본다(): void
    {
        $this->actingAs($this->staff());
        $this->get('/employments/create')->assertOk()->assertSee('건강보험 직장가입');
        $this->post('/employments', self::INPUT)->assertRedirect('/employments');
        $this->post('/employments', ['survey_year' => '2025'] + self::INPUT);                       // 같은 학생의 다른 조사연도
        $this->post('/employments', ['student_no' => '2020010002', 'outcome_code' => 'U01', 'company_name' => '', 'work_sido' => '', 'employed_on' => ''] + self::INPUT);
        $this->assertSame([
            $this->stored(), $this->stored(['survey_year' => 2025]),
            $this->stored(['student_no' => '2020010002', 'outcome_code' => 'U01', 'company_name' => null, 'work_sido' => null, 'employed_on' => null]),
        ], $this->saved());
        $this->get('/employments')->assertSee('취업 정보 3건')->assertSee('가상산업0001');
        $this->get('/employments?student_no=2020010001')->assertSee('취업 정보 2건')->assertDontSee('2020010002');
        $this->get('/employments?student_no=2020010001&survey_year=2025')->assertSee('취업 정보 1건');
    }

    public function test_학번과_조사연도를_빼고_수정한다(): void
    {
        $this->actingAs($this->staff())->post('/employments', self::INPUT);
        $id = DB::table('employments')->value('id');
        DB::table('employments')->update(['updated_at' => '2026-01-01 00:00:00+09']);
        $this->get("/employments/$id/edit")->assertOk()->assertSee('가상산업0001');

        $this->put("/employments/$id", self::INPUT)->assertRedirect('/employments');                // 바뀐 것이 없으면 수정 시각도 그대로다
        $this->assertSame('2026-01-01 00:00:00+09', DB::table('employments')->value('updated_at'));

        $this->put("/employments/$id", ['student_no' => '9', 'survey_year' => '2020', 'company_name' => '가상산업0002'] + self::INPUT)->assertRedirect('/employments');
        $this->assertSame([$this->stored(['company_name' => '가상산업0002'])], $this->saved());
        $this->assertNotSame('2026-01-01 00:00:00+09', DB::table('employments')->value('updated_at'));
    }

    public function test_잘못된_값은_저장하지_않는다(): void
    {
        $this->actingAs($this->staff());
        foreach (['student_no' => '', 'survey_year' => '26', 'outcome_code' => 'EMP-HI', 'employed_on' => '2026-02-30'] as $name => $value) {
            $this->post('/employments', [$name => $value] + self::INPUT)->assertSessionHasErrors($name);
        }
        $this->assertSame([], $this->saved());
    }

    public function test_다른_대학의_정보는_보이지_않고_바꿀_수_없다(): void
    {
        $this->actingAs($this->staff())->post('/employments', self::INPUT + ['university_code' => 'NURI']);
        $this->assertSame([$this->stored()], $this->saved());                                       // 보낸 대학 코드는 쓰지 않는다
        $id = DB::table('employments')->value('id');

        $this->actingAs($this->staff('NURI'));
        $this->get('/employments')->assertSee('취업 정보 0건');
        $this->get("/employments/$id/edit")->assertNotFound();
        $this->put("/employments/$id", ['outcome_code' => 'EMP-OV'] + self::INPUT)->assertNotFound();
        $this->assertSame([$this->stored()], $this->saved());
    }

    public function test_받은_파일을_넣고_같은_형식의_CSV로_내보낸다(): void
    {
        $folder = sys_get_temp_dir().'/career-'.bin2hex(random_bytes(6));
        mkdir($folder);
        $head = "record_id,student_no,survey_year,outcome_code,company_name,work_sido,employed_on,updated_at\n";
        foreach (['GAON' => ['E01', 'UTF-8'], 'NURI' => ['EMP-HI', 'UHC']] as $university => [$code, $encoding]) {
            // 두 번째 행은 쉼표와 빈 값. 시각은 원천이 적은 한국 시간 그대로여야 한다
            $row = fn ($id, $rest) => "$id,$rest,2024-06-01T12:26:06+09:00\n";
            $rows = ["20200001,2024,$code,가상산업0061,부산시,2024-03-03", "20200002,2024,$code,\"가상산업, 부산\",,"];
            file_put_contents("$folder/in.csv", mb_convert_encoding($head.$row(71, $rows[0]).$row(72, $rows[1]), $encoding, 'UTF-8'));
            $this->artisan('career:load', ['university' => $university, 'file' => "$folder/in.csv"])->assertSuccessful();
            $this->artisan('career:export', ['university' => $university, 'as_of' => '2026-12-23', 'folder' => $folder])->assertSuccessful();

            $ids = DB::table('employments')->where('university_code', $university)->orderBy('id')->pluck('id');
            $body = file_get_contents("$folder/employment.csv");
            $this->assertSame($head.$row($ids[0], $rows[0]).$row($ids[1], $rows[1]), mb_convert_encoding($body, 'UTF-8', $encoding));
            $this->assertSame(['file' => 'employment.csv', 'as_of' => '2026-12-23', 'rows' => 2, 'sha256' => hash('sha256', $body)], json_decode(file_get_contents("$folder/manifest.json"), true));
        }
        array_map('unlink', glob("$folder/*"));
        rmdir($folder);
    }
}
