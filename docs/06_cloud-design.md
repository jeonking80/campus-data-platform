# 클라우드 구성안

- 버전: v0.1
- 작성일: 2026-12-27
- 코드: [`infra/`](../infra), [화면 이미지](../web/Dockerfile), [파이프라인 이미지](../pipeline/Dockerfile)

> 로컬에서 도는 플랫폼을 AWS로 옮길 때의 구성을 Terraform으로 적은 것입니다. **실제로 만든 적은 없고** 문법 검사와 모의 시험까지만 했습니다. AWS 계정은 쓰지 않습니다.

## 1. 구성

```mermaid
flowchart LR
  U[사용자] -->|https| LB[로드 밸런서] --> W[화면<br/>ECS Fargate]
  E[예약 실행<br/>매일 02:00] --> P[파이프라인<br/>ECS Fargate]
  SRC[(대학의 원천<br/>학사, LMS, 취업관리)] --> P
  P -->|원본 저장| S3[(S3<br/>원본, 격리, 정제, 개인정보)]
  P -->|정제 요청| G[Glue] <--> S3
  S3 -->|정제한 표| P
  P -->|지표와 상세 게시| DB[(서비스 DB<br/>PostgreSQL)]
  W --> DB
  A[분석하는 사람] --> AT[Athena] -->|가명 처리한 표만| S3
```

| 로컬 | AWS | 정의한 곳 |
|---|---|---|
| SeaweedFS | S3. 버킷 4개와 Athena 결과, Glue 코드용 2개 | `storage.tf` |
| Glue 5.0 이미지 | Glue 작업 | `lake.tf` |
| 정제한 표를 여는 도구 | Glue 데이터 카탈로그와 Athena | `lake.tf`, `tables.json` |
| Docker Compose로 띄운 화면, 명령으로 실행하는 파이프라인 | ECS Fargate. 이미지는 ECR | `containers.tf` |
| `pipeline daily` | EventBridge Scheduler가 같은 명령을 실행 | `schedule.tf` |
| `.env`의 비밀번호 | Secrets Manager. 값은 사람이 넣음 | `containers.tf` |
| 작업마다 나눈 접근 키 | 작업마다 나눈 역할 | `iam.tf` |

**뺀 것**
- 학사, LMS, 취업관리 시스템과 로그인 서버: 대학이 운영합니다. 플랫폼은 접속만 합니다.
- 서비스 DB: 접속 주소만 받습니다. RDS나 지금 쓰는 Neon 중 어느 것이든 됩니다.

## 2. 결정과 이유

| 결정 | 이유 |
|---|---|
| 게시할 지표는 Athena가 아니라 지금처럼 파이프라인 안의 DuckDB로 계산 | Athena는 조회 결과를 저장소에 파일로 남깁니다. **숨기기 전의 값을 저장소에 남기지 않는다**는 규칙(데이터 설계서 9장)을 어기게 됩니다 |
| Athena는 사람이 조회할 때만 사용 | 가명 처리한 표만 볼 수 있는 권한을 따로 둡니다. 조회 결과는 하루 뒤에 지웁니다 |
| 어느 실행의 결과를 볼지 조회할 때 반드시 적게 함 | 재처리하면 같은 기준일의 결과가 여러 개 생깁니다. 적지 않으면 섞여서 두 번 세게 됩니다 |
| 파이프라인은 저장소를 직접 읽지 못하고 작업마다 역할을 바꿔 씀 | 수집은 원본만, 집계는 정제한 표만 다룹니다. 로컬의 접근 키와 같은 구분입니다 |
| 상태 확인 주소(`/health`)는 DB를 보지 않음 | DB가 잠깐 멈췄을 때 멀쩡한 화면 서버까지 모두 내렸다 다시 띄우게 됩니다 |
| 컨테이너는 자기 파일을 바꿀 수 없고 `/tmp`에만 씀 | 침입해도 코드를 바꿔 남을 수 없습니다 |
| 원본의 권한에 삭제를 넣지 않음 | 수집한 원본은 고치지 않습니다. 보관 기간이 지난 것은 S3가 지웁니다 |
| 서울 리전 | 학생의 개인정보를 국외로 옮기지 않습니다 |
| 로그 90일 보관 | 실행 기록입니다. 개인정보 열람 기록은 서비스 DB에 따로 2년 보관합니다 |

모든 자원을 뜻하는 `*`는 한 곳에만 있습니다. 이미지를 받을 때 쓰는 `ecr:GetAuthorizationToken`이며, AWS가 대상을 좁힐 수 없게 한 동작입니다.

## 3. 옮길 때 바꿔야 하는 코드

지금 코드는 로컬 실행에 맞춰져 있어 **이 구성안만 적용해서는 돌지 않습니다.** 연동 코드는 계정 없이 확인할 수 없어 만들지 않았고, 바꿀 곳만 적습니다.

