<?php

namespace App\Http\Controllers;

use App\Models\Employment;
use Illuminate\Http\Request;
use Illuminate\Support\Arr;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\Rule;
use Illuminate\Validation\ValidationException;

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
        $details = $this->details($request) + ['company_name' => null, 'work_sido' => null, 'employed_on' => null];     // 보내지 않은 항목도 비교한다
        // 같은 학생의 같은 조사연도가 이미 있는지는 DB의 유일 조건이 판단한다. 있으면 저장하지 않고 그 행을 받는다
        $saved = $request->user()->employments()->createOrFirst($key, $details);
        if (! $saved->wasRecentlyCreated && $saved->only(array_keys($details)) !== $details) {
            throw ValidationException::withMessages(['student_no' => '이 학생의 같은 조사연도 정보가 이미 있어 저장하지 않았습니다. 목록에서 찾아 수정하세요.']);
        }

        return redirect()->route('employments.index')->with('message', '저장했습니다.');
    }

    public function edit(Request $request, int $id)
    {
        return view('employments.form', [
            'employment' => $request->user()->employments()->findOrFail($id),
            'corrected' => DB::table('employment_histories')->where('employment_id', $id)->where('reason', 'CORRECTED')->orderByDesc('id')->get(),
        ]);
    }

    public function update(Request $request, int $id)
    {
        $details = $this->details($request);
        DB::transaction(function () use ($request, $id, $details) {
            $employment = $request->user()->employments()->lockForUpdate()->findOrFail($id)->fill($details);
            if ($employment->isDirty()) {
                DB::table('employment_histories')->insert(['employment_id' => $id, 'reason' => 'CORRECTED'] + Arr::except($employment->getRawOriginal(), 'id'));
                $employment->save();
            }
        });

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
