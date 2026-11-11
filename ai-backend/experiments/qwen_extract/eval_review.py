"""[실험] 뜻 검수 정답(sample/thinktree/ground_truth_review.json)으로 1단계 결과를 채점한다 (LLM 없음, 0원).

ground_truth_stage1.json(51개)은 값이 들어 있는지만 본다. 그래서 '로그아웃 버튼' 처럼 이름을 잘못 붙이거나,
'감은 눈 클릭 시 가림' 처럼 뜻을 뒤집거나, 기획서에 없는 '성공 시 이동' 을 지어낸 것은 못 잡았다 (2026-11-12 팀 검수).
이 스크립트는 그런 것을 본다. 규칙은 정답 파일의 _how 참고.

사용 (ai-backend 폴더에서):
  .venv/bin/python experiments/qwen_extract/eval_review.py \\
      claude=output/result.json \\
      r4=experiments/qwen_extract/output/qwen3.8-27b_split_r4/result_rule_checklist.json
  --detail 을 붙이면 실행마다 틀린 항목과 이유를 모두 보여 준다.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

GT = Path(__file__).resolve().parents[2] / "sample" / "thinktree" / "ground_truth_review.json"
_IGNORE = re.compile(r"[\s.,·:;!?\"'“”‘’()\[\]{}<>~\-–—/]+")


def squash(text: str) -> str:
    return _IGNORE.sub("", text or "").casefold()


def mine(result: dict, rid: str) -> list[dict]:
    return [r for r in result["requirements"] if r["id"] == rid or r["id"].startswith(rid + "-")]


def units(result: dict, reqs: list[dict]) -> tuple[list[str], list[str]]:
    """(요구사항 필드 글 단위, 체크리스트 글 단위). 원문(original_text)은 넣지 않는다: 원문은 맞는 게 당연하다."""
    fields: list[str] = []
    for r in reqs:
        x = r.get("extra") or r
        fields += [r.get("feature", ""), r.get("condition", ""), r.get("action", ""), r.get("expected_result", "")]
        fields += list(x.get("business_rules") or []) + list(x.get("exception_cases") or [])
    ids = {r["id"] for r in reqs}
    checklist = [c["description"] for c in result.get("checklist", []) if c["requirement_id"] in ids]
    return [f for f in fields if f], checklist


def uncertainty(r: dict) -> dict:
    return r.get("uncertainty") or (r.get("extra") or {}).get("uncertainty") or {}


def group_ok(group: list[str], texts: list[str]) -> bool:
    """그룹의 키워드(| 는 또는)가 모두 '한 글 단위' 안에 있는가."""
    alts = [[squash(a) for a in kw.split("|")] for kw in group]
    return any(all(any(a in squash(t) for a in alt) for alt in alts) for t in texts)


def check(result: dict, item: dict) -> list[str]:
    """틀린 이유 목록. 비면 통과."""
    reqs = mine(result, item["id"])
    if item.get("absent"):
        return [f"있으면 안 되는 요구사항이 있음: {', '.join(r['id'] for r in reqs)}"] if reqs else []
    if not reqs:
        return ["요구사항 없음"]
    fields, checklist = units(result, reqs)
    texts = fields + checklist
    problems = []
    for g in item.get("must", []):
        if not group_ok(g, texts):
            problems.append("빠짐: " + " + ".join(g))
    for w in item.get("must_not", []):
        hit = [t for t in texts if squash(w) in squash(t)]
        if hit:
            problems.append(f"있으면 안 됨 '{w}': {hit[0][:50]}")
    for w in item.get("must_not_checklist", []):
        hit = [t for t in checklist if squash(w) in squash(t)]
        if hit:
            problems.append(f"체크리스트에 있으면 안 됨 '{w}': {hit[0][:50]}")
    if "needs_review" in item:
        flagged = [r for r in reqs if uncertainty(r).get("status") == "NEEDS_REVIEW"]
        asked = [r for r in flagged if [q for q in uncertainty(r).get("clarification_questions") or [] if q.strip()]]
        if item["needs_review"] and not flagged:
            problems.append("확인 필요(NEEDS_REVIEW) 표시 없음")
        elif item["needs_review"] and not asked:
            problems.append("확인 필요인데 질문 없음")
        elif not item["needs_review"] and flagged:
            problems.append("확인 필요가 아닌데 표시됨: " + ", ".join(r["id"] for r in flagged))
    return problems


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("runs", nargs="+", help="이름=result.json (체크리스트가 있으면 같이 본다)")
    p.add_argument("--detail", action="store_true")
    p.add_argument("--gt", default=str(GT))
    args = p.parse_args()
    items = json.loads(Path(args.gt).read_text(encoding="utf-8"))["items"]
    groups = list(dict.fromkeys(i["group"] for i in items))
    runs = dict(a.split("=", 1) for a in args.runs)
    results = {name: json.loads(Path(path).read_text(encoding="utf-8")) for name, path in runs.items()}
    scores = {name: [check(res, it) for it in items] for name, res in results.items()}

    w = max(len(n) for n in runs) + 2
    print(f"{'실행':<{w}}" + "".join(f"{g:>12}" for g in groups) + f"{'합계':>10}")
    for name, probs in scores.items():
        row = f"{name:<{w}}"
        for g in groups:
            idx = [i for i, it in enumerate(items) if it["group"] == g]
            row += f"{sum(not probs[i] for i in idx):>8}/{len(idx):<3}"
        print(row + f"{sum(not x for x in probs):>6}/{len(items)}")

    print("\n항목별 (O 통과, X 틀림)")
    print(f"{'':<16}" + "".join(f"{n:>{w}}" for n in runs))
    for i, it in enumerate(items):
        print(f"{it['id']:<16}" + "".join(f"{('O' if not scores[n][i] else 'X'):>{w}}" for n in runs)
              + f"   {it['group']}{' (추론)' if it.get('inferred') else ''}")
    if args.detail:
        for name, probs in scores.items():
            print(f"\n== {name} 틀린 이유")
            for it, pr in zip(items, probs):
                for x in pr:
                    print(f"  {it['id']:<15} {x}")


if __name__ == "__main__":
    main()
