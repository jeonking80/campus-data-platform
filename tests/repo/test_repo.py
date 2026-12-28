"""저장소 점검: 문서의 수치와 근거(REL-02), 전체 이력의 비밀값(REL-03), 버전 고정과 사용권 목록(REL-05).
인터넷도 DB도 쓰지 않는다. 실행: uv run pytest tests/repo"""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import licenses  # noqa: E402


def git(*args, **more):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True, **more).stdout


def files(*patterns):
    return git("ls-files", "-z", *patterns, text=True).split("\0")[:-1]


# ── REL-02 문서의 수치 ───────────────────────────────────
LINK = re.compile(r"\]\(([^)\s]+)\)|href=\"([^\"]+)\"")
NUMBER = re.compile(r"(?<![\d.,A-Za-z-])(\d[\d,]*(?:\.\d+)?)\s*(초|분|시간|ms|GB|MB|kB|%p|%|건|명|행|회)(?![A-Za-z])")
# 잰 값이 아니라 정한 값이나 조건. 문서에서 없어지면 여기에서도 지운다
CHOSEN = {
    "README.md": ("디스크 여유 25GB, 메모리 8GB 이상", "시나리오 1의 오류 5건", "대학마다 1건씩", "60초 동안 다시 게시할 수 없습니다", "평가 질문 30개를 3회씩"),
    "docs/summary.html": ("오류 5건을 섞은 취업 정보",),
}


def links(path):
    """문서가 가리키는 저장소 안의 파일"""
    text = re.sub(r"```.*?```|`[^`\n]*`", "", (ROOT / path).read_text(encoding="utf-8"), flags=re.S)
    for found in LINK.findall(text):
        target = "".join(found).partition("#")[0]
        if target and not re.match(r"[a-z]+:", target):
            yield target


def unproven(text, folder, chosen=()):
    """근거가 없는 수치. 수치가 있는 줄(문단이나 표의 행)은 결과 문서를 가리키고, 그 문서에 같은 수치가 있어야 한다.
    HTML의 스타일과 태그 안의 값(그림의 좌표)은 보지 않는다. 그림에 적은 글자는 본다"""
    wrong = []
    for line in re.sub(r"```.*?```|<style>.*?</style>", "", text, flags=re.S).splitlines():
        for phrase in chosen:
            line = line.replace(phrase, "")
        targets = [folder / "".join(found).partition("#")[0] for found in LINK.findall(line)]
        proof = " ".join(t.read_text(encoding="utf-8").replace("**", "") for t in targets if re.fullmatch(r"phase-\d\.md", t.name) and t.exists())
        known = set(NUMBER.findall(proof))
        wrong += ["".join(n) for n in NUMBER.findall(re.sub(r"<[a-z/][^>]*>", "", LINK.sub("]", line)).replace("**", "")) if n not in known]
    return wrong


def summaries():
    """수치를 대조할 문서. 요약 PDF의 원고가 생기면 저절로 들어간다"""
    return ["README.md", *files("docs/summary.md", "docs/summary.html")]


def test_rel02_links_exist():
    checked = 0
    for path in files("*.md", "docs/*.html"):
        for target in links(path):
            assert ((ROOT / path).parent / target).exists(), f"{path}: 없는 파일을 가리킴 {target}"
            checked += 1
    assert checked > 50


@pytest.mark.parametrize("path", summaries())
def test_rel02_numbers_have_proof(path):
    text = (ROOT / path).read_text(encoding="utf-8")
    chosen = CHOSEN.get(path, ())
    assert [c for c in chosen if text.count(c) != 1] == []
    assert unproven(text, (ROOT / path).parent, chosen) == []


def test_rel02_readme_separates_goal_and_measured():
    rows = re.findall(r"^\| [^|]+ \| ([^|]*) \| ([^|]*) \| (\[.*\]\(docs/results/phase-\d\.md\)) \|$", (ROOT / "README.md").read_text(encoding="utf-8"), re.M)
    assert "| 항목 | 목표 | 실측 | 근거 |" in (ROOT / "README.md").read_text(encoding="utf-8") and len(rows) >= 5
    assert all(goal and measured for goal, measured, _ in rows)


