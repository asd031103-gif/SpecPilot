"""[실험] 추출 결과만으로 체크리스트를 만든다 (LLM 없음, 0원).

추출 단계가 이미 요구사항을 칸별로 나눠 둔다 (action, expected_result, business_rules[], exception_cases[]).
그래서 체크리스트는 그 칸의 문장을 항목으로 옮기고, 겹치는 것만 정리하면 된다.

  1. 후보 만들기
     - 업무 규칙 한 줄 -> LOGIC, 예외 한 줄 -> ERROR
     - 동작+결과 -> API (이동할 화면 ID 가 여기에만 있는 경우가 많아 항상 넣는다)
  2. 겹치는 항목 지우기 (남기는 순서: ERROR > LOGIC > API, 같으면 앞의 것)
     - 글자가 거의 같다 (공백·문장부호 무시, 양쪽 합쳐 다른 글자 2자 이하)
     - 한 항목이 다른 항목 안에 통째로 들어 있다
     - 숫자·오류 문구 같은 핵심 값이 다른 항목에 다 들어 있다 ("최대 50MB" 와 "50MB 초과 시 오류").
       단 종류가 다르거나(LOGIC↔ERROR) 문구만 적힌 항목일 때만. 같은 문구를 쓰는 다른 조건의 검사는 남긴다.
     - 같은 대상을 '판단한다' 와 '아니면 오류' 로 뒤집어 말했다 (글자 2개씩 겹침 비율 0.6 이상인 LOGIC·ERROR)
     - 한쪽에만 부정어(않·아니·불일치·없 등)가 있으면 반대 경우라서 지우지 않는다
  3. 빠진 문구 채우기
     - 원문의 error-msg:, msg:, 따옴표 문구가 어느 항목에도 없으면 넣는다
       (추출이 팝업 문구를 칸에 옮기지 않고 원문에만 남긴 경우. Claude 추출 2건, Qwen 4회차 7건 실측)
     - 문구 없이 "에러 메시지를 표시한다" 라고만 쓴 항목이 있으면 새 항목 대신 그 항목 뒤에 문구를 붙인다
     - 같은 기획서 행에서 나뉜 요구사항(3-1, 3-2, 3-3)은 함께 보고, 오류를 다루는 요구사항에 붙인다

사용 (ai-backend 폴더에서):
  .venv/bin/python experiments/qwen_extract/rule_checklist.py \\
      --result experiments/qwen_extract/output/qwen3.8-27b_split/result.json
  -> 같은 폴더에 result_rule_checklist.json (requirements + checklist + _experiment_rule)
"""
from __future__ import annotations

import argparse
import json
import re
from difflib import SequenceMatcher
from pathlib import Path

PRIORITY = {"ERROR": 0, "LOGIC": 1, "DATA": 1, "API": 2}

_IGNORE = re.compile(r"[\s.,·:;!?\"'“”‘’()\[\]{}<>~\-–—/]+")
_QUOTED = re.compile(r"[\"“'‘]([^\"”'’]{4,})[\"”'’]")
# 문구는 다음 번호('2)', '(1)')·'*'·'['·두 칸 공백 앞에서 끊는다. 두 문장짜리 문구('…입니다. …확인해주세요.')가 있어 마침표로는 못 끊고,
# 추출 결과의 원문은 공백이 한 칸으로 줄어 있어 두 칸 공백만으로도 못 끊는다 (2026-11-12 실측)
_MSG_END = r"(?=\s{2,}|\s*\*|\s*\[|\s*\(\d\)|\s+\d\)|\s*$)"
_ERROR_MSG = re.compile(r"error-msg\s*:\s*([^*\n]+?)" + _MSG_END)
_MSG = re.compile(r"(?<![a-z-])msg\s*:\s*([^*\n\[]+?)" + _MSG_END)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?\s*(?:MB|KB|GB|자리|자|회|건|개|%|일|분|초)|\d{2,}")


def squash(text: str) -> str:
    return _IGNORE.sub("", text or "").casefold()


def facts(text: str) -> set[str]:
    """비교에 쓰는 핵심 값: 따옴표 문구, 오류 문구, 단위 붙은 숫자."""
    found = {squash(m) for m in _QUOTED.findall(text)}
    found |= {squash(m) for m in _ERROR_MSG.findall(text)}
    found |= {squash(m) for m in _NUMBER.findall(text)}
    return {f for f in found if len(f) >= 2}


