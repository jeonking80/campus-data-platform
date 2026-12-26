@extends('layout')
@section('title', $employment->exists ? '취업 정보 수정' : '취업 정보 등록')
@section('content')
  <h2>{{ $employment->exists ? '취업 정보 수정' : '취업 정보 등록' }}</h2>
  <form method="post" action="{{ $employment->exists ? route('employments.update', $employment->id) : route('employments.store') }}">
    @csrf
    @if ($employment->exists)
      @method('put')
      <p>학번 {{ $employment->student_no }}, 조사연도 {{ $employment->survey_year }}</p>
    @else
      <label>학번 <input name="student_no" value="{{ old('student_no') }}" maxlength="12" required></label>
      <label>조사연도 <input name="survey_year" value="{{ old('survey_year', now()->year) }}" inputmode="numeric" required></label>
    @endif
    <label>취업 구분
      <select name="outcome_code" required>
        <option value="">고르세요</option>
        @foreach ($employment->outcomes() as $code => $name)
          <option value="{{ $code }}" @selected(old('outcome_code', $employment->outcome_code) === (string) $code)>{{ $name }}</option>
        @endforeach
      </select>
    </label>
    <label>사업장명 <input name="company_name" value="{{ old('company_name', $employment->company_name) }}" maxlength="100"></label>
    <label>근무 지역 <input name="work_sido" value="{{ old('work_sido', $employment->work_sido) }}" maxlength="20"></label>
    <label>취업일 <input name="employed_on" type="date" value="{{ old('employed_on', $employment->employed_on) }}"></label>
    <button>저장</button>
    <a href="{{ route('employments.index') }}">목록</a>
  </form>
  @if ($employment->exists && $corrected->isNotEmpty())
    <h3>고치기 전의 값</h3>
    <table>
      <thead><tr><th>고친 시각</th><th>취업 구분</th><th>사업장명</th><th>근무 지역</th><th>취업일</th></tr></thead>
      <tbody>
        @foreach ($corrected as $old)
          <tr>
            <td>{{ Illuminate\Support\Carbon::parse($old->moved_at)->format('Y-m-d H:i') }}</td>
            <td>{{ $employment->outcomes()[$old->outcome_code] ?? $old->outcome_code }}</td>
            <td>{{ $old->company_name }}</td>
            <td>{{ $old->work_sido }}</td>
            <td>{{ $old->employed_on }}</td>
          </tr>
        @endforeach
      </tbody>
    </table>
  @endif
@endsection
