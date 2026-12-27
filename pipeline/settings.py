"""대학별 설정과 이 PC의 접속 정보"""
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class University:
    id: int
    code: str
    name: str
    sido: str                   # 소재지의 시·도 코드
    employment_source: str      # api(취업관리 시스템의 API)나 csv(폴더에 들어오는 파일)
    employment_encoding: str    # CSV의 문자 인코딩

    # 원천 DB에서 대학마다 따로 쓰는 스키마와 읽기 전용 계정
    @property
    def haksa_schema(self):
        return f"{self.code}_HAKSA"

    @property
    def lms_schema(self):
        return self.code.lower()


def universities():
    names = University.__dataclass_fields__        # 매핑과 형식은 검증 단계가 따로 읽는다
    files = [tomllib.loads(p.read_text(encoding="utf-8")) for p in sorted((Path(__file__).parent / "universities").glob("*.toml"))]
    found = [University(**{k: f[k] for k in names}) for f in files]
    if wrong := [u.code for u in found if u.employment_source not in ("api", "csv")]:
        raise ValueError(f"employment_source는 api나 csv여야 합니다: {', '.join(wrong)}")
    return {u.code: u for u in found}


def load_env(path=ROOT / ".env"):
    """.env의 값. 포트처럼 실행할 때 환경 변수로 준 값이 우선한다"""
    values = dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines() if "=" in line and not line.startswith("#"))
    return {**values, **{k: v for k, v in os.environ.items() if k in values or k.endswith("_PORT")}}


def oracle_dsn(env):
    return f"127.0.0.1:{env.get('ORACLE_PORT', '1521')}/FREEPDB1"


def postgres(env, port_name, default_port, **params):
    return {"host": "127.0.0.1", "port": int(env.get(port_name, default_port)), "connect_timeout": 10, **params}
