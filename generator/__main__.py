import argparse
import shutil
from pathlib import Path

from . import inject, timeline, write
from .clean import Builder
from .reference import AS_OF, SEED, UNIVERSITIES
from .truth import apply_deltas, employment_truth

SETS = ("CLEAN", "S1", "ERR", "DAYS")


def summarize(tables, injections):
    """표마다 입력, 원인 격리, 파생 격리, 유효 행 수"""
    result = {}
    for table, rows in tables.items():
        counts = {derived: sum(q["count"] for i in injections for q in i["quarantine"] if q["table"] == table and q["derived"] == derived)
                  for derived in (False, True)}
        result[table] = {"input": len(rows), "quarantined": counts[False], "derived": counts[True], "valid": len(rows) - sum(counts.values())}
    return result


def generate(out, names=SETS, seed=SEED):
    built = {}
    for univ in UNIVERSITIES.values():
        builder = Builder(univ, seed)
        tables, cases = builder.build()
        built[univ.code] = (builder, tables, cases, employment_truth(univ, tables))
    for name in names:
        folder = Path(out) / name
        if folder.exists():
            if not (folder / "expected.json").exists():       # 생성기가 만든 폴더만 지운다
                raise SystemExit(f"{folder}가 이미 있고 생성기가 만든 폴더가 아니어서 지우지 않았습니다.")
            shutil.rmtree(folder)
        expected = {"set": name, "seed": seed, "as_of": AS_OF, "universities": {}}
        for code, (builder, tables, cases, truth) in built.items():
            info = expected["universities"][code] = {"cases": cases}
            if name == "DAYS":
                initial, events, days = timeline.Timeline(builder, tables).build()
                write.write_databases(folder / code / "initial", initial)
                write.save(folder / code / "industry" / "industry.xlsx", write.xlsx_bytes(tables))
                write.save(folder / code / "events.jsonl", b"".join(write.json_bytes(e) for e in events))
                for day in timeline.DAYS:
                    rows = timeline.replay({"EMPLOYMENT": initial["EMPLOYMENT"]}, [e for e in events if e["table"] == "EMPLOYMENT"],
                                           timeline.collected_at(day))["EMPLOYMENT"]
                    write.write_employment(folder / code / "employment" / day.isoformat(), rows, builder.u.encoding, day)
                info |= {"changes": days, "daily": timeline.daily_counts(tables, days)}
                continue
            injections = []
            if name != "CLEAN":
                tables, injections = (inject.scenario_1 if name == "S1" else inject.all_errors)(builder, tables)
            write.write_university(folder / code, tables, builder.u.encoding)
            info |= {"tables": summarize(tables, injections), "injections": injections, "employment": apply_deltas(truth, injections),
                     "graduate_quarantined": sum(i["graduate_quarantined"] for i in injections)}
        write.save(folder / "expected.json", write.json_bytes(expected, indent=1))      # 마지막에 써서, 있으면 완성된 세트다


def main():
    parser = argparse.ArgumentParser(prog="python -m generator", description="가상 원천 데이터를 만든다. 모든 값은 가상이다.")
    parser.add_argument("--out", type=Path, default=Path("data"))
    parser.add_argument("--set", choices=SETS, action="append", help="만들 세트. 여러 번 쓸 수 있고, 없으면 모두 만든다")
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    names = args.set or SETS
    generate(args.out, names, args.seed)
    print(f"만들었습니다: {', '.join(names)} ({args.out})")


if __name__ == "__main__":
    main()
