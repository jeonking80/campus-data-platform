<?php

namespace App\Console\Commands;

use App\Models\User;
use Illuminate\Console\Command;

class AddStaff extends Command
{
    protected $signature = 'career:staff {university} {login_id}';

    protected $description = '대학의 취업 담당자를 등록하거나 비밀번호를 바꾼다';

    public function handle(): int
    {
        if (! config("career.universities.{$this->argument('university')}")) {
            $this->error('모르는 대학입니다.');

            return self::FAILURE;
        }
        if (User::where('login_id', $this->argument('login_id'))->where('university_code', '<>', $this->argument('university'))->exists()) {
            $this->error('다른 대학의 담당자가 쓰는 아이디입니다.');

            return self::FAILURE;
        }
        $password = $this->secret('비밀번호 (12자 이상)');
        if (mb_strlen((string) $password) < 12) {
            $this->error('비밀번호는 12자 이상이어야 합니다.');

            return self::FAILURE;
        }
        User::updateOrCreate(['login_id' => $this->argument('login_id')], ['university_code' => $this->argument('university'), 'password' => $password]);
        $this->info('등록했습니다.');

        return self::SUCCESS;
    }
}
