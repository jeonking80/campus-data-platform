<?php

use App\Http\Controllers\EmploymentApiController;
use App\Http\Middleware\UniversityToken;
use Illuminate\Support\Facades\Route;

// 횟수 제한의 이름(api)이 없으면 같은 IP의 로그인 횟수와 함께 센다
Route::get('/employments', EmploymentApiController::class)->middleware(['throttle:300,1,api', UniversityToken::class]);
