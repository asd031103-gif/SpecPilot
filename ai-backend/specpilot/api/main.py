"""FastAPI 서버. 화면(React)이 이 API 만 호출한다. 엔드포인트 명세는 docs/api.md.

실행: uvicorn specpilot.api.main:app --reload   (ai-backend/ 폴더에서)
"""
from __future__ import annotations

import contextlib
import copy
import logging
import shutil
import threading
import time
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel

from specpilot.api.auth import get_current_user_id
from specpilot.api.codemap_view import describe_selection, project_codemap, try_load_codemap
from specpilot.code import versions
from specpilot.code.loader import load_repo
from specpilot.codemap.build import UnsupportedProjectError
from specpilot.config import CORS_ORIGINS, DATA_DIR, DEFAULT_PARALLEL
from specpilot.db import repository as repo
from specpilot.db.session import get_session, init_db
from specpilot.documents.parsers import SUPPORTED, read_document
from specpilot.export.excel import export_bytes
from specpilot.export.json_exporter import export_json_files
from specpilot.llm import batching
from specpilot.llm.client import LLMError
from specpilot.pipeline import spec_update
from specpilot.pipeline.runner import ALL_STAGES, STAGE1_STAGES, refresh_codemap_summaries, run_pipeline, verify_one
from specpilot.verification.fix import suggest_fix

log = logging.getLogger(__name__)

NOT_VERIFIED = "미판정"

@asynccontextmanager
async def _lifespan(_: FastAPI):
    init_db()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    session = get_session()
    try:
        if n := repo.mark_interrupted(session):   # 서버가 꺼질 때 돌던 분석은 멈췄다
            log.warning("서버 시작: 멈춘 분석 %d개를 오류로 표시", n)
    finally:
        session.close()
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
    batch: bool = False                   # 반값 분석 (Message Batches API, 단가 50%, 단계마다 보통 수 분~1시간)


class VerifyManyRequest(BaseModel):
    ids: list[str]
    batch: bool = True                    # 반값 분석. False 면 바로 판정 (검증 결과 탭의 [남은 N개 판정])


class SpecApplyRequest(BaseModel):
    batch: bool = False                   # 반값 분석
    parallel: int = DEFAULT_PARALLEL


class FileEdit(BaseModel):
    file: str        # 코드 폴더 기준 경로 (/source 의 file 과 같다)
    content: str     # 파일 전체 내용


class SaveFilesRequest(BaseModel):
    files: list[FileEdit]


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


class _Progress:
    """실행 중 진행 상태를 프로젝트에 적는다. 반값 분석은 배치 대기 스레드에서도 부르므로 잠그고, 쓸 때마다 세션을 새로 연다."""

    def __init__(self, project_id: int, run: dict):
        self.project_id = project_id
        self.state: dict = {"run": run}
        self.lock = threading.Lock()
        self.last_write = 0.0

    def _write(self, force: bool = True) -> None:
        if not force and time.monotonic() - self.last_write < 1.0:
            return   # 배치 상태는 자주 바뀌므로 1초에 한 번만
        self.last_write = time.monotonic()
        s = get_session()
        try:
            repo.set_status(s, self.project_id, "running", progress=dict(self.state))
        finally:
            s.close()

    def stage(self, stage: str, done: int, total: int, message: str) -> None:
        with self.lock:
            self.state.update(stage=stage, done=done, total=total, message=message)
            self._write()

    def batch(self, st: batching.BatchStatus) -> None:
        with self.lock:
            self.state["batch"] = {"round": st.round, "waiting": st.waiting, "stages": st.stages,
                                   "since": st.since, "reused": st.reused}
            self._write(force=st.waiting == 0)


