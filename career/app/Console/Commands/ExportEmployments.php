<?php

namespace App\Console\Commands;

use App\Models\Employment;
use Illuminate\Console\Command;

class ExportEmployments extends Command
{
    protected $signature = 'career:export {university} {as_of : 기준일} {folder : 파일을 놓을 폴더}';

    protected $description = '대학의 취업 정보 전체를 CSV와 안내 파일(manifest.json)로 내보낸다';

    private const COLUMNS = ['record_id', 'student_no', 'survey_year', 'outcome_code', 'company_name', 'work_sido', 'employed_on', 'updated_at'];

    public function handle(): int
    {
        ['university' => $university, 'as_of' => $asOf, 'folder' => $folder] = $this->arguments();
        $encoding = config("career.universities.$university.encoding");
        if (! $encoding || ! is_dir($folder)) {
            $this->error('모르는 대학이거나 폴더가 없습니다.');

            return self::FAILURE;
        }
        $out = fopen('php://temp', 'w+');
        fputcsv($out, self::COLUMNS, escape: '');
        $count = 0;
        foreach (Employment::where('university_code', $university)->orderBy('id')->lazy() as $e) {
            fputcsv($out, [$e->id, $e->student_no, $e->survey_year, $e->outcome_code, $e->company_name, $e->work_sido, $e->employed_on, $e->updated_at->format('Y-m-d\TH:i:sP')], escape: '');
            $count++;
        }
        rewind($out);
        $body = mb_convert_encoding(stream_get_contents($out), $encoding, 'UTF-8');
        file_put_contents("$folder/employment.csv", $body);
        file_put_contents("$folder/manifest.json", json_encode(['file' => 'employment.csv', 'as_of' => $asOf, 'rows' => $count, 'sha256' => hash('sha256', $body)], JSON_PRETTY_PRINT)."\n");
        $this->info("내보냈습니다: $university {$count}건");

        return self::SUCCESS;
    }
}
