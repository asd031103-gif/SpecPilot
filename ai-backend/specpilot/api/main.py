"""FastAPI 서버. 화면(React)이 이 API 만 호출한다. 엔드포인트 명세는 docs/api.md.

실행: uvicorn specpilot.api.main:app --reload   (ai-backend/ 폴더에서)
"""
from __future__ import annotations

import logging
import shutil
import tempfile
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel

from specpilot.api.auth import get_current_user_id
from specpilot.api.codemap_view import describe_selection, project_codemap, try_load_codemap
from specpilot.code.loader import load_repo
from specpilot.config import CORS_ORIGINS, DATA_DIR, DEFAULT_PARALLEL
from specpilot.db import repository as repo
from specpilot.db.session import get_session, init_db
from specpilot.documents.parsers import SUPPORTED, read_document
from specpilot.export.excel import export_bytes
from specpilot.export.json_exporter import export_json_files
from specpilot.pipeline.runner import ALL_STAGES, STAGE1_STAGES, run_pipeline

log = logging.getLogger(__name__)

NOT_VERIFIED = "미판정"

@asynccontextmanager
async def _lifespan(_: FastAPI):
    init_db()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title="SpecPilot API", version="0.1.0", lifespan=_lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------- models
class RunRequest(BaseModel):
    stages: list[str] = list(ALL_STAGES)
    scope_paths: list[str] | None = None
    parallel: int = DEFAULT_PARALLEL      # 동시에 처리할 요구사항 수


# ---------------------------------------------------------------- helpers
def _project_or_404(session, project_id: int, owner_id: int):
    project = repo.get_project(session, project_id)
    if project is None or project.owner_id != owner_id:
        raise HTTPException(404, "프로젝트가 없습니다")
    return project


def _project_view(project, session) -> dict:
    return {
        "id": project.id,
        "name": project.name,
        "status": project.status,
        "progress": project.progress,
        "error": project.error,
        "scope_paths": project.scope_paths,
        "created_at": project.created_at.isoformat(),
        "usage": repo.usage_summary(session, project.id),
        "counts": repo.result_counts(session, project.id),
    }


def _run_project(project_id: int, stages: list[str], scope_paths: list[str] | None, parallel: int = DEFAULT_PARALLEL) -> None:
    """백그라운드 작업. 자기 DB 세션을 따로 연다."""
    session = get_session()
    try:
        project = repo.get_project(session, project_id)
        if project is None:
            return
        scope = scope_paths if scope_paths is not None else (project.scope_paths or [])
        existing = repo.load_result(session, project_id)
        spec_text = read_document(project.spec_path) if "extract" in stages else None

        def progress(stage: str, done: int, total: int, message: str) -> None:
            repo.set_status(session, project_id, "running", progress={"stage": stage, "done": done, "total": total, "message": message})

        def stage_done(stage: str, partial) -> None:
            # 단계마다 저장해서 화면이 끝난 단계의 결과부터 보여 준다.
            # 호출 기록은 저장할 때마다 추가되므로, 저장한 기록은 비워 두 번 들어가지 않게 한다.
            repo.save_result(session, project_id, partial)
            partial.usage.records.clear()

        repo.set_status(session, project_id, "running", progress={"stage": stages[0], "done": 0, "total": 0, "message": "시작"})
        result = run_pipeline(
            spec_text,
            project.code_root,
            stages=tuple(stages),
            scope_paths=scope,
            existing=existing,
            progress=progress,
            parallel=parallel,
            source_document=Path(project.spec_path).name,
            on_stage_done=stage_done,
        )
        repo.save_result(session, project_id, result)
        repo.set_status(session, project_id, "done", progress={"stage": "done", "done": 1, "total": 1, "message": "완료"})
    except Exception as err:  # noqa: BLE001 - 어떤 에러든 화면에 보여줘야 한다
        log.exception("파이프라인 실패 (project %s)", project_id)
        repo.set_status(session, project_id, "error", error=f"{type(err).__name__}: {err}")
    finally:
        session.close()


# ---------------------------------------------------------------- endpoints
@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/analyze/requirements")
async def analyze_requirements_document(
    spec: UploadFile = File(..., description="기획서·요구사항서 (pdf/docx/xlsx/pptx/md/txt)"),
    parallel: int = DEFAULT_PARALLEL,
) -> dict:
    """유빈 담당 1단계 전용 API.

    기존 /projects 및 전체 파이프라인 API는 건드리지 않는다. 코드 ZIP 없이 문서만
    분석해 requirements.json·checklist.json을 생성하고, 다음 담당 단계의 입력으로 넘긴다.
    """
    filename = spec.filename or "입력 문서"
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED:
        raise HTTPException(400, f"지원하지 않는 문서 형식: {suffix} (지원: {sorted(SUPPORTED)})")
    if parallel < 1:
        raise HTTPException(400, "parallel은 1 이상이어야 합니다.")

    try:
        with tempfile.TemporaryDirectory(prefix="specpilot-") as temp_dir:
            document_path = Path(temp_dir) / f"document{suffix}"
            document_path.write_bytes(await spec.read())
            document_text = read_document(document_path)
        result = run_pipeline(
            document_text,
            stages=STAGE1_STAGES,
            source_document=filename,
            parallel=parallel,
        )
        files = export_json_files(result, DATA_DIR / "output")
    except (ValueError, FileNotFoundError) as error:
        raise HTTPException(400, str(error)) from error

    return {
        "source_document": filename,
        "requirements": [item.model_dump(mode="json") for item in result.requirements],
        "checklist": [item.model_dump(mode="json") for item in result.checklist],
        "output_files": {name: str(path) for name, path in files.items()},
    }


