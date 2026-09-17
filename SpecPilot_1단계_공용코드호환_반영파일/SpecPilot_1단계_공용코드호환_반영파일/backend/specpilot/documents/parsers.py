"""기획서 파일 -> 텍스트.

PDF / Word / Excel / 마크다운 / 텍스트를 받아 LLM 에 넣을 수 있는 순수 텍스트로 바꾼다.
표는 셀을 탭으로, 행을 줄바꿈으로 이어 붙인다. (요구사항서가 엑셀 표인 경우가 많다.)
"""
from __future__ import annotations

import re
from pathlib import Path

SUPPORTED = {".md", ".txt", ".pdf", ".docx", ".xlsx", ".xlsm", ".pptx"}


def read_document(path: str | Path) -> str:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"기획서 파일이 없습니다: {path}  (경로에 공백이 있으면 따옴표로 감싸세요)")
    suffix = path.suffix.lower()
    if suffix in {".md", ".txt"}:
        text = path.read_text(encoding="utf-8")
    elif suffix == ".pdf":
        text = _read_pdf(path)
    elif suffix == ".docx":
        text = _read_docx(path)
    elif suffix in {".xlsx", ".xlsm"}:
        text = _read_xlsx(path)
    elif suffix == ".pptx":
        text = _read_pptx(path)
    else:
        raise ValueError(f"지원하지 않는 문서 형식입니다: {suffix} (지원: {sorted(SUPPORTED)})")

    # [추가] 텍스트가 없는 스캔 PDF·빈 PPTX·빈 문서를 LLM으로 보내지 않는다.
    return _require_meaningful_text(path, text)


def _require_meaningful_text(path: Path, text: str) -> str:
    """페이지·슬라이드 같은 위치 표식만 있고 실제 내용이 없는 문서를 막는다."""
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        is_marker = bool(re.fullmatch(r"--- (?:page|slide) \d+ ---", stripped))
        is_structure = (
            stripped == "[표]"
            or bool(re.fullmatch(r"\[표 \d+\]", stripped))
            or stripped.startswith("[시트:")
        )
        if stripped and not is_marker and not is_structure:
            lines.append(stripped)

    if lines:
        return text

    ocr_hint = " PDF가 스캔 이미지라면 OCR 처리가 필요할 수 있습니다." if path.suffix.lower() == ".pdf" else ""
    raise ValueError(f"문서에서 분석 가능한 텍스트를 추출하지 못했습니다: {path.name}.{ocr_hint}")


def _read_pdf(path: Path) -> str:
    import fitz  # pymupdf

    parts: list[str] = []
    with fitz.open(path) as doc:
        for i, page in enumerate(doc, start=1):
            text = page.get_text("text").strip()
            if text:
                parts.append(f"--- page {i} ---\n{text}")
    return "\n\n".join(parts)


def _read_docx(path: Path) -> str:
    import docx

    document = docx.Document(str(path))
    parts: list[str] = []
    for para in document.paragraphs:
        if para.text.strip():
            style = (para.style.name or "").lower() if para.style is not None else ""
            prefix = "# " if style.startswith("heading") else ""
            parts.append(prefix + para.text.strip())
    for t_index, table in enumerate(document.tables, start=1):
        parts.append(f"[표 {t_index}]")
        for row_index, row in enumerate(table.rows, start=1):
            cells = [c.text.strip().replace("\n", " ") for c in row.cells]
            # [추가] 요구사항의 source_location에 Word 표 위치를 남길 수 있게 한다.
            if any(cells):
                parts.append(f"[표 {t_index}, 행 {row_index}]\t" + "\t".join(cells))
    return "\n".join(parts)


def _read_xlsx(path: Path) -> str:
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    parts: list[str] = []
    for ws in wb.worksheets:
        parts.append(f"[시트: {ws.title}]")
        for row_index, row in enumerate(ws.iter_rows(values_only=True), start=1):
            cells = ["" if v is None else str(v).strip() for v in row]
            if any(cells):
                # [추가] Excel 요구사항의 시트·행 출처를 추적할 수 있게 한다.
                parts.append(f"[행 {row_index}]\t" + "\t".join(cells))
    return "\n".join(parts)


def _read_pptx(path: Path) -> str:
    """화면설계서 형태의 PPT. 슬라이드마다 텍스트 상자와 표를 위->아래, 왼쪽->오른쪽 순서로 읽는다.

    표는 셀을 탭으로 이어 붙인다. 화면설계서의 규칙 표(번호 | 설명)와 버튼 표(A | 동작)가 여기서 나온다.
    그림(목업)은 텍스트로 나오지 않는다. 그림 안의 규칙이 필요해지면 슬라이드 이미지를 LLM 에 같이 넣는 확장이 필요하다.
    """
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    def walk(shapes):
        for shape in shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                yield from walk(shape.shapes)
            else:
                yield shape

    def position(shape):
        return (shape.top or 0, shape.left or 0)

    parts: list[str] = []
    prs = Presentation(str(path))
    for i, slide in enumerate(prs.slides, start=1):
        lines: list[str] = [f"--- slide {i} ---"]
        for shape in sorted(walk(slide.shapes), key=position):
            if getattr(shape, "has_table", False) and shape.has_table:
                lines.append("[표]")
                for row_index, row in enumerate(shape.table.rows, start=1):
                    cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                    if any(cells):
                        # [추가] PPT 표의 행 위치도 source_location 후보로 남긴다.
                        lines.append(f"[표 행 {row_index}]\t" + "\t".join(cells))
            elif getattr(shape, "has_text_frame", False) and shape.has_text_frame:
                text = shape.text_frame.text.strip()
                if text:
                    lines.append(text)
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                lines.append("[노트] " + notes)
        parts.append("\n".join(lines))
    return "\n\n".join(parts)
