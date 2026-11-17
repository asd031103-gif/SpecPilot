"""테스트 사양서 / 구현 현황 엑셀 내보내기.

기업의 실제 양식을 받으면 이 파일의 컬럼 순서와 제목만 맞추면 된다.
"""
from __future__ import annotations

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from specpilot.pipeline.runner import RunResult
from specpilot.testgen.quality import attach_verdicts

_HEADER_FILL = PatternFill("solid", fgColor="DDEBF7")
_STATUS_FILL = {
    "구현": "E2EFDA", "부분구현": "FFF2CC", "불일치": "F8CBAD", "미구현 후보": "F4B084", "확인필요": "FFE699",
}


def _write_sheet(ws, headers: list[str], rows: list[list[str]], widths: list[int], status_col: int | None = None) -> None:
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for row in rows:
        ws.append(row)
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        if status_col is not None:
            cell = row[status_col]
            color = _STATUS_FILL.get(str(cell.value))
            if color:
                cell.fill = PatternFill("solid", fgColor=color)
    ws.freeze_panes = "A2"


def _short(path: str) -> str:
    """src/main/resources/templates/auth/login.html -> auth/login.html (폴더 하나 + 파일명)."""
    return "/".join(path.replace("\\", "/").split("/")[-2:])


def _evidence_text(vers) -> str:
    seen: list[str] = []
    for v in vers:
        for e in v.evidence:
            loc = f"{_short(e.file)}:{e.start_line}-{e.end_line}"
            if loc not in seen:
                seen.append(loc)
    return "; ".join(seen)


def source_locations(result: RunResult) -> dict[str, str]:
    """요구사항 ID -> 기획서 위치 (예: 'slide 3')."""
    return {r.id: (r.source_location or "").strip() for r in result.requirements}


def tc_evidence(result: RunResult) -> dict[str, str]:
    """테스트 ID -> 이 테스트가 확인하는 코드 위치 (판정 근거, 파일:줄).

    확인 항목 ID 가 있으면 그 항목의 판정 근거, 없으면(0.3.5 결과 등) 요구사항 전체 항목의 근거를 '(요구사항 전체)' 로 표시한다.
    """
    by_item = {v.checklist_item_id: v for v in result.verifications}
    out: dict[str, str] = {}
    for t in result.test_cases:
        v = by_item.get(t.checklist_item_id) if t.checklist_item_id else None
        if v is not None:
            out[t.id] = _evidence_text([v]) or "(근거 코드 없음)"
        else:
            text = _evidence_text(result.verifications_of(t.requirement_id))
            out[t.id] = f"(요구사항 전체) {text}" if text else ""
    return out


def build_workbook(result: RunResult) -> Workbook:
    attach_verdicts(result.test_cases, result.verifications)   # 0.3.13: 다시 판정한 뒤에도 테스트의 판정·비고가 지금 판정을 따른다
    wb = Workbook()

    # 테스트 한 줄에서 기획서 위치 → 요구사항 → 확인 항목 → 현재 판정 → 근거 코드를 모두 따라갈 수 있게 한다 (0.3.6).
    ws = wb.active
    ws.title = "테스트 사양서"
    where = source_locations(result)
    original = {r.id: r.original_text for r in result.requirements}
    evidence = tc_evidence(result)
    headers = ["TC ID", "REQ ID", "기획서 위치", "기획서 원문", "확인 항목 ID", "유형", "작성 근거", "검증 관점", "테스트 항목", "사전 조건",
               "절차", "입력", "기대 결과", "현재 판정", "근거 코드", "비고", "기획 확인 질문", "검토 메모 (판정과 별개)"]
    rows = [[t.id, t.requirement_id, where.get(t.requirement_id, ""), original.get(t.requirement_id, ""), t.checklist_item_id,
             t.test_type, t.basis or "기획서", t.perspective, t.title, t.precondition, t.steps, t.input, t.expected, t.verdict,
             evidence.get(t.id, ""), t.note, t.spec_question, t.review_memo] for t in result.test_cases]
    _write_sheet(ws, headers, rows, [12, 10, 10, 36, 14, 8, 10, 12, 28, 24, 32, 24, 28, 10, 30, 28, 30, 30],
                 status_col=headers.index("현재 판정"))
    ws.auto_filter.ref = ws.dimensions   # 유형·검증 관점·판정으로 걸러 보기

    ws2 = wb.create_sheet("구현 현황")
    status_by_req = {s.requirement_id: s for s in result.requirement_statuses()}
    rows2 = []
    for r in result.requirements:
        s = status_by_req.get(r.id)
        rows2.append([r.id, r.feature, where.get(r.id, ""), r.original_text, s.status.value if s else "",
                      s.item_count if s else 0, s.spec_review if s else ""])
    _write_sheet(ws2, ["REQ ID", "기능", "기획서 위치", "요구사항 원문", "판정", "확인 항목 수", "기획서 확인 필요"], rows2,
                 [10, 24, 10, 60, 12, 12, 40], status_col=4)

    ws3 = wb.create_sheet("구현 체크리스트")
    by_item = {v.checklist_item_id: v for v in result.verifications}
    rows3 = []
    for c in result.checklist:
        v = by_item.get(c.id)
        evidence = "; ".join(f"{e.file}:{e.start_line}-{e.end_line}" for e in v.evidence) if v else ""
        rows3.append([c.id, c.requirement_id, c.category.value, c.description, v.status.value if v else "", evidence, v.reason if v else ""])
    _write_sheet(ws3, ["항목 ID", "REQ ID", "분류", "확인 항목", "판정", "근거 위치", "판정 이유"], rows3,
                 [14, 10, 8, 40, 12, 30, 50], status_col=4)
    return wb


def export_bytes(result: RunResult) -> bytes:
    buf = BytesIO()
    build_workbook(result).save(buf)
    return buf.getvalue()
