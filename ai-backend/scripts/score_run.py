#!/usr/bin/env python3
"""판정 결과(result.json) 채점. LLM 호출 없음.

출력: 요구사항 정확도(x/정답수), 틀린 목록, LLM 오류로 확인필요 처리된 항목 수, 근거 파일 적중률.
근거 파일 적중률 = 정답 요구사항의 판정 근거(evidence) 중 정답지 _근거_파일 의 파일을 가리키는 비율.
라벨만 맞고 엉뚱한 화면 코드를 근거로 든 경우(예: 회원가입 판정에 마이페이지 폼)를 잡기 위한 지표다.

예) python scripts/score_run.py output/exp/B_run1/result.json output/exp/B_run2/result.json
    python scripts/score_run.py output/result.json --map     # ID 가 정답지와 어긋난 요구사항도 참고 채점

--map (0.3.6): 추출을 새로 돌리면 요구사항을 나누는 단위가 바뀌어 정답지 ID 와 어긋난다 (11/2 실행: 19개 중 8개).
  나뉨  — 정답 ID 아래 하위 ID(정답ID-1, -2 …)만 있으면, 그 하위 항목 판정을 집계 규칙으로 합쳐 비교한다.
  합쳐짐 — 정답 ID 는 없고 상위 ID 만 있으면, 상위 요구사항 판정과 비교한다 (범위가 넓어 '대략').
  그 밖(번호가 바뀌어 사라짐)은 측정 불가로 따로 적는다.
  정식 점수는 그대로 ID 가 같은 것만 센다. 매핑 점수는 참고치다. 정식 점수는 기준선 추출을 --load 로 고정해 낸다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


def map_missing(d: dict, truth: dict, status: dict) -> list[tuple[str, str, str, str]]:
    """정답 ID 가 결과에 없을 때 나뉨/합쳐짐으로 이어 본다. (정답 ID, 방식, 이어 본 ID, 판정) 목록. 판정 '' = 측정 불가."""
    from specpilot.schemas import Verification
    from specpilot.verification.aggregate import aggregate_status

    item_req = {c["id"]: c["requirement_id"] for c in d["checklist"]}
    out = []
    for k in truth:
        if k in status:
            continue
        children = sorted(r for r in status if r.startswith(k + "-"))
        if children:
            vers = [Verification(**v) for v in d["verifications"] if item_req.get(v["checklist_item_id"]) in children]
            out.append((k, "나뉨", ",".join(children), aggregate_status(vers).value))
            continue
        parent = k.rsplit("-", 1)[0]
        if parent in status and parent != k:
            out.append((k, "합쳐짐(대략)", parent, status[parent]))
            continue
        out.append((k, "측정 불가", "", ""))
    return out


def score(path: Path, truth: dict, gold_files: dict, use_map: bool = False) -> None:
    d = json.loads(path.read_text(encoding="utf-8"))
    status = {s["requirement_id"]: s["status"] for s in d["requirement_statuses"] if s.get("item_count")}
    items = {c["id"]: c["requirement_id"] for c in d["checklist"]}
    graded = [k for k in truth if k in status]
    wrong = [(k, status[k], truth[k]) for k in graded if status[k] != truth[k]]
    llm_err = sum(1 for v in d["verifications"] if v["reason"].startswith("[LLM 오류"))
    ev_total = ev_hit = 0
    for v in d["verifications"]:
        rid = items.get(v["checklist_item_id"])
        if rid not in gold_files:
            continue
        names = {t.partition(":")[0] for t in gold_files[rid]}
        for e in v["evidence"]:
            ev_total += 1
            ev_hit += e["file"].rsplit("/", 1)[-1] in names
    missing = [k for k in truth if k not in status]
    print(f"{path}: 정확도 {len(graded) - len(wrong)}/{len(graded)}"
          + (f"  (정답 {len(truth)}개 중 {len(missing)}개 미실행: {missing})" if missing else "")
          + f"  LLM오류 {llm_err}건  근거 파일 적중 {ev_hit}/{ev_total}")
    for k, got, exp in wrong:
        print(f"    X {k}: 판정 {got} / 정답 {exp}")
    if use_map and missing:
        mapped = map_missing(d, truth, status)
        measured = [m for m in mapped if m[3]]
        ok = sum(1 for k, _, _, got in measured if got == truth[k])
        print(f"  [참고] ID 매핑 포함 {len(graded) - len(wrong) + ok}/{len(graded) + len(measured)}"
              f"  (매핑 {len(measured)}개 중 {ok}개 일치, 측정 불가 {len(mapped) - len(measured)}개)")
        for k, how, to, got in mapped:
            mark = "-" if not got else ("O" if got == truth[k] else "X")
            print(f"    {mark} {k} -> {how} {to}: 판정 {got or '-'} / 정답 {truth[k]}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("results", nargs="+")
    ap.add_argument("--truth", default=str(BACKEND / "sample" / "thinktree" / "ground_truth_spring.json"))
    ap.add_argument("--map", action="store_true", help="ID 가 어긋난 정답도 나뉨/합쳐짐으로 이어 참고 채점 (0.3.6)")
    args = ap.parse_args()
    t = json.loads(Path(args.truth).read_text(encoding="utf-8"))
    truth = {k: v for k, v in t.items() if not k.startswith("_") and isinstance(v, str)}
    for r in args.results:
        score(Path(r), truth, t.get("_근거_파일", {}), use_map=args.map)


if __name__ == "__main__":
    main()
