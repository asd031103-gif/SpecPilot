"""LLM 응답 재사용 캐시 (디스크).

같은 요청(모델·설정·system 프롬프트·출력 스키마·데이터 블록)을 다시 보내면 API 를 부르지 않고 저장해 둔 응답 텍스트를 쓴다.
- 체크리스트만 다시 돌리거나(--stages checklist,verify), 기획서 일부만 고쳐 다시 추출할 때 바뀌지 않은 부분은 비용 0.
- 같은 입력에는 같은 결과가 나오므로, 뒤 단계(판정) 실험이 앞 단계의 흔들림에 영향받지 않는다.
- 프롬프트 파일을 한 글자라도 고치면 키가 바뀌어 자동으로 새로 부른다.
- 스키마 검증을 통과한 응답만 저장한다.

키는 요청 내용 전체의 sha256 이고, 값은 {stage, model, text} JSON 파일 하나다 (RESULT_CACHE_DIR/<앞 2자>/<키>.json).
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from specpilot import config


def _enabled() -> bool:
    return config.RESULT_CACHE_ENABLED


def request_key(params: dict[str, Any]) -> str:
    """API 요청 파라미터(dict)로 키를 만든다. dict 순서와 무관하게 같은 요청이면 같은 키."""
    raw = json.dumps(params, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _path(key: str) -> Path:
    return Path(config.RESULT_CACHE_DIR) / key[:2] / f"{key}.json"


def load(key: str) -> str | None:
    """저장된 응답 텍스트. 없거나 깨졌으면 None."""
    if not _enabled():
        return None
    path = _path(key)
    try:
        return json.loads(path.read_text(encoding="utf-8"))["text"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save(key: str, stage: str, model: str, text: str) -> None:
    """병렬 스레드가 같은 키를 동시에 써도 깨지지 않도록 임시 파일에 쓰고 rename 한다."""
    if not _enabled():
        return
    path = _path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"stage": stage, "model": model, "text": text}, f, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
