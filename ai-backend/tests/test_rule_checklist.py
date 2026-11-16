"""체크리스트를 프로그램으로 만드는 기본 방식(CHECKLIST_MODE=rule) 테스트. LLM 호출 없음."""
import json

from specpilot.pipeline.runner import run_pipeline
from specpilot.documents.parsers import read_document
from specpilot.requirements.rule_checklist import build, make_rule_checklist
from specpilot.schemas import Requirement


def _req(rid="REQ-001", rules=(), excs=(), original="원문"):
    return Requirement(id=rid, feature="기능", condition="조건", action="저장 버튼을 누르면 저장한다",
                       business_rules=list(rules), expected_result="저장된다", exception_cases=list(excs),
                       original_text=original, translated_text=original, source_location="p.1")


def test_one_logic_per_rule_and_one_error_per_exception():
    items, _ = make_rule_checklist([_req(rules=["가입일 형식은 YYYY/MM/DD이다", "가입일은 수정할 수 없다"],
                                         excs=["저장에 실패하면 실패 문구를 표시한다"])])
    assert [i.category for i in items] == ["API", "LOGIC", "LOGIC", "ERROR"]
    assert [i.id for i in items] == ["REQ-001-C1", "REQ-001-C2", "REQ-001-C3", "REQ-001-C4"]
    assert all(i.keywords == [] for i in items)


def test_rule_already_covered_by_error_is_dropped():
    items, log = make_rule_checklist([_req(rules=["비밀번호는 8자리 이상이어야 한다"],
                                           excs=["8자리 미만이면 '8자리 이상 입력해 주세요' 메시지를 표시한다"])])
    assert [i.category for i in items] == ["API", "ERROR"]
    assert log["dropped"][0]["dropped"] == "비밀번호는 8자리 이상이어야 한다"


def test_opposite_cases_are_kept():
    items, _ = make_rule_checklist([_req(excs=["비밀번호가 일치하면 다음 화면으로 이동한다",
                                               "비밀번호가 일치하지 않으면 오류 문구를 표시한다"])])
    assert [i.category for i in items] == ["API", "ERROR", "ERROR"]


def test_same_as_experiment_on_real_requirements(thinktree):
    """Requirement 로 바꿔 넣어도 실험 때(result.json 그대로)와 같은 체크리스트가 나온다."""
    _, _, result_json = thinktree
    data = json.loads(result_json.read_text(encoding="utf-8"))
    expected, _ = build(data)
    items, _ = make_rule_checklist([Requirement(**r) for r in data["requirements"]])
    assert [(i.id, i.category, i.description) for i in items] == [(c["id"], c["category"], c["description"]) for c in expected]


def test_pipeline_makes_checklist_without_llm(fake_llm, stage1_spec):
    result = run_pipeline(read_document(stage1_spec), None, stages=("extract", "checklist"), parallel=1)
    assert result.checklist
    assert all(result.items_of(r.id) for r in result.requirements)        # 요구사항마다 항목이 있다
    assert not [r for r in result.usage.records if r.stage == "make_checklist"]
