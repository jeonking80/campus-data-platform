# campus-data-platform

대학 성과 데이터 통합·분석 플랫폼 (학사·LMS·취업 데이터 파이프라인, 멀티테넌트, SSO, AI 분석)

> 모든 데이터는 가상입니다. AWS 계정과 유료 서비스를 사용하지 않습니다.

**1단계(데이터 핵심)**, **2단계(첫 공개)**, **3단계(로그인과 권한)**, **4단계(산학협력)**, **5단계(Laravel 취업관리)**, **6단계(클라우드 설계)**, **7단계(AI와 음성)**, **8단계(제출 준비)** 를 마쳤습니다. 가상 데이터를 만들어 원천에 넣고, 수집·검증·정제하고, 저장된 원본으로 다시 처리하고, 지표를 계산해 독립 검산과 비교하고, 인원이 적은 집단을 숨기고, 서비스 DB에 게시하고, 통합 대시보드와 데이터 운영 화면에서 보는 것까지 됩니다. 대학별 로그인 서버로 로그인해 권한에 맞는 학생만 보고, 산학협력 실적 엑셀을 올려 목표와 실적을 비교할 수 있습니다. 성과와 규정을 글이나 말로 물으면 AI가 권한 안에서 조회해 근거와 함께 답합니다.

**공개 데모: https://campus-data-platform-lac.vercel.app** (가입 없이 체험할 역할을 골라 들어갑니다. 한동안 아무도 쓰지 않았으면 로그인해서 대시보드가 나오기까지 [2.1초](docs/results/phase-2.md)쯤 걸립니다)

[![시연 영상 보기. 흩어진 데이터를 믿을 수 있는 하나의 숫자로](docs/media/demo-poster.webp)](docs/media/demo.mp4)

**[시연 영상](docs/media/demo.mp4)** (수집부터 AI 분석까지, AI 음성 해설과 자막) · **[요약 PDF](docs/summary.pdf)** (A4 두 쪽)

| 통합 대시보드 | 데이터 운영 |
|---|---|
| ![통합 대시보드. 핵심 지표 8개, 취업률 추이와 학과별 취업률, 목표에 못 미친 항목을 보여준다](docs/media/dashboard.webp) | ![데이터 운영 화면. 대학별 수집 결과와 격리한 행의 사유, 원천별 상태를 보여준다](docs/media/operations.webp) |

## 문서

| 문서 | 내용 |
|---|---|
| [프로젝트 기획서](docs/00_proposal.md) | 목적, 시나리오, 기술 구성, 단계 |
| [데이터 설계서](docs/01_data-design.md) | 원천, 수집, 격리, 재실행, 게시, 권한 |
| [지표 정의서](docs/02_metric-definitions.md) | 지표 산식과 비공개 규칙 |
| [시험 목록](docs/03_test-scenarios.md) | 단계별 시험과 기대 결과 |
| [취업관리 시스템 분석](docs/04_career-analysis.md) | 가상의 기존 시스템의 구조와 문제점, 고치는 순서 |
| [취업관리 시스템 API](docs/05_career-api.md) | 요청과 응답, 토큰, 수집기의 처리 |
| [클라우드 구성안](docs/06_cloud-design.md) | AWS로 옮길 때의 구성과 이유, 바꿔야 할 코드 |
| [사용권 목록](docs/07_licenses.md) | 외부 라이브러리, 이미지, 도구의 버전과 사용권 |
| [1단계 결과](docs/results/phase-1.md), [2단계 결과](docs/results/phase-2.md), [3단계 결과](docs/results/phase-3.md), [4단계 결과](docs/results/phase-4.md), [5단계 결과](docs/results/phase-5.md), [6단계 결과](docs/results/phase-6.md), [7단계 결과](docs/results/phase-7.md), [8단계 결과](docs/results/phase-8.md) | 실행한 시험과 실측값 |

## 실측 결과

