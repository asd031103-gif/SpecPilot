#!/usr/bin/env python3
"""[실험] 체크리스트(1단계 후반)를 Qwen 등 오픈 모델로 만든다. 기존 코드는 수정하지 않는다.

기존 코드에서 그대로 쓰는 것: 입력 블록(_checklist_block), 지시문(prompts/make_checklist.md 원본),
출력 스키마(ChecklistItemList), 정리 규칙(_finish_checklist: ID 부여·중복 제거·0개면 대체 항목).
다른 점은 LLM 호출 하나뿐 (run_qwen_extract.py 의 OpenAI 호환 호출을 그대로 씀).

예)
  .venv/bin/python experiments/qwen_extract/run_qwen_checklist.py \\
      --result experiments/qwen_extract/output/qwen3.8-27b_split/result.json
결과: 같은 폴더의 result_checklist.json (requirements + checklist). scripts/eval_stage1.py 로 바로 채점 가능.
요구사항별 응답은 parts_checklist/ 에 저장되어, 끊겨도 다시 실행하면 이어서 한다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(HERE))

from run_qwen_extract import PROVIDERS, call_api  # noqa: E402

from specpilot.llm.prompts import load_prompt  # noqa: E402
from specpilot.requirements.checklist import _checklist_block, _finish_checklist  # noqa: E402
from specpilot.schemas import ChecklistItemList, Requirement  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description="[실험] 오픈 모델로 체크리스트 생성")
    p.add_argument("--result", required=True, help="요구사항이 든 result.json")
    p.add_argument("--provider", choices=list(PROVIDERS), default="openrouter")
    p.add_argument("--model", default="qwen/qwen3.8-27b")
    p.add_argument("--reasoning", choices=["none", "low", "medium", "high"], default="none")
    p.add_argument("--max-tokens", type=int, default=4096, help="기존 make_checklist 설정과 같은 값")
    p.add_argument("--parallel", type=int, default=8)
    args = p.parse_args()

    base_url, key_env = PROVIDERS[args.provider]
    api_key = os.getenv(key_env, "")
    if not api_key:
        raise SystemExit(f"환경변수 {key_env} 가 없습니다")
    src = Path(args.result)
    if not src.is_absolute():
        src = BACKEND / src
    data = json.loads(src.read_text(encoding="utf-8"))
    reqs = [Requirement.model_validate(r) for r in data["requirements"]]
    parts = src.parent / "parts_checklist"
    parts.mkdir(exist_ok=True)
    system = load_prompt("make_checklist")
    schema = ChecklistItemList.model_json_schema()
    call_args = SimpleNamespace(model=args.model, max_tokens=args.max_tokens, provider=args.provider, reasoning=args.reasoning)
    print(f"요구사항 {len(reqs)}개 체크리스트 생성: {args.provider} / {args.model}, 동시 {args.parallel}", flush=True)

    def one(req: Requirement) -> dict:
        cache = parts / f"{req.id}.json"
        if cache.exists():
            return json.loads(cache.read_text(encoding="utf-8"))
        t0 = time.time()
        log = {"id": req.id}
        try:
            text, stats = call_api(call_args, base_url, api_key, system, _checklist_block(req), schema, parts / f"{req.id}.partial.txt")
            log.update(stats, text=text)
            ChecklistItemList.model_validate_json(text)
            log["valid"] = True
        except Exception as e:   # noqa: BLE001 - 실험: 실패도 기록
            log.update(valid=False, error=str(e)[:500])
        log["seconds"] = round(time.time() - t0, 1)
        if log["valid"]:
            cache.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            print(f"  실패 {req.id}: {log.get('error', '')[:200]}", flush=True)
        return log

    started = time.time()
    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        logs = list(pool.map(one, reqs))
    wall = round(time.time() - started, 1)

    checklist = []
    for req, log in zip(reqs, logs):
        if log["valid"]:
            checklist += _finish_checklist(req, ChecklistItemList.model_validate_json(log["text"]), strict=False)
    exp = {
        "model": args.model,
        "provider": args.provider,
        "requirements": len(reqs),
        "failed": sum(not log["valid"] for log in logs),
        "items": len(checklist),
        "seconds": wall,
        "input_tokens": sum(log.get("input_tokens", 0) for log in logs),
        "output_tokens": sum(log.get("output_tokens", 0) for log in logs),
        "cost_usd": round(sum(log.get("cost_usd", 0) for log in logs), 5),
    }
    out = dict(data)
    out["requirements"] = [r.model_dump(mode="json") for r in reqs]
    out["checklist"] = [c.model_dump(mode="json") for c in checklist]
    out["_experiment_checklist"] = exp
    dst = src.parent / "result_checklist.json"
    dst.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"체크리스트 {len(checklist)}개 -> {dst}")
    print(json.dumps(exp, ensure_ascii=False))


if __name__ == "__main__":
    main()
