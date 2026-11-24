"""유빈 담당: 1단계 문서 입력·요구사항 구조화·JSON 저장 테스트."""

from __future__ import annotations

import json
from pathlib import Path

import fitz
import openpyxl
import pytest
from docx import Document
from fastapi.testclient import TestClient
from pptx import Presentation

from specpilot.documents.parsers import _require_meaningful_text, read_document
from specpilot.export.json_exporter import export_json_files
from specpilot.pipeline.runner import STAGE1_STAGES, run_pipeline
from specpilot.requirements.extractor import extract_requirements, split_document


def test_docx_parser_keeps_table_row_location(tmp_path: Path):
    document = Document()
    document.add_heading("2. 로그인", level=1)
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "번호"
    table.cell(0, 1).text = "요구사항"
    table.cell(1, 0).text = "1"
    table.cell(1, 1).text = "비밀번호를 5회 틀리면 계정을 잠근다."
    path = tmp_path / "requirement.docx"
    document.save(path)

    text = read_document(path)
    assert "# 2. 로그인" in text
    assert "[표 1, 행 2]\t1\t비밀번호를 5회" in text


def test_xlsx_parser_keeps_sheet_and_row_location(tmp_path: Path):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "회원"
    sheet.append(["ID", "요구사항"])
    sheet.append(["REQ-001", "회원가입 시 이메일을 검증한다."])
    path = tmp_path / "requirements.xlsx"
    workbook.save(path)

    text = read_document(path)
    assert "[시트: 회원]" in text
    assert "[행 2]\tREQ-001\t회원가입 시 이메일을 검증한다." in text


def test_pdf_parser_keeps_page_location(tmp_path: Path):
    path = tmp_path / "notice.pdf"
    pdf = fitz.open()
    page = pdf.new_page()
    # 기본 PDF 글꼴은 한글 글리프를 보장하지 않으므로, 페이지 표식·본문 보존만 영문으로 확인한다.
    page.insert_text((72, 72), "Notice title must be at most 50 characters.")
    pdf.save(path)
    pdf.close()

    text = read_document(path)
    assert text.startswith("--- page 1 ---")
    assert "Notice title" in text


def test_pptx_parser_keeps_slide_location(tmp_path: Path):
    presentation = Presentation()
    presentation.slides.add_slide(presentation.slide_layouts[1]).shapes.title.text = "로그인 화면"
    path = tmp_path / "screen_design.pptx"
    presentation.save(path)

    text = read_document(path)
    assert "--- slide 1 ---" in text
    assert "로그인 화면" in text


def test_parser_blocks_empty_scan_like_pdf_text():
    with pytest.raises(ValueError, match="OCR"):
        _require_meaningful_text(Path("scan.pdf"), "--- page 1 ---\n--- page 2 ---")


def test_long_excel_section_is_split_with_sheet_marker():
    text = "[시트: 공지]\n" + "[행 2]\t공지 등록 규칙\n" * 300
    parts = split_document(text, max_chars=400)

    assert len(parts) > 1
    assert all(part.startswith("[시트: 공지]") for part in parts)


def test_extractor_keeps_uploaded_filename_and_page(fake_llm):
    text = "--- page 12 ---\n- REQ-001: 사용자는 아이디와 비밀번호로 로그인한다."
    requirements, _ = extract_requirements(text, source_document="요구사항서.docx")

    assert requirements[0].source_document == "요구사항서.docx"
    assert requirements[0].source_location == "p.12"
    assert "[원본 문서: spec.docx]" in fake_llm.calls[0]["text"]   # 요청에는 고정 이름, 결과에는 실제 파일명


def test_a_signup_password_rule_is_structured_without_losing_values(fake_llm):
    text = "--- page 3 ---\n비밀번호는 8자 이상이며 영문, 숫자, 특수문자를 포함해야 한다."
    requirements, _ = extract_requirements(text, source_document="한성대 specpilot 기획서.pdf")

    requirement = requirements[0]
    assert requirement.source_location == "p.3"
    assert any("8자 이상" in rule for rule in requirement.business_rules)
    assert any("영문, 숫자, 특수문자" in rule for rule in requirement.business_rules)
    assert "오류 메시지" in requirement.exception_cases[0]


def test_a_login_error_message_is_structured_without_invention(fake_llm):
    text = "--- page 1 ---\n이메일 형식이 올바르지 않습니다."
    requirements, _ = extract_requirements(text, source_document="한성대 specpilot 기획서.pdf")

    requirement = requirements[0]
    assert requirement.source_location == "p.1"
    assert requirement.original_text == "이메일 형식이 올바르지 않습니다."
    assert "오류 메시지" in requirement.exception_cases[0]


