<?php

namespace App\Http\Middleware;

use Closure;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

/** Authorization 헤더의 토큰으로 대학을 정한다. 요청에 적힌 대학은 보지 않는다 */
class UniversityToken
{
    public function handle(Request $request, Closure $next)
    {
        $university = DB::table('api_clients')->where('token_hash', hash('sha256', (string) $request->bearerToken()))->value('university_code');
        abort_unless($university, 401, '토큰이 없거나 맞지 않습니다.', ['WWW-Authenticate' => 'Bearer']);
        $request->attributes->set('university', $university);

        return $next($request);
    }
}
