#!/usr/bin/env python3
"""[실험] 요구사항 추출 결과 여러 개를 같은 기준으로 비교한다. LLM 호출 없음, 기존 코드 수정 없음.

비교 항목
  1. 정답 비교: sample/thinktree/ground_truth_stage1.json 의 51개 항목마다
     - ID 로 시작하는 요구사항이 있는가 (ID 일치)
     - 그 요구사항들의 필드에 기준값·오류 메시지(must_include)가 모두 있는가 (값 포함)
     체크리스트는 Qwen 실험에서 만들지 않으므로 보지 않는다. (scripts/eval_stage1.py 의 '요구사항' 부분과 같은 기준)
  2. 원문 근거: 요구사항의 original_text 가 기획서 원문에 실제로 있는가 (공백·따옴표 무시).
     없으면 원문을 바꿔 쓰거나 지어낸 것. 피드백의 '기획서에 없는 내용 추가' 확인용.
  3. 요구사항 수, 시간, 토큰, 비용

예)
  .venv/bin/python experiments/qwen_extract/compare.py \\
      claude=output/result.json qwen3-8b=experiments/qwen_extract/output/qwen3_8b/result.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "scripts"))

from eval_stage1 import matches, requirement_text, squash  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
from id_fix import _split_id  # noqa: E402

from specpilot.documents.parsers import read_document  # noqa: E402


_SLIDE = re.compile(r"slide\s*(\d+)", re.IGNORECASE)


def parse_slides(spec: str) -> set[int]:
    """'1-6' 또는 '1,3,5-7' -> {1..6}"""
    out: set[int] = set()
    for piece in spec.split(","):
        a, _, b = piece.strip().partition("-")
        out.update(range(int(a), int(b or a) + 1))
    return out


def in_slides(req: dict, slides: set[int]) -> bool:
    """원문 위치의 슬라이드 번호가 범위 안인가. 위치를 알 수 없으면 남긴다 (판단 불가)."""
    m = _SLIDE.search(req.get("source_location", ""))
    return True if not m else int(m.group(1)) in slides


SCREENS: list[str] = []


def score(result: dict, gold_items: list[dict], spec_squashed: str) -> dict:
    reqs = result.get("requirements", [])
    per_key: dict = {}
    for r in reqs:
        k = _split_id(r["id"], SCREENS)
        key = (k[0], k[1]) if k else r["id"]
        per_key[key] = per_key.get(key, 0) + 1
    per_item = {}
    for g in gold_items:
        mine = [r for r in reqs if matches(r["id"], g["id"])]
        text = squash("\n".join(requirement_text(r) for r in mine))
        missing = [m for m in g.get("must_include", []) if squash(m) not in text]
        per_item[g["id"]] = "ID없음" if not mine else ("통과" if not missing else "값누락: " + ", ".join(missing))

    grounded = [r for r in reqs if r.get("original_text") and squash(r["original_text"]) in spec_squashed]
    ungrounded = [r["id"] for r in reqs if r not in grounded]
    return {
        "count": len(reqs),
        "id_found": sum(v != "ID없음" for v in per_item.values()),
        "passed": sum(v == "통과" for v in per_item.values()),
        "grounded": len(grounded),
        "ungrounded_ids": ungrounded,
        "per_item": per_item,
        "items_covered": len(per_key),
        "items_split": sum(1 for v in per_key.values() if v > 1),
    }


# Claude Sonnet 5 현재 정가 (공식 문서 기준, 2026-09-01부터). config.PRICES 의 $2/$10 은 끝난 출시 할인가로 보인다.
SONNET5_NOW = {"input": 3.0, "output": 15.0, "cache_read": 0.30}


def run_info(result: dict) -> dict:
    """시간·비용·메모. 시간과 비용은 실행 전체(조각 일부만 돌렸으면 그 조각들) 기준."""
    exp = result.get("_experiment")
    if exp:
        notes = []
        if exp["parts_run"] < exp["parts_total"]:
            notes.append(f"조각 {exp['parts_run']}/{exp['parts_total']}개만 실행")
        if exp["parts_failed"]:
            notes.append(f"실패 조각 {exp['parts_failed']}개")
        if "id_fixes" in exp:
            notes.append(f"ID 보정 {len(exp['id_fixes'])}개, 확인 필요 {len(exp['id_invalid'])}개")
        return {
            "time": f"{exp['seconds']:.0f}초",
            "cost": "$0 (로컬)" if exp.get("local", True) else f"${exp.get('cost_usd', 0):.4f} (실제 청구액)",
            "tokens": f"입력 {exp['input_tokens']:,} / 출력 {exp['output_tokens']:,}",
            "note": ", ".join(notes),
        }
    stage = result.get("usage", {}).get("by_stage", {}).get("extract_requirements")
    if stage:
        now = (stage.get("input_tokens", 0) * SONNET5_NOW["input"] + stage.get("output_tokens", 0) * SONNET5_NOW["output"]
               + stage.get("cache_read_tokens", 0) * SONNET5_NOW["cache_read"]) / 1_000_000
        return {
            "time": "기록 없음",
            "cost": f"${stage['cost_usd']:.4f} (기록) / ${now:.4f} (현재 정가 환산)",
            "tokens": f"입력 {stage.get('input_tokens', 0):,} / 출력 {stage.get('output_tokens', 0):,}",
            "note": "기획서 전체 5조각 기준",
        }
    return {"time": "-", "cost": "-", "tokens": "-", "note": ""}


def main() -> None:
    p = argparse.ArgumentParser(description="[실험] 요구사항 추출 결과 비교")
    p.add_argument("runs", nargs="+", help="이름=result.json 경로")
    p.add_argument("--gold", default=str(BACKEND / "sample" / "thinktree" / "ground_truth_stage1.json"))
    p.add_argument("--spec", default=str(BACKEND / "data" / "thinktree" / "spec_v0_2.pptx"))
    p.add_argument("--detail", action="store_true", help="정답 항목별 결과 표 출력")
    p.add_argument("--slides", default="",
                   help="이 슬라이드 범위만 비교 (예: 1-6). 조각 일부만 돌린 실험용. "
                        "정답 항목은 첫 번째 실행에서 그 범위의 요구사항으로 나온 것만 쓴다")
    args = p.parse_args()

    gold_items = json.loads(Path(args.gold).read_text(encoding="utf-8"))["items"]
    spec_raw = read_document(args.spec)
    spec_squashed = squash(spec_raw)
    SCREENS.extend(sorted(set(re.findall(r"(?m)^\s*([A-Z]+-\d{3}(?:-\d+)*)\s*$", spec_raw))))
    loaded = {}
    for arg in args.runs:
        name, _, path = arg.partition("=")
        path = Path(path)
        if not path.is_absolute():
            path = BACKEND / path
        loaded[name] = json.loads(path.read_text(encoding="utf-8"))

    if args.slides:
        slides = parse_slides(args.slides)
        for result in loaded.values():
            result["requirements"] = [r for r in result.get("requirements", []) if in_slides(r, slides)]
        ref = next(iter(loaded.values()))["requirements"]
        gold_items = [g for g in gold_items if any(matches(r["id"], g["id"]) for r in ref)]
        print(f"슬라이드 {args.slides} 범위만 비교 (정답 항목 {len(gold_items)}개)")

    runs = {name: (score(result, gold_items, spec_squashed), run_info(result)) for name, result in loaded.items()}

    n = len(gold_items)
    print("=" * 100)
    print(f"{'실행':<16}{'요구사항 수':>10}{'ID 일치':>14}{'값 포함 통과':>16}{'원문 근거 있음':>18}")
    print("-" * 100)
    for name, (s, _) in runs.items():
        print(f"{name:<16}{s['count']:>10}{s['id_found']:>9}/{n} ({s['id_found'] / max(n, 1):>4.0%})"
              f"{s['passed']:>9}/{n} ({s['passed'] / max(n, 1):>4.0%})"
              f"{s['grounded']:>10}/{s['count']} ({s['grounded'] / max(s['count'], 1):>4.0%})")
    print("-" * 100)
    for name, (s, _) in runs.items():
        print(f"{name:<16} 다룬 기획서 항목 {s['items_covered']}개, 그중 2개 이상으로 나눈 항목 {s['items_split']}개")
    print("-" * 100)
    print(f"{'실행':<16}{'시간':>10}   {'비용':<40}{'토큰':<30}")
    for name, (_, info) in runs.items():
        print(f"{name:<16}{info['time']:>10}   {info['cost']:<40}{info['tokens']:<30}{info['note']}")

    names = list(runs)
    diff = [gid for gid in (g["id"] for g in gold_items) if len({runs[k][0]["per_item"][gid] for k in names}) > 1]
    rows = [g["id"] for g in gold_items] if args.detail else diff
    if rows:
        print("=" * 100)
        print("정답 항목별 결과" + ("" if args.detail else " (실행마다 결과가 다른 것만)"))
        for gid in rows:
            print(f"  {gid:<16}" + " | ".join(f"{k}: {runs[k][0]['per_item'][gid]}" for k in names))
    for name, (s, _) in runs.items():
        if s["ungrounded_ids"]:
            shown = ", ".join(s["ungrounded_ids"][:15]) + (" ..." if len(s["ungrounded_ids"]) > 15 else "")
            print(f"[{name}] 원문 근거 없음 {len(s['ungrounded_ids'])}개: {shown}")


if __name__ == "__main__":
    main()
