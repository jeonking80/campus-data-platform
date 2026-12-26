<?php

namespace Tests;

use Illuminate\Support\Facades\DB;

/** 같은 학생의 같은 조사연도는 한 건만 저장한다 */
class DuplicateTest extends TestCase
{
    public function test_PHP_02_저장_버튼을_두_번_눌러도_한_건만_저장한다(): void
    {
        $this->actingAs($this->staff());
        $this->post('/employments', self::INPUT)->assertRedirect('/employments');
        $this->post('/employments', self::INPUT)->assertRedirect('/employments')->assertSessionHasNoErrors();
        $this->assertCount(1, $this->saved());
    }

    public function test_이미_있는_학생을_다른_값으로_등록하면_알려주고_바꾸지_않는다(): void
    {
        $this->actingAs($this->staff())->post('/employments', self::INPUT);
        $this->post('/employments', ['company_name' => '가상산업0002'] + self::INPUT)->assertSessionHasErrors('student_no');
        $this->post('/employments', array_diff_key(self::INPUT, ['company_name' => 1]))->assertSessionHasErrors('student_no');     // 항목을 아예 빼고 보낸 요청
        $this->assertSame(['가상산업0001'], array_column($this->saved(), 'company_name'));
    }

    public function test_PHP_03_동시에_들어온_등록_두_개_중_한_건만_저장한다(): void
    {
        $staff = $this->staff();
        DB::beginTransaction();
        DB::statement('lock table employments in share mode');                  // 읽기는 되고 저장은 기다린다
        // 두 요청이 모두 저장 직전까지 온 뒤에 풀어 주므로, 코드에서 먼저 찾아보는 것만으로는 막을 수 없다
        $children = [$this->register($staff), $this->register($staff)];
        $waiting = "select count(*) as n from pg_locks where relation = 'employments'::regclass and not granted";
        for ($i = 0; $i < 100 && ($waited = DB::selectOne($waiting)->n) < 2; $i++) {
            usleep(50_000);
        }
        DB::commit();                                                           // 기다리지 않았어도 먼저 풀어 자식이 끝나게 한다
        foreach ($children as $child) {
            $this->assertSame('302', stream_get_contents($child));
            pcntl_wait($status);
        }
        $this->assertSame(2, $waited);
        $this->assertCount(1, $this->saved());
    }

    /** 복제한 프로세스에서 등록 요청을 보낸다. 돌려주는 통로에서 응답 상태를 읽을 수 있다 */
    private function register($staff)
    {
        [$parent, $child] = stream_socket_pair(STREAM_PF_UNIX, STREAM_SOCK_STREAM, 0);
        if (pcntl_fork() === 0) {
            $inherited = DB::getPdo();                  // 닫으면 원래 프로세스의 접속도 끊기므로 들고만 있는다
            DB::purge();
            fwrite($child, $this->actingAs($staff)->post('/employments', self::INPUT)->status());
            posix_kill(getmypid(), SIGKILL);            // 시험 도구의 마무리 작업을 하지 않고 끝낸다
        }
        fclose($child);

        return $parent;
    }
}