def test_a_notice_rules_flow_to_json_with_fake_llm(fake_llm, tmp_path: Path):
    """A p.9의 제목·날짜·첨부파일 제한이 1단계 JSON까지 남는지 확인한다."""
    text = """--- page 9 ---
제목은 최대 50자까지 입력할 수 있다.
종료 날짜는 시작 날짜보다 빠를 수 없다.
첨부파일은 1개, 50MB 이하만 등록할 수 있다.
본문은 최대 2,000자까지 입력할 수 있다.
"""
    result = run_pipeline(
        text,
        stages=STAGE1_STAGES,
        source_document="한성대 specpilot 기획서.pdf",
        parallel=1,
    )
    files = export_json_files(result, tmp_path)

    requirements = json.loads(files["requirements"].read_text(encoding="utf-8"))["requirements"]
    checklist = json.loads(files["checklist"].read_text(encoding="utf-8"))["checklist"]
    all_rules = " ".join(rule for requirement in requirements for rule in requirement["business_rules"])
    all_errors = " ".join(item["description"] for item in checklist if item["category"] == "ERROR")

    assert len(requirements) == 4
    assert "50자" in all_rules
    assert "50MB" in all_rules
    assert "2,000자" in all_rules
    assert "종료 날짜" in all_rules
    assert "오류 메시지" in all_errors
    assert all(requirement["source_location"] == "p.9" for requirement in requirements)


def test_japanese_original_and_korean_translation_fields_are_kept():
    """C p.2 §4.1의 일본어 원문·한국어 번역 권장 구조를 확인한다."""
    from specpilot.schemas import Requirement

    requirement = Requirement(
        id="LOGIN-001",
        feature="계정 잠금",
        condition="5회 실패 시",
        action="계정을 잠근다",
        business_rules=["실패 횟수는 5회이다"],
        expected_result="로그인을 차단한다",
        exception_cases=["잠금 안내 메시지를 표시한다"],
        requirement_type="business_rule",
        original_text="パスワードを5回間違えるとアカウントをロックする。",
        original_language="ja",
        translated_text="비밀번호를 5회 틀리면 계정을 잠금 처리한다.",
        source_document="ログイン要件書.docx",
        source_location="p.3",
    )

    assert requirement.original_language == "ja"
    assert "パスワードを5回" in requirement.original_text
    assert "5회" in requirement.translated_text


def test_api_accepts_only_document_without_code_zip(fake_llm, tmp_path, monkeypatch):
    """C p.3 기준: 1단계 API는 기획서만 받아 분석할 수 있어야 한다."""
    import specpilot.api.main as api

    monkeypatch.setattr(api, "DATA_DIR", tmp_path)   # 실제 data/output 에 가짜 결과를 남기지 않는다
    client = TestClient(api.app)
    response = client.post(
        "/analyze/requirements",
        files={
            "spec": (
                "requirement.md",
                "--- page 1 ---\n- REQ-001: 사용자는 로그인할 수 있다.".encode("utf-8"),
                "text/markdown",
            )
        },
    )

    assert response.status_code == 200
    assert response.json()["source_document"] == "requirement.md"
    assert len(response.json()["requirements"]) == 1


def test_llm_facing_requirement_schema_stays_flat():
    """API 가 'Schema is too complex' 로 거부한 적이 있다. LLM 출력 스키마는 중첩 객체·선택 필드가 없어야 한다."""
    from specpilot.schemas import RequirementDraft, RequirementDraftList, draft_to_requirement

    schema = RequirementDraftList.model_json_schema()
    assert set(schema["$defs"]) == {"RequirementDraft"}
    draft_schema = schema["$defs"]["RequirementDraft"]
    assert set(draft_schema["required"]) == set(draft_schema["properties"])          # 전부 필수
    for prop in draft_schema["properties"].values():
        assert prop["type"] in {"string", "array"}                                    # 중첩 객체 없음
        if prop["type"] == "array":
            assert prop["items"] == {"type": "string"}

    draft = RequirementDraft(
        id="LOGIN-001-2", feature="이메일 검증", condition="입력 시", action="형식 검사", business_rules=["이메일 형식"],
        expected_result="오류 표시", exception_cases=["형식 오류 메시지"], requirement_type="UI", original_language="KO",
        original_text="원문", translated_text="", source_location="slide 2", screen=" 로그인 ",
        uncertainty_status="needs_review", uncertainty_reason="문구 미정", clarification_questions=["메시지 확정?"],
    )
    req = draft_to_requirement(draft, "spec.pptx")
    assert req.screen == "로그인"
    assert req.requirement_type.value == "ui" and req.original_language == "ko"
    assert req.uncertainty.status.value == "NEEDS_REVIEW" and req.source_document == "spec.pptx"
