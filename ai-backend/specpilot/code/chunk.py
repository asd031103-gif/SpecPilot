"""LLM 에 보여주는 코드 조각(CodeChunk)과 토큰 추정.

조각은 코드 지도(specpilot.codemap)의 노드(컴포넌트·함수·템플릿 ...)에서 만들어진다 (codemap/context.py).
판정(verifier), 코드 표시(formatting), 근거 검증(grounding)이 이 형식을 공유한다.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class CodeChunk:
    file: str
    start_line: int   # 1-based, inclusive
    end_line: int     # inclusive
    symbol: str       # 컴포넌트·함수·템플릿 이름
    text: str

    @property
    def line_count(self) -> int:
        return self.end_line - self.start_line + 1

    @property
    def key(self) -> str:
        return f"{self.file}:{self.start_line}-{self.end_line}"


def estimate_tokens(text: str) -> int:
    """대략적인 토큰 수. 예산 계산용이라 정확할 필요는 없고 과소평가만 피한다."""
    ascii_chars = sum(1 for c in text if ord(c) < 128)
    other = len(text) - ascii_chars
    return int(ascii_chars / 3.2 + other / 1.3) + 1
