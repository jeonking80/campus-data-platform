<?php

namespace App\Models;

use Illuminate\Foundation\Auth\User as Authenticatable;

/** 대학의 취업 담당자. 소속 대학의 자료만 다룬다 */
class User extends Authenticatable
{
    protected $fillable = ['login_id', 'password', 'university_code'];

    protected $hidden = ['password'];

    protected $rememberTokenName = '';      // '로그인 유지'를 쓰지 않는다

    protected function casts(): array
    {
        return ['password' => 'hashed'];
    }

    public function employments()
    {
        return $this->hasMany(Employment::class, 'university_code', 'university_code');
    }
}
