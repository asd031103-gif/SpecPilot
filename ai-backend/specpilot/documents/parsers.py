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


_MARKER_TEXT = re.compile(r"^(?:[A-Z]|\d{1,2})$")
_EMU_PER_INCH = 914400
_MARKER_MAX_GAP = 0.12 * _EMU_PER_INCH     # 이보다 멀면 붙이지 않는다 (엉뚱한 글자를 붙이는 것보다 낫다)
_MARKER_MAX_SIZE = 0.3 * _EMU_PER_INCH
# 마커를 감싸는 상자가 이보다 높으면(여러 줄) 배경(팝업 뒤 본문 등)으로 본다. 넓이로 보면 긴 한 줄 입력 칸(4.2x0.16)까지 걸러졌다.
_ENCLOSING_MAX_HEIGHT = 0.4 * _EMU_PER_INCH


def _is_marker(shape) -> bool:
    """색 칠한 작은 도형 안의 기호 한 글자/숫자. 채우기 없는 글상자(목록의 게시물 번호 등)는 마커가 아니다."""
    from pptx.enum.dml import MSO_FILL
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    if shape.shape_type != MSO_SHAPE_TYPE.AUTO_SHAPE or not shape.has_text_frame:
        return False
    if not _MARKER_TEXT.match(shape.text_frame.text.strip()):
        return False
    if (shape.width or 0) > _MARKER_MAX_SIZE or (shape.height or 0) > _MARKER_MAX_SIZE:
        return False
    try:
        return shape.fill.type == MSO_FILL.SOLID
    except Exception:
        return False


def _marker_neighbors(shapes: list) -> dict[int, str]:
    """마커 도형 id -> 가장 가까운 글자 (마커가 아닌 글자 상자 중)."""
    def box(s):
        left, top = s.left or 0, s.top or 0
        return left, top, left + (s.width or 0), top + (s.height or 0)

    texts = [s for s in shapes if getattr(s, "has_text_frame", False) and s.has_text_frame
             and s.text_frame.text.strip() and not _MARKER_TEXT.match(s.text_frame.text.strip())]
    out: dict[int, str] = {}
    for m in (s for s in shapes if _is_marker(s)):
        ml, mt, mr, mb = box(m)
        cx, cy = (ml + mr) / 2, (mt + mb) / 2
        best, best_gap = None, None
        for s in texts:
            sl, st, sr, sb = box(s)
            inside = sl <= cx <= sr and st <= cy <= sb
            if inside and (sb - st) > _ENCLOSING_MAX_HEIGHT:
                continue
            gap = 0.0 if inside else ((max(sl - cx, 0, cx - sr)) ** 2 + (max(st - cy, 0, cy - sb)) ** 2) ** 0.5
            if best_gap is None or gap < best_gap:
                best, best_gap = s, gap
        if best is not None and best_gap <= _MARKER_MAX_GAP:
            out[id(m)] = " ".join(best.text_frame.text.split())[:40]
    return out


def _read_pptx(path: Path) -> str:
    """화면설계서 형태의 PPT. 슬라이드마다 텍스트 상자와 표를 위->아래, 왼쪽->오른쪽 순서로 읽는다.

    표는 셀을 탭으로 이어 붙인다. 화면설계서의 규칙 표(번호 | 설명)와 버튼 표(A | 동작)가 여기서 나온다.
    그림(목업)은 텍스트로 나오지 않는다. 그림 안의 규칙이 필요해지면 슬라이드 이미지를 LLM 에 같이 넣는 확장이 필요하다.

    마커(화면 위에 붙인 'A', '1' 같은 색 칠한 작은 배지)에는 가장 가까운 글자를 붙인다: "A (옆: 공지사항 목록 > 공지사항 상세)".
    글자만 순서대로 늘어놓으면 마커가 어느 요소를 가리키는지 모델이 순서로 짐작하다 틀린다
    (2026-11-12: 브레드크럼 옆의 A 를 다른 슬라이드의 'A = 로그아웃' 으로 읽음).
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
        shapes = list(walk(slide.shapes))
        near = _marker_neighbors(shapes)
        for shape in sorted(shapes, key=position):
            if getattr(shape, "has_table", False) and shape.has_table:
                lines.append("[표]")
                for row_index, row in enumerate(shape.table.rows, start=1):
                    cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                    if any(cells):
                        # [추가] PPT 표의 행 위치도 source_location 후보로 남긴다.
                        lines.append(f"[표 행 {row_index}]\t" + "\t".join(cells))
            elif getattr(shape, "has_text_frame", False) and shape.has_text_frame:
                text = shape.text_frame.text.strip()
                if text and id(shape) in near:
                    lines.append(f"{text} (옆: {near[id(shape)]})")
                elif text:
                    lines.append(text)
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                lines.append("[노트] " + notes)
        parts.append("\n".join(lines))
    return "\n\n".join(parts)
