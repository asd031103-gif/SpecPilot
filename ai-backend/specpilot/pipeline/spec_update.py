"""기획서 수정본 반영: 바뀐 슬라이드/페이지만 다시 추출하고, 바뀌지 않은 요구사항의 결과(체크리스트·판정·테스트)는 그대로 쓴다.

흐름 (api/main.py)
  1. preview(): 수정본을 올리면 AI 없이 이전 기획서와 비교만 한다. 화면이 바뀐 내용·영향받는 요구사항·예상 비용을 보여 준다.
  2. apply(): 사용자가 [추출]을 누르면 바뀐 단위만 추출해 이전 결과와 합친다.
     - 바뀌지 않은 슬라이드의 요구사항: 그대로 (번호가 밀렸으면 출처 번호만 고침)
     - 다시 추출했는데 내용이 예전과 같은 요구사항: 체크리스트·판정·테스트 그대로 (kept)
     - 새로 생기거나 내용이 바뀐 요구사항: 체크리스트를 새로 만들고 판정·테스트는 비운다 (다시 판정 필요로 표시)
     - 없어진 요구사항: 결과와 함께 지운다
  슬라이드/페이지 구분이 없는 문서(md·txt·xlsx 등)나 이전 요구사항의 출처를 한 단위로 특정할 수 없으면
  바뀐 부분만 고를 수 없어 전체를 다시 추출한다 (mode=full). 이때도 내용이 같은 요구사항의 판정은 그대로 쓴다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from specpilot import config
from specpilot.documents.document_diff import DocumentDiff, compare_document_texts
from specpilot.documents.parsers import read_document
from specpilot.llm.usage import UsageRecord
from specpilot.pipeline.runner import RunResult
from specpilot.requirements.checklist import make_checklist
from specpilot.requirements.extractor import extract_requirements, split_document
from specpilot.requirements.incremental_extractor import (
    extraction_groups, group_previous_requirements, incremental_extract_requirements,
)
from specpilot.requirements.rule_checklist import make_rule_checklist
from specpilot.schemas import Requirement

# 내용이 같은지 볼 때 비교하는 칸. 출처(source_location·문서 이름)는 슬라이드 번호가 밀리면 바뀌므로 보지 않는다.
# 화면 이름(screen)이 바뀌면 판정 때 보는 코드가 달라지므로 바뀐 것으로 본다.
CONTENT_FIELDS = ("feature", "condition", "action", "business_rules", "expected_result", "exception_cases",
                  "requirement_type", "original_text", "screen")


@dataclass
class Preview:
    mode: str                      # incremental | full
    mode_reason: str               # full 인 이유
    units: list[dict]              # [{status, old, new, title, requirements, with}] — 바뀌지 않은 단위는 빼고 요약만. with: 같은 화면이라 함께 읽는 단위
    counts: dict[str, int]         # {unchanged, modified, added, deleted}
    affected: list[str]            # 수정·삭제되는 단위에 있던 요구사항 (다시 추출되거나 없어질 수 있음)
    unchanged_count: int           # 바뀌지 않은 단위의 요구사항 수 (그대로 씀)
    extract_units: int             # AI 추출 호출 수 (같은 화면 묶음마다. full 이면 문서 전체 1)


@dataclass
class Applied:
    result: RunResult
    added: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    unchanged_count: int = 0
    previous_status: dict[str, str] = field(default_factory=dict)   # 바뀐 요구사항의 이전 판정 (전후 비교용)


def _title(content: str) -> str:
    """단위의 앞 세 줄을 이은 것 (화면에 어떤 슬라이드인지 보여 주는 용도). 첫 줄은 '통합 로그인' 같은 큰 분류인 경우가 많다."""
    lines = [line.strip() for line in content.splitlines() if line.strip() and not line.strip().startswith("[")][:3]
    return " · ".join(lines)[:80]


def _unit_ref(unit) -> dict | None:
    return {"kind": unit.kind, "number": unit.number} if unit is not None else None


def _full_reason(diff: DocumentDiff, previous: list[Requirement]) -> str:
    """바뀐 부분만 고를 수 없는 이유. 고를 수 있으면 ''."""
    units = [c.new or c.old for c in diff.changes]
    if all(u.kind == "document" for u in units):
        return "슬라이드·페이지 구분이 없는 문서라 바뀐 부분만 고를 수 없어요"
    try:
        group_previous_requirements(diff, previous)
    except ValueError as err:
        return f"기존 요구사항의 위치를 슬라이드 하나로 정할 수 없어요 ({err})"
    return ""


def preview(old_path: str | Path, new_path: str | Path, previous: list[Requirement]) -> Preview:
    """수정본을 이전 기획서와 비교한다 (AI 없음). 달라진 내용이 없으면 counts 에 unchanged 만 있다."""
    diff = compare_document_texts(read_document(old_path), read_document(new_path))
    counts = diff.counts()
    reason = _full_reason(diff, previous)
    if reason:
        return Preview(mode="full", mode_reason=reason, units=[], counts=counts, affected=[r.id for r in previous],
                       unchanged_count=0, extract_units=1)
    by_unit = group_previous_requirements(diff, previous)
    groups = extraction_groups(diff, by_unit)
    read_with = {(c.new.kind, c.new.number): [_unit_ref(x.new) for x in g.context] for g in groups for c in g.changed}
    units, affected, unchanged = [], [], 0
    for c in diff.changes:
        ids = [r.id for r in by_unit.get((c.old.kind, c.old.number), [])] if c.old is not None else []
        if c.status == "unchanged":
            unchanged += len(ids)
            continue
        affected += ids
        units.append({"status": c.status, "old": _unit_ref(c.old), "new": _unit_ref(c.new),
                      "title": _title((c.new or c.old).content), "requirements": ids,
                      "with": read_with.get((c.new.kind, c.new.number), []) if c.new is not None else []})
    calls = sum(len(split_document(g.text())) for g in groups)
    return Preview(mode="incremental", mode_reason="", units=units, counts=counts, affected=affected,
                   unchanged_count=unchanged, extract_units=calls)


def has_changes(p: Preview) -> bool:
    return any(p.counts.get(k) for k in ("modified", "added", "deleted"))


def _same_content(a: Requirement, b: Requirement) -> bool:
    return all(getattr(a, f) == getattr(b, f) for f in CONTENT_FIELDS)


def apply(old_path: str | Path, new_path: str | Path, existing: RunResult, *, mode: str,
          parallel: int = config.DEFAULT_PARALLEL) -> Applied:
    """수정본으로 요구사항을 다시 추출해 이전 결과와 합친다. AI 호출은 바뀐 단위(또는 full 이면 전체)의 추출뿐이다.

    반값 분석이면 호출하는 쪽이 batching.BatchCollector 를 켜 두면 된다 (바뀐 단위들은 동시에 출발한다).
    """
    previous = existing.requirements
    usages: list[UsageRecord] = []
    if mode == "incremental":
        inc = incremental_extract_requirements(old_path, new_path, previous, parallel=parallel)
        merged, usages, reused = inc.requirements, list(inc.usages), set(inc.reused_ids)
    else:
        merged, usages = extract_requirements(read_document(new_path), parallel, source_document=Path(new_path).name)
        reused = set()

    old_by_id = {r.id: r for r in previous}
    out = Applied(result=RunResult())
    keep = set(reused)
    for r in merged:
        if r.id in reused:
            continue
        old = old_by_id.get(r.id)
        if old is not None and _same_content(old, r):
            keep.add(r.id)
            out.kept.append(r.id)
        elif old is not None:
            out.changed.append(r.id)
        else:
            out.added.append(r.id)
    merged_ids = {r.id for r in merged}
    out.removed = [r.id for r in previous if r.id not in merged_ids]
    out.unchanged_count = len(reused)
    statuses = {s.requirement_id: s for s in existing.requirement_statuses()}
    out.previous_status = {rid: statuses[rid].status.value for rid in out.changed if statuses[rid].item_count}

    # 결과 합치기: 그대로 쓰는 요구사항은 이전 체크리스트·판정·테스트를 옮기고, 나머지는 체크리스트만 새로 만든다
    res = out.result
    res.requirements = merged
    fresh = [r for r in merged if r.id not in keep]
    if config.CHECKLIST_MODE == "rule":
        # 같은 기획서 행의 요구사항을 함께 보므로 전체로 만들고 새 요구사항 것만 쓴다 (AI 호출 없음)
        new_items = [it for it in make_rule_checklist(merged)[0] if it.requirement_id not in keep]
    else:
        new_items = []
        for r in fresh:
            items, usage = make_checklist(r)
            usage.requirement_id = r.id
            new_items += items
            usages.append(usage)
    fresh_ids = {r.id for r in fresh}
    for r in merged:
        if r.id in fresh_ids:
            res.checklist += [it for it in new_items if it.requirement_id == r.id]
            continue
        items = existing.items_of(r.id)
        item_ids = {it.id for it in items}
        res.checklist += items
        res.verifications += [v for v in existing.verifications if v.checklist_item_id in item_ids]
        res.test_cases += [t for t in existing.test_cases if t.requirement_id == r.id]
        res.grounding_problems.update({k: v for k, v in existing.grounding_problems.items() if k in item_ids})
        if r.id in existing.shown_code:
            res.shown_code[r.id] = existing.shown_code[r.id]
        if r.id in existing.code_selection:
            res.code_selection[r.id] = existing.code_selection[r.id]
    res.usage.records.extend(usages)
    return out
