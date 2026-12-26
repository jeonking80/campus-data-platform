<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/** 취업 정보를 API로 받아 가는 쪽. 대학마다 토큰이 하나이고 해시만 저장한다 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('api_clients', function (Blueprint $table) {
            $table->string('university_code', 20)->primary();
            $table->char('token_hash', 64)->unique();
        });
    }

    public function down(): void
    {
        Schema::drop('api_clients');
    }
};
