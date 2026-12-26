<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/** 졸업자의 취업 정보 */
class Employment extends Model
{
    protected $fillable = ['university_code', 'student_no', 'survey_year', 'outcome_code', 'company_name', 'work_sido', 'employed_on'];

    /** 데이터 플랫폼에 주는 한 건. CSV와 API가 함께 쓴다 */
    public function record(): array
    {
        return [
            'record_id' => $this->id,
            ...$this->only(['student_no', 'survey_year', 'outcome_code', 'company_name', 'work_sido', 'employed_on']),
            'updated_at' => $this->updated_at->format('Y-m-d\TH:i:sP'),
        ];
    }

    public function outcomes(): array
    {
        return config("career.universities.{$this->university_code}.outcomes");
    }
}
