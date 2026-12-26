<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::create('employments', function (Blueprint $table) {
            $table->id();
            $table->string('university_code', 20);
            $table->string('student_no', 12);
            $table->smallInteger('survey_year');
            $table->string('outcome_code', 10);
            $table->string('company_name', 100)->nullable();
            $table->string('work_sido', 20)->nullable();
            $table->date('employed_on')->nullable();
            $table->timestampsTz();
        });
    }

    public function down(): void
    {
        Schema::drop('employments');
    }
};
