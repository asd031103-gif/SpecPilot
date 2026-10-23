"""LLM 에 보여줄 코드 문자열 만들기.

조각마다 "### 파일: 경로" 제목을 한 번 쓰고, 각 줄 앞에는 줄번호만 붙인다 ("79 | 코드").
LLM 은 줄을 '세지' 못하고 '읽는' 것만 잘하므로 줄번호는 직접 붙여 줘야 근거(Evidence)에 진짜 줄번호가 돌아온다.
예전에는 줄마다 "경로:줄번호 | " 를 붙였는데, 경로가 길어 코드 블록의 절반 이상이 접두사였다 (토큰 낭비).
"""
from __future__ import annotations

from specpilot.code.chunk import CodeChunk


def format_chunks(chunks: list[CodeChunk]) -> str:
    if not chunks:
        return "(관련 코드가 검색되지 않았습니다)"
    parts: list[str] = []
    for c in sorted(chunks, key=lambda x: (x.file, x.start_line)):
        parts.append(f"### 파일: {c.file}  [{c.symbol}]  lines {c.start_line}-{c.end_line}")
        for offset, line in enumerate(c.text.split("\n")):
            parts.append(f"{c.start_line + offset} | {line}")
        parts.append("")
    return "\n".join(parts)
