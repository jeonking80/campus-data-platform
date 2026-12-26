<?php

namespace App\Http\Controllers;

use App\Models\Employment;
use Illuminate\Http\Request;

/** 토큰의 대학이 가진 취업 정보 전체를 번호 순서로 나눠 준다. 명세는 docs/05_career-api.md */
class EmploymentApiController
{
    private const PAGE = 500;

    public function __invoke(Request $request)
    {
        $given = $request->validate(['after' => 'integer|min:0', 'through' => 'integer|min:0']);
        $university = $request->attributes->get('university');
        // 첫 요청 때의 마지막 번호까지만 준다. 넘기는 동안 등록된 행이 섞이지 않고, 받는 쪽이 전체 건수로 빠진 것을 알 수 있다
        $through = (int) ($given['through'] ?? Employment::where('university_code', $university)->max('id'));
        $all = Employment::where('university_code', $university)->where('id', '<=', $through);
        $rows = (clone $all)->where('id', '>', $given['after'] ?? 0)->orderBy('id')->limit(self::PAGE)->get();
        $last = $rows->last()?->id;

        return [
            'university' => $university,
            'total' => $all->count(),
            'through' => $through,
            'next' => $last && $last < $through ? $last : null,
            'rows' => $rows->map->record(),
        ];
    }
}