def _run_project(project_id: int, stages: list[str], scope_paths: list[str] | None, parallel: int = DEFAULT_PARALLEL,
                 batch: bool = False) -> None:
    """백그라운드 작업. 자기 DB 세션을 따로 연다."""
    session = get_session()
    try:
        project = repo.get_project(session, project_id)
        if project is None:
            return
        scope = scope_paths if scope_paths is not None else (project.scope_paths or [])
        existing = repo.load_result(session, project_id)
        spec_text = read_document(project.spec_path) if "extract" in stages else None
        tracker = _Progress(project_id, {"stages": stages, "batch": batch})

        def progress(stage: str, done: int, total: int, message: str) -> None:
            tracker.stage(stage, done, total, message)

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
            batch=batch,
            batch_store=repo.DbBatchStore(get_session, project_id) if batch else None,
            on_batch_status=tracker.batch if batch else None,
        )
        repo.save_result(session, project_id, result)
        if "verify" in stages:
            repo.clear_stale(session, project_id)   # 모든 요구사항을 지금 코드로 다시 판정했다
        repo.set_status(session, project_id, "done", progress={"stage": "done", "done": 1, "total": 1, "message": "완료"})
    except Exception as err:  # noqa: BLE001 - 어떤 에러든 화면에 보여줘야 한다
        log.exception("파이프라인 실패 (project %s)", project_id)
        repo.set_status(session, project_id, "error", error=f"{type(err).__name__}: {err}")
    finally:
        session.close()


def _requirement_rows(project, result, only: str | None = None) -> list[dict]:
    """요구사항 화면용 행 (/requirements). only 를 주면 그 요구사항 하나만."""
    statuses = {s.requirement_id: s for s in result.requirement_statuses()}
    # 판정 때 고른 화면·코드에 이름을 붙이려고 코드 지도를 읽는다 (LLM 없음). 고른 기록이 없으면 건너뛴다.
    cm = try_load_codemap(project.code_root, project.scope_paths or None) if result.code_selection else None
    by_item = {v.checklist_item_id: v for v in result.verifications}
    rows = []
    for r in result.requirements:
        if only is not None and r.id != only:
            continue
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
    return rows


def _usage_view(usages) -> dict:
    """화면에 보여 줄 호출 요약: 모델(마지막 호출), 호출 수, 걸린 시간 합, 비용 합."""
    real = [u for u in usages if not u.from_cache]
    return {
        "model": real[-1].model if real else "",
        "calls": len(real),
        "seconds": round(sum(u.seconds for u in real), 1),
        "cost_usd": round(sum(u.cost_usd for u in real), 4),
    }


def _not_running(project) -> None:
    if project.status == "running":
        raise HTTPException(409, "분석이 실행 중이에요. 끝난 뒤 다시 해 주세요")


def _managed_code_dir(project) -> Path:
    """zip 으로 올려 서버가 관리하는 코드 폴더. 서버 경로(code_path)로 만든 프로젝트는 그 폴더를 고치지 않는다."""
    code = DATA_DIR / "projects" / str(project.id) / "code"
    if not project.code_root or Path(project.code_root).resolve() != code.resolve():
        raise HTTPException(400, "서버 경로로 만든 프로젝트는 코드를 바꿀 수 없어요. 코드 zip 으로 만든 프로젝트만 돼요")
    return code


def _version_dir(project, version: int) -> Path:
    return DATA_DIR / "projects" / str(project.id) / "versions" / f"v{version}"


def _new_code_version(session, project, *, source: str, changes: list[dict], apply) -> dict:
    """새 코드 버전을 만든다: 지금 코드를 이전 버전으로 보관 → apply() 로 코드를 바꿈 → 영향받는 요구사항 기록 → 새 버전 보관."""
    code = Path(project.code_root)
    scope = project.scope_paths or None
    versions.snapshot(code, _version_dir(project, repo.current_code_version(session, project.id)))
    nodes_before = versions.code_nodes(code, scope)
    apply()
    result = repo.load_result(session, project.id)
    affected = versions.affected_requirements(result, {c["file"] for c in changes})
    # 새 파일·함수가 생겼으면, 판정 때 그 코드를 못 본 미구현 후보도 다시 볼 만하다고 안내한다 (자동으로 판정하지는 않는다)
    new_code = versions.new_code_files(nodes_before, versions.code_nodes(code, scope), changes)
    maybe = [rid for rid in versions.unimplemented_candidates(result) if rid not in affected] if new_code else []
    row = repo.add_code_version(session, project.id, source=source, files=changes, affected=affected,
                                unchanged_count=len(result.requirements) - len(affected), new_code=new_code, maybe=maybe)
    versions.snapshot(code, _version_dir(project, row.version))
    return _changes_view(session, project.id, row)


def _changes_view(session, project_id: int, row) -> dict:
    """CodeChanges: 최신 버전의 차이 + 버전이 여러 번 바뀌어도 쌓인 다시 판정 필요 목록 + 1개당 예상 시간·비용."""
    return {**repo.code_version_view(row), "stale": repo.stale_requirements(session, project_id),
            "estimate": repo.rejudge_estimate(session, project_id)}