목표는 만들기 전에 정한 값이고, 실측은 가상 데이터로 직접 잰 값입니다. 재는 방법과 조건은 근거 문서에 있습니다.

| 항목 | 목표 | 실측 | 근거 |
|---|---|---|---|
| 일부러 넣은 오류의 격리 | 넣은 목록과 같음 | 격리한 행과 사유가 완전히 같음 | [1단계 결과](docs/results/phase-1.md) |
| 지표 계산 | 독립 검산과 같음 | 지표 15개의 분자와 분모가 모두 같음 | [1단계 결과](docs/results/phase-1.md) |
| 공개 DB의 크기 | 200MB 이하 | 54.5MB | [3단계 결과](docs/results/phase-3.md) |
| 공개 데모의 대시보드 | 정하지 않음 | 가운데 값 0.39초 (8번) | [2단계 결과](docs/results/phase-2.md) |
| AI 답변 90회에서 조회 결과에 없는 숫자 | 0건 | 0건 | [7단계 결과](docs/results/phase-7.md) |
| AI에 보낸 학생 정보와 다른 대학의 규정 | 0건 | 0건 | [7단계 결과](docs/results/phase-7.md) |
| 다른 대학 학생과 담당 밖 학생의 노출 | 0건 | 0건 | [8단계 결과](docs/results/phase-8.md) |
| 빈 폴더에서 문서만 보고 시나리오 1까지 | 도달 | 4.3분 (이미지 받기 1.2분, 실행 3.1분) | [8단계 결과](docs/results/phase-8.md) |

## 로컬 실행

