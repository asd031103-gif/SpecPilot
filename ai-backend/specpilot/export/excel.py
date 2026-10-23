"""테스트 사양서 / 구현 현황 엑셀 내보내기.

기업의 실제 양식을 받으면 이 파일의 컬럼 순서와 제목만 맞추면 된다.
"""
from __future__ import annotations

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from specpilot.pipeline.runner import RunResult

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


def build_workbook(result: RunResult) -> Workbook:
    wb = Workbook()

    ws = wb.active
    ws.title = "테스트 사양서"
    rows = [[t.id, t.requirement_id, t.title, t.precondition, t.steps, t.input, t.expected, t.note] for t in result.test_cases]
    _write_sheet(ws, ["TC ID", "REQ ID", "테스트 항목", "사전 조건", "절차", "입력", "기대 결과", "비고"], rows,
                 [12, 10, 28, 24, 32, 24, 28, 28])

    ws2 = wb.create_sheet("구현 현황")
    status_by_req = {s.requirement_id: s for s in result.requirement_statuses()}
    rows2 = []
    for r in result.requirements:
        s = status_by_req.get(r.id)
        rows2.append([r.id, r.feature, r.original_text, s.status.value if s else "", s.item_count if s else 0,
                      s.spec_review if s else ""])
    _write_sheet(ws2, ["REQ ID", "기능", "요구사항 원문", "판정", "확인 항목 수", "기획서 확인 필요"], rows2,
                 [10, 24, 60, 12, 12, 40], status_col=3)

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
