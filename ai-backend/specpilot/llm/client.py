"""모든 LLM 호출이 지나가는 단 하나의 함수: call_llm().

각 단계는 (1) prompts/<단계>.md 의 지시문을 system 으로, (2) 데이터 블록들을 user 메시지로 보내고,
(3) pydantic 스키마에 맞는 JSON 을 받는다. 모델·max_tokens·thinking 은 config.STAGE_CONFIG 에서 온다.

Claude Sonnet 5 주의사항 (platform.claude.com/docs/en/models/sonnet-5/whats-new-sonnet-5):
- temperature / top_p / top_k 를 보내면 400 에러. 그래서 아예 안 보낸다.
- adaptive thinking 이 기본. 끄려면 thinking={"type": "disabled"}. thinking 토큰도 max_tokens 에 포함된다.
- 구조화 출력: output_config.format 에 JSON 스키마를 넣으면 그 형식으로만 답한다 (constrained decoding).
  SDK 의 parse() 헬퍼 대신 create() 를 쓰는 이유: 응답이 max_tokens 에서 잘렸는지(stop_reason) 를
  JSON 파싱 전에 확인해서 사람이 이해할 수 있는 에러로 바꾸기 위해서다.
- 프롬프트 캐싱: 블록에 cache_control={"type": "ephemeral"} 를 붙이면 그 블록까지의 접두사가 5분간 캐시된다.
  (최소 1,024 토큰 이상이어야 캐시됨. 같은 접두사를 다시 보내면 입력 단가의 10%만 낸다.)
  StageConfig.cache_system 이면 system 프롬프트에도 붙인다. 캐시는 첫 응답이 나오기 시작해야 읽을 수 있으므로,
  동시에 출발한 병렬 호출들은 서로의 캐시를 못 읽는다 -> 호출부가 첫 호출 하나를 먼저 보낸다 (runner._map_requirements).
- 응답 재사용(StageConfig.reuse_results): 완전히 같은 요청이면 API 를 부르지 않는다 (llm/result_cache.py).
- Batch(call_llm_batch): 같은 요청을 Message Batches API 로 보내 단가 50%. 결과가 늦게 오므로 CLI 전용.
- 반값 분석(llm/batching.py): BatchCollector 가 켜져 있으면 call_llm 이 바로 보내지 않고 모아서 배치로 보낸다.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from specpilot.config import ANTHROPIC_API_KEY, STAGE_CONFIG, StageConfig
from specpilot.llm import batching, result_cache
from specpilot.llm.prompts import load_prompt
from specpilot.llm.usage import UsageRecord

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

_client = None


class LLMError(RuntimeError):
    pass


class LLMTruncatedError(LLMError):
    """출력이 max_tokens 에서 잘렸다. 입력을 더 잘게 나누거나 max_tokens 를 올려야 한다."""

    usage: UsageRecord | None = None   # 잘린 호출도 과금되므로 호출부가 비용 집계에 넣을 수 있게 싣는다


def _get_client():
    """Anthropic 클라이언트 싱글턴. 테스트에서는 이 함수를 가짜로 바꿔 끼운다."""
    global _client
    if _client is None:
        if not ANTHROPIC_API_KEY:
            raise LLMError("ANTHROPIC_API_KEY 가 없습니다. backend/.env 파일에 넣으세요 (.env.example 참고).")
        import anthropic

        # SDK 가 429(rate limit)/5xx 는 자동으로 재시도한다.
        _client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY, max_retries=5, timeout=300.0)
    return _client


def _output_schema(schema: type[BaseModel]) -> dict[str, Any]:
    from anthropic import transform_schema

    return transform_schema(schema.model_json_schema())


def _build_blocks(blocks: list[str], cache_until_block: int) -> list[dict[str, Any]]:
    content: list[dict[str, Any]] = []
    for i, text in enumerate(blocks):
        block: dict[str, Any] = {"type": "text", "text": text}
        if cache_until_block and i == cache_until_block - 1:
            block["cache_control"] = {"type": "ephemeral"}
        content.append(block)
    return content


def _request_params(
    stage: str,
    blocks: list[str],
    schema: type[BaseModel],
    cfg: StageConfig,
    cache_until_block: int,
) -> dict[str, Any]:
    """messages.create() 에 그대로 넘길 요청. 일반 호출·Batch·응답 재사용 캐시 키가 모두 이것을 쓴다."""
    system_block: dict[str, Any] = {"type": "text", "text": load_prompt(stage)}
    if cfg.cache_system:
        system_block["cache_control"] = {"type": "ephemeral"}

    output_config: dict[str, Any] = {"format": {"type": "json_schema", "schema": _output_schema(schema)}}
    params: dict[str, Any] = {
        "model": cfg.model,
        "max_tokens": cfg.max_tokens,
        "system": [system_block],
        "messages": [{"role": "user", "content": _build_blocks(blocks, cache_until_block)}],
        "output_config": output_config,
    }
    if cfg.thinking == "disabled":
        params["thinking"] = {"type": "disabled"}
    else:
        output_config["effort"] = cfg.effort
    return params


def _response_text(stage: str, cfg: StageConfig, response: Any, usage: UsageRecord) -> str:
    """잘림·거부를 사람이 읽을 수 있는 에러로 바꾸고, 응답의 text 블록을 이어 붙여 돌려준다."""
    if response.stop_reason == "max_tokens":
        err = LLMTruncatedError(
            f"[{stage}] 출력이 max_tokens({cfg.max_tokens})에서 잘렸습니다 "
            f"(출력 {usage.output_tokens} 토큰). 입력을 더 잘게 나누거나 config.STAGE_CONFIG 의 max_tokens 를 올리세요."
        )
        err.usage = usage
        raise err
    if response.stop_reason == "refusal":
        raise LLMError(f"[{stage}] 모델이 응답을 거부했습니다.")
    return "".join(getattr(b, "text", "") for b in response.content if getattr(b, "type", "") == "text")


def _from_result_cache(stage: str, cfg: StageConfig, schema: type[T], key: str | None) -> tuple[T, UsageRecord] | None:
    if key is None:
        return None
    text = result_cache.load(key)
    if text is None:
        return None
    try:
        return schema.model_validate_json(text), UsageRecord(stage=stage, model=cfg.model, from_cache=True)
    except (ValidationError, ValueError):
        return None   # 스키마가 바뀌었으면 새로 부른다


def _create(client: Any, stage: str, params: dict[str, Any]) -> Any:
    import anthropic

    try:
        return client.messages.create(**params)
    except anthropic.APIError as err:   # SDK 자동 재시도(429/5xx, 5회) 후에도 실패
        raise LLMError(f"[{stage}] API 오류: {err}") from err


def call_llm(
    stage: str,
    blocks: list[str],
    schema: type[T],
    *,
    cache_until_block: int = 0,
    config: StageConfig | None = None,
    retries: int = 1,
) -> tuple[T, UsageRecord]:
    """단계 하나를 실행한다.

    Args:
        stage: prompts/<stage>.md 와 STAGE_CONFIG 의 키.
        blocks: user 메시지에 들어갈 텍스트 블록들 (예: [코드 블록, 질문 블록]).
        schema: 응답을 검증할 pydantic 모델.
        cache_until_block: 1 이상이면 그 번째 블록까지를 캐시 접두사로 표시한다.
            예: blocks=[코드, 질문], cache_until_block=1 -> system + 코드 가 캐시된다.
        config: 단계 설정을 덮어쓰고 싶을 때 (모델 비교 실험용).
    Returns:
        (검증된 응답 객체, 사용량 기록)
    Raises:
        LLMTruncatedError: 출력이 max_tokens 에서 잘림.
        LLMError: 거부되었거나 스키마 검증에 계속 실패.
    """
    cfg = config or STAGE_CONFIG[stage]
    params = _request_params(stage, blocks, schema, cfg, cache_until_block)
    key = result_cache.request_key(params) if cfg.reuse_results else None
    cached = _from_result_cache(stage, cfg, schema, key)
    if cached is not None:
        return cached

    client = _get_client()
    collector = batching.current()
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        started = time.monotonic()
        response, reused = None, False
        if collector is not None and attempt == 0:
            # 반값 분석: 배치로 보내고 결과를 기다린다. 배치에서 못 받았으면(실패·만료) 아래에서 일반 호출로
            response, reused = collector.request(stage, params, result_cache.request_key(params))
        from_batch = response is not None
        if response is None:
            response = _create(client, stage, params)
        usage = _usage_from_response(stage, cfg.model, response, batch=from_batch)
        usage.from_cache = reused   # 예전 배치의 결과를 다시 쓴 것: 이번에 낸 돈이 없어 호출 기록·비용에서 뺀다
        usage.seconds = 0.0 if from_batch else round(time.monotonic() - started, 2)   # 배치 대기 시간은 판정 시간이 아니다
        text = _response_text(stage, cfg, response, usage)
        try:
            parsed = schema.model_validate_json(text)
        except (ValidationError, ValueError) as err:
            last_error = err
            log.warning("[%s] 응답 검증 실패 (시도 %d/%d): %s", stage, attempt + 1, retries + 1, str(err)[:200])
            continue
        if key is not None:
            result_cache.save(key, stage, cfg.model, text)
        return parsed, usage
    raise LLMError(f"[{stage}] 응답이 스키마와 맞지 않습니다: {str(last_error)[:300]}")


def call_llm_batch(
    stage: str,
    requests: list[list[str]],
    schema: type[T],
    *,
    config: StageConfig | None = None,
    poll_seconds: float = 30.0,
    on_wait: Callable[[int, int], None] | None = None,
) -> list[tuple[T, UsageRecord]]:
    """같은 단계의 호출 여러 개를 Message Batches API 로 한 번에 보낸다 (토큰 단가 50%).

    결과는 보통 몇 분, 길면 최대 24시간 뒤에 온다. 그래서 사람이 화면에서 기다리는 API 경로가 아니라
    CLI 실행(scripts/run_pipeline.py --batch)에서만 쓴다. 요청 내용은 call_llm 과 똑같아서 결과 품질도 같다.

    - 응답 재사용 캐시에 있는 요청은 보내지 않는다.
    - 배치 안에서 실패·만료되었거나 스키마 검증에 실패한 요청은 call_llm 으로 하나씩 다시 부른다.
    - 잘림·거부는 call_llm 과 같은 에러를 올린다.
    Returns: requests 와 같은 순서의 (검증된 응답, 사용량) 목록.
    """
    cfg = config or STAGE_CONFIG[stage]
    results: list[tuple[T, UsageRecord] | None] = [None] * len(requests)
    pending: dict[str, tuple[int, dict[str, Any], str | None]] = {}   # custom_id -> (순번, 요청, 캐시 키)
    for i, blocks in enumerate(requests):
        params = _request_params(stage, blocks, schema, cfg, 0)
        key = result_cache.request_key(params) if cfg.reuse_results else None
        results[i] = _from_result_cache(stage, cfg, schema, key)
        if results[i] is None:
            pending[f"{stage[:40]}-{i}"] = (i, params, key)

    if pending:
        client = _get_client()
        batch = client.messages.batches.create(
            requests=[{"custom_id": cid, "params": params} for cid, (_, params, _) in pending.items()]
        )
        log.info("[%s] 배치 %s 제출: 요청 %d개", stage, batch.id, len(pending))
        while batch.processing_status != "ended":
            if on_wait:
                counts = batch.request_counts
                on_wait(len(pending) - counts.processing, len(pending))
            time.sleep(poll_seconds)
            batch = client.messages.batches.retrieve(batch.id)

        for item in client.messages.batches.results(batch.id):
            entry = pending.get(item.custom_id)
            if entry is None or item.result.type != "succeeded":
                continue   # 실패·만료·취소는 아래에서 하나씩 다시 부른다
            i, _, key = entry
            message = item.result.message
            usage = _usage_from_response(stage, cfg.model, message, batch=True)
            text = _response_text(stage, cfg, message, usage)
            try:
                parsed = schema.model_validate_json(text)
            except (ValidationError, ValueError) as err:
                log.warning("[%s] 배치 응답 검증 실패, 일반 호출로 다시 시도: %s", stage, str(err)[:200])
                continue
            if key is not None:
                result_cache.save(key, stage, cfg.model, text)
            results[i] = (parsed, usage)

    for i, blocks in enumerate(requests):
        if results[i] is None:
            results[i] = call_llm(stage, blocks, schema, config=cfg)
    return results  # type: ignore[return-value]


def _usage_from_response(stage: str, model: str, response: Any, *, batch: bool = False) -> UsageRecord:
    u = getattr(response, "usage", None)
    return UsageRecord(
        stage=stage,
        model=model,
        input_tokens=getattr(u, "input_tokens", 0) or 0,
        output_tokens=getattr(u, "output_tokens", 0) or 0,
        cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
        cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
        batch=batch,
    )