@app.post("/projects", status_code=201)
async def create_project(
    name: str = Form(...),
    spec: UploadFile = File(..., description="기획서 (md/txt/pdf/docx/xlsx)"),
    code_zip: UploadFile | None = File(None, description="소스코드 zip"),
    code_path: str | None = Form(None, description="서버에 이미 있는 코드 폴더 경로 (zip 대신)"),
    scope_paths: str | None = Form(None, description="쉼표로 구분한 코드 범위. 예: src/main/java/com/x/member"),
    current_user_id: int = Depends(get_current_user_id),
) -> dict:
    suffix = Path(spec.filename or "").suffix.lower()
    if suffix not in SUPPORTED:
        raise HTTPException(400, f"지원하지 않는 기획서 형식: {suffix}")
    if code_zip is None and not code_path:
        raise HTTPException(400, "code_zip 또는 code_path 중 하나는 필요합니다")

    session = get_session()
    try:
        project = repo.create_project(session, owner_id=current_user_id, name=name, spec_path="", code_root="",
                                      scope_paths=[s.strip() for s in (scope_paths or "").split(",") if s.strip()])
        project_dir = DATA_DIR / "projects" / str(project.id)
        project_dir.mkdir(parents=True, exist_ok=True)

        spec_path = project_dir / f"spec{suffix}"
        spec_path.write_bytes(await spec.read())

        if code_zip is not None:
            zip_path = project_dir / "code.zip"
            zip_path.write_bytes(await code_zip.read())
            code_root = project_dir / "code"
            shutil.rmtree(code_root, ignore_errors=True)
            with zipfile.ZipFile(zip_path) as zf:
                zf.extractall(code_root)
            code_root_str = str(code_root)
        else:
            if not Path(code_path).exists():  # type: ignore[arg-type]
                raise HTTPException(400, f"코드 경로가 없습니다: {code_path}")
            code_root_str = str(Path(code_path).resolve())  # type: ignore[arg-type]

        project.spec_path = str(spec_path)
        project.code_root = code_root_str
        session.commit()
        return _project_view(project, session)
    finally:
        session.close()


@app.get("/projects")
def list_projects(current_user_id: int = Depends(get_current_user_id)) -> list[dict]:
    session = get_session()
    try:
        return [_project_view(p, session) for p in repo.list_projects(session, current_user_id)]
    finally:
        session.close()


@app.get("/projects/{project_id}")
def get_project(project_id: int, current_user_id: int = Depends(get_current_user_id)) -> dict:
    session = get_session()
    try:
        return _project_view(_project_or_404(session, project_id, current_user_id), session)
    finally:
        session.close()


@app.patch("/projects/{project_id}")
def rename_project(project_id: int, name: str = Form(...), current_user_id: int = Depends(get_current_user_id)) -> dict:
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        repo.update_project(session, project.id, name)
        return _project_view(project, session)
    finally:
        session.close()


@app.delete("/projects/{project_id}", status_code=204)
def remove_project(project_id: int, current_user_id: int = Depends(get_current_user_id)) -> None:
    session = get_session()
    try:
        _project_or_404(session, project_id, current_user_id)
        repo.delete_project(session, project_id)
    finally:
        session.close()


@app.post("/projects/{project_id}/run", status_code=202)
def run_project(project_id: int, body: RunRequest, background: BackgroundTasks, current_user_id: int = Depends(get_current_user_id)) -> dict:
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        if project.status == "running":
            raise HTTPException(409, "이미 실행 중입니다")
        bad = [s for s in body.stages if s not in ALL_STAGES]
        if bad:
            raise HTTPException(400, f"알 수 없는 단계: {bad} (가능: {list(ALL_STAGES)})")
        # 탭마다 단계를 따로 돌리므로, 앞 단계 결과가 없으면 백그라운드에서 실패하기 전에 여기서 알려 준다
        counts = repo.result_counts(session, project_id)
        if "extract" not in body.stages and "checklist" in body.stages and not counts["requirements"]:
            raise HTTPException(400, "요구사항이 없습니다. 요구사항 분석을 먼저 실행하세요")
        if "checklist" not in body.stages and {"verify", "tests"} & set(body.stages) and not counts["checklist"]:
            raise HTTPException(400, "요구사항 분석(체크리스트)이 아직 없습니다. 요구사항 분석을 먼저 실행하세요")
        repo.set_status(session, project_id, "running", progress={"stage": body.stages[0], "done": 0, "total": 0, "message": "대기"})
    finally:
        session.close()
    background.add_task(_run_project, project_id, body.stages, body.scope_paths, body.parallel)
    return {"id": project_id, "status": "running", "stages": body.stages}


