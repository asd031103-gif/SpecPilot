#!/usr/bin/env python3
"""테스트 케이스 품질 점검. LLM 호출 없음. result.json 여러 개를 나란히 비교한다.

예)
  python scripts/check_tests.py output/result.json                        # 하나
  python scripts/check_tests.py output/result.json output/tc2/result.json # 0.3.5 결과 vs 0.3.6 결과
  python scripts/check_tests.py output/tc2/result.json --show 판정과       # 지표 이름 일부로 해당 테스트 목록 보기
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from specpilot.testgen.quality import FIXED_YEAR, PLACEHOLDER, VAGUE, quality_report  # noqa: E402


def _show(result: dict, key: str) -> None:
    ver = {v["checklist_item_id"]: v for v in result.get("verifications", [])}
    rules = {
        "모호": lambda t: VAGUE.search(t["expected"]),
        "설명형": lambda t: PLACEHOLDER.search(t["input"]),
        "연도": lambda t: FIXED_YEAR.search(t["input"]),
        "판정과": lambda t: t.get("note") and t.get("checklist_item_id")
        and ver.get(t["checklist_item_id"], {}).get("status") == "구현",
        "기획확인": lambda t: t.get("test_type") == "기획확인",
    }
    rule = next((f for k, f in rules.items() if k in key), None)
    if rule is None:
        print(f"--show 는 {list(rules)} 중 하나를 포함해야 합니다")
        return
    for t in result["test_cases"]:
        if rule(t):
            extra = f" | 질문: {t['spec_question']}" if t.get("spec_question") else ""
            print(f"  {t['id']:<24} {t['expected'][:70]} | 비고: {(t.get('note') or '')[:50]}{extra}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("results", nargs="+")
    ap.add_argument("--show", default="", help="모호 | 설명형 | 연도 | 판정과 | 기획확인")
    args = ap.parse_args()
    data = [json.loads(Path(p).read_text(encoding="utf-8")) for p in args.results]
    reports = [quality_report(d) for d in data]
    keys: list[str] = []
    for r in reports:
        keys += [k for k in r if k not in keys]
    width = max(len(k) for k in keys) + 2
    print("지표".ljust(width) + "".join(Path(p).parent.name[:22].ljust(24) for p in args.results))
    for k in keys:
        print(k.ljust(width) + "".join(str(r.get(k, "-"))[:22].ljust(24) for r in reports))
    if args.show:
        print()
        _show(data[-1], args.show)


if __name__ == "__main__":
    main()
