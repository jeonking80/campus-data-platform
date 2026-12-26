<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/** 더는 쓰지 않는 취업 정보. 정리한 중복(DUPLICATE)과 고치기 전의 값(CORRECTED)을 그대로 옮겨 둔다 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('employment_histories', function (Blueprint $table) {
            $table->id();
            $table->unsignedBigInteger('employment_id')->index();       // 옮긴 중복은 employments에 없으므로 참조 조건을 두지 않는다
            $table->string('university_code', 20);
            $table->string('student_no', 12);
            $table->smallInteger('survey_year');
            $table->string('outcome_code', 10);
            $table->string('company_name', 100)->nullable();
            $table->string('work_sido', 20)->nullable();
            $table->date('employed_on')->nullable();
            $table->timestampsTz();                                     // 원래 행의 시각
            $table->enum('reason', ['DUPLICATE', 'CORRECTED']);
            $table->timestampTz('moved_at')->useCurrent();
        });
    }

    public function down(): void
    {
        Schema::drop('employment_histories');
    }
};
