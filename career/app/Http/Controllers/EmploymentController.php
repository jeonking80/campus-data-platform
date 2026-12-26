<?php

namespace App\Http\Controllers;

use App\Models\Employment;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

/** 취업 정보의 조회, 등록, 수정. 언제나 로그인한 담당자의 대학 안에서만 찾는다 */
class EmploymentController
{
    public function index(Request $request)
    {
        $given = $request->validate(['student_no' => 'nullable|string|max:12', 'survey_year' => 'nullable|integer|between:2000,2100']);
        $found = $request->user()->employments()
            ->when($given['student_no'] ?? null, fn ($query, $value) => $query->where('student_no', $value))
            ->when($given['survey_year'] ?? null, fn ($query, $value) => $query->where('survey_year', $value))
            ->orderByDesc('id')->paginate(50)->withQueryString();

        return view('employments.index', ['found' => $found]);
    }

    public function create(Request $request)
    {
        return view('employments.form', ['employment' => new Employment(['university_code' => $request->user()->university_code])]);
    }

    public function store(Request $request)
    {
        $key = $request->validate(['student_no' => 'required|string|max:12', 'survey_year' => 'required|integer|between:2000,2100']);
        $request->user()->employments()->create($key + $this->details($request));

        return redirect()->route('employments.index')->with('message', '저장했습니다.');
    }

    public function edit(Request $request, int $id)
    {
        return view('employments.form', ['employment' => $request->user()->employments()->findOrFail($id)]);
    }

    public function update(Request $request, int $id)
    {
        $request->user()->employments()->findOrFail($id)->update($this->details($request));

        return redirect()->route('employments.index')->with('message', '저장했습니다.');
    }

    /** 고칠 수 있는 항목. 학번과 조사연도는 등록한 뒤에 바꾸지 않는다 */
    private function details(Request $request): array
    {
        $outcomes = config("career.universities.{$request->user()->university_code}.outcomes");

        return $request->validate([
            'outcome_code' => ['required', Rule::in(array_keys($outcomes))],
            'company_name' => 'nullable|string|max:100',
            'work_sido' => 'nullable|string|max:20',
            'employed_on' => 'nullable|date_format:Y-m-d',
        ]);
    }
}
