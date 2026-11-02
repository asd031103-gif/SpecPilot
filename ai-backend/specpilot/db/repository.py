"""DB 읽기/쓰기 함수 모음. API 와 파이프라인은 이 함수들만 쓴다."""
from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from specpilot.db.models import ChecklistItemRow, LLMCallRow, Project, RequirementRow, TestCaseRow, VerificationRow
from specpilot.pipeline.runner import RunResult
from specpilot.schemas import ChecklistItem, Requirement, TestCase, Verification


# ---------------------------------------------------------------- project
def create_project(
    session: Session, owner_id: int, name: str, spec_path: str, code_root: str, scope_paths: list[str] | None = None,
) -> Project:
    project = Project(owner_id=owner_id, name=name, spec_path=spec_path, code_root=code_root, scope_paths=scope_paths or [])
    session.add(project)
    session.commit()
    session.refresh(project)
    return project


def get_project(session: Session, project_id: int) -> Project | None:
    return session.get(Project, project_id)


def list_projects(session: Session, owner_id: int) -> list[Project]:
    return list(
        session.scalars(
            select(Project).where(Project.owner_id == owner_id).order_by(Project.id.desc())
        )
    )


def update_project(session: Session, project_id: int, name: str) -> Project | None:
    project = session.get(Project, project_id)
    if project is None:
        return None
    project.name = name
    session.commit()
    session.refresh(project)
    return project


def delete_project(session: Session, project_id: int) -> None:
    for table in (RequirementRow, ChecklistItemRow, VerificationRow, TestCaseRow, LLMCallRow):
        session.execute(delete(table).where(table.project_id == project_id))
    session.execute(delete(Project).where(Project.id == project_id))
    session.commit()


def set_status(session: Session, project_id: int, status: str, *, progress: dict | None = None, error: str = "") -> None:
    project = session.get(Project, project_id)
    if project is None:
        return
    project.status = status
    if progress is not None:
        project.progress = progress
    project.error = error
    session.commit()


# ---------------------------------------------------------------- result
def save_result(session: Session, project_id: int, result: RunResult) -> None:
    """프로젝트의 결과를 통째로 바꿔 넣는다 (단계 재실행에도 일관성 유지)."""
    for table in (RequirementRow, ChecklistItemRow, VerificationRow, TestCaseRow):
        session.execute(delete(table).where(table.project_id == project_id))

    status_by_req = {s.requirement_id: s.status.value for s in result.requirement_statuses()}
    core = {"id", "feature", "condition", "action", "expected_result", "original_text"}
    for r in result.requirements:
        data = r.model_dump(mode="json")
        session.add(RequirementRow(
            project_id=project_id, req_id=r.id, feature=r.feature, condition=r.condition, action=r.action,
            expected_result=r.expected_result, original_text=r.original_text,
            status=status_by_req.get(r.id, ""), shown_code=result.shown_code.get(r.id, []),
            code_selection=result.code_selection.get(r.id, {}),
            extra={k: v for k, v in data.items() if k not in core},
        ))
    for c in result.checklist:
        session.add(ChecklistItemRow(
            project_id=project_id, item_id=c.id, req_id=c.requirement_id, category=c.category.value,
            description=c.description, keywords=list(c.keywords),
        ))
    for v in result.verifications:
        session.add(VerificationRow(
            project_id=project_id, item_id=v.checklist_item_id, status=v.status.value, reason=v.reason,
            confidence=v.confidence, evidence=[e.model_dump() for e in v.evidence],
            grounding_problems=result.grounding_problems.get(v.checklist_item_id, []),
        ))
    for t in result.test_cases:
        session.add(TestCaseRow(
            project_id=project_id, tc_id=t.id, req_id=t.requirement_id, title=t.title, precondition=t.precondition,
            steps=t.steps, input=t.input, expected=t.expected, note=t.note,
        ))
    for u in result.usage.records:
        if u.from_cache:
            continue   # 응답 재사용: 실제 API 호출이 아니므로 호출 기록에 남기지 않는다
        session.add(LLMCallRow(
            project_id=project_id, stage=u.stage, model=u.model, requirement_id=u.requirement_id, input_tokens=u.input_tokens,
            output_tokens=u.output_tokens, cache_read_tokens=u.cache_read_tokens,
            cache_write_tokens=u.cache_write_tokens, cost_usd=u.cost_usd,
        ))
    session.commit()


