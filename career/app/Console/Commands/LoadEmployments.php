<?php

namespace App\Console\Commands;

use Illuminate\Console\Command;
use Illuminate\Support\Facades\DB;

class LoadEmployments extends Command
{
    protected $signature = 'career:load {university} {file}';

    protected $description = '대학의 취업 정보와 이력을 지우고 생성기가 만든 파일의 것으로 채운다. 행 번호는 새로 매긴다';

    public function handle(): int
    {
        $university = $this->argument('university');
        $encoding = config("career.universities.$university.encoding");
        $file = $encoding ? @fopen($this->argument('file'), 'r') : false;
        if (! $file) {
            $this->error('모르는 대학이거나 파일을 읽을 수 없습니다.');

            return self::FAILURE;
        }
        $read = fn () => ($line = fgetcsv($file, escape: '')) ? array_map(fn ($v) => $v === '' ? null : mb_convert_encoding($v, 'UTF-8', $encoding), $line) : null;
        $head = $read();
        $count = DB::transaction(function () use ($university, $head, $read) {
            DB::table('employment_histories')->where('university_code', $university)->delete();
            DB::table('employments')->where('university_code', $university)->delete();
            for ($rows = [], $count = 0; $line = $read(); $count++) {
                $row = array_combine($head, $line);
                unset($row['record_id']);
                $rows[] = $row + ['university_code' => $university, 'created_at' => $row['updated_at']];
                if (count($rows) === 500) {
                    DB::table('employments')->insert($rows);
                    $rows = [];
                }
            }
            DB::table('employments')->insert($rows);

            return $count;
        });
        $this->info("넣었습니다: $university {$count}건");

        return self::SUCCESS;
    }
}