def bigrams(text: str) -> set[str]:
    s = squash(text)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def dice(a: str, b: str) -> float:
    x, y = bigrams(a), bigrams(b)
    return 2 * len(x & y) / (len(x) + len(y)) if x and y else 0.0


def messages_in_original(text: str) -> list[tuple[str, str]]:
    """원문에 있는 화면 문구. (category, 문구)"""
    out: list[tuple[str, str]] = []
    for m in _ERROR_MSG.findall(text):
        out.append(("ERROR", m.strip()))
    for m in _MSG.findall(text):
        out.append(("API", m.strip()))
    for m in _QUOTED.findall(text):
        out.append(("API", m.strip()))
    seen, uniq = set(), []
    for cat, m in out:
        if squash(m) and squash(m) not in seen:
            seen.add(squash(m))
            uniq.append((cat, m))
    return uniq


def candidates(req: dict) -> list[dict]:
    x = req.get("extra") or req
    rules = [r.strip() for r in x.get("business_rules") or [] if r and r.strip()]
    excs = [e.strip() for e in x.get("exception_cases") or [] if e and e.strip()]
    action, result = (req.get("action") or "").strip(), (req.get("expected_result") or "").strip()
    # 동작 문장은 규칙과 겹쳐도 뺄 수 없다: 이동할 화면 ID(LOGIN-001 등)가 동작에만 있는 경우가 많다 (2026-11-11 실측)
    main = f"{action} → {result}" if action and result else (action or result)
    out = [{"category": "API", "description": main, "from": "동작+결과"}] if main else []
    out += [{"category": "LOGIC", "description": r, "from": "업무 규칙"} for r in rules]
    out += [{"category": "ERROR", "description": e, "from": "예외"} for e in excs]
    return out


def why_redundant(a: dict, b: dict) -> str:
    """a 를 지워도 되는 이유 (b 가 a 를 대신한다). 아니면 ''."""
    sa, sb = squash(a["description"]), squash(b["description"])
    if not sa:
        return "빈 항목"
    # 다른 글자 수로 본다. 비율(0.85)로 보면 '시작일'↔'종료일', '일치하면 성공'↔'일치하지 않으면 실패' 까지 같다고 봤다 (2026-11-11 실측)
    # 양쪽 글자를 다 센다 ('시작'→'종료' 는 4자). 한쪽만 세면 2자라 같은 문장으로 봤다.
    diff = sum((i2 - i1) + (j2 - j1) for tag, i1, i2, j1, j2 in SequenceMatcher(None, sa, sb).get_opcodes() if tag != "equal")
    if diff <= 2:
        return "거의 같은 문장"
    if sa in sb:
        return "다른 항목 안에 통째로 들어 있음"
    # 한쪽만 부정이면 반대 경우다 ('일치하면 성공' ↔ '일치하지 않으면 실패')
    if negated(a["description"]) != negated(b["description"]) and a["category"] == b["category"] == "ERROR":
        return ""
    fa, fb = facts(a["description"]), facts(b["description"])
    # 핵심 값이 같아도 둘 다 조건이 붙은 같은 종류 항목이면 다른 검사일 수 있다
    # ('자릿수 미달이면 X 오류' 와 '조합 규칙 위반이면 X 오류' 는 같은 문구를 쓰는 다른 검사, 2026-11-11 실측)
    if fa and fa <= fb and len(sa) <= len(sb) * 1.5 and (a["category"] != b["category"] or message_only(a["description"])):
        return "핵심 값(" + ", ".join(sorted(fa))[:40] + ")이 다른 항목에 다 있음"
    if (a["category"] == "LOGIC" and b["category"] == "ERROR" and negated(a["description"]) == negated(b["description"])
            and dice(a["description"], b["description"]) >= 0.6):
        return "같은 검사를 '판단'과 '오류'로 나눠 말함"
    return ""


_NEGATION = re.compile(r"않|아니|불일치|미충족|미달|없|못")


def negated(text: str) -> bool:
    return bool(_NEGATION.search(text))


def message_only(text: str) -> bool:
    """따옴표 문구를 빼면 거의 남는 게 없는 항목 ("에러 메시지: '…'")."""
    return len(squash(_QUOTED.sub("", text))) <= 12


def dedupe(items: list[dict]) -> tuple[list[dict], list[dict]]:
    order = sorted(range(len(items)), key=lambda i: (PRIORITY.get(items[i]["category"], 1), i))
    kept: list[dict] = []
    dropped: list[dict] = []
    for i in order:
        a = items[i]
        reason, by = "", None
        for b in kept:
            reason = why_redundant(a, b)
            if reason:
                by = b
                break
        if reason:
            dropped.append({"dropped": a["description"], "kept": by["description"], "reason": reason})
        else:
            kept.append(a)
    kept.sort(key=lambda it: items.index(it))  # 원래 순서(결과 → 규칙 → 예외)로 되돌린다
    return kept, dropped


