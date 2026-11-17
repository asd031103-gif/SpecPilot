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
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from specpilot.documents.document_diff import DocumentDiff, DocumentUnit, UnitChange, compare_document_files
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
    reused_ids: list[str]  # 변경 없는 슬라이드 및 수정 슬라이드 안의 동일한 요구사항
    extracted_ids: list[str]
    removed_ids: list[str]  # 이전 결과에서 무효화할 ID (수정/삭제 모두 포함)
    deleted_ids: list[str]  # 실제 삭제된 문서 단위에 속한 ID
    replaced_ids: list[str]  # 수정 단위 안에서 실제 교체·제외된 기존 ID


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



def _identity_text(value: str) -> str:
    """불필요한 공백·대소문자 차이만 제거한다. 숫자와 업무 규칙은 유지한다."""
    return " ".join(value.split()).casefold()


def _requirement_signature(req: Requirement) -> tuple:
    """ID·슬라이드 번호와 무관한 요구사항 내용의 보수적인 지문.

    원문은 같아도 업무 규칙 등이 달라지면 다른 요구사항으로 취급한다.
    의미가 유사하다는 이유만으로 동일 항목으로 추측하지 않는다.
    """
    return (
        _identity_text(req.feature),
        _identity_text(req.original_text),
        _identity_text(req.condition),
        _identity_text(req.action),
        tuple(_identity_text(x) for x in req.business_rules),
        _identity_text(req.expected_result),
        tuple(_identity_text(x) for x in req.exception_cases),
        str(req.requirement_type),
        _identity_text(req.screen),
    )


def _exact_matches(old_reqs: list[Requirement], new_reqs: list[Requirement]) -> dict[int, Requirement]:
    """수정된 단위 내에서 내용이 확실히 같은 요구사항만 1:1 매칭한다.

    LLM이 ID를 바꿔도 일치한다. 양쪽 중 어느 한편에 같은 내용이
    여러 번 나오면 모호하므로 자동 매칭하지 않는다.
    반환: 새 요구사항 인덱스 -> 기존 Requirement
    """
    old_by_sig: dict[tuple, list[Requirement]] = {}
    new_by_sig: dict[tuple, list[int]] = {}
    for req in old_reqs:
        old_by_sig.setdefault(_requirement_signature(req), []).append(req)
    for i, req in enumerate(new_reqs):
        new_by_sig.setdefault(_requirement_signature(req), []).append(i)
    return {
        indices[0]: old_by_sig[sig][0]
        for sig, indices in new_by_sig.items()
        if len(indices) == 1 and len(old_by_sig.get(sig, [])) == 1
    }


# 요구사항 ID 의 화면 부분 (LOGIN-001-A → LOGIN-001). 같은 화면이 여러 슬라이드에 걸칠 때(표 + 화면 시안) 묶는 기준.
_SCREEN_PREFIX = re.compile(r"^([A-Za-z]+-\d+)")
# 바뀐 슬라이드가 언급하는 화면이 이보다 많으면 목차·요약 슬라이드로 보고 다른 슬라이드를 함께 읽지 않는다.
MAX_SCREENS_FOR_CONTEXT = 2


@dataclass
class ExtractionGroup:
    """한 번에 다시 추출하는 슬라이드 묶음. changed 는 바뀐(수정·추가) 단위, context 는 같은 화면이라 함께 읽는 바뀌지 않은 단위."""

    changed: list[UnitChange]
    context: list[UnitChange] = field(default_factory=list)

    @property
    def key(self) -> tuple[str, int]:
        return _key(self.changed[0].new)

    def members(self) -> list[UnitChange]:
        return sorted(self.changed + self.context, key=lambda c: c.new.number)

    def text(self) -> str:
        return "\n\n".join(c.new.text for c in self.members())


def _screen(rid: str) -> str:
    m = _SCREEN_PREFIX.match(rid.strip())
    return m.group(1).upper() if m else ""


def _mentions(text: str, screen: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(screen)}(?!\d)", text, flags=re.IGNORECASE) is not None


