@extends('layout')
@section('title', '취업 정보')
@section('content')
  <h2>취업 정보 {{ number_format($found->total()) }}건</h2>
  <form class="row" method="get" action="{{ route('employments.index') }}">
    <label>학번 <input name="student_no" value="{{ request('student_no') }}" maxlength="12"></label>
    <label>조사연도 <input name="survey_year" value="{{ request('survey_year') }}" inputmode="numeric"></label>
    <button>찾기</button>
    <a href="{{ route('employments.create') }}">새로 등록</a>
  </form>
  <table>
    <thead><tr><th>번호</th><th>학번</th><th>조사연도</th><th>취업 구분</th><th>사업장명</th><th>근무 지역</th><th>취업일</th><th>수정 시각</th></tr></thead>
    <tbody>
      @foreach ($found as $e)
        <tr>
          <td><a href="{{ route('employments.edit', $e->id) }}">{{ $e->id }}</a></td>
          <td>{{ $e->student_no }}</td>
          <td>{{ $e->survey_year }}</td>
          <td>{{ $e->outcomes()[$e->outcome_code] ?? $e->outcome_code }}</td>
          <td>{{ $e->company_name }}</td>
          <td>{{ $e->work_sido }}</td>
          <td>{{ $e->employed_on }}</td>
          <td>{{ $e->updated_at->format('Y-m-d H:i') }}</td>
        </tr>
      @endforeach
    </tbody>
  </table>
  <p>
    @if ($found->previousPageUrl()) <a href="{{ $found->previousPageUrl() }}">이전</a> @endif
    {{ $found->currentPage() }} / {{ $found->lastPage() }}
    @if ($found->nextPageUrl()) <a href="{{ $found->nextPageUrl() }}">다음</a> @endif
  </p>
@endsection
