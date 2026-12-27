# 외부 라이브러리와 이미지의 사용권

이 문서는 `python3 scripts/licenses.py`가 잠금 파일에서 만듭니다. 손으로 고치지 않습니다. 목록이 잠금 파일과 다르면 CI가 실패합니다.

- 외부 코드와 이미지는 저장소에 넣지 않았습니다. 설치할 때 각 배포처에서 받습니다. 직접 만든 이미지도 배포하지 않습니다.
- 라이브러리는 잠금 파일, 이미지는 다이제스트, GitHub Actions는 커밋으로 고정합니다.
- 고정하지 못한 것: CI가 제공하는 Ubuntu 24.04의 PHP 8.3, Composer, Java 17, Docker. Vercel의 Node.js는 22의 최신 버전을 씁니다.
- npm과 Composer는 잠금 파일에 적힌 사용권이고, Python은 설치한 패키지의 정보와 사용권 파일에서 확인했습니다.

## 살펴본 사용권

| 사용권 | 어디에 | 이 프로젝트에서 |
|---|---|---|
| LGPL-3.0 | psycopg, npm의 `@img/sharp-libvips-*`(Next.js가 고르는 이미지 처리) | 고치지 않고 라이브러리로만 사용 |
| MPL-2.0 | `axe-core`(접근성 시험), Terraform의 AWS 공급자, `lightningcss`(Tailwind CSS가 스타일을 만들 때) | 고치지 않고 시험하고 빌드할 때만 사용. 브라우저로 보내지 않음 |
| OFL-1.1 | `pretendard`(화면 글꼴) | 고치지 않고 화면과 함께 보냄. 글꼴만 따로 팔지 않음 |
| BlueOak-1.0.0 | `graceful-fs`(빌드 도구) | MIT와 비슷한 조건. 빌드할 때만 사용 |
| Amazon Software License 1.0 | AWS의 Glue 이미지 | 로컬에서 정제 작업을 개발하고 시험하는 데만 사용. 고치거나 배포하지 않음 |
| BUSL-1.1 | Terraform | 구성안 검사에만 사용. HashiCorp와 경쟁하는 서비스를 만들지 않음 |
| GPL이 함께 적힌 것 | Composer의 `nette/*` | 셋 가운데 BSD-3-Clause를 고름 |
| Oracle Free Use Terms | Oracle Database Free | 로컬 개발과 시연에만 사용. 외부에 공개하지 않음 |

## 라이브러리

### 파이프라인 (Python)

[uv.lock](../uv.lock)에 적힌 28개입니다. 시험에만 쓰는 것도 들어 있습니다.

| 사용권 | 수 | 패키지 |
|---|---:|---|
| Apache-2.0 | 6 | boto3 1.45.7, botocore 1.45.7, pyarrow 27.0.0, pyspark 3.5.4, s3transfer 0.19.5, tzdata 2026.6 |
| Apache-2.0 OR BSD-2-Clause | 1 | packaging 26.4 |
| Apache-2.0 OR BSD-3-Clause | 1 | cryptography 51.0.1 |
| BSD-2-Clause | 1 | pygments 2.21.1 |
| BSD-3-Clause | 4 | colorama 0.4.6, py4j 0.10.9.7, pycparser 3.12, python-dateutil 4.0.0 |
| LGPL-3.0-only | 2 | psycopg 3.3.10, psycopg-binary 3.3.10 |
| MIT | 10 | duckdb 2.0.1, et-xmlfile 2.0.0, execnet 2.1.2, iniconfig 2.3.1, jmespath 1.1.0, openpyxl 3.1.5, pluggy 1.7.0, pytest 9.2.0, pytest-xdist 3.9.0, urllib3 2.8.1 |
| MIT-0 | 1 | cffi 2.1.1 |
| PSF-2.0 | 1 | typing-extensions 4.16.0 |
| UPL-1.0 OR Apache-2.0 | 1 | oracledb 26.2.0 |

### 화면 (npm)

[web/package-lock.json](../web/package-lock.json)에 적힌 296개입니다. 시험에만 쓰는 것도 들어 있습니다.