def test_rel02_finds_wrong_numbers(tmp_path):
    (tmp_path / "phase-1.md").write_text("크기는 **111MB**, 1,205건, 0.5초, 12.2GB", encoding="utf-8")
    proof = "[1단계](phase-1.md)"
    assert unproven(f"크기 111MB와 1,205건 {proof}", tmp_path) == []
    for wrong in ("112MB", "11MB", "1.205건", "205건", "5초", "2.2GB", "111GB"):
        assert unproven(f"{wrong} {proof}", tmp_path) == [wrong], wrong
    assert unproven("크기 111MB", tmp_path) == ["111MB"]
    assert unproven(f"다른 줄의 근거 {proof}\n\n크기 111MB", tmp_path) == ["111MB"]
    page = '<style>\nth { width: 20% }\n</style>\n<rect width="50%"/><text x="3">{}</text> <a href="phase-1.md">1단계</a>'
    assert unproven(page.replace("{}", "<b>111</b>MB"), tmp_path) == [] and unproven(page.replace("{}", "<b>112</b>MB"), tmp_path) == ["112MB"]


# ── REL-03 전체 이력의 비밀값 ─────────────────────────────
SECRET = re.compile(
    rb"-----BEGIN [A-Z ]*PRIVATE KEY"
    rb"|(?:AKIA|ASIA)[0-9A-Z]{16}"
    rb"|npg_[A-Za-z0-9]{8}"                                  # Neon
    rb"|nvapi-[A-Za-z0-9_-]{16}"                             # NVIDIA
    rb"|gh[pousr]_[A-Za-z0-9]{30}|github_pat_[A-Za-z0-9_]{30}"
    rb"|sk-[A-Za-z0-9_-]{30}|xox[abprs]-[A-Za-z0-9-]{10}|AIza[A-Za-z0-9_-]{35}"
    rb"|postgres(?:ql)?://[^:/\s]+:[A-Za-z0-9]{8,}@")
OWN_FILE = re.compile(r"(^|/)\.env(?!\.example$)|\.tfstate|(^|/)\.vercel/")


def history():
    """[(이름, 내용)]. 모든 커밋의 파일을 내용마다 한 번씩, 그리고 커밋 메시지"""
    listed = [line.partition(" ") for line in git("rev-list", "--objects", "--all", text=True).splitlines()]
    names = {sha: path for sha, _, path in listed}
    raw = git("cat-file", "--batch", input="\n".join(names).encode())
    at = 0
    while at < len(raw):
        end = raw.index(b"\n", at)
        sha, kind, size = raw[at:end].decode().split()
        body = raw[end + 1:end + 1 + int(size)]
        if kind != "tree":
            yield f"{kind} {sha[:10]} {names[sha]}", body
        at = end + 2 + int(size)


def test_rel03_whole_history_is_here():
    # 얕게 받은 저장소에서는 지난 커밋을 보지 못하고 통과한다
    assert git("rev-parse", "--is-shallow-repository", text=True).strip() == "false"
    assert int(git("rev-list", "--count", "HEAD", text=True)) > 80


def test_rel03_no_secret_in_history():
    # 이 컴퓨터에서 실제로 쓰는 값도 찾는다. CI에는 이 파일들이 없다
    own = {v.strip().strip("\"'").encode() for f in (".env", "web/.env.local", "career/.env") if (ROOT / f).exists()
           for name, _, v in (line.partition("=") for line in (ROOT / f).read_text(encoding="utf-8").splitlines())
           if re.search("PASSWORD|SECRET|KEY|TOKEN|DATABASE_URL", name) and len(v.strip()) >= 16}
    seen, wrong = 0, []
    for name, body in history():
        seen += 1
        # 값은 적지 않는다. 시험의 기록은 공개된다
        if SECRET.search(body) or any(v in body for v in own) or (name.startswith("blob") and OWN_FILE.search(name.split(" ", 2)[2])):
            wrong.append(name)
    assert wrong == [] and seen > 500


