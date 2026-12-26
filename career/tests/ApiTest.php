<?php

namespace Tests;

use Illuminate\Support\Facades\DB;

/** 데이터 플랫폼이 취업 정보를 받아 가는 API */
class ApiTest extends TestCase
{
    private const URL = '/api/employments';

    protected function setUp(): void
    {
        parent::setUp();
        foreach (['GAON', 'NURI'] as $university) {
            $this->artisan('career:token', ['university' => $university])->expectsQuestion('토큰 (32자 이상)', $this->token($university))->assertSuccessful();
        }
    }

    private function token(string $university): string
    {
        return str_repeat($university, 8);
    }

    private function read(string $university, array $query = []): array
    {
        return $this->withToken($this->token($university))->getJson(self::URL.'?'.http_build_query($query))->assertOk()->json();
    }

    private function insert(string $university, int $count, int $from = 1): void
    {
        DB::insert("insert into employments (university_code, student_no, survey_year, outcome_code, company_name, work_sido, employed_on, created_at, updated_at)
            select ?, (2020000000 + n)::text, 2026, 'E01', case when n % 2 = 0 then '가상산업, '||n end, '부산시', date '2026-03-02', now(), timestamptz '2026-06-01 10:00:00+09' - n * interval '1 second'
            from generate_series(?::int, ?::int) n", [$university, $from, $from + $count - 1]);
    }

    public function test_PHP_06_토큰의_대학_정보만_준다(): void
    {
        $this->insert('GAON', 3);
        $this->insert('NURI', 2);
        $this->get(self::URL)->assertUnauthorized()->assertJsonMissingPath('rows');
        $this->withToken('wrong')->get(self::URL)->assertUnauthorized();
        $this->withToken(hash('sha256', $this->token('GAON')))->get(self::URL)->assertUnauthorized();           // 저장된 해시로는 들어갈 수 없다
        $this->flushHeaders()->get(self::URL.'?token='.$this->token('GAON'))->assertUnauthorized();             // 주소에 적은 토큰은 받지 않는다
        $this->flushHeaders()->actingAs($this->staff())->get(self::URL)->assertUnauthorized();                  // 화면의 로그인과 따로다

        $gaon = $this->read('GAON', ['university' => 'NURI', 'university_code' => 'NURI', 'through' => 1000]);
        $nuri = $this->read('NURI');
        $this->assertSame(['GAON', 3, 'NURI', 2], [$gaon['university'], $gaon['total'], $nuri['university'], $nuri['total']]);
        $this->assertSame(DB::table('employments')->where('university_code', 'GAON')->pluck('id')->all(), array_column($gaon['rows'], 'record_id'));
        $this->assertSame(DB::table('employments')->where('university_code', 'NURI')->pluck('id')->all(), array_column($nuri['rows'], 'record_id'));

        $this->artisan('career:token', ['university' => 'GAON'])->expectsQuestion('토큰 (32자 이상)', str_repeat('new-', 8));
        $this->withToken($this->token('GAON'))->get(self::URL)->assertUnauthorized();                           // 바꾸기 전의 토큰
    }

    public function test_PHP_07_넘기는_동안_행이_추가돼도_빠지거나_중복되지_않는다(): void
    {
        $this->insert('GAON', 700);
        $this->insert('NURI', 10);
        $this->insert('GAON', 500, 701);
        $wanted = DB::table('employments')->where('university_code', 'GAON')->orderBy('id')->pluck('id')->all();

        [$found, $query, $pages] = [[], [], 0];
        do {
            $page = $this->read('GAON', $query);
            $this->assertSame(1200, $page['total']);
            array_push($found, ...array_column($page['rows'], 'record_id'));
            $query = ['after' => $page['next'], 'through' => $page['through']];
            $this->insert('GAON', 5, 5000 + 10 * $pages++);
            DB::table('employments')->where('id', $wanted[0])->update(['updated_at' => now()]);                 // 이미 준 행을 고쳐도 순서가 바뀌지 않는다
        } while ($page['next']);
        $this->assertSame([3, $wanted], [$pages, $found]);
        $this->assertSame(1215, $this->read('GAON')['total']);                                                  // 추가된 행은 다음 수집에서 받는다
    }

    public function test_CSV로_내보낸_것과_모든_항목이_같다(): void
    {
        $this->insert('GAON', 4);
        $folder = sys_get_temp_dir().'/career-'.bin2hex(random_bytes(6));
        mkdir($folder);
        $this->artisan('career:export', ['university' => 'GAON', 'as_of' => '2026-12-23', 'folder' => $folder])->assertSuccessful();
        $lines = array_map(fn ($line) => str_getcsv($line, escape: ''), file("$folder/employment.csv", FILE_IGNORE_NEW_LINES));
        $rows = $this->read('GAON')['rows'];
        $this->assertSame($lines, [array_keys($rows[0]), ...array_map(fn ($row) => array_map(strval(...), array_values($row)), $rows)]);
        array_map('unlink', glob("$folder/*"));
        rmdir($folder);
    }

    public function test_API를_많이_불러도_같은_곳의_로그인은_막히지_않는다(): void
    {
        for ($i = 0; $i < 11; $i++) {
            $this->read('GAON');
        }
        $this->post('/login', ['login_id' => 'none', 'password' => 'wrong'])->assertSessionHasErrors('login_id');
    }

    public function test_취업_정보가_없는_대학은_빈_목록을_받는다(): void
    {
        $this->assertSame(['university' => 'GAON', 'total' => 0, 'through' => 0, 'next' => null, 'rows' => []], $this->read('GAON'));
    }
}
