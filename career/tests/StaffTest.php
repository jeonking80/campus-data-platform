<?php

namespace Tests;

use App\Models\User;

class StaffTest extends TestCase
{
    public function test_다른_대학의_아이디로는_등록하지_않는다(): void
    {
        $add = fn (string $university) => $this->artisan('career:staff', ['university' => $university, 'login_id' => 'kim']);
        $add('GAON')->expectsQuestion('비밀번호 (12자 이상)', 'virtual-password')->assertSuccessful();
        $add('NURI')->assertFailed();
        $add('GAON')->expectsQuestion('비밀번호 (12자 이상)', 'virtual-password-2')->assertSuccessful();
        $this->assertSame(['GAON'], User::pluck('university_code')->all());
    }
}