def test_rel03_finds_every_kind():
    # 이 파일이 걸리지 않게 나눠 적는다
    for a, b in (("-----BEGIN RSA PRIV", "ATE KEY-----"), ("AKI", "A" + "B" * 16), ("npg", "_" + "a1" * 6), ("nva", "pi-" + "x" * 40), ("gh", "p_" + "a" * 36), ("github", "_pat_" + "a" * 40),
                 ("s", "k-" + "a" * 40), ("xo", "xb-1234567890-a"), ("AI", "za" + "a" * 35), ("postgresql://user", ":abcd1234efgh@host/db")):
        assert SECRET.search(f"값 {a}{b} 끝".encode()), a
    assert not SECRET.search("postgresql://app_user:비밀번호@풀링호스트/neondb postgresql://... nvapi-..., AKIA".encode())
    for path in (".env", "web/.env.local", "career/.env", "infra/terraform.tfstate"):
        assert OWN_FILE.search(path)
    assert not OWN_FILE.search("career/.env.example")


# ── REL-05 버전 고정과 사용권 ─────────────────────────────
def test_rel05_list_matches_locks():
    assert licenses.TARGET.read_text(encoding="utf-8") == licenses.document(), "python3 scripts/licenses.py를 다시 실행하세요"


def test_rel05_versions_are_fixed():
    package = json.loads(licenses.read("web/package.json"))
    for name, version in {**package["dependencies"], **package["devDependencies"], **package["overrides"]}.items():
        assert re.fullmatch(r"\d+\.\d+\.\d+", version), name
    packages = json.loads(licenses.read("web/package-lock.json"))["packages"]
    for path, p in packages.items():
        # 다른 패키지의 압축 파일 안에 함께 든 것은 그 파일의 해시로 고정된다
        holder, at = p, path
        while holder.get("inBundle"):
            at = at.rsplit("/node_modules/", 1)[0]
            holder = packages[at]
        assert not path or (holder["integrity"] and p["license"]), path
    ci = licenses.read(".github/workflows/ci.yml")
    assert re.findall(r"uv run (?!.*--locked).*", ci) == [] and "npm install" not in ci and "composer update" not in ci
    assert set(re.findall(r"runs-on: (\S+)", ci)) == {"ubuntu-24.04"}
    # 받아 쓰는 Terraform은 해시로 확인한다
    assert re.search(r"[0-9a-f]{64}  \$RUNNER_TEMP/terraform\.zip\" \| sha256sum -c", ci)


@pytest.mark.parametrize("path, old, new", (
    ("compose.yaml", r"@sha256:\w+", ""),                         # 태그만 적은 이미지
    ("compose.yaml", r"postgres:17\.12@sha256:\w{4}", "postgres:17.12@sha256:0000"),  # 다른 곳과 다른 다이제스트
    (".github/workflows/ci.yml", r"actions/checkout@[0-9a-f]{40} # v[\d.]+", "actions/checkout@v7"),
    ("uv.lock", r'\nname = "duckdb"', '\nname = "duckdb-new"'),       # 사용권을 확인하지 않은 패키지
    ("web/package-lock.json", r'"version": "16\.5\.3"', '"version": "16.5.4"'),
))
def test_rel05_finds_changes(monkeypatch, path, old, new):
    original = licenses.read

    def changed(name):
        text = original(name)
        if name != path:
            return text
        text, count = re.subn(old, new, text, count=1)
        assert count == 1
        return text

    monkeypatch.setattr(licenses, "read", changed)
    try:
        assert licenses.document() != licenses.TARGET.read_text(encoding="utf-8")
    except ValueError as error:
        assert "다릅니다" in str(error) or "고정하지 않은" in str(error)