| 사용권 | 수 | 패키지 |
|---|---:|---|
| 0BSD | 2 | tslib 2.8.1, tslib 2.9.1 |
| Apache-2.0 | 46 | @img/sharp-darwin-arm64 0.35.6, @img/sharp-darwin-x64 0.35.6, @img/sharp-freebsd-wasm32 0.35.6, @img/sharp-linux-arm 0.35.6, @img/sharp-linux-arm64 0.35.6, @img/sharp-linux-ppc64 0.35.6, @img/sharp-linux-riscv64 0.35.6, @img/sharp-linux-s390x 0.35.6, @img/sharp-linux-x64 0.35.6, @img/sharp-linuxmusl-arm64 0.35.6, @img/sharp-linuxmusl-x64 0.35.6, @img/sharp-webcontainers-wasm32 0.35.6, @playwright/test 1.63.0, @swc/helpers 0.5.24, @typescript/typescript-aix-ppc64 7.1.2, @typescript/typescript-android-arm64 7.1.2, @typescript/typescript-darwin-arm64 7.1.2, @typescript/typescript-darwin-x64 7.1.2, @typescript/typescript-freebsd-arm64 7.1.2, @typescript/typescript-freebsd-x64 7.1.2, @typescript/typescript-linux-arm 7.1.2, @typescript/typescript-linux-arm64 7.1.2, @typescript/typescript-linux-loong64 7.1.2, @typescript/typescript-linux-mips64el 7.1.2, @typescript/typescript-linux-ppc64 7.1.2, @typescript/typescript-linux-riscv64 7.1.2, @typescript/typescript-linux-s390x 7.1.2, @typescript/typescript-linux-x64 7.1.2, @typescript/typescript-netbsd-arm64 7.1.2, @typescript/typescript-netbsd-x64 7.1.2, @typescript/typescript-openbsd-arm64 7.1.2, @typescript/typescript-openbsd-x64 7.1.2, @typescript/typescript-sunos-x64 7.1.2, @typescript/typescript-win32-arm64 7.1.2, @typescript/typescript-win32-x64 7.1.2, @vercel/cli-config 0.6.4, @vercel/cli-exec 2.0.4, @vercel/functions 4.0.8, @vercel/oidc 6.0.8, baseline-browser-mapping 2.11.46, detect-libc 2.1.2, human-signals 2.1.0, playwright 1.63.0, playwright-core 1.63.0, sharp 0.35.6, typescript 7.1.2 |
| Apache-2.0 AND LGPL-3.0-or-later | 3 | @img/sharp-win32-arm64 0.35.6, @img/sharp-win32-ia32 0.35.6, @img/sharp-win32-x64 0.35.6 |
| Apache-2.0 AND LGPL-3.0-or-later AND MIT | 1 | @img/sharp-wasm32 0.35.6 |
| BSD-3-Clause | 2 | d3-ease 3.0.2, source-map-js 1.3.0 |
| BlueOak-1.0.0 | 1 | graceful-fs 4.2.12 |
| CC-BY-4.0 | 1 | caniuse-lite 1.0.30001835 |
| ISC | 19 | d3-array 3.2.5, d3-color 3.1.1, d3-format 3.1.3, d3-interpolate 3.0.2, d3-path 3.1.1, d3-scale 4.0.3, d3-shape 3.2.1, d3-time 3.1.1, d3-time-format 4.1.1, d3-timer 3.0.2, internmap 2.0.3, isexe 2.0.0, lucide-react 1.96.0, pg-int8 1.0.1, picocolors 1.1.1, semver 7.8.6, signal-exit 3.0.7, split2 4.2.0, which 2.0.2 |
| LGPL-3.0-or-later | 10 | @img/sharp-libvips-darwin-arm64 1.3.5, @img/sharp-libvips-darwin-x64 1.3.5, @img/sharp-libvips-linux-arm 1.3.5, @img/sharp-libvips-linux-arm64 1.3.5, @img/sharp-libvips-linux-ppc64 1.3.5, @img/sharp-libvips-linux-riscv64 1.3.5, @img/sharp-libvips-linux-s390x 1.3.5, @img/sharp-libvips-linux-x64 1.3.5, @img/sharp-libvips-linuxmusl-arm64 1.3.5, @img/sharp-libvips-linuxmusl-x64 1.3.5 |
| MIT | 195 | @alloc/quick-lru 5.3.0, @emnapi/core 1.11.3, @emnapi/runtime 1.11.3, @emnapi/wasi-threads 1.2.3, @floating-ui/core 1.8.1, @floating-ui/dom 1.8.1, @floating-ui/react-dom 2.1.10, @floating-ui/utils 0.2.13, @img/colour 1.1.0, @jridgewell/gen-mapping 0.3.13, @jridgewell/remapping 2.3.5, @jridgewell/resolve-uri 3.1.3, @jridgewell/sourcemap-codec 1.6.0, @jridgewell/trace-mapping 0.3.31, @napi-rs/wasm-runtime 1.2.2, @next/env 16.5.3, @next/safe-image-optimization 0.0.5, @next/safe-image-optimization-darwin-arm64 0.0.5, @next/safe-image-optimization-darwin-x64 0.0.5, @next/safe-image-optimization-freebsd-wasm 0.0.5, @next/safe-image-optimization-linux-arm64-gnu 0.0.5, @next/safe-image-optimization-linux-arm64-musl 0.0.5, @next/safe-image-optimization-linux-riscv64-gnu 0.0.5, @next/safe-image-optimization-linux-x64-gnu 0.0.5, @next/safe-image-optimization-linux-x64-musl 0.0.5, @next/safe-image-optimization-webcontainers-wasm 0.0.5, @next/safe-image-optimization-win32-arm64-msvc 0.0.5, @next/safe-image-optimization-win32-x64-msvc 0.0.5, @next/swc-darwin-arm64 16.5.3, @next/swc-darwin-x64 16.5.3, @next/swc-linux-arm64-gnu 16.5.3, @next/swc-linux-arm64-musl 16.5.3, @next/swc-linux-x64-gnu 16.5.3, @next/swc-linux-x64-musl 16.5.3, @next/swc-win32-arm64-msvc 16.5.3, @next/swc-win32-x64-msvc 16.5.3, @radix-ui/react-accessible-icon 1.2.7, @radix-ui/react-accordion 1.3.8, @radix-ui/react-alert-dialog 1.2.8, @radix-ui/react-arrow 1.1.23, @radix-ui/react-aspect-ratio 1.2.6, @radix-ui/react-avatar 1.3.7, @radix-ui/react-checkbox 1.4.8, @radix-ui/react-collapsible 1.2.8, @radix-ui/react-collection 1.2.6, @radix-ui/react-compose-refs 1.1.7, @radix-ui/react-context 1.3.2, @radix-ui/react-context-menu 2.5.3, @radix-ui/react-dialog 1.3.8, @radix-ui/react-direction 1.2.2, @radix-ui/react-dismissable-layer 1.3.1, @radix-ui/react-dropdown-menu 2.3.3, @radix-ui/react-focus-guards 1.2.4, @radix-ui/react-focus-scope 1.4.1, @radix-ui/react-form 0.3.7, @radix-ui/react-hover-card 1.3.3, @radix-ui/react-id 1.1.9, @radix-ui/react-label 2.1.23, @radix-ui/react-menu 2.3.3, @radix-ui/react-menubar 1.3.3, @radix-ui/react-navigation-menu 1.4.8, @radix-ui/react-one-time-password-field 0.3.1, @radix-ui/react-password-toggle-field 0.2.8, @radix-ui/react-popover 1.5.1, @radix-ui/react-popper 1.5.3, @radix-ui/react-portal 1.3.3, @radix-ui/react-presence 1.1.17, @radix-ui/react-primitive 2.2.6, @radix-ui/react-progress 1.2.7, @radix-ui/react-radio-group 1.5.8, @radix-ui/react-roving-focus 1.3.1, @radix-ui/react-scroll-area 1.4.7, @radix-ui/react-select 2.5.3, @radix-ui/react-separator 1.2.6, @radix-ui/react-slider 1.7.3, @radix-ui/react-slot 1.5.6, @radix-ui/react-switch 1.4.8, @radix-ui/react-tabs 1.2.8, @radix-ui/react-toast 1.3.8, @radix-ui/react-toggle 1.2.7, @radix-ui/react-toggle-group 1.2.8, @radix-ui/react-toolbar 1.2.8, @radix-ui/react-tooltip 1.5.3, @radix-ui/react-use-callback-ref 1.1.9, @radix-ui/react-use-controllable-state 1.3.6, @radix-ui/react-use-effect-event 0.0.9, @radix-ui/react-use-escape-keydown 1.1.10, @radix-ui/react-use-is-hydrated 0.1.5, @radix-ui/react-use-layout-effect 1.1.8, @radix-ui/react-use-previous 1.1.6, @radix-ui/react-use-size 1.1.10, @radix-ui/react-visually-hidden 1.2.19, @radix-ui/utils 0.0.8, @reduxjs/toolkit 2.17.0, @standard-schema/spec 1.1.0, @standard-schema/utils 0.3.0, @tailwindcss/node 4.3.5, @tailwindcss/oxide 4.3.5, @tailwindcss/oxide-android-arm64 4.3.5, @tailwindcss/oxide-darwin-arm64 4.3.5, @tailwindcss/oxide-darwin-x64 4.3.5, @tailwindcss/oxide-freebsd-x64 4.3.5, @tailwindcss/oxide-linux-arm-gnueabihf 4.3.5, @tailwindcss/oxide-linux-arm64-gnu 4.3.5, @tailwindcss/oxide-linux-arm64-musl 4.3.5, @tailwindcss/oxide-linux-x64-gnu 4.3.5, @tailwindcss/oxide-linux-x64-musl 4.3.5, @tailwindcss/oxide-wasm32-wasi 4.3.5, @tailwindcss/oxide-win32-arm64-msvc 4.3.5, @tailwindcss/oxide-win32-x64-msvc 4.3.5, @tailwindcss/postcss 4.3.5, @tybys/wasm-util 0.10.3, @types/d3-array 3.2.2, @types/d3-color 3.1.3, @types/d3-ease 3.0.2, @types/d3-interpolate 3.0.4, @types/d3-path 3.1.1, @types/d3-scale 4.0.9, @types/d3-shape 3.2.0, @types/d3-time 3.0.4, @types/d3-timer 3.0.2, @types/node 22.20.8, @types/pg 8.23.1, @types/react 19.3.4, @types/react-dom 19.3.0, client-only 0.0.1, clsx 2.1.1, cross-spawn 7.1.2, csstype 3.2.4, decimal.js-light 2.5.1, detect-node-es 1.1.0, enhanced-resolve 5.27.3, es-toolkit 1.54.0, eventemitter3 5.0.4, execa 5.1.1, get-nonce 1.0.1, get-stream 6.0.1, immer 11.2.26, is-stream 2.0.1, jiti 2.7.0, jose 6.3.1, magic-string 1.5.3, merge-stream 2.0.0, mimic-fn 2.1.0, nanoid 3.3.20, next 16.5.3, npm-run-path 4.0.1, oauth4webapi 3.8.9, onetime 5.1.2, openid-client 6.9.1, os-paths 4.4.0, path-key 3.1.1, pg 8.23.1, pg-cloudflare 1.4.1, pg-connection-string 2.14.1, pg-pool 3.14.0, pg-protocol 1.16.1, pg-types 2.2.0, pgpass 1.0.5, postcss 8.5.23, postcss 8.5.35, postgres-array 2.0.0, postgres-bytea 1.0.1, postgres-date 1.0.7, postgres-interval 1.2.0, radix-ui 1.10.1, react 19.3.1, react-dom 19.3.1, react-is 19.3.1, react-redux 9.3.3, react-remove-scroll 2.7.2, react-remove-scroll-bar 2.3.9, react-style-singleton 2.2.3, recharts 3.11.3, redux 5.0.1, redux-thunk 3.1.0, reselect 5.2.0, reselect 5.4.0, scheduler 0.28.0, shebang-command 2.0.0, shebang-regex 3.0.0, strip-final-newline 2.0.0, styled-jsx 5.1.6, tailwind-merge 3.7.3, tailwindcss 4.3.5, tapable 2.3.6, tiny-invariant 1.3.3, undici-types 6.21.0, use-callback-ref 1.3.3, use-sidecar 1.1.3, use-sync-external-store 1.7.0, xdg-app-paths 5.1.0, xdg-portable 7.3.0, xtend 4.0.2, zod 4.6.7 |
| MIT AND ISC AND BSD-3-Clause | 1 | victory-vendor 38.2.1 |
| MPL-2.0 | 14 | @axe-core/playwright 4.14.1, axe-core 4.14.1, lightningcss 1.33.0, lightningcss-android-arm64 1.33.0, lightningcss-darwin-arm64 1.33.0, lightningcss-darwin-x64 1.33.0, lightningcss-freebsd-x64 1.33.0, lightningcss-linux-arm-gnueabihf 1.33.0, lightningcss-linux-arm64-gnu 1.33.0, lightningcss-linux-arm64-musl 1.33.0, lightningcss-linux-x64-gnu 1.33.0, lightningcss-linux-x64-musl 1.33.0, lightningcss-win32-arm64-msvc 1.33.0, lightningcss-win32-x64-msvc 1.33.0 |
| OFL-1.1 | 1 | pretendard 1.3.9 |

