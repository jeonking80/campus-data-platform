# 파이프라인의 컨테이너 이미지. 만들기: docker build -t campus-pipeline -f pipeline/Dockerfile .
FROM ghcr.io/astral-sh/uv:0.11.32@sha256:df4cae8f3a96d175e2e5f992e597550000edbe78fdc2594d5cd8de1a217f504c AS uv

FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv uv sync --locked --no-default-groups --no-cache --no-python-downloads && chmod go-w .venv/.lock
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Seoul
COPY pipeline ./pipeline
COPY service_db/schema.sql ./service_db/schema.sql
RUN useradd --system --create-home --uid 10001 app
USER app
# DuckDB의 S3 확장을 미리 받아 둔다. 실행할 때마다 외부에서 받지 않는다
RUN python -c "import duckdb; from pipeline.lake import install_httpfs; install_httpfs(duckdb.connect())"
# 클라우드에서 /tmp를 일반 계정이 쓸 수 있게 한다. 이 줄이 없으면 Fargate가 관리자만 쓸 수 있는 폴더를 붙인다
VOLUME /tmp
ENTRYPOINT ["python", "-m", "pipeline"]
