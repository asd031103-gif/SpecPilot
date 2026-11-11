#!/usr/bin/env python3
"""[실험] 요구사항 추출(1단계)을 Qwen 등 오픈 모델로 돌려 result.json 을 만든다. 기존 코드는 수정하지 않는다.

Claude 파이프라인과 조건을 맞추기 위해 다음은 기존 코드를 그대로 불러 쓴다.
  문서 읽기(read_document) / 조각 나누기(split_document) / 조각 블록 형식(_part_block)
  지시문(prompts/extract_requirements.md) / 출력 스키마(RequirementDraftList)
  후처리(draft_to_requirement, _unique_ids, normalize_requirements)
다른 점은 LLM 호출 하나뿐이다: Anthropic API 대신 OpenAI 호환 API(Hugging Face, OpenRouter 등) 또는 Ollama.

예) Hugging Face Inference Providers (토큰: 환경변수 HF_TOKEN)
  .venv/bin/python experiments/qwen_extract/run_qwen_extract.py --provider hf --model Qwen/Qwen3.8-27B --limit-parts 1
예) OpenRouter (키: 환경변수 OPENROUTER_API_KEY)
  .venv/bin/python experiments/qwen_extract/run_qwen_extract.py --provider openrouter --model qwen/qwen3.8-27b

- 응답은 스트리밍으로 받아 <out>/parts/NN.partial.txt 에 실시간 저장한다 (끝나기 전에도 내용 확인 가능).
- 끝난 조각은 <out>/parts/NN.json 에 저장되고, 다시 실행하면 건너뛴다 (크레딧이 떨어져 끊겨도 이어서 가능).
- 스키마 검증 실패 시 재시도하지 않는다 (비용 절약). 실패도 결과로 기록한다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from pydantic import ValidationError

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from specpilot.documents.parsers import read_document  # noqa: E402
from specpilot.llm.prompts import load_prompt  # noqa: E402
from specpilot.requirements.extractor import _part_block, _unique_ids, split_document  # noqa: E402
from specpilot.requirements.normalizer import normalize_requirements  # noqa: E402
from specpilot.schemas import RequirementDraftList, draft_to_requirement  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
from id_fix import fix_ids  # noqa: E402

PROVIDERS = {
    "hf": ("https://router.huggingface.co/v1", "HF_TOKEN"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
}


class SchemaUnsupported(Exception):
    pass


def stream_chat(base_url: str, api_key: str, body: dict, partial: Path) -> tuple[str, dict]:
    """OpenAI 호환 chat/completions 를 스트리밍으로 부르고, 받은 글을 partial 파일에 계속 덧붙인다."""
    text, reasoning, usage = [], [], {}
    headers = {"Authorization": f"Bearer {api_key}"}
    with partial.open("w", encoding="utf-8") as f, \
            httpx.stream("POST", f"{base_url}/chat/completions", json=body, headers=headers, timeout=httpx.Timeout(600, connect=30)) as r:
        if r.status_code >= 400:
            msg = r.read().decode("utf-8", "replace")[:800]
            if r.status_code in (400, 422) and "response_format" in msg.lower():
                raise SchemaUnsupported(msg)
            raise RuntimeError(f"HTTP {r.status_code}: {msg}")
        for line in r.iter_lines():
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            chunk = json.loads(payload)
            if chunk.get("error"):
                raise RuntimeError(f"API 에러: {chunk['error']}")
            if chunk.get("usage"):
                usage = chunk["usage"]
            for choice in chunk.get("choices", []):
                delta = choice.get("delta", {})
                if delta.get("content"):
                    text.append(delta["content"])
                    f.write(delta["content"])
                    f.flush()
                r_piece = delta.get("reasoning_content") or delta.get("reasoning")
                if r_piece:
                    reasoning.append(r_piece)
                if choice.get("finish_reason"):
                    usage["finish_reason"] = choice["finish_reason"]
    return "".join(text), {
        "input_tokens": usage.get("prompt_tokens", 0),
        "output_tokens": usage.get("completion_tokens", 0),
        "reasoning_chars": sum(map(len, reasoning)),
        "finish_reason": usage.get("finish_reason", ""),
        "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens", 0),
        "cost_usd": usage.get("cost", 0) or 0,   # OpenRouter 가 알려주는 실제 청구액
    }


def call_api(args, base_url: str, api_key: str, system: str, user: str, schema: dict, partial: Path) -> tuple[str, dict]:
    body = {
        "model": args.model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": 0,
        "max_tokens": args.max_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
        "response_format": {"type": "json_schema", "json_schema": {"name": "requirements", "schema": schema, "strict": True}},
    }
    if args.provider == "openrouter":
        # 생각(thinking) 끄기가 기본. 켜면 출력 상한을 생각에 다 써서 JSON 을 못 쓰는 경우가 있었다 (2026-11-10 실측)
        body["reasoning"] = {"enabled": False} if args.reasoning == "none" else {"effort": args.reasoning}
    try:
        return stream_chat(base_url, api_key, body, partial)
    except SchemaUnsupported:
        # 스키마 강제를 지원하지 않는 제공사: 스키마를 지시문에 붙이고 JSON 모드로
        body["response_format"] = {"type": "json_object"}
        body["messages"][0]["content"] = system + "\n\n반드시 아래 JSON 스키마에 맞는 JSON 하나로만 답하세요.\n" + json.dumps(schema, ensure_ascii=False)
        text, stats = stream_chat(base_url, api_key, body, partial)
        stats["schema_fallback"] = True
        return text, stats


def run_part(args, base_url, api_key, system, schema, out, i, total, part, source_document) -> dict:
    cache = out / "parts" / f"{i:02d}.json"
    if cache.exists():
        print(f"  [{i}/{total}] 저장된 응답 사용", flush=True)
        return json.loads(cache.read_text(encoding="utf-8"))
    print(f"  [{i}/{total}] 시작 ({len(part)}자)", flush=True)
    t0 = time.time()
    log = {"part": i, "chars": len(part)}
    try:
        text, stats = call_api(args, base_url, api_key, system, _part_block(i, total, part, source_document),
                               schema, out / "parts" / f"{i:02d}.partial.txt")
        log.update(stats, text=text)
        try:
            RequirementDraftList.model_validate_json(text)
            log["valid"] = True
        except ValidationError as e:
            log["valid"], log["error"] = False, str(e)[:500]
    except Exception as e:   # noqa: BLE001 - 실험: 어떤 실패든 기록하고 다음 조각으로
        log.update(valid=False, error=str(e)[:800], text="")
    log["seconds"] = round(time.time() - t0, 1)
    if log["valid"]:   # 성공한 조각만 저장 (실패는 다시 돌릴 수 있게)
        cache.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    status = "성공" if log["valid"] else f"실패: {log.get('error', '')[:200]}"
    print(f"  [{i}/{total}] {log['seconds']}초, 출력 {log.get('output_tokens', 0):,} 토큰 (생각 {log.get('reasoning_tokens', 0):,}), "
          f"${log.get('cost_usd', 0):.4f}, "
          f"종료 {log.get('finish_reason', '-')}, {status}", flush=True)
    return log


def main() -> None:
    p = argparse.ArgumentParser(description="[실험] 오픈 모델로 요구사항 추출")
    p.add_argument("--spec", default=str(BACKEND / "data" / "thinktree" / "spec_v0_2.pptx"))
    p.add_argument("--provider", choices=list(PROVIDERS), default="hf")
    p.add_argument("--model", default="Qwen/Qwen3.8-27B")
    p.add_argument("--max-tokens", type=int, default=16000, help="조각 하나의 출력 상한 (넘으면 잘림 -> 실패로 기록)")
    p.add_argument("--reasoning", choices=["none", "low", "medium", "high"], default="none",
                   help="생각 모드 (OpenRouter). 기본 끔")
    p.add_argument("--prompt", default="", help="지시문 파일 (기본: prompts/extract_requirements.md 원본). 예: experiments/qwen_extract/prompts/extract_requirements.md")
    p.add_argument("--no-fix-ids", action="store_true", help="ID 확인·보정(id_fix.py) 끄기")
    p.add_argument("--parallel", type=int, default=5, help="동시에 보낼 조각 수")
    p.add_argument("--limit-parts", type=int, default=0, help="앞에서부터 N 조각만 (비용 아끼기용)")
    p.add_argument("--out", default="", help="기본: experiments/qwen_extract/output/<모델 이름>")
    args = p.parse_args()

    base_url, key_env = PROVIDERS[args.provider]
    api_key = os.getenv(key_env, "")
    if not api_key:
        raise SystemExit(f"환경변수 {key_env} 가 없습니다")
    out = Path(args.out or Path(__file__).parent / "output" / args.model.replace(":", "_").replace("/", "_"))
    (out / "parts").mkdir(parents=True, exist_ok=True)

    spec_path = Path(args.spec)
    source_document = spec_path.name
    spec_text = read_document(spec_path)
    parts = split_document(spec_text)
    total = len(parts)
    if args.limit_parts:
        parts = parts[: args.limit_parts]
    prompt_path = Path(args.prompt) if args.prompt else None
    if prompt_path and not prompt_path.is_absolute():
        prompt_path = BACKEND / prompt_path
    system = prompt_path.read_text(encoding="utf-8") if prompt_path else load_prompt("extract_requirements")
    schema = RequirementDraftList.model_json_schema()
    print(f"{source_document}: 조각 {total}개 중 {len(parts)}개, {args.provider} / {args.model}, 동시 {args.parallel}", flush=True)

    started = time.time()
    with ThreadPoolExecutor(max_workers=max(1, args.parallel)) as pool:
        logs = list(pool.map(
            lambda ip: run_part(args, base_url, api_key, system, schema, out, ip[0], total, ip[1], source_document),
            enumerate(parts, start=1),
        ))
    wall = round(time.time() - started, 1)

    requirements = []
    for log in logs:   # 문서 순서 유지
        if log["valid"]:
            drafts = RequirementDraftList.model_validate_json(log["text"]).requirements
            requirements += [draft_to_requirement(d, source_document) for d in drafts]
    fixes, invalid = ([], []) if args.no_fix_ids else fix_ids(requirements, spec_text)
    for f in fixes:
        print(f"  ID 보정: {f['from']} -> {f['to']}  ({f['source_location']})")
    for v in invalid:
        print(f"  ID 확인 필요: {v['id']} - {v['reason']}")
    if requirements:
        _unique_ids(requirements)
        requirements = normalize_requirements(requirements)

    experiment = {
        "model": args.model,
        "provider": args.provider,
        "spec": source_document,
        "parts_total": total,
        "parts_run": len(parts),
        "parts_failed": sum(not log["valid"] for log in logs),
        "seconds": wall,   # 실제 걸린 시간 (병렬)
        "input_tokens": sum(log.get("input_tokens", 0) for log in logs),
        "output_tokens": sum(log.get("output_tokens", 0) for log in logs),
        "reasoning_tokens": sum(log.get("reasoning_tokens", 0) for log in logs),
        "cost_usd": round(sum(log.get("cost_usd", 0) for log in logs), 5),
        "reasoning": args.reasoning,
        "prompt": str(prompt_path.relative_to(BACKEND)) if prompt_path else "prompts/extract_requirements.md",
        "id_fixes": fixes,
        "id_invalid": invalid,
        "local": False,
    }
    result = {"requirements": [r.model_dump(mode="json") for r in requirements], "checklist": [], "_experiment": experiment}
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"요구사항 {len(requirements)}개 -> {out / 'result.json'}")
    print(json.dumps(experiment, ensure_ascii=False))


if __name__ == "__main__":
    main()
