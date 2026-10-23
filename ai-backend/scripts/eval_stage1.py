#!/usr/bin/env python3
"""1단계(요구사항 추출·체크리스트) 정확도 측정. LLM 을 부르지 않는다 (이미 저장된 result.json 만 읽음).

비용을 줄이는 변경(프롬프트·출력 형식·모델·설정)을 넣기 전후에 같은 기획서로 --stage1 을 돌리고 이걸로 비교한다.

예)
  python scripts/eval_stage1.py --result output/result.json                       # 정답과 비교
  python scripts/eval_stage1.py --result output/new/result.json --compare output/old/result.json   # 이전 실행 대비 빠진 것

1) 정답 비교 (--gold, 기본 sample/thinktree/ground_truth_stage1.json)
   정답 항목마다: ID 로 시작하는 요구사항이 있는가 / 그 요구사항들의 필드에 기준값·오류 메시지가 다 있는가 /
   그 요구사항들의 체크리스트 설명에도 다 있는가. 셋 다 통과해야 그 항목 통과.
2) 이전 실행과 비교 (--compare)
   이전 실행에만 있는 요구사항 ID, 그리고 원문의 숫자·따옴표 문구·error-msg 중 이전 결과의 구조화 필드(조건·처리·
   업무규칙·예외 등)에 있던 것이 새 결과의 같은 ID 에서 사라진 경우를 보여준다.
   같은 코드로 두 번 돌려도 LLM 결과는 조금씩 다르므로, 여기 나온 것은 '확인할 후보'다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
DEFAULT_GOLD = BACKEND / "sample" / "thinktree" / "ground_truth_stage1.json"

_IGNORE = re.compile(r"[\s.\"'“”‘’`]+")
# 원문에서 코드와 그대로 비교할 만한 값: 따옴표 안 문구, error-msg 문구, 숫자(+단위)
_QUOTED = re.compile(r"[\"“]([^\"”]{4,})[\"”]")
_ERROR_MSG = re.compile(r"error-msg\s*:\s*([^*\n]+?)(?=\s{2,}|\s*\*|\s*\(\d\)|$)")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?\s*(?:MB|KB|GB|자리|자|회|건|개|%|일|분|초)?")


def squash(text: str) -> str:
    """비교용: 공백·마침표·따옴표를 지우고 소문자로."""
    return _IGNORE.sub("", text).casefold()


def load_result(path: Path) -> dict:
    if not path.exists():
        raise SystemExit(f"결과 파일이 없습니다: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def structured_text(req: dict) -> str:
    """LLM 이 구조화한 필드만 (원문 제외). 원문은 같은 기획서에서 그대로 오므로 값이 빠졌는지 볼 때는 뺀다."""
    parts = [req.get(k, "") for k in ("feature", "condition", "action", "expected_result")]
    parts += req.get("business_rules", []) + req.get("exception_cases", [])
    return "\n".join(p for p in parts if p)


def requirement_text(req: dict) -> str:
    return "\n".join(p for p in (structured_text(req), req.get("original_text", ""), req.get("translated_text", "")) if p)


def matches(req_id: str, prefix: str) -> bool:
    return req_id == prefix or req_id.startswith(prefix + "-")


def evaluate_gold(result: dict, gold: dict) -> tuple[int, int]:
    reqs = result.get("requirements", [])
    checklist = result.get("checklist", [])
    passed = 0
    items = gold.get("items", [])
    print("=" * 90)
    print("1단계 정답 비교")
    print("=" * 90)
    for g in items:
        mine = [r for r in reqs if matches(r["id"], g["id"])]
        ids = {r["id"] for r in mine}
        req_text = squash("\n".join(requirement_text(r) for r in mine))
        chk_text = squash("\n".join(c["description"] for c in checklist if c["requirement_id"] in ids))
        need = g.get("must_include", [])
        miss_req = [m for m in need if squash(m) not in req_text]
        miss_chk = [m for m in need if squash(m) not in chk_text]

        if not mine:
            elsewhere = sorted({r["id"] for r in reqs if all(squash(m) in squash(requirement_text(r)) for m in need)})
            hint = f"  (다른 ID 에 있음: {', '.join(elsewhere[:5])})" if elsewhere else ""
            print(f"X {g['id']:<16} 요구사항 없음{hint}")
            continue
        if miss_req or miss_chk:
            print(f"X {g['id']:<16} 요구사항 {len(mine)}개, 체크리스트 {sum(c['requirement_id'] in ids for c in checklist)}개")
            for m in miss_req:
                print(f"      요구사항에 없음: {m}")
            for m in miss_chk:
                if m not in miss_req:
                    print(f"      체크리스트에 없음: {m}")
            continue
        passed += 1
    print("-" * 90)
    total = len(items)
    print(f"통과 {passed}/{total} ({passed / total:.0%})" if total else "정답 항목이 없습니다")
    return passed, total


def facts(text: str) -> set[str]:
    found = {m.strip() for m in _QUOTED.findall(text)}
    found |= {m.strip() for m in _ERROR_MSG.findall(text)}
    found |= {re.sub(r"\s+", "", m) for m in _NUMBER.findall(text)}
    return {f for f in found if f}


def compare(new: dict, old: dict) -> int:
    new_reqs = {r["id"]: r for r in new.get("requirements", [])}
    old_reqs = {r["id"]: r for r in old.get("requirements", [])}
    new_chk: dict[str, list[str]] = {}
    for c in new.get("checklist", []):
        new_chk.setdefault(c["requirement_id"], []).append(c["description"])

    print("=" * 90)
    print("이전 실행과 비교 (확인할 후보)")
    print("=" * 90)
    gone = sorted(set(old_reqs) - set(new_reqs))
    added = sorted(set(new_reqs) - set(old_reqs))
    print(f"요구사항: 이전 {len(old_reqs)}개, 새 {len(new_reqs)}개")
    if gone:
        print(f"이전에만 있음 ({len(gone)}): {', '.join(gone)}")
    if added:
        print(f"새로 생김 ({len(added)}): {', '.join(added)}")

    problems = len(gone)
    for rid, old_req in old_reqs.items():
        if rid not in new_reqs:
            continue
        expected = facts(old_req.get("original_text", ""))
        expected = {f for f in expected if squash(f) in squash(structured_text(old_req))}   # 이전에 구조화돼 있던 값만
        new_req_text = squash(structured_text(new_reqs[rid]))
        new_chk_text = squash("\n".join(new_chk.get(rid, [])))
        lost_req = sorted(f for f in expected if squash(f) not in new_req_text)
        lost_chk = sorted(f for f in expected if squash(f) in new_req_text and squash(f) not in new_chk_text)
        if new_reqs[rid].get("original_text", "") != old_req.get("original_text", ""):
            print(f"~ {rid}: original_text 가 다름")
        if lost_req:
            problems += 1
            print(f"! {rid}: 요구사항에서 사라진 값 {lost_req}")
        if lost_chk:
            print(f"? {rid}: 체크리스트에 없는 원문 값 {lost_chk}")
    print("-" * 90)
    print(f"사라진 요구사항·값: {problems}건")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description="1단계 결과 정확도 측정 (LLM 호출 없음)")
    parser.add_argument("--result", default=str(BACKEND / "output" / "result.json"))
    parser.add_argument("--gold", default=str(DEFAULT_GOLD))
    parser.add_argument("--compare", default="", help="비교할 이전 실행의 result.json")
    args = parser.parse_args()

    result = load_result(Path(args.result))
    failed = False
    if args.gold and Path(args.gold).exists():
        passed, total = evaluate_gold(result, json.loads(Path(args.gold).read_text(encoding="utf-8")))
        failed |= passed < total
    if args.compare:
        failed |= compare(result, load_result(Path(args.compare))) > 0
    usage = result.get("usage", {})
    if usage:
        stages = {k: v for k, v in usage.get("by_stage", {}).items() if k in ("extract_requirements", "make_checklist")}
        print("비용: " + ", ".join(f"{k} ${v['cost_usd']} (호출 {v['calls']}, 재사용 {v.get('reused', 0)}, "
                                    f"캐시 읽기 {v['cache_read_tokens']} 토큰)" for k, v in stages.items()))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
