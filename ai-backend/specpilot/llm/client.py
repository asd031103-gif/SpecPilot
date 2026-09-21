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
"""
from __future__ import annotations

import logging
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from specpilot.config import ANTHROPIC_API_KEY, STAGE_CONFIG, StageConfig
from specpilot.llm.prompts import load_prompt
from specpilot.llm.usage import UsageRecord

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

_client = None


class LLMError(RuntimeError):
    pass


class LLMTruncatedError(LLMError):
    """출력이 max_tokens 에서 잘렸다. 입력을 더 잘게 나누거나 max_tokens 를 올려야 한다."""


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
    client = _get_client()
    system_prompt = load_prompt(stage)

    output_config: dict[str, Any] = {"format": {"type": "json_schema", "schema": _output_schema(schema)}}
    kwargs: dict[str, Any] = {}
    if cfg.thinking == "disabled":
        kwargs["thinking"] = {"type": "disabled"}
    else:
        output_config["effort"] = cfg.effort

    last_error: Exception | None = None
    for attempt in range(retries + 1):
        response = client.messages.create(
            model=cfg.model,
            max_tokens=cfg.max_tokens,
            system=[{"type": "text", "text": system_prompt}],
            messages=[{"role": "user", "content": _build_blocks(blocks, cache_until_block)}],
            output_config=output_config,
            **kwargs,
        )
        usage = _usage_from_response(stage, cfg.model, response)

        if response.stop_reason == "max_tokens":
            raise LLMTruncatedError(
                f"[{stage}] 출력이 max_tokens({cfg.max_tokens})에서 잘렸습니다 "
                f"(출력 {usage.output_tokens} 토큰). 입력을 더 잘게 나누거나 config.STAGE_CONFIG 의 max_tokens 를 올리세요."
            )
        if response.stop_reason == "refusal":
            raise LLMError(f"[{stage}] 모델이 응답을 거부했습니다.")

        text = "".join(getattr(b, "text", "") for b in response.content if getattr(b, "type", "") == "text")
        try:
            return schema.model_validate_json(text), usage
        except (ValidationError, ValueError) as err:
            last_error = err
            log.warning("[%s] 응답 검증 실패 (시도 %d/%d): %s", stage, attempt + 1, retries + 1, str(err)[:200])
    raise LLMError(f"[{stage}] 응답이 스키마와 맞지 않습니다: {str(last_error)[:300]}")


def _usage_from_response(stage: str, model: str, response: Any) -> UsageRecord:
    u = getattr(response, "usage", None)
    return UsageRecord(
        stage=stage,
        model=model,
        input_tokens=getattr(u, "input_tokens", 0) or 0,
        output_tokens=getattr(u, "output_tokens", 0) or 0,
        cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
        cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
    )