def load_result(session: Session, project_id: int) -> RunResult:
    """DB -> RunResult (단계 재실행이나 API 응답에 사용)."""
    result = RunResult()
    for row in session.scalars(select(RequirementRow).where(RequirementRow.project_id == project_id).order_by(RequirementRow.id)):
        result.requirements.append(Requirement(
            id=row.req_id, feature=row.feature, condition=row.condition, action=row.action,
            expected_result=row.expected_result, original_text=row.original_text, **(row.extra or {}),
        ))
        result.shown_code[row.req_id] = row.shown_code or []
        if row.code_selection:
            result.code_selection[row.req_id] = row.code_selection
    for row in session.scalars(select(ChecklistItemRow).where(ChecklistItemRow.project_id == project_id).order_by(ChecklistItemRow.id)):
        result.checklist.append(ChecklistItem(
            id=row.item_id, requirement_id=row.req_id, category=row.category, description=row.description, keywords=row.keywords or [],
        ))
    for row in session.scalars(select(VerificationRow).where(VerificationRow.project_id == project_id).order_by(VerificationRow.id)):
        result.verifications.append(Verification(
            checklist_item_id=row.item_id, status=row.status, evidence=row.evidence or [], reason=row.reason, confidence=row.confidence,
        ))
        if row.grounding_problems:
            result.grounding_problems[row.item_id] = row.grounding_problems
    for row in session.scalars(select(TestCaseRow).where(TestCaseRow.project_id == project_id).order_by(TestCaseRow.id)):
        result.test_cases.append(TestCase(
            id=row.tc_id, requirement_id=row.req_id, title=row.title, precondition=row.precondition,
            steps=row.steps, input=row.input, expected=row.expected, note=row.note,
        ))
    return result


def result_counts(session: Session, project_id: int) -> dict:
    """단계별 결과가 몇 개 있는지. 화면이 어느 탭을 채우고 어느 버튼을 열지 정하는 데 쓴다."""
    def _count(table) -> int:
        return session.scalar(select(func.count()).select_from(table).where(table.project_id == project_id)) or 0

    return {
        "requirements": _count(RequirementRow),
        "checklist": _count(ChecklistItemRow),
        "verifications": _count(VerificationRow),
        "test_cases": _count(TestCaseRow),
    }


# LLM 호출 단계(config.STAGE_CONFIG) -> 화면의 4단계. 코드 요약·화면 고르기는 판정 단계를 돌릴 때 함께 부른다.
PIPELINE_STEP_OF = {
    "extract_requirements": "extract",
    "make_checklist": "checklist",
    "summarize_components": "verify",
    "summarize_screens": "verify",
    "select_screens": "verify",
    "select_components": "verify",
    "verify": "verify",
    "gen_tests": "tests",
}


def usage_summary(session: Session, project_id: int) -> dict:
    rows = list(session.scalars(select(LLMCallRow).where(LLMCallRow.project_id == project_id)))
    by_step: dict[str, dict] = {}
    for r in rows:
        step = by_step.setdefault(PIPELINE_STEP_OF.get(r.stage, r.stage), {"calls": 0, "cost_usd": 0.0})
        step["calls"] += 1
        step["cost_usd"] += r.cost_usd
    for step in by_step.values():
        step["cost_usd"] = round(step["cost_usd"], 4)
    return {
        "by_step": by_step,
        "calls": len(rows),
        "input_tokens": sum(r.input_tokens for r in rows),
        "output_tokens": sum(r.output_tokens for r in rows),
        "cache_read_tokens": sum(r.cache_read_tokens for r in rows),
        "total_cost_usd": round(sum(r.cost_usd for r in rows), 4),
    }