def extraction_groups(diff: DocumentDiff, previous_by_unit: dict[tuple[str, int], list[Requirement]]) -> list[ExtractionGroup]:
    """바뀐 단위마다, 같은 화면(ID 앞부분)의 요구사항이 있는 다른 단위를 함께 읽도록 묶는다 (LLM 없음).

    예) 화면 시안 슬라이드(요구사항 없음, 글에 LOGIN-001)만 바뀌면 LOGIN-001 요구사항이 있는 표 슬라이드도 같이 보낸다.
    시안만 따로 보내면 AI 가 표에 이미 있는 내용을 새 요구사항으로 다시 만들어 중복이 생긴다.
    같은 화면의 바뀐 단위끼리는 한 묶음이 된다. 기준은 이 프로젝트의 기존 요구사항 ID 다 (기획서마다 정한 규칙 없음).
    """
    screens_of_old = {key: {_screen(r.id) for r in reqs} - {""} for key, reqs in previous_by_unit.items()}
    all_screens = set().union(*screens_of_old.values()) if screens_of_old else set()
    present = [c for c in diff.changes if c.new is not None]
    changed = [c for c in present if c.status in ("added", "modified")]
    owners: dict[str, list[UnitChange]] = {}
    for c in present:
        if c.old is not None:
            for sc in screens_of_old.get(_key(c.old), ()):
                owners.setdefault(sc, []).append(c)

    parent: dict[tuple[str, int], tuple[str, int]] = {}

    def find(k):
        while parent.setdefault(k, k) != k:
            k = parent[k]
        return k

    linked: dict[tuple[str, int], set[tuple[str, int]]] = {}
    for c in changed:
        own = screens_of_old.get(_key(c.old), set()) if c.old is not None else set()
        mentioned = {sc for sc in all_screens if _mentions(c.new.content, sc)}
        screens = (own | mentioned) if len(mentioned) <= MAX_SCREENS_FOR_CONTEXT else own
        partners = {_key(o.new) for sc in screens for o in owners.get(sc, ())} - {_key(c.new)}
        linked[_key(c.new)] = partners
        for k in partners:
            parent[find(k)] = find(_key(c.new))
        find(_key(c.new))

    by_key = {_key(c.new): c for c in present}
    groups: dict[tuple[str, int], ExtractionGroup] = {}
    for c in changed:
        g = groups.setdefault(find(_key(c.new)), ExtractionGroup(changed=[]))
        g.changed.append(c)
    for root, g in groups.items():
        ctx = {k for c in g.changed for k in linked[_key(c.new)]} - {_key(c.new) for c in g.changed}
        g.context = [by_key[k] for k in sorted(ctx, key=lambda k: k[1]) if by_key[k].status == "unchanged"]
    return [groups[r] for r in sorted(groups, key=lambda r: min(c.new.number for c in groups[r].changed))]


def _anchor(req: Requirement, unit: DocumentUnit, source_document: str, *, warn: str = "") -> Requirement:
    """새 요구사항을 묶음 안의 한 단위에 연결한다. AI 가 적은 위치가 그 단위가 아니면 그 단위로 고치고 경고를 붙인다."""
    anchored = req.model_copy(deep=True)
    anchored.source_document = source_document
    if unit.kind == "document":
        return anchored
    if _location_keys(anchored.source_location) != {_key(unit)}:
        original = anchored.source_location.strip()
        if warn:
            anchored.validation_warnings.append(warn)
        if _location_keys(original):
            original = ""
        anchored.source_location = f"{unit.kind} {unit.number}" + (f" / {original}" if original and original != "문서 내 위치 확인 필요" else "")
    for atom in anchored.atomic_requirements:
        if _location_keys(atom.source_location) != {_key(unit)}:
            atom.source_location = anchored.source_location
    return anchored


def _rename(req: Requirement, chosen: str) -> None:
    original_id = req.id
    req.id = chosen
    for index, atom in enumerate(req.atomic_requirements, start=1):
        atom.parent_requirement_id = chosen
        if chosen != original_id:
            if original_id and (atom.id == original_id or atom.id.startswith(original_id + "-")):
                atom.id = chosen + atom.id[len(original_id):]
            else:
                atom.id = f"{chosen}-A{index}"


