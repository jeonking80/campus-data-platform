<?php

use App\Http\Controllers\EmploymentController;
use App\Http\Controllers\LoginController;
use Illuminate\Support\Facades\Route;

Route::redirect('/', '/employments');
Route::get('/login', [LoginController::class, 'show'])->name('login');
Route::post('/login', [LoginController::class, 'login'])->middleware('throttle:10,1');

Route::middleware('auth')->group(function () {
    Route::post('/logout', [LoginController::class, 'logout'])->name('logout');
    Route::resource('employments', EmploymentController::class)->only(['index', 'create', 'store', 'edit', 'update'])
        ->parameters(['employments' => 'id'])->whereNumber('id');
});