def _refresh_summaries(project_id: int) -> None:
    """백그라운드: 바뀐 코드의 요약을 새로 만든다. 다시 판정은 이걸 기다리지 않고 예전 요약으로 화면을 고른다."""
    session = get_session()
    try:
        project = repo.get_project(session, project_id)
        if project is None:
            return
        usages = refresh_codemap_summaries(project.code_root, project.scope_paths or None)
        repo.add_llm_calls(session, project_id, usages)
    except Exception:  # noqa: BLE001 - 요약 갱신 실패는 다음 판정·전체 분석 때 다시 만들므로 기록만 한다
        log.exception("코드 지도 요약 갱신 실패 (project %s)", project_id)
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
        repo.set_status(session, project_id, "running", progress={
            "stage": body.stages[0], "done": 0, "total": 0, "message": "대기", "run": {"stages": body.stages, "batch": body.batch}})
    finally:
        session.close()
    background.add_task(_run_project, project_id, body.stages, body.scope_paths, body.parallel, body.batch)
    return {"id": project_id, "status": "running", "stages": body.stages, "batch": body.batch}


@app.get("/projects/{project_id}/estimates")
def run_estimates(project_id: int, current_user_id: int = Depends(get_current_user_id)) -> dict:
    """실행 버튼마다 예상 비용(정가 USD). 반값 분석은 대략 이것의 절반. 기록이 없어 어림할 수 없으면 null."""
    session = get_session()
    try:
        _project_or_404(session, project_id, current_user_id)
        return repo.run_estimates(session, project_id)
    finally:
        session.close()


def _verify_many(project_id: int, ids: list[str], batch: bool = True) -> None:
    """백그라운드: 고른 요구사항들을 판정한다 (batch 면 반값). 끝난 요구사항부터 저장한다."""
    session = get_session()
    tracker = _Progress(project_id, {"stages": ["rejudge"], "batch": batch, "ids": ids})
    try:
        project = repo.get_project(session, project_id)
        result = repo.load_result(session, project_id)
        if batch:
            tracker.stage("rejudge", 0, len(ids), "배치로 보낼 요청을 모으는 중")
            collector = batching.BatchCollector(store=repo.DbBatchStore(get_session, project_id), on_status=tracker.batch)
            active, workers = collector.active(), max(1, len(ids))   # 배치는 모두 동시에 출발해야 한 번에 묶인다
        else:
            tracker.stage("rejudge", 0, len(ids), "판정 중")
            active, workers = contextlib.nullcontext(), max(1, min(DEFAULT_PARALLEL, len(ids)))

        def one(rid: str):
            own = copy.deepcopy(result)   # verify_one 은 결과를 고치므로 요구사항마다 따로
            return rid, own, verify_one(own, rid, project.code_root, project.scope_paths or None)

        failed: list[str] = []
        with active, ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [batching.submit_with_context(pool, one, rid) for rid in ids]
            for n, fut in enumerate(as_completed(futures), start=1):
                try:
                    rid, own, usages = fut.result()
                except Exception as err:  # noqa: BLE001 - 하나가 실패해도 나머지는 저장한다
                    log.exception("다시 판정 실패")
                    failed.append(str(err)[:200])
                    continue
                repo.save_requirement_verification(session, project_id, own, rid, usages)
                repo.mark_rejudged(session, project_id, rid)
                tracker.stage("rejudge", n, len(ids), f"{rid} 판정 완료")
        if failed:
            repo.set_status(session, project_id, "error", error=f"{len(failed)}개를 판정하지 못했어요: {failed[0]}")
        else:
            repo.set_status(session, project_id, "done", progress={"stage": "done", "done": 1, "total": 1, "message": "완료"})
    except Exception as err:  # noqa: BLE001
        log.exception("다시 판정 실패 (project %s)", project_id)
        repo.set_status(session, project_id, "error", error=f"{type(err).__name__}: {err}")
    finally:
        session.close()