### 취업관리 시스템 (Composer)

[career/composer.lock](../career/composer.lock)에 적힌 99개입니다. 시험에만 쓰는 것도 들어 있습니다.

| 사용권 | 수 | 패키지 |
|---|---:|---|
| Apache-2.0 | 1 | phpoption/phpoption 1.10.0 |
| BSD-3-Clause | 27 | league/commonmark 2.11.5, league/config 1.2.0, nikic/php-parser 5.10.0, phar-io/manifest 2.0.4, phar-io/version 3.2.1, phpunit/php-code-coverage 12.5.11, phpunit/php-file-iterator 6.0.2, phpunit/php-invoker 6.0.0, phpunit/php-text-template 5.0.1, phpunit/php-timer 8.0.0, phpunit/phpunit 12.5.51, sebastian/cli-parser 4.2.1, sebastian/comparator 7.1.9, sebastian/complexity 5.0.1, sebastian/diff 7.0.2, sebastian/environment 8.1.2, sebastian/exporter 7.0.3, sebastian/global-state 8.0.5, sebastian/lines-of-code 4.0.1, sebastian/object-enumerator 7.0.0, sebastian/object-reflector 5.0.0, sebastian/recursion-context 7.0.1, sebastian/type 6.0.4, sebastian/version 6.0.2, theseer/tokenizer 2.0.1, tijsverkoyen/css-to-inline-styles 2.4.0, vlucas/phpdotenv 5.8.1 |
| BSD-3-Clause OR GPL-2.0-only OR GPL-3.0-only | 2 | nette/schema 1.4.0, nette/utils 4.1.6 |
| MIT | 69 | brick/math 1.0.0, carbonphp/carbon-doctrine-types 3.2.1, dflydev/dot-access-data 3.0.3, doctrine/inflector 2.1.1, doctrine/lexer 3.0.3, dragonmantank/cron-expression 3.6.1, egulias/email-validator 4.0.5, fruitcake/php-cors 1.4.0, graham-campbell/result-type 1.2.0, guzzlehttp/guzzle 8.8.1, guzzlehttp/promises 3.2.1, guzzlehttp/psr7 3.8.0, guzzlehttp/uri-template 2.0.1, laravel/framework 13.49.0, laravel/prompts 0.3.29, laravel/serializable-closure 2.2.0, league/flysystem 3.36.0, league/flysystem-local 3.35.3, league/mime-type-detection 1.17.0, league/uri 7.10.1, league/uri-interfaces 7.10.1, monolog/monolog 3.14.0, nesbot/carbon 3.17.0, nunomaduro/termwind 2.4.1, psr/clock 1.0.0, psr/container 2.0.2, psr/event-dispatcher 1.0.0, psr/http-client 1.0.3, psr/http-factory 1.1.0, psr/http-message 2.0, psr/log 3.0.2, psr/simple-cache 3.0.0, ramsey/collection 2.1.1, ramsey/uuid 4.10.0, staabm/side-effects-detector 1.0.6, symfony/clock 7.4.21, symfony/console 7.4.27, symfony/css-selector 7.4.26, symfony/deprecation-contracts 3.8.1, symfony/error-handler 7.4.27, symfony/event-dispatcher 7.4.17, symfony/event-dispatcher-contracts 3.8.1, symfony/finder 7.4.27, symfony/http-foundation 7.4.27, symfony/http-kernel 7.4.27, symfony/mailer 7.4.27, symfony/mime 7.4.27, symfony/polyfill-ctype 1.37.0, symfony/polyfill-intl-grapheme 1.44.1, symfony/polyfill-intl-idn 1.43.0, symfony/polyfill-intl-normalizer 1.43.0, symfony/polyfill-mbstring 1.44.1, symfony/polyfill-php80 1.43.0, symfony/polyfill-php82 1.43.0, symfony/polyfill-php83 1.44.1, symfony/polyfill-php84 1.43.0, symfony/polyfill-php85 1.44.0, symfony/polyfill-php86 1.44.1, symfony/polyfill-time 1.42.0, symfony/polyfill-uuid 1.43.0, symfony/process 7.4.27, symfony/routing 7.4.27, symfony/service-contracts 3.8.1, symfony/string 7.4.27, symfony/translation 7.4.27, symfony/translation-contracts 3.8.1, symfony/uid 7.4.26, symfony/var-dumper 7.4.26, voku/portable-ascii 2.1.1 |

