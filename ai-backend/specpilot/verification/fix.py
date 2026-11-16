"""코드 검토 탭: 틀린 요구사항을 고치는 코드 추천 (요구사항 하나, LLM 1번).

판정 때 LLM 에 보여준 코드 범위(shown_code)와 틀린 항목의 근거 주변을 지금 코드에서 다시 읽어 보여 주고,
그 범위 안에서만 바꾸는 수정안(hunk)을 받는다. 코드는 바꾸지 않는다 — 적용은 화면에서 사용자가 한다.
돌아온 수정안은 실제 파일·보여준 범위 안인지 확인하고, 벗어나거나 서로 겹치는 것은 버린다.
"""
from __future__ import annotations

import json

from specpilot.code.chunk import CodeChunk
from specpilot.code.formatting import format_chunks
from specpilot.code.loader import CodeFile
from specpilot.llm.client import call_llm
from specpilot.llm.usage import UsageRecord
from specpilot.schemas import ChecklistItem, FixSuggestion, Requirement, Status, Verification

FIX_STAGE = "suggest_fix"
# 추천을 받을 수 있는 판정. 확인필요는 근거가 모자란 경우라 고칠 대상을 정할 수 없다.
FIXABLE = {Status.MISMATCH, Status.PARTIAL, Status.NOT_FOUND}
EVIDENCE_MARGIN = 10   # 근거 줄 앞뒤로 더 보여 줄 줄 수


def _ranges(shown_code: list[dict], failing: list[Verification], files: dict[str, CodeFile]) -> dict[str, list[tuple[int, int]]]:
    """파일별로 보여 줄 줄 범위 (겹치거나 붙은 범위는 합친다)."""
    raw: dict[str, list[tuple[int, int]]] = {}
    for c in shown_code:
        if c.get("file") in files:
            raw.setdefault(c["file"], []).append((c["start_line"], c["end_line"]))
    for v in failing:
        for e in v.evidence:
            if e.file in files:
                raw.setdefault(e.file, []).append((e.start_line - EVIDENCE_MARGIN, e.end_line + EVIDENCE_MARGIN))
    merged: dict[str, list[tuple[int, int]]] = {}
    for file, spans in raw.items():
        n = files[file].line_count
        out: list[tuple[int, int]] = []
        for s, e in sorted((max(1, s), min(n, e)) for s, e in spans):
            if s > e:
                continue
            if out and s <= out[-1][1] + 1:
                out[-1] = (out[-1][0], max(out[-1][1], e))
            else:
                out.append((s, e))
        if out:
            merged[file] = out
    return merged


def _inside(spans: list[tuple[int, int]], start: int, end: int) -> bool:
    """수정안이 보여준 범위 안인지. 끼워 넣기(end = start - 1)는 범위 끝 바로 다음 줄까지 허용한다."""
    if end < start:
        return any(s <= start <= e + 1 for s, e in spans)
    return any(s <= start and end <= e for s, e in spans)


def suggest_fix(
    req: Requirement,
    items: list[ChecklistItem],
    verifications: list[Verification],
    shown_code: list[dict],
    files: dict[str, CodeFile],
) -> tuple[dict, UsageRecord]:
    """반환: ({summary, hunks: [{file, start_line, end_line, old_text, new_text}], dropped}, 사용량)."""
    by_item = {v.checklist_item_id: v for v in verifications}
    failing = [(it, by_item[it.id]) for it in items if it.id in by_item and by_item[it.id].status in FIXABLE]
    if not failing:
        raise ValueError("고칠 항목이 없습니다 (불일치·부분구현·미구현 후보인 항목만 추천을 받을 수 있어요)")
    spans = _ranges(shown_code, [v for _, v in failing], files)
    if not spans:
        raise ValueError("판정에 쓴 코드를 지금 코드에서 찾지 못했습니다. 다시 판정한 뒤 추천을 받아 주세요")

    chunks = [
        CodeChunk(file=f, start_line=s, end_line=e, symbol="판정에 쓴 코드", text="\n".join(files[f].lines[s - 1:e]))
        for f, ss in spans.items() for s, e in ss
    ]
    question = (
        "요구사항:\n"
        + json.dumps({"id": req.id, "feature": req.feature, "original_text": req.original_text,
                      "expected_result": req.expected_result}, ensure_ascii=False, indent=2)
        + "\n\n고칠 항목 (판정과 이유, 근거):\n"
        + json.dumps([{"id": it.id, "description": it.description, "status": v.status.value, "reason": v.reason,
                       "evidence": [e.model_dump() for e in v.evidence]} for it, v in failing], ensure_ascii=False, indent=2)
    )
    code_block = "소스코드 (수정안의 file 은 조각 제목 '### 파일:' 의 경로, 줄 번호는 줄 앞 번호를 그대로 쓸 것):\n" + format_chunks(chunks)
    parsed, usage = call_llm(FIX_STAGE, [code_block, question], FixSuggestion)
    usage.requirement_id = req.id

    hunks: list[dict] = []
    dropped = 0
    taken: dict[str, list[tuple[int, int]]] = {}
    for h in sorted(parsed.hunks, key=lambda x: (x.file, x.start_line)):
        file = h.file.strip()
        ok = file in spans and h.end_line >= h.start_line - 1 and _inside(spans[file], h.start_line, h.end_line)
        # 겹치는 수정안은 앞의 것만 쓴다 (화면에서 차례로 적용할 수 없다)
        lo, hi = h.start_line, max(h.start_line, h.end_line)
        if ok and any(lo <= e and s <= hi for s, e in taken.get(file, [])):
            ok = False
        if not ok:
            dropped += 1
            continue
        taken.setdefault(file, []).append((lo, hi))
        lines = files[file].lines
        hunks.append({
            "file": file, "start_line": h.start_line, "end_line": h.end_line,
            "old_text": "\n".join(lines[h.start_line - 1:h.end_line]) if h.end_line >= h.start_line else "",
            "new_text": h.new_text.rstrip("\n"),
        })
    return {"summary": parsed.summary, "hunks": hunks, "dropped": dropped}, usage