def incremental_extract_requirements(
    old_file: str | Path,
    new_file: str | Path,
    previous_requirements: list[Requirement],
    *,
    parallel: int = 1,
    similarity_threshold: float = 0.50,
) -> IncrementalExtractionResult:
    """변경된 문서 단위(와 같은 화면의 단위)만 LLM에 보내고 이전 추출 결과와 합친다.

    - 바뀌지 않은 단위의 요구사항은 그대로 쓴다. 같은 화면이라 함께 읽은 단위도 마찬가지이며,
      거기서 다시 나온 요구사항(같은 ID·같은 내용·같은 원문, 또는 출처가 그 단위인 것)은 AI 가 문장을 바꿔 써도 버린다.
    - 바뀐 단위에서 내용이 그대로인 요구사항은 AI 가 ID 를 바꿔도 예전 것을 쓴다.
    - 바뀐 단위에 원래 있던 ID 는 새 내용에 다시 쓸 수 있다 ('바뀜'). 다른 단위의 ID 와 겹치면 -INC-001 을 붙이고 경고한다.
    변경이 없다면 LLM을 호출하지 않는다. 실패 시 입력 목록은 변경하지 않는다. 출처 모호성은 오류로 처리한다.
    """
    diff = compare_document_files(old_file, new_file, similarity_threshold=similarity_threshold)
    source_document = Path(new_file).name
    previous_by_unit = group_previous_requirements(diff, previous_requirements)
    groups = extraction_groups(diff, previous_by_unit)

    # 묶음들을 동시에 추출한다. 반값 분석(batching)일 때 한 배치에 모이게 하려면 동시에 출발해야 한다.
    extracted: dict[tuple[str, int], tuple[list[Requirement], list]] = {}
    if groups:
        def run(g: ExtractionGroup):
            return extract_requirements(g.text(), parallel=parallel, source_document=source_document)
        with ThreadPoolExecutor(max_workers=len(groups)) as pool:
            futures = {g.key: batching.submit_with_context(pool, run, g) for g in groups}
            extracted = {key: fut.result() for key, fut in futures.items()}

    old_of = lambda c: previous_by_unit.get(_key(c.old), []) if c.old is not None else []  # noqa: E731
    all_previous = {r.id for r in previous_requirements}
    used: set[str] = {r.id for c in diff.changes if c.status == "unchanged" for r in old_of(c)}
    out_by_unit: dict[tuple[str, int], list[Requirement]] = {}
    usages: list[UsageRecord] = []
    reused_ids: list[str] = []
    extracted_ids: list[str] = []
    removed_ids: list[str] = []
    replaced_ids: list[str] = []

    for g in groups:
        raw, group_usages = extracted[g.key]
        usages.extend(group_usages)
        own_old = [r for c in g.changed for r in old_of(c)]
        ctx_old = [r for c in g.context for r in old_of(c)]
        ctx_ids = {r.id for r in ctx_old}
        ctx_texts = {_identity_text(r.original_text) for r in ctx_old if r.original_text.strip()}
        new_of_old = {r.id: c for c in g.changed for r in old_of(c)}
        member_units = {_key(c.new): c.new for c in g.members()}
        ctx_keys = {_key(c.new) for c in g.context}
        exact = _exact_matches(own_old + ctx_old, raw)
        own_ids = {r.id for r in own_old}
        reserved = all_previous - own_ids
        kept_own: set[str] = set()

        for idx, req in enumerate(raw):
            prior = exact.get(idx)
            if prior is not None:
                if prior.id in own_ids and prior.id not in kept_own:     # 바뀐 단위 안에서 그대로인 요구사항
                    c = new_of_old[prior.id]
                    out_by_unit.setdefault(_key(c.new), []).append(_reuse(prior, c.old, c.new, source_document))
                    reused_ids.append(prior.id)
                    kept_own.add(prior.id)
                    used.add(prior.id)
                continue                                                   # 함께 읽은 단위의 요구사항: 예전 것을 그대로 쓴다
            if req.id.strip() in ctx_ids or (req.original_text.strip() and _identity_text(req.original_text) in ctx_texts):
                continue                                                   # 함께 읽은 단위에 이미 있는 요구사항
            src = _location_keys(req.source_location)
            if len(src) == 1 and next(iter(src)) in ctx_keys:
                continue    # 함께 읽은 단위는 바뀌지 않았으므로 거기서 새 요구사항이 나올 수 없다 (AI 가 ID·문장을 바꿔 다시 뽑은 것)
            new_req = req.model_copy(deep=True)
            proposed = new_req.id.strip() or "REQ"
            if proposed in reserved or proposed in used:
                number = 1
                while f"{proposed}-INC-{number:03d}" in reserved | used:
                    number += 1
                chosen = f"{proposed}-INC-{number:03d}"
                new_req.validation_warnings.append(
                    f"증분 추출 ID 충돌/재사용 방지: '{proposed}' → '{chosen}'. 기존 요구사항과 같은 항목인지 확인이 필요합니다."
                )
            else:
                chosen = proposed
            _rename(new_req, chosen)
            used.add(chosen)
            keys = _location_keys(new_req.source_location)
            if len(keys) == 1 and next(iter(keys)) in member_units:
                unit = member_units[next(iter(keys))]
                warn = ""
            else:
                unit = g.changed[0].new
                warn = (f"AI 가 적은 출처 {new_req.source_location!r} 를 추출 대상 {unit.kind} {unit.number} 로 고쳤습니다."
                        if keys else "")
            anchored = _anchor(new_req, unit, source_document, warn=warn)
            out_by_unit.setdefault(_key(unit), []).append(anchored)
            extracted_ids.append(anchored.id)

        retired = [r.id for r in own_old if r.id not in kept_own]
        replaced_ids.extend(retired)
        removed_ids.extend(retired)

    # 관계: 참조 대상이 결과에 없으면 보류
    final_ids = used
    for items in out_by_unit.values():
        for req in items:
            if req.id in extracted_ids:
                safe = [rel for rel in req.relations if rel.related_requirement_id in final_ids]
                for rel in req.relations:
                    if rel not in safe:
                        req.validation_warnings.append(f"증분 추출 후 참조 대상이 확인되지 않아 관계 보류: {rel.related_requirement_id}")
                req.relations = safe

    merged: list[Requirement] = []
    deleted_ids: list[str] = []
    for change in diff.changes:
        if change.status == "deleted":
            retired = [req.id for req in previous_by_unit[_key(change.old)]]
            deleted_ids.extend(retired)
            removed_ids.extend(retired)
            continue
        assert change.new is not None
        if change.status == "unchanged":
            for req in old_of(change):
                merged.append(_reuse(req, change.old, change.new, source_document))
                reused_ids.append(req.id)
        merged.extend(out_by_unit.get(_key(change.new), []))

    # 방어적 최종 검사: 병합 결과의 ID는 반드시 모두 달라야 한다.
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
