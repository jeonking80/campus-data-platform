<?php

return [
    'required' => ':attribute 항목을 입력하세요.',
    'string' => ':attribute 항목은 글자여야 합니다.',
    'integer' => ':attribute 항목은 숫자여야 합니다.',
    'in' => ':attribute 항목을 목록에서 고르세요.',
    'date_format' => ':attribute 항목은 2026-03-02처럼 적으세요.',
    'between' => ['numeric' => ':attribute 항목은 :min부터 :max까지입니다.'],
    'max' => ['string' => ':attribute 항목은 :max자까지 적을 수 있습니다.'],
    'attributes' => [
        'login_id' => '아이디', 'password' => '비밀번호', 'student_no' => '학번', 'survey_year' => '조사연도', 'outcome_code' => '취업 구분',
        'company_name' => '사업장명', 'work_sido' => '근무 지역', 'employed_on' => '취업일',
    ],
];