@app.post("/projects/{project_id}/requirements/verify-many", status_code=202)
def verify_many(project_id: int, body: VerifyManyRequest, background: BackgroundTasks,
                current_user_id: int = Depends(get_current_user_id)) -> dict:
    """고른 요구사항들을 판정한다 (백그라운드, batch 면 반값). 진행은 /projects/{id} 의 progress 로 본다."""
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        _not_running(project)
        known = {r.id for r in repo.load_result(session, project_id).requirements}
        ids = list(dict.fromkeys(i for i in body.ids if i in known))
        if not ids:
            raise HTTPException(400, "다시 판정할 요구사항이 없어요")
        repo.set_status(session, project_id, "running", progress={
            "stage": "rejudge", "done": 0, "total": len(ids), "message": "대기", "run": {"stages": ["rejudge"], "batch": body.batch, "ids": ids}})
    finally:
        session.close()
    background.add_task(_verify_many, project_id, ids, body.batch)
    return {"id": project_id, "status": "running", "ids": ids}


# ---------------------------------------------------------------- spec versions (기획서 수정본)
def _spec_view(session, project, row) -> dict:
    view = repo.spec_version_view(row)
    view["affected"] = list(dict.fromkeys(rid for u in view["units"] for rid in u["requirements"])) if row.mode == "incremental" \
        else [r.id for r in repo.load_result(session, project.id).requirements]
    if row.mode != "incremental":
        view["extract_units"] = 1
    elif not view["extract_units"]:   # 같은 화면 묶음 전에 올린 기록
        view["extract_units"] = view["counts"].get("modified", 0) + view["counts"].get("added", 0)
    return view


@app.post("/projects/{project_id}/spec")
async def upload_spec_version(project_id: int, spec: UploadFile = File(..., description="수정한 기획서"),
                              current_user_id: int = Depends(get_current_user_id)) -> dict:
    """기획서 수정본을 올린다. AI 없이 이전 기획서와 비교만 해서 바뀐 슬라이드·영향받는 요구사항·예상 비용을 돌려준다.
    추출은 하지 않는다. 화면이 보여 주고 사용자가 [추출]을 누르면 /spec/apply. 먼저 올려 둔 수정본이 있으면 바꾼다."""
    suffix = Path(spec.filename or "").suffix.lower()
    if suffix not in SUPPORTED:
        raise HTTPException(400, f"지원하지 않는 기획서 형식: {suffix}")
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        _not_running(project)
        folder = DATA_DIR / "projects" / str(project_id) / "spec_versions"
        folder.mkdir(parents=True, exist_ok=True)
        # 비교가 끝나기 전에는 먼저 올려 둔 수정본을 건드리지 않는다 (달라진 게 없는 파일을 올려도 미리보기가 남게)
        path = folder / f"upload-{time.time_ns()}{suffix}"
        path.write_bytes(await spec.read())
        try:
            previous = repo.load_result(session, project_id).requirements
            if previous:
                pv = spec_update.preview(project.spec_path, path, previous)
            else:
                # 아직 추출한 요구사항이 없으면 비교할 게 없다: 수정본 전체를 추출한다
                pv = spec_update.Preview(mode="full", mode_reason="아직 추출한 요구사항이 없어 전체를 추출해요", units=[],
                                         counts={"unchanged": 0, "modified": 0, "added": 1, "deleted": 0}, affected=[],
                                         unchanged_count=0, extract_units=1)
        except ValueError as err:   # 내용 없는 문서 등
            path.unlink(missing_ok=True)
            raise HTTPException(400, str(err)) from err
        if not spec_update.has_changes(pv):
            path.unlink(missing_ok=True)
            raise HTTPException(400, "이전 기획서와 달라진 내용이 없어요")
        if pv.mode == "incremental":
            per_call = repo.avg_call_cost(session, project_id, "extract_requirements")
            estimate = round(per_call * pv.extract_units, 4) if per_call is not None else None
        else:
            estimate = repo.run_estimates(session, project_id)["requirements"]
        repo.discard_pending_spec(session, project_id)
        final = folder / f"v{repo.current_spec_version(session, project_id) + 1}{suffix}"
        path.replace(final)
        row = repo.add_pending_spec(session, project_id, filename=spec.filename or final.name, path=str(final), mode=pv.mode,
                                    mode_reason=pv.mode_reason, units=pv.units, counts=pv.counts, estimate_usd=estimate,
                                    unchanged_count=pv.unchanged_count, extract_units=pv.extract_units)
        return _spec_view(session, project, row)
    finally:
        session.close()


