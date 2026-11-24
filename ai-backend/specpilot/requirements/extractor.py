"""1단계: 기획서 텍스트 -> Requirement 목록.

긴 기획서를 한 번에 넣으면 출력(JSON)이 max_tokens 를 넘어 잘린다. 그래서
  1. 파서가 남긴 슬라이드/페이지 표시("--- slide 3 ---", "--- page 2 ---")를 기준으로 문서를 나누고,
  2. 작은 조각은 MAX_PART_CHARS 까지 묶은 뒤,
  3. 조각마다 LLM 을 (병렬로) 불러 합친다.
화면설계서는 슬라이드 하나가 화면 하나라서 이 단위가 자연스럽고, ID 도 화면 ID 를 살려 붙일 수 있다.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from specpilot.llm import batching
from specpilot.config import DEFAULT_PARALLEL
from specpilot.llm.client import call_llm, call_llm_batch
from specpilot.llm.usage import UsageRecord
from specpilot.requirements.normalizer import normalize_requirements
from specpilot.schemas import Requirement, RequirementDraftList, draft_to_requirement

MAX_PART_CHARS = 4_000   # 요구사항 필드가 늘어(업무규칙·예외·출처 등) 출력이 길어졌으므로 조각을 작게 유지한다
# PDF/PPTX의 페이지·슬라이드뿐 아니라 Word 표와 Excel 시트도 분할 단위의 출처로 보존한다.
_MARKER = re.compile(
    r"^(?:--- (?:slide|page) \d+ ---|\[시트: .+\]|\[표 \d+\])\s*$",
    re.MULTILINE,
)


def _split_oversized_unit(unit: str, max_chars: int) -> list[str]:
    """max_chars보다 긴 페이지·슬라이드·표를 줄 경계에서 안전하게 다시 나눈다.

    분할된 모든 조각에 첫 줄의 페이지/슬라이드 표시를 남겨 LLM이 출처를 잃지 않게 한다.
    """
    if len(unit) <= max_chars:
        return [unit]

    lines = unit.splitlines()
    marker = lines[0] if lines and _MARKER.fullmatch(lines[0].strip()) else ""
    body = lines[1:] if marker else lines
    prefix = marker + "\n" if marker else ""
    available = max(1, max_chars - len(prefix))
    parts: list[str] = []
    current = ""

    for line in body:
        # 한 줄이 유난히 길면 그 줄도 잘라서 토큰 초과를 막는다.
        line_parts = [line[i:i + available] for i in range(0, len(line), available)] or [""]
        for line_part in line_parts:
            candidate = line_part if not current else current + "\n" + line_part
            if current and len(candidate) > available:
                parts.append((prefix + current).strip())
                current = line_part
            else:
                current = candidate
    if current:
        parts.append((prefix + current).strip())
    return parts or [unit]


def split_document(text: str, max_chars: int = MAX_PART_CHARS) -> list[str]:
    """슬라이드/페이지 단위로 나누고, 작은 것들은 max_chars 까지 묶는다.

    표시가 없으면 문단 단위로 나눈다. 긴 단일 페이지·슬라이드·표도 max_chars 이하가
    되도록 재분할해 LLM 출력·입력 토큰 초과 가능성을 낮춘다.
    """
    starts = [m.start() for m in _MARKER.finditer(text)]
    if starts:
        units = []
        head = text[: starts[0]].strip()
        if head:
            units.append(head)
        for a, b in zip(starts, starts[1:] + [len(text)]):
            unit = text[a:b].strip()
            if unit:
                units.append(unit)
    else:
        units = [p.strip() for p in text.split("\n\n") if p.strip()]

    # 페이지 하나 또는 표 하나가 매우 긴 경우에도 LLM 입력 크기를 제한한다.
    safe_units = [piece for unit in units for piece in _split_oversized_unit(unit, max_chars)]

    parts: list[str] = []
    current: list[str] = []
    size = 0
    for unit in safe_units:
        if current and size + len(unit) > max_chars:
            parts.append("\n\n".join(current))
            current, size = [], 0
        current.append(unit)
        size += len(unit) + 2
    if current:
        parts.append("\n\n".join(current))
    return parts


def _part_block(index: int, total: int, part: str, source_document: str) -> str:
    # 파일명은 버전마다 다르므로(spec.pptx, v2.pptx) 그대로 넣으면 내용이 같아도 응답 재사용 캐시를 못 쓴다.
    # 그래서 확장자만 살린 고정 이름을 쓴다. 요구사항의 source_document 는 서버가 실제 이름으로 붙인다.
    return (
        f"[원본 문서: spec{Path(source_document).suffix.lower()}]\n"
        f"[기획서 {index}/{total} 부분]\n"
        f"---\n{part}\n---"
    )


def _extract_part(
    index: int,
    total: int,
    part: str,
    source_document: str,
) -> tuple[list[Requirement], UsageRecord]:
    result, usage = call_llm("extract_requirements", [_part_block(index, total, part, source_document)], RequirementDraftList)
    return [draft_to_requirement(d, source_document) for d in result.requirements], usage


def _unique_ids(requirements: list[Requirement]) -> None:
    """중복 ID를 보존 가능한 새 ID로 바꾸고, 원문 검토 경고를 남긴다."""
    seen: dict[str, int] = {}
    for i, req in enumerate(requirements, start=1):
        rid = req.id.strip() or f"REQ-{i:03d}"
        if rid in seen:
            seen[rid] += 1
            original_id = rid
            rid = f"{rid}-{seen[rid]}"
            req.validation_warnings.append(
                f"문서에 중복 요구사항 ID '{original_id}'가 있어 '{rid}'로 구분했습니다. 원문 중복 여부를 확인하세요."
            )
        seen.setdefault(rid, 1)
        req.id = rid


def extract_requirements(
    spec_text: str,
    parallel: int = DEFAULT_PARALLEL,
    *,
    source_document: str = "입력 문서",
    batch: bool = False,
) -> tuple[list[Requirement], list[UsageRecord]]:
    """기획서 텍스트에서 요구사항을 추출한다.

    source_document는 UI·API·스크립트가 실제 업로드 파일명으로 넘겨야 한다.
    호출부가 아직 파일명을 넘기지 않은 경우에도 구조화 출력은 유지하도록 기본값을 둔다.
    batch=True 면 조각들을 Message Batches API 로 한 번에 보낸다 (단가 50%, 결과가 늦게 옴. CLI 전용).
    """
    # 스캔 PDF·빈 파일·파싱 실패로 텍스트가 없을 때 조용히 0건 처리하지 않는다.
    if not spec_text or not spec_text.strip():
        raise ValueError("요구사항을 추출할 문서 텍스트가 없습니다. 스캔 PDF는 OCR이 필요할 수 있습니다.")

    parts = split_document(spec_text)
    total = len(parts)
    if not total:
        raise ValueError("요구사항 추출용 문서 조각을 만들지 못했습니다.")

    if batch:
        answers = call_llm_batch(
            "extract_requirements",
            [[_part_block(i, total, part, source_document)] for i, part in enumerate(parts, start=1)],
            RequirementDraftList,
        )
        outputs = [([draft_to_requirement(d, source_document) for d in r.requirements], u) for r, u in answers]
    elif batching.current() is not None:
        # 반값 분석: 조각을 한꺼번에 맡겨 배치 하나로 보낸다 (캐시 준비용 첫 호출 없이)
        with ThreadPoolExecutor(max_workers=total) as pool:
            futures = [batching.submit_with_context(pool, _extract_part, i, total, part, source_document)
                       for i, part in enumerate(parts, start=1)]
            outputs = [f.result() for f in futures]
    elif parallel > 1 and total > 1:
        # 첫 조각을 먼저 끝내 system 프롬프트 캐시를 만든 뒤 나머지를 병렬로 (runner._map_requirements 의 warm_first 참고)
        outputs = [_extract_part(1, total, parts[0], source_document)]
        with ThreadPoolExecutor(max_workers=min(parallel, total - 1)) as pool:
            outputs += list(
                pool.map(
                    lambda ip: _extract_part(ip[0], total, ip[1], source_document),
                    enumerate(parts[1:], start=2),
                )
            )
    else:
        outputs = [
            _extract_part(i, total, part, source_document)
            for i, part in enumerate(parts, start=1)
        ]

    requirements: list[Requirement] = []
    usages: list[UsageRecord] = []
    for reqs, usage in outputs:          # 문서 순서 유지
        requirements.extend(reqs)
        usages.append(usage)
    # LLM이 아무 요구사항도 찾지 못한 결과는 정상 완료가 아니라 검토 대상이다.
    if not requirements:
        raise ValueError("요구사항이 0건 추출되었습니다. 문서 내용·프롬프트·OCR 결과를 확인하세요.")
    _unique_ids(requirements)
    return normalize_requirements(requirements), usages
