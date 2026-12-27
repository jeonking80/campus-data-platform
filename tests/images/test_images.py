"""TF-04: 컨테이너 이미지. 클라우드에서 띄울 때처럼 읽기 전용으로, 추가 권한 없이 실행한다. 먼저 이미지를 만든다 (README의 '컨테이너 이미지')"""
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LOCKED = ("--rm", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges")
IMAGES = ("campus-web", "campus-pipeline")


def docker(*args, check=True):
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check, timeout=60)


@pytest.mark.parametrize("image", IMAGES)
def test_not_an_administrator(image):
    assert int(docker("run", *LOCKED, "--entrypoint", "id", image, "-u").stdout) > 0
    # 실행하는 계정은 자기 코드를 바꿀 수 없다
    wrote = docker("run", "--rm", "--entrypoint", "sh", image, "-c", "find /app -writable ! -type l | head", check=True).stdout
    assert wrote == ""
    # 읽기 전용이어도 /tmp에는 쓸 수 있다. 이미지에 VOLUME으로 적어 두어야 Fargate에서도 그렇다
    assert docker("inspect", "--format", "{{json .Config.Volumes}}", image).stdout.strip() == '{"/tmp":{}}'
    docker("run", *LOCKED, "--entrypoint", "touch", image, "/tmp/x")


@pytest.mark.parametrize("image", IMAGES)
def test_no_settings_or_secrets_inside(image):
    found = docker("run", *LOCKED, "--entrypoint", "sh", image, "-c", "find /app \\( -name '.env*' -o -name '.local' -o -name 'tests' \\) -not -path '*/node_modules/*' -not -path '*/.venv/*'").stdout
    assert found == ""
    names = re.findall(r"([A-Z_]+)=", docker("inspect", "--format", "{{range .Config.Env}}{{println .}}{{end}}", image).stdout)
    assert not [n for n in names if re.search("PASSWORD|SECRET|TOKEN|DATABASE_URL|ACCESS_KEY", n)]


def test_health_address_answers_without_database():
    """로드 밸런서가 부르는 주소. 구성안에 적은 것과 같은 주소를 쓴다"""
    path = re.search(r'health_check \{\s*path\s*=\s*"([^"]+)"', (ROOT / "infra" / "containers.tf").read_text(encoding="utf-8"))[1]
    name = docker("run", "-d", *LOCKED, "-p", "127.0.0.1::3000", "campus-web").stdout.strip()
    try:
        address = docker("port", name, "3000").stdout.strip()
        for _ in range(60):
            try:
                with urllib.request.urlopen(f"http://{address}{path}", timeout=5) as r:
                    assert (r.status, r.read()) == (200, b"ok")
                    break
            except (urllib.error.URLError, ConnectionError):
                time.sleep(0.5)
        else:
            pytest.fail(docker("logs", name, check=False).stderr)
    finally:
        docker("rm", "-f", "-v", name)


def test_pipeline_starts_without_downloading():
    """외부에 접속하지 못해도 명령이 시작되고 S3 확장을 불러온다"""
    assert "daily" in docker("run", *LOCKED, "--network", "none", "campus-pipeline", "--help").stdout
    docker("run", *LOCKED, "--network", "none", "--entrypoint", "python", "campus-pipeline", "-c", "from pipeline import lake; lake.connect('127.0.0.1:1', 'a', 'b')")