필요한 것: Docker(Compose 포함), [uv](https://docs.astral.sh/uv/), 디스크 여유 25GB, 메모리 8GB 이상 권장. 이미지에만 약 [21GB](docs/results/phase-1.md)를 씁니다

Linux amd64에서 확인했습니다. Mac과 Windows에서는 아직 확인하지 않았습니다.

저장소를 받아 그 폴더에서 실행합니다.

```bash
git clone https://github.com/jeonking80/campus-data-platform.git
```

```bash
cd campus-data-platform
```

**1. 비밀번호 만들기** (처음 한 번). 이 PC에서만 쓸 비밀번호와 접근 키를 만듭니다. 저장소에는 올라가지 않습니다. 이미 만들었다면 새로 생긴 항목만 더하고, 저장소를 다시 시작해야 하면 알려 줍니다.

```bash
uv run python scripts/init_env.py
```

**2. Glue 이미지 받기** (처음 한 번). 디스크를 [12.2GB](docs/results/phase-1.md) 쓰며 회선에 따라 오래 걸립니다.

```bash
docker compose --profile job pull glue
```

**3. 원천과 저장소 시작**

```bash
docker compose up -d --wait storage oracle lms service-db
```

**4. 시험 실행**

```bash
uv run pytest tests/local
```

**5. 끝내기**. 데이터는 남습니다.

```bash
docker compose down
```

### 시나리오 1을 화면에서 보기

오류가 섞여 들어와도 취업률이 그대로인지 확인합니다. '로컬 실행'의 3번까지 마친 뒤 차례로 실행합니다. 이미지를 받은 뒤 화면에 나올 때까지 [3.1분](docs/results/phase-8.md) 걸렸습니다. Node.js 22 이상이 필요하고 PHP는 필요 없습니다.

가온대의 취업 정보를 파일로 받도록 바꿉니다. 평소에 쓰는 취업관리 시스템은 이미 고쳐서 중복을 저장하지 않으므로, 중복이 섞인 상황은 파일로만 볼 수 있습니다.

```bash
sed -i.bak 's/employment_source = "api"/employment_source = "csv"/' pipeline/universities/gaon.toml
```

데이터를 만들어 원천에 넣고, 운영 DB와 서비스 DB를 준비합니다.

```bash
uv run python -m generator
```

```bash
uv run python -m generator.load --set S1
```

```bash
uv run python -m pipeline.ops
```

```bash
uv run python -m pipeline.service_db
```

두 대학을 수집하고 정제해 게시한 뒤, 체험 로그인에 쓸 계정을 만듭니다.

```bash
uv run python -m pipeline daily --day 2026-12-23
```

```bash
uv run python -m pipeline.service_db --demo
```

화면을 켭니다.

```bash
npm --prefix web ci
```

```bash
npm --prefix web run dev
```

http://localhost:3000 에서 플랫폼의 데이터 운영자로 들어가 '데이터 운영'을 엽니다. 취업 등록의 올해 조사연도에 `입력 1,205 = 적재 1,200 + 격리 5`와 격리한 사유가 나옵니다. 다른 터미널에서 같은 기준일을 한 번 더 처리해 게시해도 건수와 취업률이 같습니다.

```bash
uv run python -m pipeline reprocess --univ GAON --from 2026-12-23
```

```bash
uv run python -m pipeline reprocess --univ NURI --from 2026-12-23
```

```bash
uv run python -m pipeline publish --day 2026-12-23
```

끝나면 가온대의 설정을 되돌립니다.

```bash
mv pipeline/universities/gaon.toml.bak pipeline/universities/gaon.toml
```

### 가상 데이터 만들기

Docker 없이 실행할 수 있습니다. 두 대학의 원천 데이터를 `data/`에 약 10초 만에 만듭니다(약 50MB, 저장소에는 올라가지 않음. [잰 기록](docs/results/phase-1.md)). 난수 시드가 고정되어 있어 누가 실행해도 같은 파일이 나옵니다.

```bash
uv run python -m generator
```

| 폴더 | 내용 |
|---|---|
| `CLEAN` | 오류가 없는 기본 데이터 |
| `S1` | 시나리오 1의 오류 5건을 넣은 데이터 |
| `ERR` | 오류 21종을 대학마다 1건씩 넣은 데이터 |
| `DAYS` | 7일 동안의 변경 이력 |

폴더마다 있는 `expected.json`은 시험의 정답입니다. 파이프라인은 읽지 않습니다. 생성 결과는 다음 명령으로 시험합니다.

```bash
uv run pytest tests/unit
```

### 원천에 넣고 수집 시험하기

'로컬 실행'의 3번까지 마친 뒤, 만든 데이터를 Oracle과 LMS DB, 파일 폴더(`.local/inbox/`)에 넣습니다. **원천에 있던 데이터는 지워집니다.**

```bash
uv run python -m generator.load --set CLEAN
```

수집기의 실행 순서, 재시도, 증분 규칙은 PostgreSQL만으로 시험합니다.

```bash
uv run pytest tests/pipeline
```

Oracle과 저장소까지 쓰는 전체 흐름은 `tests/local`에 있습니다. 시험은 `TEST_`로 시작하는 스키마를 따로 만들어 쓰고 지우므로 위에서 넣은 데이터는 그대로입니다.

### 하루치 수집하고 정제하기

원천에 `DAYS` 세트를 넣고 운영 DB와 저장소의 버킷을 준비한 뒤 실행합니다. Glue 작업을 한 번 띄워 원천 6개를 차례로 처리합니다.

```bash
uv run python -m generator.load --set DAYS --day 2026-12-19
```

가온대의 취업 정보는 취업관리 시스템의 API로 받습니다. 아래 '취업관리 시스템'처럼 설치한 뒤 같은 날의 데이터를 넣고, 다른 터미널에서 서버를 켜 둡니다. PHP 없이 실행하려면 `pipeline/universities/gaon.toml`의 `employment_source`를 `"csv"`로 바꿉니다.

```bash
uv run python -m generator.career --set DAYS --day 2026-12-19
```

```bash
php career/artisan serve
```

```bash
uv run python -m pipeline.ops
```

```bash
uv run python -m pipeline run --univ GAON --day 2026-12-19
```

결과는 원천마다 `ACCEPTED`(승인), `BLOCKED`(기준을 넘어 중단), `FAILED`(실패)로 나옵니다. 하나라도 승인되지 않으면 종료 코드가 1입니다. 산학협력의 실패는 게시를 막지 않지만(재처리하다 멈춘 경우는 막습니다) 사람이 확인해야 하므로 마찬가지입니다. 중단된 실행은 내용을 확인한 뒤 화면에 나온 실행 번호로 승인하고, 하던 명령(`run`이나 `reprocess`)을 다시 실행합니다.

```bash
uv run python -m pipeline approve 실행번호 --by 이름 --reason "확인한 내용"
```

코드나 매핑을 고쳤다면 저장된 원본으로 다시 정제합니다. 지정한 날부터 마지막 기준일까지 차례대로 하며 원천은 읽지 않습니다. 코드가 같으면 결과도 같습니다. 도중에 멈추면 어느 날부터 다시 할지 `run`이 알려 줍니다.

```bash
uv run python -m pipeline reprocess --univ GAON --from 2026-12-19
```

수집부터 아래의 게시까지 두 대학을 한 번에 처리하려면 `daily`를 씁니다. 기준일을 적지 않으면 어제입니다.

```bash
uv run python -m pipeline daily --day 2026-12-19
```

매일 자동으로 실행하려면 아래 명령을 켜 둡니다. 한국 시간으로 정한 시각에 어제 기준의 `daily`를 한 번 시작합니다. 앞에서 시작한 `daily`가 끝나지 않았으면 시작하지 않고, 실패해도 다음 날 다시 시작합니다. 끄려면 `Ctrl+C`를 누릅니다.

```bash
uv run python -m pipeline schedule --at 02:00
```

표본 자료는 2026-12-23까지입니다. 그 뒤의 날짜에는 누리대의 취업 파일이 오지 않은 것으로 보아 누리대만 '갱신 실패'로 남고 직전 게시를 유지합니다.

### 서비스 DB에 게시하기

처음 한 번 서비스 DB를 준비합니다. 구조가 바뀌었다고 나오면 `--reset`을 붙입니다. 게시한 데이터를 지우고 새로 만듭니다.

```bash
uv run python -m pipeline.service_db
```

두 대학을 모두 `run`으로 처리한 뒤 그 기준일을 게시합니다. 두 대학의 데이터를 한 번에 바꾸므로 대학을 고르지 않습니다.

```bash
uv run python -m pipeline publish --day 2026-12-19
```

원천 하나라도 승인되지 않은 대학은 직전에 게시한 결과를 그대로 두고 '갱신 실패'와 원천 이름을 남깁니다. 고친 뒤 다시 게시하면 됩니다. 종료 코드는 모두 게시하면 0, 실패한 대학이 있거나 도중에 멈추면 1, 시작하지 않았으면 2입니다. 한 번 게시하면 60초 동안 다시 게시할 수 없습니다.

게시 시험은 작은 표본으로 합니다. `service-db`만 있으면 됩니다. 실제 원천에서 게시까지 이어지는 시험은 `tests/local`에 있습니다.

```bash
uv run pytest tests/publish -n auto
```

### 화면 실행

Node.js 22 이상이 필요합니다. 먼저 위의 순서대로 게시까지 마칩니다. 체험 로그인에 쓸 계정을 만듭니다.

```bash
uv run python -m pipeline.service_db --demo
```

`web` 폴더에서 설치하고 실행합니다. 설정(`web/.env.local`)은 `scripts/init_env.py`가 만듭니다. 이전에 1번을 실행했다면 한 번 더 실행하세요.

```bash
npm --prefix web ci
```

```bash
npm --prefix web run dev
```

http://localhost:3000 에서 대학과 역할을 고르면 통합 대시보드가 나옵니다. 데이터 운영 화면(실행 이력, 건수 대조, 격리 사유)은 대학 관리자와 데이터 운영자만 볼 수 있습니다. 학생 관리 화면은 취업지원 담당자와 사업단 담당자, 그리고 아래의 SSO로 들어온 교수가 보며, 역할마다 보이는 학생과 항목이 다릅니다. 시스템 관리 화면은 대학 관리자(계정, 열람 기록, 변경 이력)와 플랫폼 관리자(대학, SSO 설정, 계정, 변경 이력)가 봅니다. 체험 계정으로는 볼 수만 있고, 등록하고 바꾸는 것은 SSO로 들어온 관리자가 합니다.

### 산학협력 실적 엑셀 올리기

사업단 담당자로 들어가 산학협력 성과의 '실적 파일 올리기'에서 올립니다. 형식을 검사해 통과한 파일만 `.local/inbox/<대학>/industry/`에 둡니다. 행의 검사와 반영은 수집과 게시가 합니다. 이미 처리한 기준일이면 새 파일만 처리합니다.

```bash
uv run python -m pipeline run --univ GAON --day 2026-12-19
```

```bash
uv run python -m pipeline publish --day 2026-12-19
```

올리기는 `web/.env.local`의 `INDUSTRY_INBOX`가 있을 때만 켜집니다. 이전에 만든 파일이면 `python3 scripts/init_env.py`를 한 번 더 실행하면 더해집니다. 공개 데모는 파일을 받지 않고 예시 파일의 검증 결과를 보여줍니다.

### AI에게 묻기

학생과 플랫폼 계정을 뺀 사용자는 'AI 분석' 화면에서 성과와 규정을 물을 수 있습니다. LLM의 키가 없으면 미리 준비한 예시 답변을 보여주므로 다른 화면을 쓰는 데는 필요 없습니다. 실제로 물으려면 [NVIDIA API](https://build.nvidia.com)의 무료 키를 `web/.env.local`에 한 줄로 더합니다. OpenAI와 같은 형식의 다른 서비스도 쓸 수 있습니다.

| 이름 | 값 |
|---|---|
| `LLM_API_KEY` | 키. 비어 있으면 예시 답변 |
| `LLM_MODEL` | 모델. 기본값 `nvidia/nemotron-3.5-super-vl-120b-a12b` |
| `LLM_BASE_URL` | 주소. 기본값 `https://integrate.api.nvidia.com/v1` |
| `LLM_TIMEOUT_MS` | 질문 하나에 기다리는 시간. 기본값 30000 |

'말로 묻기'와 '답변 듣기'는 브라우저에 들어 있는 기능이라 설정할 것이 없습니다. 말소리는 브라우저를 만든 회사의 서버로 보내질 수 있고, 이 플랫폼은 받지 않습니다. 말로 묻기를 지원하지 않는 브라우저에서는 글로 묻습니다. `localhost`가 아닌 주소에서는 HTTPS로 열어야 마이크를 쓸 수 있습니다.

한 사람이 하루에 30번까지 물을 수 있습니다. 실제 LLM에 평가 질문 30개를 3회씩 묻는 평가는 [4.8분](docs/results/phase-7.md) 걸렸으며, 로컬 서비스 DB를 복사해 쓰고 지웁니다.

```bash
uv run python tests/web/evaluate.py
```

### 대학 계정으로 로그인 (SSO)

대학마다 따로 있는 로그인 서버를 로컬의 Keycloak으로 재현합니다. 메모리를 약 [475MB](docs/results/phase-8.md) 쓰며, 체험 로그인만 볼 때는 필요 없습니다. `scripts/init_env.py`를 한 번 더 실행해 빠진 항목을 더한 뒤, 로그인 서버의 설정과 가상 사용자를 만듭니다. 학생과 교수 계정은 게시한 데이터에서 한 명씩 고르므로 **게시한 뒤에** 실행하고, 서비스 DB를 새로 만들었으면 다시 실행합니다.

```bash
uv run python -m pipeline.sso
```

```bash
docker compose --profile sso up -d --wait --force-recreate keycloak
```

http://localhost:3000 의 로그인 화면에서 대학을 고르고 `admin`, `career`, `project`, `professor`, `student`(대학)나 `platform`, `operator`(플랫폼)로 로그인합니다. 비밀번호는 모두 `.env`의 `SSO_USER_PASSWORD`입니다. `newcomer`는 로그인 서버에만 있고 이 서비스에는 등록하지 않은 사람이라 거부됩니다.

Keycloak으로 로그인하는 시험은 `web` 폴더에서 `npm run build`를 한 뒤 실행합니다. 3000번 포트를 씁니다.

```bash
npm --prefix web test -- -c sso.config.ts
```

### 화면 시험하기

화면 시험은 작은 대학 두 곳을 시험용 DB에 게시한 뒤 실제 브라우저로 확인합니다. `service-db`만 있으면 됩니다. 처음 한 번은 `web` 폴더에서 `npx playwright install chromium`으로 브라우저를 받습니다.

```bash
npm --prefix web run build
```

```bash
uv run python tests/web/run.py
```

### 공개 데모에 올리기

로컬에서 게시하고 확인한 결과를 Neon에 그대로 옮깁니다. 지표, 게시 상태, 실행 이력, 격리 목록과 학생 상세(가상 데이터)를 올립니다. Neon의 HTTPS용 SQL 주소를 쓰므로 PostgreSQL 접속 포트가 막힌 곳에서도 됩니다.

이 프로젝트만 쓰는 Neon 프로젝트를 PostgreSQL 17, 싱가포르(화면을 실행하는 곳과 같은 지역)로 만들고, `app_user`와 `publisher` 역할은 Neon 화면에서 미리 만들지 않습니다. RLS를 우회하는 권한이 붙어 준비 명령이 거부합니다. 소유자 역할의 접속 주소를 `.env`에 `NEON_DATABASE_URL=postgresql://...` 한 줄로 더합니다. 풀링이 없는 주소(`-pooler`가 없는 것)를 씁니다. 그다음 준비 명령을 처음 한 번 실행합니다.

```bash
python3 scripts/init_env.py
```

```bash
uv run python -m pipeline.service_db --neon --demo
```

`publish`로 게시할 때마다 올립니다. 도중에 끊기면 아무것도 바뀌지 않으며, 같은 명령을 다시 실행하면 됩니다.

```bash
uv run python -m pipeline upload
```

권한, 내용, 크기가 로컬과 맞는지 확인합니다.

```bash
uv run pytest tests/local/test_neon.py -s
```

### 화면을 Vercel에 배포하기

`main`에 올리면 Vercel이 `web` 폴더를 배포합니다. 처음 한 번 이 저장소를 연결한 Vercel 프로젝트를 만들어 Root Directory를 `web`으로 정하고, 환경 변수를 **Production에만** 넣습니다. 앞의 두 값은 Sensitive로 저장합니다. 함수의 위치(Neon과 같은 싱가포르)는 `web/vercel.json`에 있습니다.

| 이름 | 값 |
|---|---|
| `DATABASE_URL` | `postgresql://app_user:비밀번호@풀링호스트/neondb?sslmode=verify-full`. 비밀번호는 `.env`의 `NEON_APP_USER_PASSWORD`, 풀링 호스트는 이름에 `-pooler`가 있는 것, `neondb`는 Neon의 데이터베이스 이름 |
| `SESSION_SECRET` | SSO로 다녀오는 동안 쓰는 값의 서명 키. 새로 만든 32자 이상의 무작위 값. 로컬과 다른 값을 씀 |
| `DEMO_LOGIN` | `1` |

공개 데모에는 `LLM_API_KEY`를 넣지 않습니다. 'AI 분석' 화면은 예시 답변임을 밝히고 보여줍니다.

배포한 뒤 공개 화면이 같은 결과를 올린 로컬 화면과 같은지 확인합니다. `web` 폴더에서 `npm run build`를 먼저 합니다. `DEMO_URL`에는 배포한 주소를 넣고, 로컬 `service-db`에는 올린 것과 같은 결과가 있어야 합니다. 짧은 시간에 많이 열면 Vercel이 자동 접속으로 보고 막으므로 천천히 하나씩 열며, 모두 약 [11분](docs/results/phase-8.md) 걸립니다. 도중에 막히면 한동안 쉬었다가 같은 명령에 `--last-failed`를 붙여 남은 것만 실행합니다.

```bash
DEMO_URL=https://campus-data-platform-lac.vercel.app npm --prefix web test -- -c public.config.ts
```

### 검증 규칙 시험하기

검증 규칙은 작은 표본으로 시험합니다. Java 17과 시험용 PostgreSQL(로컬에서는 위의 `service-db`)이 필요합니다. 전체 데이터는 `tests/local`에서 Glue 이미지로 확인합니다.

```bash
uv run pytest tests/refine -n 2 --dist loadfile
```

### 지표 시험하기

집계와 비공개 처리를 작은 표본에서 독립 검산과 비교합니다. Docker 없이 실행할 수 있습니다.

```bash
uv run pytest tests/metrics -n auto
```

### 취업관리 시스템 (Laravel)

`career` 폴더는 취업 담당자가 쓰던 **가상의 기존 시스템**입니다. 유지보수 과정을 보여주려고 직접 만들었고, 로컬과 CI에서만 실행합니다. PHP 8.3 이상(`pdo_pgsql` 포함)과 Composer가 필요합니다.

```bash
composer install --working-dir career
```

LMS와 같은 PostgreSQL 서버에 이 시스템의 DB를 만들고 가상 데이터를 넣습니다. 있던 취업 정보는 지워집니다.

```bash
uv run python -m generator.career
```

담당자 계정을 만들고(비밀번호를 물어봅니다) 실행합니다. 주소는 `http://127.0.0.1:8000`입니다.

```bash
php career/artisan career:staff GAON gaon-staff
```

```bash
php career/artisan serve
```

시험은 별도의 DB(`career_test`)를 쓰므로 넣은 데이터를 바꾸지 않습니다.

```bash
cd career && vendor/bin/phpunit
```

같은 데이터를 CSV와 API로 수집한 결과를 비교합니다. '로컬 실행'의 3번까지 마친 뒤 실행합니다.

```bash
uv run pytest tests/local/test_career.py
```

### 클라우드 구성안과 컨테이너 이미지

구성안은 [Terraform](https://developer.hashicorp.com/terraform/install) 1.17로 검사합니다. AWS 계정이 필요 없고 자원을 만들지 않습니다.

```bash
terraform -chdir=infra init -backend=false
```

```bash
terraform -chdir=infra test
```

이미지를 만들고 시험합니다.

```bash
docker build -t campus-web web
```

```bash
docker build -t campus-pipeline -f pipeline/Dockerfile .
```

```bash
uv run --no-group spark pytest tests/images
```

### 비밀번호 다시 만들기

비밀번호를 새로 만들려면 `docker compose down -v`로 **데이터까지 모두 지운 뒤** `.env`, `.local/`, `web/.env.local`, `career/.env`를 지우고 1번부터 다시 합니다.

### 서비스 DB 구조와 지표 산식 시험

위 과정과 관계없이 따로 실행할 수 있습니다.

```bash
docker run --rm --network none -v "$PWD/service_db:/service_db:ro" -e PG_BIN=/usr/lib/postgresql/17/bin postgres:17.12@sha256:00bac32e99d4924150fa2a55aa5ae7ef0cea493b04f9484af55219ca20152a57 bash /service_db/run_test.sh
```

```bash
uv run python docs/design/metric_check.py
```
