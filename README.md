# campus-data-platform

대학 성과 데이터 통합·분석 플랫폼 (학사·LMS·취업 데이터 파이프라인, 멀티테넌트, SSO, AI 분석)

> 모든 데이터는 가상입니다. AWS 계정과 유료 서비스를 사용하지 않습니다.

현재 **1단계(데이터 핵심)** 를 만들고 있습니다. 실행 환경과 저장소 연동을 확인했고 가상 데이터를 생성할 수 있습니다. 수집과 정제는 아직 없습니다.

## 문서

| 문서 | 내용 |
|---|---|
| [프로젝트 기획서](docs/00_proposal.md) | 목적, 시나리오, 기술 구성, 단계 |
| [데이터 설계서](docs/01_data-design.md) | 원천, 수집, 격리, 재실행, 게시, 권한 |
| [지표 정의서](docs/02_metric-definitions.md) | 지표 산식과 비공개 규칙 |
| [시험 목록](docs/03_test-scenarios.md) | 단계별 시험과 기대 결과 |
| [1단계 결과](docs/results/phase-1.md) | 실행한 시험과 실측값 |

## 로컬 실행

필요한 것: Docker(Compose 포함), [uv](https://docs.astral.sh/uv/), 디스크 여유 약 25GB, 메모리 8GB 이상 권장

Linux amd64에서 확인했습니다. Mac과 Windows에서는 아직 확인하지 않았습니다.

**1. 비밀번호 만들기** (처음 한 번). 이 PC에서만 쓸 비밀번호와 접근 키를 만듭니다. 저장소에는 올라가지 않습니다.

```bash
uv run python scripts/init_env.py
```

**2. Glue 이미지 받기** (처음 한 번). 디스크를 약 12GB 쓰며 회선에 따라 오래 걸립니다.

```bash
docker compose --profile job pull glue
```

**3. 원천과 저장소 시작**

```bash
docker compose up -d --wait storage oracle lms
```

**4. 시험 실행**

```bash
uv run pytest tests/local
```

**5. 끝내기**. 데이터는 남습니다.

```bash
docker compose down
```

### 가상 데이터 만들기

Docker 없이 실행할 수 있습니다. 두 대학의 원천 데이터를 `data/`에 약 10초 만에 만듭니다(약 50MB, 저장소에는 올라가지 않음). 난수 시드가 고정되어 있어 누가 실행해도 같은 파일이 나옵니다.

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

### 비밀번호 다시 만들기

비밀번호를 새로 만들려면 `docker compose down -v`로 **데이터까지 모두 지운 뒤** `.env`와 `.local/`을 지우고 1번부터 다시 합니다.

### 서비스 DB 구조와 지표 산식 시험

위 과정과 관계없이 따로 실행할 수 있습니다.

```bash
docker run --rm --network none -v "$PWD/docs/design:/design:ro" -e PG_BIN=/usr/lib/postgresql/17/bin postgres:17.12@sha256:00bac32e99d4924150fa2a55aa5ae7ef0cea493b04f9484af55219ca20152a57 bash /design/run_test.sh
```

```bash
uv run python docs/design/metric_check.py
```
