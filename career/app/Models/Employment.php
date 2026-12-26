<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/** 졸업자의 취업 정보 */
class Employment extends Model
{
    protected $fillable = ['university_code', 'student_no', 'survey_year', 'outcome_code', 'company_name', 'work_sido', 'employed_on'];

    public function outcomes(): array
    {
        return config("career.universities.{$this->university_code}.outcomes");
    }
}