@app.get("/projects/{project_id}/requirements")
def list_requirements(project_id: int, current_user_id: int = Depends(get_current_user_id)) -> dict:
    """요구사항 단위 구현 현황 (Traceability 화면용)."""
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        result = repo.load_result(session, project_id)
        statuses = {s.requirement_id: s for s in result.requirement_statuses()}
        # 판정 때 고른 화면·코드에 이름을 붙이려고 코드 지도를 읽는다 (LLM 없음). 고른 기록이 없으면 건너뛴다.
        cm = try_load_codemap(project.code_root, project.scope_paths or None) if result.code_selection else None
        by_item = {v.checklist_item_id: v for v in result.verifications}
        rows = []
        for r in result.requirements:
            s = statuses[r.id]
            rows.append({
                **r.model_dump(),
                "status": s.status.value if s.item_count else NOT_VERIFIED,   # 판정을 안 돌린 요구사항
                "counts": s.counts,
                "checklist": [
                    {**it.model_dump(mode="json"),
                     "verification": by_item[it.id].model_dump(mode="json") if it.id in by_item else None}
                    for it in result.items_of(r.id)
                ],
                "code_selection": describe_selection(cm, result.code_selection.get(r.id)),
            })
        summary = {"total": len(rows)}
        for row in rows:
            summary[row["status"]] = summary.get(row["status"], 0) + 1
        return {"summary": summary, "requirements": rows}
    finally:
        session.close()


@app.get("/projects/{project_id}/requirements/{req_id}/evidence")
def evidence_snippets(project_id: int, req_id: str, context: int = 3, current_user_id: int = Depends(get_current_user_id)) -> list[dict]:
    """근거 위치의 실제 코드 조각 (앞뒤 context 줄 포함)."""
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        result = repo.load_result(session, project_id)
        files = {f.path: f for f in load_repo(project.code_root)}
        out = []
        for v in result.verifications_of(req_id):
            for e in v.evidence:
                f = files.get(e.file)
                if f is None:
                    continue
                start = max(1, e.start_line - context)
                end = min(f.line_count, e.end_line + context)
                out.append({
                    "checklist_item_id": v.checklist_item_id,
                    "file": e.file, "start_line": e.start_line, "end_line": e.end_line, "note": e.note,
                    "snippet_start": start,
                    "snippet": [{"line": n, "text": f.lines[n - 1], "highlight": e.start_line <= n <= e.end_line} for n in range(start, end + 1)],
                })
        return out
    finally:
        session.close()


@app.get("/projects/{project_id}/codemap")
def get_codemap(project_id: int, current_user_id: int = Depends(get_current_user_id)) -> dict:
    """코드 분석 탭: 라우트 → 화면 → 컴포넌트 → 의존 코드 트리. LLM 을 부르지 않는다.

    판정을 돌린 뒤라면 저장된 화면·컴포넌트 요약이 함께 온다. 지원하지 않는 프로젝트면 supported=false 와 이유.
    """
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        if not project.code_root or not Path(project.code_root).exists():
            raise HTTPException(404, "업로드된 코드가 없습니다")
        return project_codemap(project.code_root, project.scope_paths or None)
    finally:
        session.close()


MAX_SOURCE_LINES = 400


@app.get("/projects/{project_id}/source")
def get_source(project_id: int, file: str, start: int = 1, end: int | None = None,
               current_user_id: int = Depends(get_current_user_id)) -> dict:
    """코드 지도 노드의 원문. 업로드된 코드 파일(load_repo 가 읽는 파일)만 열 수 있다."""
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        code = next((f for f in load_repo(project.code_root) if f.path == file), None)
        if code is None:
            raise HTTPException(404, "파일이 없습니다")
        start = max(1, start)
        end = min(code.line_count, end or code.line_count, start + MAX_SOURCE_LINES - 1)
        return {
            "file": file, "start_line": start, "end_line": end, "total_lines": code.line_count,
            "lines": [{"line": n, "text": code.lines[n - 1]} for n in range(start, end + 1)],
        }
    finally:
        session.close()


@app.get("/projects/{project_id}/test-cases")
def list_test_cases(project_id: int, current_user_id: int = Depends(get_current_user_id)) -> list[dict]:
    session = get_session()
    try:
        _project_or_404(session, project_id, current_user_id)
        return [t.model_dump() for t in repo.load_result(session, project_id).test_cases]
    finally:
        session.close()


@app.get("/projects/{project_id}/export/test-spec.xlsx")
def export_test_spec(project_id: int, current_user_id: int = Depends(get_current_user_id)) -> Response:
    session = get_session()
    try:
        _project_or_404(session, project_id, current_user_id)
        data = export_bytes(repo.load_result(session, project_id))
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="specpilot_project_{project_id}.xlsx"'},
        )
    finally:
        session.close()
