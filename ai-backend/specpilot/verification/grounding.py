"""근거 검증 (LLM 없이).

LLM 이 말한 파일·줄이 실제로 보여준 코드 조각 안에 있는지 확인한다.
- 보여주지 않은 줄을 인용했으면 지어낸 것이므로 버린다.
- 남는 근거가 하나도 없는데 '구현/부분구현/불일치' 라고 했다면 판정을 '확인필요' 로 낮춘다.
"""
from __future__ import annotations

from collections import defaultdict

from specpilot.code.chunker import CodeChunk
from specpilot.schemas import Evidence, Status, Verification


def _shown_lines(chunks: list[CodeChunk]) -> dict[str, set[int]]:
    shown: dict[str, set[int]] = defaultdict(set)
    for c in chunks:
        shown[c.file].update(range(c.start_line, c.end_line + 1))
    return shown


def _match_file(name: str, files: list[str]) -> str | None:
    if name in files:
        return name
    name = name.strip().replace("\\", "/")
    for f in files:
        if f == name or f.endswith("/" + name) or name.endswith("/" + f):
            return f
    return None


def ground_evidence(v: Verification, chunks: list[CodeChunk]) -> tuple[Verification, list[str]]:
    shown = _shown_lines(chunks)
    files = list(shown.keys())
    valid: list[Evidence] = []
    problems: list[str] = []

    for ev in v.evidence:
        f = _match_file(ev.file, files)
        if f is None:
            problems.append(f"보여주지 않은 파일 인용: {ev.file}")
            continue
        if ev.start_line > ev.end_line:
            ev.start_line, ev.end_line = ev.end_line, ev.start_line
        lines = set(range(ev.start_line, ev.end_line + 1))
        if not lines.issubset(shown[f]):
            problems.append(f"보여주지 않은 줄 인용: {f}:{ev.start_line}-{ev.end_line}")
            continue
        ev.file = f
        valid.append(ev)

    v.evidence = valid
    if problems and not valid and v.status in (Status.IMPLEMENTED, Status.PARTIAL, Status.MISMATCH):
        v.status = Status.NEEDS_REVIEW
        v.confidence = "low"
        v.reason = "[근거 검증 실패 -> 확인필요] " + v.reason
    return v, problems