def row_key(req_id: str) -> str:
    """같은 기획서 행에서 나뉜 요구사항끼리 같은 키. LOGIN-001-3-2 -> LOGIN-001-3"""
    return "-".join(req_id.split("-")[:3])


def build(result: dict) -> tuple[list[dict], dict]:
    checklist, log = [], {"dropped": [], "added": []}
    built = [(req, *dedupe(candidates(req))) for req in result["requirements"]]
    # 같은 행에서 나뉜 요구사항(3-1, 3-2, 3-3)은 원문을 함께 쓴다. 문구가 형제 요구사항 항목에 있으면 보충하지 않는다
    # (안 그러면 '가림 표시' 요구사항에까지 오류 문구가 붙는다, 2026-11-12 실측)
    row_text: dict[str, str] = {}
    for req, items, _ in built:
        row_text[row_key(req["id"])] = row_text.get(row_key(req["id"]), "") + squash(" ".join(it["description"] for it in items))
    siblings: dict[str, list] = {}
    for b in built:
        siblings.setdefault(row_key(b[0]["id"]), []).append(b)
    for req, items, dropped in built:
        key = row_key(req["id"])
        for cat, msg in messages_in_original(req.get("original_text", "")):
            if squash(msg) in row_text[key]:
                continue
            # 붙일 곳: 형제 중 오류·메시지를 다루는 요구사항 (없으면 지금 요구사항)
            target = next((s for s in siblings[key] if any(it["category"] == "ERROR" or "메시지" in it["description"] for it in s[1])),
                          (req, items, dropped))
            row_text[key] += squash(msg)
            # 문구 없이 "메시지를 표시한다" 라고만 쓴 항목이 있으면 거기에 문구를 붙인다. 새 항목을 만들면 같은 말이 두 번 된다 (2026-11-12 실측)
            bare = [(s[0]["id"], it) for s in siblings[key] for it in s[1]
                    if "메시지" in it["description"] and not _QUOTED.search(it["description"])]
            if bare:
                owner, it = max(bare, key=lambda p: (p[1]["category"] == "ERROR", dice(p[1]["description"], msg)))
                it["description"] = f"{it['description'].rstrip('.')} ('{msg}')"
                it["from"] += " + 원문 문구"
                log["added"].append({"requirement_id": owner, "description": it["description"], "merged": True})
                continue
            desc = f"'{msg}' 오류 메시지를 표시한다" if cat == "ERROR" else f"'{msg}' 문구를 표시한다"
            target[1].append({"category": cat, "description": desc, "from": "원문 문구 보충"})
            log["added"].append({"requirement_id": target[0]["id"], "description": desc})
    for req, items, dropped in built:
        if not items:  # 칸이 다 비었으면 원문 자체를 항목으로 (기존 checklist.py 와 같은 처리)
            items = [{"category": "API", "description": req.get("original_text", ""), "from": "원문"}]
        for n, it in enumerate(items, start=1):
            checklist.append({"id": f"{req['id']}-C{n}", "requirement_id": req["id"], "category": it["category"],
                              "description": it["description"], "keywords": [], "_from": it["from"]})
        log["dropped"] += [{"requirement_id": req["id"], **d} for d in dropped]
    return checklist, log


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--result", required=True, help="추출 결과 result.json")
    p.add_argument("--out", default="", help="기본: 같은 폴더의 result_rule_checklist.json")
    args = p.parse_args()
    src = Path(args.result)
    result = json.loads(src.read_text(encoding="utf-8"))
    checklist, log = build(result)
    out = Path(args.out) if args.out else src.with_name("result_rule_checklist.json")
    exp = {"method": "rule (LLM 없음)", "source": str(src), "requirements": len(result["requirements"]),
           "items": len(checklist), "dropped": len(log["dropped"]), "added": len(log["added"]), "cost_usd": 0}
    out.write_text(json.dumps({"requirements": result["requirements"], "checklist": checklist,
                               "_experiment": result.get("_experiment", {}), "_experiment_rule": {**exp, **log}},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{out}  요구사항 {exp['requirements']}개 -> 항목 {exp['items']}개 (중복 제거 {exp['dropped']}, 문구 보충 {exp['added']})")


if __name__ == "__main__":
    main()
