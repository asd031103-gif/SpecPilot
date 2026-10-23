#!/usr/bin/env python3
"""판정 결과(result.json) 채점. LLM 호출 없음.

출력: 요구사항 정확도(x/정답수), 틀린 목록, LLM 오류로 확인필요 처리된 항목 수, 근거 파일 적중률.
근거 파일 적중률 = 정답 요구사항의 판정 근거(evidence) 중 정답지 _근거_파일 의 파일을 가리키는 비율.
라벨만 맞고 엉뚱한 화면 코드를 근거로 든 경우(예: 회원가입 판정에 마이페이지 폼)를 잡기 위한 지표다.

예) python scripts/score_run.py output/exp/B_run1/result.json output/exp/B_run2/result.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def score(path: Path, truth: dict, gold_files: dict) -> None:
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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("results", nargs="+")
    ap.add_argument("--truth", default=str(BACKEND / "sample" / "thinktree" / "ground_truth_spring.json"))
    args = ap.parse_args()
    t = json.loads(Path(args.truth).read_text(encoding="utf-8"))
    truth = {k: v for k, v in t.items() if not k.startswith("_") and isinstance(v, str)}
    for r in args.results:
        score(Path(r), truth, t.get("_근거_파일", {}))


if __name__ == "__main__":
    main()
