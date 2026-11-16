# 김승철: 기획서 변경 부분만 요구사항을 재추출하고 기존 결과와 병합
"""문서 단위 비교 결과를 이용한 증분 요구사항 추출.

기존 schemas.py, extractor.py, runner.py, repository.py를 수정하지 않는다.
이전 Requirement 목록은 기존 분석의 추출 결과여야 한다. 호출자가 결과를
DB/JSON에서 불러와 전달하고, 반환 결과를 저장하는 것은 별도 연동 단계다.

지원 범위: parsers.py가 추출한 PPTX 슬라이드, PDF 페이지, 단일 문서 텍스트.
이미지/도형만 변경된 경우는 감지할 수 없다.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from specpilot.documents.document_diff import DocumentDiff, DocumentUnit, compare_document_files
from specpilot.llm import batching
from specpilot.requirements.extractor import extract_requirements
from specpilot.schemas import Requirement

if TYPE_CHECKING:
    from specpilot.llm.usage import UsageRecord


_LOCATION_PATTERN = re.compile(
    r"(?<![\w])(?:(?P<english>slide|page)\s*#?\s*(?P<en_number>\d+)"
    r"|(?P<korean>슬라이드|페이지)\s*(?P<ko_number>\d+)"
    r"|(?P<short>p\.)\s*(?P<short_number>\d+))\b",
    re.IGNORECASE,
)


@dataclass
class IncrementalExtractionResult:
    """병합 결과 및 변경 추적 정보. DB에 저장하는 작업은 수행하지 않는다."""

    requirements: list[Requirement]
    usages: list[UsageRecord]
    diff: DocumentDiff
    reused_ids: list[str]
    extracted_ids: list[str]
    removed_ids: list[str]  # 이전 결과에서 무효화할 ID (수정/삭제 모두 포함)
    deleted_ids: list[str]  # 실제 삭제된 문서 단위에 속한 ID
    replaced_ids: list[str]  # 수정된 문서 단위에 속했던 ID


def _location_keys(location: str) -> set[tuple[str, int]]:
    """위치 문자열에서 문서 단위 참조를 찾는다. p.12는 PDF 페이지로 취급한다."""
    keys: set[tuple[str, int]] = set()
    for match in _LOCATION_PATTERN.finditer(location):
        kind = (match.group("english") or match.group("korean") or match.group("short")).lower()
        number = int(match.group("en_number") or match.group("ko_number") or match.group("short_number"))
        keys.add(("slide" if kind in ("slide", "슬라이드") else "page", number))
    return keys


def _key(unit: DocumentUnit) -> tuple[str, int]:
    return unit.kind, unit.number


def _previous_unit(req: Requirement, old_units: dict[tuple[str, int], DocumentUnit]) -> tuple[str, int]:
    keys = _location_keys(req.source_location)
    # 표식이 없는 텍스트 파일은 문서 전체를 하나의 단위로 취급한다.
    if not keys and set(old_units) == {("document", 1)}:
        return "document", 1
    if len(keys) != 1:
        raise ValueError(
            f"기존 요구사항 {req.id!r}의 출처를 한 단위로 특정할 수 없습니다: "
            f"source_location={req.source_location!r}. 자동 재사용을 중단합니다."
        )
    unit_key = next(iter(keys))
    if unit_key not in old_units:
        raise ValueError(
            f"기존 요구사항 {req.id!r}의 위치 {req.source_location!r}가 이전 문서에 없습니다."
        )
    return unit_key


def _remap_location(location: str, old: DocumentUnit, new: DocumentUnit) -> str:
    """번호가 밀린 동일 슬라이드/페이지의 출처 표기를 새 번호로 갱신한다."""
    if old.number == new.number or old.kind == "document":
        return location
    def replace(match: re.Match[str]) -> str:
        kind = (match.group("english") or match.group("korean") or match.group("short")).lower()
        mapped_kind = "slide" if kind in ("slide", "슬라이드") else "page"
        matched_num = int(match.group("en_number") or match.group("ko_number") or match.group("short_number"))
        if mapped_kind != old.kind or matched_num != old.number:
            return match.group(0)
        return re.sub(r"\d+", str(new.number), match.group(0), count=1)
    return _LOCATION_PATTERN.sub(replace, location)


def _reuse(req: Requirement, old: DocumentUnit, new: DocumentUnit, source_document: str) -> Requirement:
    """원본 객체를 변경하지 않고 복제, 출처 번호와 문서명을 갱신한다."""
    reused = req.model_copy(deep=True)
    reused.source_location = _remap_location(req.source_location, old, new)
    reused.source_document = source_document
    for atom in reused.atomic_requirements:
        atom.source_location = _remap_location(atom.source_location, old, new)
    return reused


def _anchor_new(req: Requirement, new: DocumentUnit, source_document: str) -> Requirement:
    """단일 슬라이드로부터 나온 새 요구사항을 그 슬라이드에 연결한다."""
    anchored = req.model_copy(deep=True)
    anchored.source_document = source_document
    if new.kind == "document":
        return anchored
    keys = _location_keys(anchored.source_location)
    expected = {_key(new)}
    if keys and keys != expected:
        raise ValueError(
            f"새 요구사항 {req.id!r}의 출처 {req.source_location!r}가 "
            f"추출 대상 {new.kind} {new.number}와 다릅니다."
        )
    if not keys:
        # 단일 단위만 LLM에 보냈으므로 출처를 안전하게 확정할 수 있다.
        original = anchored.source_location.strip()
        anchored.source_location = f"{new.kind} {new.number}" + (f" / {original}" if original and original != "문서 내 위치 확인 필요" else "")
    for atom in anchored.atomic_requirements:
        atomic_keys = _location_keys(atom.source_location)
        if atomic_keys and atomic_keys != expected:
            raise ValueError(f"새 원자 요구사항 {atom.id!r}의 출처가 추출 대상과 다릅니다: {atom.source_location!r}")
        if not atomic_keys:
            atom.source_location = anchored.source_location
    return anchored


def group_previous_requirements(diff: DocumentDiff, previous_requirements: list[Requirement]) -> dict[tuple[str, int], list[Requirement]]:
    """이전 요구사항을 이전 문서의 슬라이드/페이지별로 묶는다 (LLM 없음). 미리보기(바뀐 슬라이드의 요구사항 수)에도 쓴다.

    출처를 한 단위로 특정할 수 없거나 ID 가 겹치면 ValueError (자동 추측하지 않는다).
    """
    old_units = {_key(c.old): c.old for c in diff.changes if c.old is not None}
    if not previous_requirements and any(c.status == "unchanged" for c in diff.changes):
        raise ValueError("재사용할 이전 요구사항이 없습니다. 최초 전체 추출 결과를 전달해야 합니다.")
    previous_by_unit: dict[tuple[str, int], list[Requirement]] = {key: [] for key in old_units}
    ids: set[str] = set()
    for req in previous_requirements:
        if req.id in ids:
            raise ValueError(f"기존 요구사항 ID가 중복됩니다: {req.id}")
        ids.add(req.id)
        previous_by_unit[_previous_unit(req, old_units)].append(req)
    return previous_by_unit


def incremental_extract_requirements(
    old_file: str | Path,
    new_file: str | Path,
    previous_requirements: list[Requirement],
    *,
    parallel: int = 1,
    similarity_threshold: float = 0.50,
) -> IncrementalExtractionResult:
    """변경된 문서 단위만 LLM에 보내고 이전 추출 결과와 합친다.

    각 수정/추가 단위를 별도로 추출하여 출처 연결을 보장한다.
    변경이 없다면 LLM을 호출하지 않는다. 실패 시 입력 목록은 변경하지 않는다.
    요구사항 ID 충돌 및 기존 source_location 모호성은 자동 추측 없이 오류로 처리한다.
    """
    diff = compare_document_files(old_file, new_file, similarity_threshold=similarity_threshold)
    source_document = Path(new_file).name
    previous_by_unit = group_previous_requirements(diff, previous_requirements)

    # 바뀐 단위들을 동시에 추출한다. 반값 분석(batching)일 때 한 배치에 모이게 하려면 동시에 출발해야 한다.
    targets = [c.new for c in diff.changes if c.status in ("added", "modified") and c.new is not None]
    extracted: dict[tuple[str, int], tuple[list[Requirement], list]] = {}
    if targets:
        def run(unit: DocumentUnit):
            return extract_requirements(unit.text, parallel=parallel, source_document=source_document)
        with ThreadPoolExecutor(max_workers=len(targets)) as pool:
            futures = {_key(u): batching.submit_with_context(pool, run, u) for u in targets}
            extracted = {key: fut.result() for key, fut in futures.items()}

    merged: list[Requirement] = []
    usages: list[UsageRecord] = []
    reused_ids: list[str] = []
    extracted_ids: list[str] = []
    removed_ids: list[str] = []
    deleted_ids: list[str] = []
    replaced_ids: list[str] = []

    for change in diff.changes:
        if change.status == "deleted":
            retired = [req.id for req in previous_by_unit[_key(change.old)]]
            deleted_ids.extend(retired)
            removed_ids.extend(retired)
            continue
        if change.status == "unchanged":
            assert change.old is not None and change.new is not None
            for req in previous_by_unit[_key(change.old)]:
                merged.append(_reuse(req, change.old, change.new, source_document))
                reused_ids.append(req.id)
            continue
        assert change.new is not None
        if change.old is not None:
            retired = [req.id for req in previous_by_unit[_key(change.old)]]
            replaced_ids.extend(retired)
            removed_ids.extend(retired)
        new_reqs, new_usages = extracted[_key(change.new)]
        for req in new_reqs:
            anchored = _anchor_new(req, change.new, source_document)
            merged.append(anchored)
            extracted_ids.append(anchored.id)
        usages.extend(new_usages)

    # 새 추출 ID가 재사용 ID와 겹치면 추적 결과가 잘못 연결될 수 있으므로 저장 금지.
    seen: set[str] = set()
    for req in merged:
        if req.id in seen:
            raise ValueError(
                f"병합된 요구사항 ID가 중복됩니다: {req.id}. "
                "새 추출 결과의 ID 매핑을 확인한 뒤 다시 실행하세요."
            )
        seen.add(req.id)

    return IncrementalExtractionResult(
        requirements=merged,
        usages=usages,
        diff=diff,
        reused_ids=reused_ids,
        extracted_ids=extracted_ids,
        removed_ids=removed_ids,
        deleted_ids=deleted_ids,
        replaced_ids=replaced_ids,
    )