@app.get("/projects/{project_id}/spec/pending")
def get_pending_spec(project_id: int, current_user_id: int = Depends(get_current_user_id)) -> dict | None:
    """올려 두고 아직 [추출]을 누르지 않은 수정본 (없으면 null). 화면을 새로 열어도 미리보기를 다시 보여 줄 수 있다."""
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        row = repo.pending_spec_version(session, project_id)
        return _spec_view(session, project, row) if row else None
    finally:
        session.close()


@app.delete("/projects/{project_id}/spec/pending", status_code=204)
def discard_pending_spec(project_id: int, current_user_id: int = Depends(get_current_user_id)) -> None:
    """올려 둔 수정본을 버린다 (미리보기 팝업의 [취소])."""
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        _not_running(project)
        repo.discard_pending_spec(session, project_id)
    finally:
        session.close()


def _apply_spec(project_id: int, batch: bool, parallel: int) -> None:
    """백그라운드: 올려 둔 수정본에서 바뀐 부분만 추출해 결과에 합친다. 실패하면 수정본은 pending 으로 남는다."""
    session = get_session()
    try:
        project = repo.get_project(session, project_id)
        row = repo.pending_spec_version(session, project_id)
        if project is None or row is None:
            return
        existing = repo.load_result(session, project_id)
        tracker = _Progress(project_id, {"stages": ["spec"], "batch": batch, "version": row.version})
        total = (row.counts.get("modified", 0) + row.counts.get("added", 0)) if row.mode == "incremental" else 1
        tracker.stage("spec", 0, total, "바뀐 부분 추출 중" if row.mode == "incremental" else "기획서 전체 추출 중")
        if batch:
            collector = batching.BatchCollector(store=repo.DbBatchStore(get_session, project_id), on_status=tracker.batch)
            with collector.active():
                applied = spec_update.apply(project.spec_path, row.path, existing, mode=row.mode, parallel=parallel)
        else:
            applied = spec_update.apply(project.spec_path, row.path, existing, mode=row.mode, parallel=parallel)
        repo.save_result(session, project_id, applied.result)
        repo.apply_spec_version(session, row, added=applied.added, changed=applied.changed, kept=applied.kept,
                                removed=applied.removed, unchanged_count=applied.unchanged_count,
                                previous_status=applied.previous_status)
        repo.set_status(session, project_id, "done", progress={"stage": "done", "done": 1, "total": 1, "message": "완료"})
    except Exception as err:  # noqa: BLE001 - 어떤 에러든 화면에 보여줘야 한다
        log.exception("기획서 수정본 추출 실패 (project %s)", project_id)
        repo.set_status(session, project_id, "error", error=f"{type(err).__name__}: {err}")
    finally:
        session.close()


@app.post("/projects/{project_id}/spec/apply", status_code=202)
def apply_spec(project_id: int, body: SpecApplyRequest, background: BackgroundTasks,
               current_user_id: int = Depends(get_current_user_id)) -> dict:
    """올려 둔 수정본으로 바뀐 슬라이드/페이지만 다시 추출한다 (백그라운드). 진행은 /projects/{id} 의 progress 로 본다.
    새로 생기거나 바뀐 요구사항은 다시 판정 필요(reason=spec)로 표시만 하고, 판정은 사용자가 따로 누른다."""
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        _not_running(project)
        row = repo.pending_spec_version(session, project_id)
        if row is None:
            raise HTTPException(400, "올려 둔 기획서 수정본이 없어요")
        repo.set_status(session, project_id, "running", progress={
            "stage": "spec", "done": 0, "total": 0, "message": "대기", "run": {"stages": ["spec"], "batch": body.batch, "version": row.version}})
        version = row.version
    finally:
        session.close()
    background.add_task(_apply_spec, project_id, body.batch, body.parallel)
    return {"id": project_id, "status": "running", "version": version, "batch": body.batch}


@app.get("/projects/{project_id}/spec/versions")
def list_spec_versions(project_id: int, current_user_id: int = Depends(get_current_user_id)) -> dict:
    """기획서 버전 기록. current: 지금 버전 (처음 올린 기획서는 1), versions: 추출까지 마친 수정본 (최신부터)."""
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        rows = repo.spec_versions(session, project_id)
        pending = repo.pending_spec_version(session, project_id)
        return {"current": repo.current_spec_version(session, project_id),
                "versions": [_spec_view(session, project, r) for r in rows],
                "pending": _spec_view(session, project, pending) if pending else None}
    finally:
        session.close()


