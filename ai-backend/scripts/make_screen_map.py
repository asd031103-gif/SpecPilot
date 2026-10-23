#!/usr/bin/env python3
"""추출 결과(result.json)의 screen 필드로 화면 이름 표(screen_map.json)를 만든다. LLM 호출 없음.

screen 필드는 0.3.4 추출부터 생긴다. 새로 추출한 결과로 표를 만들어
(1) 손으로 만든 표와 비교하고, (2) screen 필드가 없는 예전 기준선(output/result.json)에 SPECPILOT_SCREEN_MAP 으로 끼워 쓴다.

예) python scripts/make_screen_map.py output/new_baseline/result.json --out output/new_baseline/screen_map.json \
        --compare sample/thinktree/screen_map.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from specpilot.schemas import Requirement  # noqa: E402
from specpilot.verification.spec_screens import build_screen_map, screen_code  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("result", help="screen 필드가 있는 추출 결과 result.json")
    ap.add_argument("--out", help="저장할 screen_map.json 경로 (없으면 화면에만 출력)")
    ap.add_argument("--compare", help="비교할 화면 이름 표 (예: sample/thinktree/screen_map.json)")
    args = ap.parse_args()

    reqs = [Requirement(**r) for r in json.loads(Path(args.result).read_text(encoding="utf-8"))["requirements"]]
    table = build_screen_map(reqs)
    with_screen = sum(1 for r in reqs if r.screen)
    print(f"요구사항 {len(reqs)}개 중 screen 있음 {with_screen}개, 화면 코드 {len(table)}개")

    # 같은 화면 코드 안에서 screen 값이 갈린 경우 (추출이 한 화면을 다르게 부름)
    values: dict[str, set[str]] = {}
    for r in reqs:
        if r.screen:
            values.setdefault(screen_code(r.id), set()).add(r.screen)
    for code, vs in sorted(values.items()):
        if len(vs) > 1:
            print(f"  [갈림] {code}: {sorted(vs)}")

    if args.compare:
        ref = {k: v for k, v in json.loads(Path(args.compare).read_text(encoding="utf-8")).items() if not k.startswith("_")}
        print(f"\n{'화면 코드':<12} {'비교 표':<28} 자동")
        for code in sorted(set(ref) | set(table)):
            mark = "=" if ref.get(code) == table.get(code) else "≠"
            print(f"{mark} {code:<12} {ref.get(code, '-'):<28} {table.get(code, '-')}")

    if args.out:
        data = {"_설명": f"{args.result} 의 screen 필드로 만든 화면 이름 표 (scripts/make_screen_map.py)", **dict(sorted(table.items()))}
        Path(args.out).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"\n저장: {args.out}")


if __name__ == "__main__":
    main()