## 컨테이너 이미지

대표 프로그램의 사용권입니다. 이미지 안의 운영체제 패키지는 저마다의 사용권을 따릅니다.

| 이미지 | 쓰는 곳 | 사용권 | 확인한 곳 |
|---|---|---|---|
| `amazon/aws-glue-libs:5.0.10-amd64` | 정제 작업 | Amazon Software License 1.0. 안에 든 Spark는 Apache-2.0 | [원문](https://github.com/awslabs/aws-glue-libs) |
| `chrislusf/seaweedfs:4.59` | 로컬 S3 호환 저장소 | Apache-2.0 | [원문](https://github.com/seaweedfs/seaweedfs) |
| `ghcr.io/astral-sh/uv:0.11.32` | 파이프라인 이미지를 만들 때 | Apache-2.0 OR MIT | [원문](https://github.com/astral-sh/uv) |
| `gvenzl/oracle-free:23.26.4-slim-faststart` | 학사 원천 | 이미지를 만드는 코드는 Apache-2.0. 안에 든 Oracle Database Free는 Oracle Free Use Terms and Conditions | [원문](https://www.oracle.com/downloads/licenses/oracle-free-license.html) |
| `keycloak/keycloak:26.8` | 로컬 로그인 서버 | Apache-2.0 | [원문](https://github.com/keycloak/keycloak) |
| `node:22-slim` | 화면 이미지 | MIT. 함께 든 라이브러리는 Node.js의 LICENSE에 적힌 대로 | [원문](https://github.com/nodejs/node) |
| `postgres:16.16` | LMS 원천, 서비스 DB. 16은 구조 시험에만 | PostgreSQL License | [원문](https://www.postgresql.org/about/licence/) |
| `postgres:17.12` | LMS 원천, 서비스 DB. 16은 구조 시험에만 | PostgreSQL License | [원문](https://www.postgresql.org/about/licence/) |
| `python:3.13-slim` | 파이프라인 이미지 | PSF-2.0 | [원문](https://docs.python.org/3/license.html) |

## 도구

| 도구 | 쓰는 곳 | 사용권 |
|---|---|---|
| [actions/checkout](https://github.com/actions/checkout) 7.0.1 | CI | MIT |
| [actions/setup-node](https://github.com/actions/setup-node) 7.2.0 | CI | MIT |
| [astral-sh/setup-uv](https://github.com/astral-sh/setup-uv) 10.4.2 | CI | MIT |
| [hashicorp/terraform](https://github.com/hashicorp/terraform) 1.17.3 | 클라우드 구성안 검사 | BUSL-1.1 |
| [hashicorp/terraform-provider-aws](https://github.com/hashicorp/terraform-provider-aws) 6.75.0 | 클라우드 구성안 검사 | MPL-2.0 |
