@extends('layout')
@section('title', '로그인')
@section('content')
  <form method="post" action="{{ route('login') }}">
    @csrf
    <label>아이디 <input name="login_id" value="{{ old('login_id') }}" autocomplete="username" required></label>
    <label>비밀번호 <input name="password" type="password" autocomplete="current-password" required></label>
    <button>로그인</button>
  </form>
@endsection
