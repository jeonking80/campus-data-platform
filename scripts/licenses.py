"""외부 라이브러리와 이미지의 사용권 목록(docs/07_licenses.md)을 잠금 파일에서 만든다. 인터넷을 쓰지 않는다.
실행: python3 scripts/licenses.py (Python 3.11 이상)"""
import json
import re
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "docs" / "07_licenses.md"

# uv.lock에는 사용권이 없어 설치한 패키지의 정보와 사용권 파일에서 확인해 적는다. 패키지를 더하면 여기에도 더해야 한다
PYTHON = {
    "Apache-2.0": "boto3 botocore pyarrow pyspark s3transfer tzdata",
    "Apache-2.0 OR BSD-2-Clause": "packaging",
    "Apache-2.0 OR BSD-3-Clause": "cryptography",
    "BSD-2-Clause": "pygments",
    "BSD-3-Clause": "colorama py4j pycparser python-dateutil",
    "LGPL-3.0-only": "psycopg psycopg-binary",
    "MIT": "duckdb et-xmlfile execnet iniconfig jmespath openpyxl pluggy pytest pytest-xdist urllib3",
    "MIT-0": "cffi",
    "PSF-2.0": "typing-extensions",
    "UPL-1.0 OR Apache-2.0": "oracledb",
}
# 이미지는 대표 프로그램의 사용권이다. 안에 든 운영체제 패키지는 저마다의 사용권을 따른다
IMAGES = {
    "amazon/aws-glue-libs": ("정제 작업", "Amazon Software License 1.0. 안에 든 Spark는 Apache-2.0", "https://github.com/awslabs/aws-glue-libs"),
    "chrislusf/seaweedfs": ("로컬 S3 호환 저장소", "Apache-2.0", "https://github.com/seaweedfs/seaweedfs"),
    "ghcr.io/astral-sh/uv": ("파이프라인 이미지를 만들 때", "Apache-2.0 OR MIT", "https://github.com/astral-sh/uv"),
    "gvenzl/oracle-free": ("학사 원천", "이미지를 만드는 코드는 Apache-2.0. 안에 든 Oracle Database Free는 Oracle Free Use Terms and Conditions", "https://www.oracle.com/downloads/licenses/oracle-free-license.html"),
    "keycloak/keycloak": ("로컬 로그인 서버", "Apache-2.0", "https://github.com/keycloak/keycloak"),
    "node": ("화면 이미지", "MIT. 함께 든 라이브러리는 Node.js의 LICENSE에 적힌 대로", "https://github.com/nodejs/node"),
    "postgres": ("LMS 원천, 서비스 DB. 16은 구조 시험에만", "PostgreSQL License", "https://www.postgresql.org/about/licence/"),
    "python": ("파이프라인 이미지", "PSF-2.0", "https://docs.python.org/3/license.html"),
}
TOOLS = {
    "actions/checkout": ("CI", "MIT"), "actions/setup-node": ("CI", "MIT"), "astral-sh/setup-uv": ("CI", "MIT"),
    "hashicorp/terraform": ("클라우드 구성안 검사", "BUSL-1.1"), "hashicorp/terraform-provider-aws": ("클라우드 구성안 검사", "MPL-2.0"),
}


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def tracked(*patterns):
    return subprocess.run(["git", "ls-files", *patterns], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()


def python():
    known = {name: spdx for spdx, names in PYTHON.items() for name in names.split()}
    locked = {p["name"]: p["version"] for p in tomllib.loads(read("uv.lock"))["package"] if "registry" in p["source"]}
    if wrong := known.keys() ^ locked.keys():
        raise ValueError(f"scripts/licenses.py의 PYTHON과 uv.lock이 다릅니다: {', '.join(sorted(wrong))}")
    return [(known[name], name, version) for name, version in locked.items()]


def npm():
    rows = {(p["license"], path.split("node_modules/")[-1], p["version"]) for path, p in json.loads(read("web/package-lock.json"))["packages"].items() if path}
    return sorted(rows)


def composer():
    lock = json.loads(read("career/composer.lock"))
    return [(" OR ".join(p["license"]), p["name"], p["version"].removeprefix("v")) for p in lock["packages"] + lock["packages-dev"]]


def images():
    """{(이름, 태그): 다이제스트}. 저장소에 적힌 모든 이미지. 다이제스트가 없거나 같은 태그에 둘이면 오류"""
    found = {}
    for path in tracked("*compose*.y*ml", ".github/workflows/*", "*Dockerfile", "README.md"):
        for line in read(path).splitlines():
            line = re.sub(r"\s#.*", "", line)
            for ref in re.findall(r"(?:\bimage:\s*(?:&\w+\s+)?|^FROM\s+)[\"']?([^\s\"'}]+)", line) + re.findall(r"\s([\w./-]+:[\w.-]+@sha256:\w+)", line):
                if ref.startswith(("*", "$")):
                    continue
                m = re.fullmatch(r"([\w./-]+):([\w.-]+)@sha256:([0-9a-f]{64})", ref)
                if not m:
                    raise ValueError(f"{path}: 다이제스트로 고정하지 않은 이미지 {ref}")
                name, tag, digest = m.groups()
                if found.setdefault((name, tag), digest) != digest:
                    raise ValueError(f"{path}: {name}:{tag}의 다이제스트가 다른 곳과 다릅니다")
    if wrong := {name for name, _ in found} ^ IMAGES.keys():
        raise ValueError(f"scripts/licenses.py의 IMAGES와 저장소의 이미지가 다릅니다: {', '.join(sorted(wrong))}")
    return found


def tools():
    """{이름: 버전}. GitHub Actions는 커밋으로 고정해야 한다"""
    found = {}
    for path in tracked(".github/workflows/*"):
        text = read(path)
        for ref in re.findall(r"\buses:\s*(\S+.*)", text):
            m = re.fullmatch(r"([\w./-]+)@[0-9a-f]{40} # v([\d.]+)", ref.strip())
            if not m:
                raise ValueError(f"{path}: 커밋으로 고정하지 않은 {ref}")
            found[m[1]] = m[2]
        found |= {"hashicorp/terraform": v for v in re.findall(r"releases\.hashicorp\.com/terraform/([\d.]+)/", text)}
    found["hashicorp/terraform-provider-aws"] = re.search(r'hashicorp/aws" \{\s*version\s*= "([\d.]+)"', read("infra/.terraform.lock.hcl"))[1]
    if wrong := found.keys() ^ TOOLS.keys():
        raise ValueError(f"scripts/licenses.py의 TOOLS와 저장소의 도구가 다릅니다: {', '.join(sorted(wrong))}")
    return found


def table(rows):
    groups = {}
    for spdx, name, version in rows:
        groups.setdefault(spdx, []).append(f"{name} {version}")
    return "\n".join(["| 사용권 | 수 | 패키지 |", "|---|---:|---|", *(f"| {spdx} | {len(names)} | {', '.join(sorted(names))} |" for spdx, names in sorted(groups.items()))])


def document():
    parts = {"파이프라인 (Python)": ("uv.lock", python()), "화면 (npm)": ("web/package-lock.json", npm()), "취업관리 시스템 (Composer)": ("career/composer.lock", composer())}
    image_rows = [f"| `{name}:{tag}` | {IMAGES[name][0]} | {IMAGES[name][1]} | [원문]({IMAGES[name][2]}) |" for name, tag in sorted(images())]
    tool_rows = [f"| [{name}](https://github.com/{name}) {version} | {TOOLS[name][0]} | {TOOLS[name][1]} |" for name, version in sorted(tools().items())]
    libraries = "\n\n".join(f"### {title}\n\n[{path}](../{path})에 적힌 {len(rows)}개입니다. 시험에만 쓰는 것도 들어 있습니다.\n\n{table(rows)}" for title, (path, rows) in parts.items())
    return f"""# 외부 라이브러리와 이미지의 사용권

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

{libraries}

## 컨테이너 이미지

대표 프로그램의 사용권입니다. 이미지 안의 운영체제 패키지는 저마다의 사용권을 따릅니다.

| 이미지 | 쓰는 곳 | 사용권 | 확인한 곳 |
|---|---|---|---|
{chr(10).join(image_rows)}

## 도구

| 도구 | 쓰는 곳 | 사용권 |
|---|---|---|
{chr(10).join(tool_rows)}
"""


if __name__ == "__main__":
    TARGET.write_text(document(), encoding="utf-8")
    print(f"{TARGET.relative_to(ROOT)}를 만들었습니다")
