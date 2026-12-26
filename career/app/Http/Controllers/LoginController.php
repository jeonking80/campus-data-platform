<?php

namespace App\Http\Controllers;

use Illuminate\Http\Request;
use Illuminate\Support\Facades\Auth;
use Illuminate\Validation\ValidationException;

class LoginController
{
    public function show()
    {
        return view('login');
    }

    public function login(Request $request)
    {
        $given = $request->validate(['login_id' => 'required|string', 'password' => 'required|string']);
        if (! Auth::attempt($given)) {
            throw ValidationException::withMessages(['login_id' => '아이디나 비밀번호가 맞지 않습니다.']);
        }
        $request->session()->regenerate();

        return redirect()->intended(route('employments.index'));
    }

    public function logout(Request $request)
    {
        Auth::logout();
        $request->session()->invalidate();
        $request->session()->regenerateToken();

        return redirect()->route('login');
    }
}