@app.get("/projects/{project_id}/requirements")
def list_requirements(project_id: int, current_user_id: int = Depends(get_current_user_id)) -> dict:
    """요구사항 단위 구현 현황 (Traceability 화면용)."""
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        rows = _requirement_rows(project, repo.load_result(session, project_id))
        summary = {"total": len(rows)}
        for row in rows:
            summary[row["status"]] = summary.get(row["status"], 0) + 1
        # 다시 판정 필요 (코드나 기획서가 바뀐 뒤 아직 다시 판정하지 않은 요구사항). 코드 버전이 없어도 기획서 수정본으로 생긴다
        return {"summary": summary, "requirements": rows, "stale": repo.stale_requirements(session, project_id)}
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


# ---------------------------------------------------------------- 코드 버전 · 고른 요구사항만 다시 판정 · AI 추천
@app.post("/projects/{project_id}/code")
async def upload_code_version(project_id: int, background: BackgroundTasks,
                              code_zip: UploadFile = File(..., description="새 소스코드 zip"),
                              current_user_id: int = Depends(get_current_user_id)) -> dict:
    """코드를 다시 올린다. 이전 코드와 비교해 바뀐 파일과 그 파일을 판정에 쓴 요구사항을 돌려준다 (LLM 없음)."""
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        _not_running(project)
        code = _managed_code_dir(project)
        project_dir = code.parent
        with tempfile.TemporaryDirectory(prefix="upload-", dir=project_dir) as tmp:   # 같은 디스크라 옮기기가 빠르다
            zip_path = Path(tmp) / "code.zip"
            zip_path.write_bytes(await code_zip.read())
            new_root = Path(tmp) / "code"
            try:
                versions.safe_extract(zip_path, new_root)
            except zipfile.BadZipFile as err:
                raise HTTPException(400, "zip 파일을 열 수 없어요") from err
            except ValueError as err:
                raise HTTPException(400, str(err)) from err
            new_root = versions.match_layout(code, new_root)   # 폴더째 압축했는지에 따라 맨 위 폴더가 하나 더 있을 수 있다
            changes = versions.diff_files(versions.read_code(code), versions.read_code(new_root))
            if not changes:
                raise HTTPException(400, "이전 코드와 달라진 코드 파일이 없어요")

            def apply() -> None:
                shutil.rmtree(code)
                shutil.move(str(new_root), str(code))
                shutil.copyfile(zip_path, project_dir / "code.zip")

            view = _new_code_version(session, project, source="upload", changes=changes, apply=apply)
        background.add_task(_refresh_summaries, project_id)
        return view
    finally:
        session.close()


@app.put("/projects/{project_id}/code/files")
def save_code_files(project_id: int, body: SaveFilesRequest, background: BackgroundTasks,
                    current_user_id: int = Depends(get_current_user_id)) -> dict:
    """코드 검토 탭에서 고친 파일을 저장한다. 다시 올린 것과 똑같이 새 코드 버전이 생긴다. 있는 파일만 고칠 수 있다."""
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        _not_running(project)
        code = _managed_code_dir(project)
        current = versions.read_code(code)
        unknown = [f.file for f in body.files if f.file not in current]
        if unknown:
            raise HTTPException(400, f"코드 파일이 아니에요: {', '.join(unknown)}")
        edits = {f.file: f.content for f in body.files}
        changes = versions.diff_files({p: current[p] for p in edits}, {p: c.splitlines() for p, c in edits.items()})
        if not changes:
            raise HTTPException(400, "바뀐 내용이 없어요")

        def apply() -> None:
            for c in changes:
                versions.write_file(code, c["file"], edits[c["file"]])

        view = _new_code_version(session, project, source="editor", changes=changes, apply=apply)
        background.add_task(_refresh_summaries, project_id)
        return view
    finally:
        session.close()


