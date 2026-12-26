<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>@yield('title') - 취업관리 시스템</title>
  <style>
    body { margin: 0 auto; max-width: 1000px; padding: 16px; font: 15px/1.6 system-ui, sans-serif; color: #1a2230; }
    header, .row { display: flex; flex-wrap: wrap; gap: 12px; align-items: end; justify-content: space-between; }
    .row { justify-content: start; }
    label { display: grid; gap: 4px; max-width: 360px; margin-bottom: 12px; }
    .row label { margin: 0; }
    input, select, button { font: inherit; padding: 6px 10px; }
    table { width: 100%; border-collapse: collapse; margin: 16px 0; }
    th, td { padding: 8px; border-bottom: 1px solid #cfd6e0; text-align: left; }
    .message { padding: 10px 14px; background: #e8f3ea; }
    .error { color: #b3261e; }
    .note { color: #56606f; }
  </style>
</head>
<body>
  <header>
    <h1>취업관리 시스템</h1>
    @auth
      <form method="post" action="{{ route('logout') }}">
        @csrf
        {{ config('career.universities.'.auth()->user()->university_code.'.name') }} {{ auth()->user()->login_id }}
        <button>로그아웃</button>
      </form>
    @endauth
  </header>
  @if (session('message'))
    <p class="message" role="status">{{ session('message') }}</p>
  @endif
  @foreach ($errors->all() as $error)
    <p class="error" role="alert">{{ $error }}</p>
  @endforeach
  @yield('content')
  <p class="note">모든 데이터는 프로그램으로 만든 가상 데이터입니다.</p>
</body>
</html>
