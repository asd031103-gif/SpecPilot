#!/usr/bin/env python3
"""파이프라인을 터미널에서 돌린다 (API/DB 없이). 프롬프트를 다듬을 때 이걸로 반복한다.

예)
  python scripts/run_pipeline.py                                  # 샘플로 4단계 전부
  python scripts/run_pipeline.py --stage1 --spec 기획서.pdf       # 유빈 1단계만
  python scripts/run_pipeline.py --stages verify,tests            # output/result.json 의 앞 단계 결과 재사용
  python scripts/run_pipeline.py --spec 기획서.xlsx --code ../repo --scope src/main/java/com/x/member
  python scripts/run_pipeline.py --truth sample/ground_truth.json # 정답과 비교해 정확도 출력
  python scripts/run_pipeline.py --parallel 1                     # 요구사항을 하나씩 순서대로 (디버깅용)
  python scripts/run_pipeline.py --stages verify --only LOGIN-001,NOTICE-002-7   # 일부 요구사항만 (output/subset 에 저장)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from specpilot.config import DEFAULT_PARALLEL  # noqa: E402
from specpilot.documents.parsers import read_document  # noqa: E402
from specpilot.export.json_exporter import export_json_files  # noqa: E402
from specpilot.pipeline.runner import ALL_STAGES, STAGE1_STAGES, RunResult, run_pipeline  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]


def _w(s: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def _pad(s: str, n: int) -> str:
    return s + " " * max(0, n - _w(s))


def print_report(result: RunResult, truth: dict[str, str]) -> None:
    statuses = {s.requirement_id: s for s in result.requirement_statuses()}
    by_item = {v.checklist_item_id: v for v in result.verifications}
    print("\n" + "=" * 90)
    print("REQUIREMENT TRACEABILITY")
    print("=" * 90)
    print(_pad("ID", 18) + _pad("기능", 24) + _pad("판정", 13) + _pad("정답", 15) + "항목")
    print("-" * 90)
    correct = graded = 0
    for r in result.requirements:
        s = statuses[r.id]
        expected = truth.get(r.id, "-")
        mark = ""
        if expected != "-":
            graded += 1
            ok = s.status.value == expected
            correct += ok
            mark = " O" if ok else " X"
        shown_status = s.status.value if s.item_count else "-"          # 판정을 안 돌린 요구사항은 '-'
        print(_pad(r.id, 18) + _pad(r.feature[:22], 24) + _pad(shown_status, 13) + _pad(expected + mark, 15) + str(s.item_count))
        for it in result.items_of(r.id):
            v = by_item.get(it.id)
            if v is None:
                continue
            ev = ", ".join(f"{e.file.rsplit('/', 1)[-1]}:{e.start_line}-{e.end_line}" for e in v.evidence) or "-"
            print(f"      [{it.category.value:<5}] {it.id:<12} {_pad(v.status.value, 11)} {ev}")
            print(f"              -> {v.reason[:110]}")
            for p in result.grounding_problems.get(it.id, []):
                print(f"              ! {p}")
        print()
    if graded:
        print("-" * 90)
        print(f"요구사항 판정 정확도: {correct}/{graded} ({correct / graded:.0%})")
    if result.test_cases:
        print("-" * 90)
        print(f"테스트 케이스 {len(result.test_cases)}개")
        for t in result.test_cases[:10]:
            print(f"  {t.id:<10} {t.title[:30]:<32} -> {t.expected[:40]}" + (f"  ({t.note[:40]})" if t.note else ""))
        if len(result.test_cases) > 10:
            print(f"  ... 외 {len(result.test_cases) - 10}개 (output/result.json)")
    u = result.usage.summary()
    print("-" * 90)
    print(f"LLM 호출 {u['calls']}회, 비용 약 ${u['total_cost_usd']}  " + ", ".join(f"{k}: ${v['cost_usd']}" for k, v in u["by_stage"].items()))
    print("=" * 90)


def main() -> None:
    parser = argparse.ArgumentParser(description="SpecPilot 파이프라인 실행")
    parser.add_argument("--spec", default=str(BACKEND / "sample" / "spec.md"))
    parser.add_argument("--code", default=str(BACKEND / "sample" / "app"))
    parser.add_argument("--scope", default="", help="쉼표로 구분한 코드 범위 (상대 경로 접두사)")
    parser.add_argument("--stages", default=",".join(ALL_STAGES), help="쉼표로 구분. extract,checklist,verify,tests")
    parser.add_argument("--out", default=str(BACKEND / "output"))
    parser.add_argument("--truth", default=str(BACKEND / "sample" / "ground_truth.json"))
    parser.add_argument("--parallel", type=int, default=DEFAULT_PARALLEL, help="동시에 처리할 요구사항 수 (기본 4)")
    parser.add_argument("--only", default="", help="쉼표로 구분한 요구사항 ID 접두사. 예: LOGIN-001,NOTICE-002-7  (결과는 output/subset 에 저장)")
    parser.add_argument(
        "--stage1",
        action="store_true",
        help="문서 입력 → 요구사항 추출·정규화 → 체크리스트 → JSON 저장만 실행 (코드 경로 불필요)",
    )
    args = parser.parse_args()

    stages = STAGE1_STAGES if args.stage1 else tuple(s.strip() for s in args.stages.split(",") if s.strip())
    bad = [s for s in stages if s not in ALL_STAGES]
    if bad:
        raise SystemExit(f"알 수 없는 단계 {bad}. 가능: {ALL_STAGES}")

    only = [o.strip() for o in args.only.split(",") if o.strip()] or None
    load_dir = args.out
    if only and args.out == str(BACKEND / "output"):
        args.out = str(BACKEND / "output" / "subset")      # 전체 result.json 을 덮어쓰지 않도록 따로 저장
    existing = None if "extract" in stages else (RunResult.load_json(load_dir) or RunResult.load_json(args.out))
    if "extract" not in stages and existing is None:
        raise SystemExit(f"{load_dir}/result.json 이 없습니다. extract 부터 실행하세요")

    spec_text = read_document(args.spec) if "extract" in stages else None
    scope = [s for s in args.scope.split(",") if s.strip()] or None

    t0 = time.time()

    def progress(stage: str, done: int, total: int, msg: str) -> None:
        print(f"[{stage:<9}] {done}/{total}  {msg}  ({time.time() - t0:.0f}s)")

    result = run_pipeline(spec_text, args.code, stages=stages, scope_paths=scope, existing=existing,
                          progress=progress, parallel=args.parallel, source_document=Path(args.spec).name,
                          only_prefixes=only)
    path = result.save_json(args.out)

    if args.stage1:
        files = export_json_files(result, args.out)
        print(f"요구사항 JSON: {files['requirements']}")
        print(f"체크리스트 JSON: {files['checklist']}")

    truth: dict[str, str] = {}
    if args.truth and Path(args.truth).exists():
        truth = {k: v for k, v in json.loads(Path(args.truth).read_text(encoding="utf-8")).items() if k.startswith("REQ")}
    print_report(result, truth)
    print(f"결과 저장: {path}")


if __name__ == "__main__":
    main()