@app.get("/projects/{project_id}/code/download")
def download_code(project_id: int, changed_only: bool = False, current_user_id: int = Depends(get_current_user_id)) -> Response:
    """지금 서버에 있는 코드를 zip 으로 내려받는다. 코드 검토 탭에서 고친 내용을 내 PC 로 가져갈 때 쓴다.

    changed_only: 마지막으로 올린 코드(다시 올린 적이 없으면 처음 올린 코드)와 비교해 바뀌었거나 새로 생긴 파일만.
    지워진 파일은 zip 에 넣을 수 없으니 안내 파일에 적는다.
    """
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        code = _managed_code_dir(project)
        version = repo.current_code_version(session, project_id)
        if not changed_only:
            data = versions.zip_files(code)
            name = f"specpilot_{project_id}_v{version}_code.zip"
        else:
            base_version = repo.last_upload_version(session, project_id)
            base = _version_dir(project, base_version)
            changed, deleted = versions.changed_since(base, code) if base.exists() else ([], [])
            if not changed and not deleted:
                raise HTTPException(400, f"v{base_version}(마지막으로 올린 코드) 이후 바뀐 파일이 없어요")
            note = (f"v{base_version}(마지막으로 올린 코드) → v{version} 에서 바뀐 파일 {len(changed)}개입니다.\n"
                    "프로젝트 폴더에 풀어서 덮어쓰면 됩니다.\n")
            if deleted:
                note += "\n아래 파일은 지워졌습니다. 직접 지워 주세요:\n" + "".join(f"  {f}\n" for f in deleted)
            data = versions.zip_files(code, changed, note)
            name = f"specpilot_{project_id}_v{base_version}-v{version}_changed.zip"
        return Response(content=data, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})
    finally:
        session.close()


@app.get("/projects/{project_id}/code/changes")
def code_changes(project_id: int, current_user_id: int = Depends(get_current_user_id)) -> dict | None:
    """최신 코드 버전과 그 직전 버전의 차이. 코드를 한 번만 올렸으면 null."""
    session = get_session()
    try:
        _project_or_404(session, project_id, current_user_id)
        row = repo.latest_code_version(session, project_id)
        return _changes_view(session, project_id, row) if row else None
    finally:
        session.close()


@app.post("/projects/{project_id}/requirements/{req_id}/verify")
def verify_requirement_now(project_id: int, req_id: str, current_user_id: int = Depends(get_current_user_id)) -> dict:
    """요구사항 하나만 지금 코드로 다시 판정한다 (동기, 보통 수십 초). 다른 요구사항의 판정은 그대로 둔다."""
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        _not_running(project)
        result = repo.load_result(session, project_id)
        before = next((s for s in result.requirement_statuses() if s.requirement_id == req_id), None)
        if before is None:
            raise HTTPException(404, f"요구사항이 없습니다: {req_id}")
        previous = before.status.value if before.item_count else NOT_VERIFIED
        try:
            usages = verify_one(result, req_id, project.code_root, project.scope_paths or None)
        except (ValueError, UnsupportedProjectError) as err:
            raise HTTPException(400, str(err)) from err
        except LLMError as err:
            raise HTTPException(502, f"판정 중 LLM 오류: {err}") from err
        repo.save_requirement_verification(session, project_id, result, req_id, usages)
        repo.mark_rejudged(session, project_id, req_id)
        return {"requirement": _requirement_rows(project, result, only=req_id)[0], "previous_status": previous,
                "usage": _usage_view(usages)}
    finally:
        session.close()


@app.post("/projects/{project_id}/requirements/{req_id}/suggest-fix")
def suggest_fix_now(project_id: int, req_id: str, current_user_id: int = Depends(get_current_user_id)) -> dict:
    """틀린 요구사항을 고치는 코드 추천 (LLM 1번). 코드는 바꾸지 않는다 — 적용은 화면에서 한다."""
    session = get_session()
    try:
        project = _project_or_404(session, project_id, current_user_id)
        result = repo.load_result(session, project_id)
        req = next((r for r in result.requirements if r.id == req_id), None)
        if req is None:
            raise HTTPException(404, f"요구사항이 없습니다: {req_id}")
        files = {f.path: f for f in load_repo(project.code_root)}
        try:
            data, usage = suggest_fix(req, result.items_of(req_id), result.verifications_of(req_id),
                                      result.shown_code.get(req_id, []), files)
        except ValueError as err:
            raise HTTPException(400, str(err)) from err
        except LLMError as err:
            if getattr(err, "usage", None) is not None:
                repo.add_llm_calls(session, project_id, [err.usage])
            raise HTTPException(502, f"추천 중 LLM 오류: {err}") from err
        repo.add_llm_calls(session, project_id, [usage])
        return {**data, "usage": _usage_view([usage])}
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
