<?php

namespace App\Console\Commands;

use Illuminate\Console\Command;
use Illuminate\Support\Facades\DB;

class SetToken extends Command
{
    protected $signature = 'career:token {university}';

    protected $description = '대학의 API 토큰을 등록한다. 이전 토큰은 바로 쓸 수 없게 된다';

    public function handle(): int
    {
        if (! config("career.universities.{$this->argument('university')}")) {
            $this->error('모르는 대학입니다.');

            return self::FAILURE;
        }
        $token = (string) $this->secret('토큰 (32자 이상)');
        if (strlen($token) < 32) {
            $this->error('토큰은 32자 이상이어야 합니다.');

            return self::FAILURE;
        }
        DB::table('api_clients')->updateOrInsert(['university_code' => $this->argument('university')], ['token_hash' => hash('sha256', $token)]);
        $this->info('등록했습니다.');

        return self::SUCCESS;
    }
}