| 곳 | 지금 | 바꿀 것 |
|---|---|---|
| `pipeline/settings.py`, `career.py` | `.env` 파일을 읽고, 원천과 DB와 취업관리 API의 주소가 `127.0.0.1`. API는 http | 환경 변수에서 읽고 주소를 설정으로 받음. 외부의 DB와 API는 암호화한 접속만 씀 |
| `pipeline/__main__.py`, `lake.py` | 로컬 저장소의 주소와 접근 키, http | S3의 주소와 서울 리전, https, 바꿔 맡은 역할의 임시 키. 임시 키는 지금의 두 값에 세션 토큰이 더 있음 |
| `pipeline/__main__.py`의 `build` | 어제 상태(`lake-pii/state`)를 정제 작업의 키로 읽음 | `publisher` 역할로 읽음. 정제 역할은 Glue만 맡을 수 있고, `publisher`에 이미 읽기 권한이 있음 |
| 버킷 이름 (`raw.py`, `refine.py`, `process.py`, `publish.py`, `ops.py`) | `lake-raw`처럼 고정 | 앞부분이 붙은 이름(`campus-data-platform-lake-raw`)을 설정으로 받음 |
| `pipeline/process.py`의 `GlueEngine` | Docker로 Glue 이미지를 띄우고 표준 입력으로 요청을 보냄 | Glue 작업을 시작하고 끝나기를 기다림 |
| `pipeline/refine_job.py`, `scripts/glue_submit.sh` | 표준 입력에서 요청을 읽고, Spark 설정을 실행할 때 줌 | 작업의 인자로 요청을 받고, 비밀키는 Secrets Manager에서, Spark 설정은 코드에서 정함 |
| 파일로 받는 자료(누리대의 취업 CSV, 산학협력 엑셀) | 이 PC의 폴더 | 파일을 받을 저장소와 그 권한 |
| 화면의 엑셀 올리기 (`web/src/lib/upload.ts`) | 화면 서버가 같은 PC의 파이프라인 명령을 실행 | **이 구성안에서는 끔.** 화면 이미지에는 파이프라인이 없고 화면에 AWS 권한도 없음. 켜려면 파일을 검사하고 저장하는 기능과 그 권한이 따로 필요함 |
| 정제 결과의 보관 | 없음 | '최근 30일과 매월 말일'만 남기는 작업. S3의 수명 주기로는 적을 수 없음 |

바꾸지 않아도 되는 것은 정제 규칙, 지표 계산과 검산, 게시, 그리고 엑셀 올리기를 뺀 화면입니다. 화면 이미지는 엑셀 올리기가 꺼진 상태로 그대로 실행되고, 파이프라인 이미지는 로컬의 저장소와 DB에 연결해 실제로 게시하는 것까지 확인했습니다.

처음 적용할 때는 순서가 있습니다. 이미지 저장소와 비밀값의 자리를 먼저 만들고, 이미지를 올리고 비밀값을 모두 넣은 다음 나머지를 만듭니다. 순서가 바뀌면 컨테이너가 뜨지 않습니다.

## 4. 확인한 것과 확인하지 못한 것

| 확인한 것 | 방법 |
|---|---|
| 문법과 항목 이름 | `terraform validate` |
| 모든 버킷의 비공개·암호화·보관 기간, 역할마다 닿는 버킷, 로그 보관 기간 등 | 모의 공급자로 전체를 만들어 본 뒤 규칙 검사 (`infra/tests`) |
| Athena 표의 열 | 실제 정제 코드가 만든 파일과 대조 (`tests/refine/test_catalog.py`) |
| 두 이미지 | 일반 계정, 읽기 전용, 추가 권한 없이 실행 (`tests/images`) |

실제 AWS에서 만들어지는지, 권한이 실행에 충분한지, 비용과 성능은 확인하지 못했습니다. 모의 시험은 AWS가 거부할 설정을 알려 주지 않습니다. 실제로 이번에도 두 가지는 모의 시험을 통과했지만 AWS 문서를 찾아보고 고쳤습니다.

- 아직 만들지 않은 역할을 다른 역할의 신뢰 대상으로 적었습니다. AWS는 없는 역할을 거부합니다. 계정을 적고 조건으로 역할을 정하게 했습니다.
- Fargate가 붙이는 임시 폴더는 관리자만 쓸 수 있습니다. 이미지에 `VOLUME`으로 적어 일반 계정도 쓸 수 있게 했습니다.

근거로 삼은 AWS 문서: [Glue 작업의 로그](https://docs.aws.amazon.com/glue/latest/dg/monitor-continuous-logging.html), [Athena의 파티션 계산](https://docs.aws.amazon.com/athena/latest/ug/partition-projection-dynamic-id-partitioning.html), [ECS의 바인드 마운트](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/bind-mounts.html), [신뢰 정책의 오류](https://repost.aws/knowledge-center/iam-trust-policy-error), [ECR 권한](https://docs.aws.amazon.com/AmazonECR/latest/userguide/security_iam_id-based-policy-examples.html), [로드 밸런서의 헤더](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/x-forwarded-headers.html), [예약 실행](https://docs.aws.amazon.com/scheduler/latest/UserGuide/what-is-scheduler.html). 원문에 접속할 수 없어 검색 결과에 나온 내용으로 확인했습니다.
