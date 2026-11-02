"""파이프라인 오케스트레이터.

    spec_text ─▶ [extract] ─▶ requirements
                 [checklist] ─▶ checklist items
    code_root ─▶ 코드 지도(트리·요약) ─▶ 화면·컴포넌트 선택 ─▶ 맥락 확장 ─▶ [verify] ─▶ verifications (+ 요구사항별 집계)
                 [tests] ─▶ test cases

- stages 로 일부 단계만 돌릴 수 있다. 앞 단계 결과는 RunResult 에 이미 있어야 한다 (DB 나 JSON 에서 불러옴).
- parallel: 요구사항 몇 개를 동시에 처리할지. 요구사항끼리는 독립이라 병렬로 돌리고,
  한 요구사항 안의 체크리스트 항목들은 순서대로 돈다 (같은 코드 블록을 재사용해야 프롬프트 캐시가 먹기 때문).
- progress 콜백은 항상 메인 스레드에서만 부른다 (API 가 DB 세션에 쓰기 때문에 스레드 안전해야 한다).
- LLM 은 각 단계 모듈이 부르고, 여기서는 순서·병렬·저장만 다룬다.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeVar

from specpilot.codemap.build import codemap_path, load_or_build
from specpilot.codemap.context import expand_context
from specpilot.codemap.indexer import CodeMap
from specpilot.codemap.navigator import select_code
from specpilot.codemap.summarizer import summarize_codemap
from specpilot.config import CONTEXT_DEP_DEPTH, CONTEXT_TOKEN_CAP, DEFAULT_PARALLEL, STYLE_TOKEN_CAP
from specpilot.llm.usage import UsageRecord, UsageTracker
from specpilot.requirements.checklist import make_checklist, make_checklists_batch
from specpilot.requirements.extractor import extract_requirements
from specpilot.schemas import ChecklistItem, Requirement, RequirementStatus, TestCase, Verification
from specpilot.testgen.generator import generate_tests
from specpilot.verification.aggregate import requirement_status, spec_review_reason
from specpilot.verification.related import find_related
from specpilot.verification.verifier import VerificationOutcome, verify_items

log = logging.getLogger(__name__)

ALL_STAGES = ("extract", "checklist", "verify", "tests")
# 유빈 담당 1단계만 독립 실행할 때 쓰는 단계 묶음이다.
# ALL_STAGES를 바꾸지 않으므로 이후 코드 분석·검증·테스트 생성은 그대로 유지된다.
STAGE1_STAGES = ("extract", "checklist")
ProgressFn = Callable[[str, int, int, str], None]   # (stage, done, total, message)
StageDoneFn = Callable[[str, "RunResult"], None]     # (stage, 지금까지의 결과) — 단계가 끝날 때마다 저장하려고
T = TypeVar("T")


@dataclass
class RunResult:
    requirements: list[Requirement] = field(default_factory=list)
    checklist: list[ChecklistItem] = field(default_factory=list)
    verifications: list[Verification] = field(default_factory=list)
    test_cases: list[TestCase] = field(default_factory=list)
    shown_code: dict[str, list[dict]] = field(default_factory=dict)   # req_id -> 보여준 조각 [{file,start,end}]
    code_selection: dict[str, dict] = field(default_factory=dict)     # req_id -> 고른 화면·컴포넌트·이유, 맥락 확장 내역
    grounding_problems: dict[str, list[str]] = field(default_factory=dict)  # item_id -> 문제들
    usage: UsageTracker = field(default_factory=UsageTracker)

    # ----- 조회 헬퍼 -----
    def items_of(self, req_id: str) -> list[ChecklistItem]:
        return [it for it in self.checklist if it.requirement_id == req_id]

    def verifications_of(self, req_id: str) -> list[Verification]:
        ids = {it.id for it in self.items_of(req_id)}
        return [v for v in self.verifications if v.checklist_item_id in ids]

    def requirement_statuses(self) -> list[RequirementStatus]:
        return [requirement_status(r.id, self.verifications_of(r.id), spec_review_reason(r)) for r in self.requirements]

    # ----- 저장/복원 -----
    def to_dict(self) -> dict:
        return {
            "requirements": [r.model_dump(mode="json") for r in self.requirements],
            "checklist": [c.model_dump(mode="json") for c in self.checklist],
            "verifications": [v.model_dump(mode="json") for v in self.verifications],
            "test_cases": [t.model_dump(mode="json") for t in self.test_cases],
            "shown_code": self.shown_code,
            "code_selection": self.code_selection,
            "grounding_problems": self.grounding_problems,
            "requirement_statuses": [s.model_dump(mode="json") for s in self.requirement_statuses()],
            "usage": self.usage.summary(),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "RunResult":
        return cls(
            requirements=[Requirement(**r) for r in d.get("requirements", [])],
            checklist=[ChecklistItem(**c) for c in d.get("checklist", [])],
            verifications=[Verification(**v) for v in d.get("verifications", [])],
            test_cases=[TestCase(**t) for t in d.get("test_cases", [])],
            shown_code=d.get("shown_code", {}),
            code_selection=d.get("code_selection", {}),
            grounding_problems=d.get("grounding_problems", {}),
        )

    def save_json(self, out_dir: str | Path) -> Path:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        path = out / "result.json"
        path.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    @classmethod
    def load_json(cls, out_dir: str | Path) -> "RunResult | None":
        path = Path(out_dir) / "result.json"
        if not path.exists():
            return None
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))


# ---------------------------------------------------------------------------
# 병렬 실행 헬퍼
# ---------------------------------------------------------------------------
def _map_requirements(
    reqs: list[Requirement],
    fn: Callable[[Requirement], T],
    parallel: int,
    notify: ProgressFn,
    stage: str,
    *,
    warm_first: bool = False,
) -> list[T]:
    """요구사항마다 fn 을 실행하고 결과를 요구사항 순서대로 돌려준다.

    parallel > 1 이면 스레드 풀로 동시에 돌린다. 진행 알림(notify)은 완료 순서대로 메인 스레드에서만 부른다.
    하나라도 실패하면 나머지를 취소하고 예외를 올린다.
    warm_first: 첫 요구사항을 먼저 끝낸 뒤 나머지를 병렬로 돌린다. system 프롬프트 캐시는 첫 응답이 나와야
        읽을 수 있어서, 처음부터 동시에 출발하면 병렬 수만큼 캐시를 새로 쓰고(1.25배) 아무도 못 읽는다.
    """
    total = len(reqs)
    results: dict[str, T] = {}
    if parallel <= 1 or total <= 1:
        for i, req in enumerate(reqs, start=1):
            notify(stage, i - 1, total, f"{req.id} 처리 중")
            results[req.id] = fn(req)
        return [results[r.id] for r in reqs]

    done = 0
    rest = reqs
    if warm_first:
        notify(stage, 0, total, f"{reqs[0].id} 처리 중 (캐시 준비)")
        results[reqs[0].id] = fn(reqs[0])
        done, rest = 1, reqs[1:]
        notify(stage, done, total, f"{reqs[0].id} 완료")

    pool = ThreadPoolExecutor(max_workers=min(parallel, len(rest)))
    try:
        futures = {pool.submit(fn, req): req for req in rest}
        for future in as_completed(futures):
            req = futures[future]
            results[req.id] = future.result()   # 작업 중 예외는 여기서 다시 올라온다
            done += 1
            notify(stage, done, total, f"{req.id} 완료")
    except BaseException:
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    pool.shutdown(wait=True)
    return [results[r.id] for r in reqs]


def _verify_requirement(
    req: Requirement,
    items: list[ChecklistItem],
    cm: CodeMap,
    all_reqs: list[Requirement] | None = None,
) -> tuple[list[VerificationOutcome], list[UsageRecord], list[dict], dict]:
    """요구사항 하나: 화면·컴포넌트 선택 (저렴한 모델 2번) → 맥락 확장 → 항목들을 묶어 판정 (보통 1번).

    all_reqs: 기획서 전체 요구사항 (--only 로 줄이기 전). 금지문의 관련 요구사항을 여기서 찾는다.
    """
    sel = select_code(req, items, cm)
    selected = list(sel.components)
    if selected:
        selected += [n for n in cm.shared if cm.nodes[n].kind == "config"]   # application.yml 같은 설정은 항상 함께
    ctx = expand_context(cm, selected, dep_depth=CONTEXT_DEP_DEPTH, token_cap=CONTEXT_TOKEN_CAP,
                         style_cap=STYLE_TOKEN_CAP)
    shown = [{"file": c.file, "start_line": c.start_line, "end_line": c.end_line, "symbol": c.symbol} for c in ctx.chunks]
    # 고른 화면 이름 (관련 높은 순). 판정 대상 화면 후보로 보낸다 (못박지 않음).
    screens = [f"{cm.nodes[s].name} ({', '.join(cm.screens[s].routes) or '경로 없음'})" for s in sel.screens if s in cm.screens]
    related = find_related(req, all_reqs or [req])
    outcomes, usages = verify_items(items, req, ctx.chunks, screens=screens, related=related)
    log = dict(sel.log)
    if related:
        log["related_requirements"] = [r["id"] for r in related]
    log["context"] = [{"id": i.node_id, "depth": i.depth, "mode": i.mode, "reason": i.reason} for i in ctx.items]
    log["context_tokens"] = ctx.tokens
    return outcomes, sel.usages + usages, shown, log


def _subset(result: RunResult, ids: set[str]) -> RunResult:
    """요구사항 ID 집합에 속한 것만 남긴 새 RunResult (usage 는 이어서 쓴다)."""
    items = [c for c in result.checklist if c.requirement_id in ids]
    item_ids = {c.id for c in items}
    return RunResult(
        requirements=[r for r in result.requirements if r.id in ids],
        checklist=items,
        verifications=[v for v in result.verifications if v.checklist_item_id in item_ids],
        test_cases=[t for t in result.test_cases if t.requirement_id in ids],
        shown_code={k: v for k, v in result.shown_code.items() if k in ids},
        code_selection={k: v for k, v in result.code_selection.items() if k in ids},
        grounding_problems={k: v for k, v in result.grounding_problems.items() if k in item_ids},
        usage=result.usage,
    )


# ---------------------------------------------------------------------------
# 파이프라인
# ---------------------------------------------------------------------------
def run_pipeline(
    spec_text: str | None,
    code_root: str | Path | None = None,
    *,
    stages: tuple[str, ...] = ALL_STAGES,
    scope_paths: list[str] | None = None,
    existing: RunResult | None = None,
    progress: ProgressFn | None = None,
    parallel: int = DEFAULT_PARALLEL,
    source_document: str = "입력 문서",
    only_prefixes: list[str] | None = None,
    batch: bool = False,
    on_stage_done: StageDoneFn | None = None,
) -> RunResult:
    """only_prefixes: 예 ["LOGIN-001", "NOTICE-002-7"] -> 그 ID 로 시작하는 요구사항만 뒤 단계에 태운다 (실험용, 비용 절약).
    batch: 추출·체크리스트를 Message Batches API 로 보낸다 (단가 50%, 결과가 몇 분~몇 시간 뒤에 옴). CLI 전용.
    on_stage_done: 단계가 하나 끝날 때마다 부른다. API 는 여기서 DB 에 저장해, 전체가 끝나기 전에 앞 단계 결과를 화면에 보여 준다.
    """
    result = existing or RunResult()
    notify = progress or (lambda stage, done, total, msg: log.info("[%s] %d/%d %s", stage, done, total, msg))
    stage_done = on_stage_done or (lambda stage, res: None)

    def _track(u: UsageRecord | list[UsageRecord] | None, requirement_id: str = "") -> None:
        if u is None:
            return
        for rec in (u if isinstance(u, list) else [u]):
            if requirement_id and not rec.requirement_id:
                rec.requirement_id = requirement_id
            result.usage.add(rec)

    # ---- 1. 요구사항 추출 (슬라이드/페이지 조각별 병렬) ----
    if "extract" in stages:
        if spec_text is None:
            raise ValueError("extract 단계에는 spec_text 가 필요합니다")
        notify("extract", 0, 1, "기획서 분석 중")
        result.requirements, usages = extract_requirements(
            spec_text,
            parallel=parallel,
            source_document=source_document,
            batch=batch,
        )
        _track(usages)
        result.checklist, result.verifications, result.test_cases = [], [], []   # 뒤 단계 결과는 무효
        notify("extract", 1, 1, f"요구사항 {len(result.requirements)}개")
        stage_done("extract", result)
    elif not result.requirements:
        raise ValueError("요구사항이 없습니다. extract 단계를 먼저 실행하세요")

    all_requirements = list(result.requirements)   # --only 로 줄이기 전 전체 (판정 때 관련 요구사항을 찾는다)
    if only_prefixes:
        prefixes = [p.strip().rstrip("-") for p in only_prefixes if p.strip()]

        def _hit(rid: str, p: str) -> bool:
            # 접두사 뒤가 '-' 이거나 완전히 같을 때만. (예전: LOGIN-002-1 이 LOGIN-002-10 까지 골랐다)
            return rid == p or rid.startswith(p + "-")

        keep = [r for r in result.requirements if any(_hit(r.id, p) for p in prefixes)]
        missing = [p for p in prefixes if not any(_hit(r.id, p) for r in result.requirements)]
        if missing:
            log.warning("--only 중 일치하는 요구사항이 없는 값: %s", missing)
            notify("filter", 0, 0, f"경고: 일치하는 요구사항 없음 {missing}")
        if not keep:
            raise ValueError(f"--only 에 해당하는 요구사항이 없습니다: {only_prefixes}")
        result = _subset(result, {r.id for r in keep})
        notify("filter", len(keep), len(keep), f"요구사항 {len(keep)}개만 처리 ({', '.join(only_prefixes)})")

    # ---- 2. 체크리스트 (요구사항별 병렬) ----
    if "checklist" in stages:
        result.checklist, result.verifications, result.test_cases = [], [], []
        if batch:
            total = len(result.requirements)
            outputs = make_checklists_batch(
                result.requirements, on_wait=lambda done, n: notify("checklist", done, total, f"배치 처리 중 ({done}/{n})"),
            )
        else:
            outputs = _map_requirements(result.requirements, make_checklist, parallel, notify, "checklist", warm_first=True)
        for req, (items, usage) in zip(result.requirements, outputs):
            result.checklist.extend(items)
            _track(usage, req.id)
        notify("checklist", len(result.requirements), len(result.requirements), f"항목 {len(result.checklist)}개")
        stage_done("checklist", result)
    elif ("verify" in stages or "tests" in stages) and not result.checklist:
        raise ValueError("체크리스트가 없습니다. checklist 단계를 먼저 실행하세요")

    # ---- 3. 판정 (요구사항별 병렬, 항목은 순서대로) ----
    if "verify" in stages:
        if code_root is None:
            raise ValueError("verify 단계에는 code_root 가 필요합니다")
        # 1단계: 코드 지도 (트리는 매번 다시 만들고, 요약은 파일 해시가 같으면 저장본에서 이어받는다)
        cm = load_or_build(code_root, scope_paths)
        notify("verify", 0, len(result.requirements),
               f"코드 지도: {cm.router}, 화면 {len(cm.screens)}개, 노드 {len(cm.nodes)}개")
        _track(summarize_codemap(cm, parallel))
        cm.save(codemap_path(code_root, scope_paths))
        for w in cm.warnings:
            log.warning("[codemap] %s", w)

        result.verifications, result.shown_code, result.grounding_problems, result.code_selection = [], {}, {}, {}
        outputs = _map_requirements(
            result.requirements,
            lambda req: _verify_requirement(req, result.items_of(req.id), cm, all_requirements),
            parallel, notify, "verify", warm_first=True,   # 첫 판정이 지시문 캐시를 만든 뒤 나머지를 병렬로
        )
        for req, (outcomes, usages, shown, selection_log) in zip(result.requirements, outputs):
            result.shown_code[req.id] = shown
            result.code_selection[req.id] = selection_log
            _track(usages, req.id)
            for outcome in outcomes:
                result.verifications.append(outcome.verification)
                if outcome.grounding_problems:
                    result.grounding_problems[outcome.verification.checklist_item_id] = outcome.grounding_problems
        notify("verify", len(result.requirements), len(result.requirements), f"항목 {len(result.verifications)}개 판정")
        stage_done("verify", result)

    # ---- 4. 테스트 생성 (요구사항별 병렬) ----
    if "tests" in stages:
        result.test_cases = []
        outputs = _map_requirements(
            result.requirements,
            lambda req: generate_tests(req, result.items_of(req.id), result.verifications_of(req.id)),
            parallel, notify, "tests",
        )
        for req, (tests, usage) in zip(result.requirements, outputs):
            result.test_cases.extend(tests)
            _track(usage, req.id)
        notify("tests", len(result.requirements), len(result.requirements), f"테스트 {len(result.test_cases)}개")
        stage_done("tests", result)

    return result
