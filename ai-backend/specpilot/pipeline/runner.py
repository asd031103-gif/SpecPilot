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

import hashlib
import json
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeVar

from specpilot.llm import batching
from specpilot.codemap.build import codemap_path, load_or_build
from specpilot.codemap.context import expand_context
from specpilot.codemap.indexer import CodeMap
from specpilot.codemap.navigator import Selection, select_code
from specpilot.codemap.summarizer import summarize_codemap
from specpilot import config
from specpilot.config import CONTEXT_DEP_DEPTH, CONTEXT_TOKEN_CAP, DEFAULT_PARALLEL, STYLE_TOKEN_CAP
from specpilot.llm.usage import UsageRecord, UsageTracker
from specpilot.requirements.checklist import make_checklist
from specpilot.requirements.rule_checklist import make_rule_checklist
from specpilot.requirements.extractor import extract_requirements
from specpilot.schemas import ChecklistItem, Requirement, RequirementStatus, Status, TestCase, Verification
from specpilot.testgen.generator import generate_diff_tests, generate_tests
from specpilot.testgen.quality import merge_screen_questions
from specpilot.verification.aggregate import requirement_status, spec_review_reason
from specpilot.verification.related import find_related
from specpilot.code.formatting import format_chunks
from specpilot.verification.verifier import CODE_BLOCK_HEADER, VerificationOutcome, verify_items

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
    if batching.current() is not None:
        # 반값 분석: 모든 요구사항을 한꺼번에 출발시켜야 호출이 같은 배치에 모인다. 캐시 준비용 첫 호출도 하지 않는다
        parallel, warm_first = max(total, 1), False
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
        futures = {batching.submit_with_context(pool, fn, req): req for req in rest}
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


def nodes_signature(cm: CodeMap) -> str:
    """코드 지도의 노드(화면·컴포넌트·함수) 목록 지문. 노드가 생기거나 없어지면 바뀐다 (내용 변경은 무관)."""
    return hashlib.sha1("\n".join(sorted(cm.nodes)).encode("utf-8")).hexdigest()[:12]


@dataclass
class _Prepared:
    """판정 전 준비: 고른 화면·컴포넌트와 LLM 에 보여줄 코드."""

    sel: Selection
    ctx: Any                      # codemap.context.ExpandedContext
    screens: list[str]
    related: list[dict]
    selection_given: bool         # 예전 선택을 다시 썼다 (선택 LLM 을 부르지 않음)

    @property
    def code_key(self) -> str:
        """보여줄 코드 블록의 지문. 같으면 LLM 에 똑같은 코드 블록이 간다 (캐시를 함께 쓸 수 있다)."""
        if not self.ctx.chunks:
            return ""
        return hashlib.sha1((CODE_BLOCK_HEADER + format_chunks(self.ctx.chunks)).encode("utf-8")).hexdigest()


def _prepare_requirement(
    req: Requirement, items: list[ChecklistItem], cm: CodeMap, all_reqs: list[Requirement] | None = None,
    selection: Selection | None = None,
) -> _Prepared:
    """요구사항 하나: 화면·컴포넌트 선택 (저렴한 모델 2번) → 맥락 확장. 판정은 하지 않는다."""
    sel = selection or select_code(req, items, cm)
    selected = list(sel.components)
    if selected:
        selected += [n for n in cm.shared if cm.nodes[n].kind == "config"]   # application.yml 같은 설정은 항상 함께
    ctx = expand_context(cm, selected, dep_depth=CONTEXT_DEP_DEPTH, token_cap=CONTEXT_TOKEN_CAP,
                         style_cap=STYLE_TOKEN_CAP)
    # 고른 화면 이름 (관련 높은 순). 판정 대상 화면 후보로 보낸다 (못박지 않음).
    screens = [f"{cm.nodes[s].name} ({', '.join(cm.screens[s].routes) or '경로 없음'})" for s in sel.screens if s in cm.screens]
    return _Prepared(sel, ctx, screens, find_related(req, all_reqs or [req]), selection is not None)


def _judge_requirement(
    req: Requirement, items: list[ChecklistItem], cm: CodeMap, prep: _Prepared, share_code: bool = False,
) -> tuple[list[VerificationOutcome], list[UsageRecord], list[dict], dict]:
    """준비한 코드로 항목들을 묶어 판정한다 (보통 1번). share_code: 같은 코드를 보는 요구사항이 더 있어 코드까지 캐시한다."""
    sel, ctx = prep.sel, prep.ctx
    shown = [{"file": c.file, "start_line": c.start_line, "end_line": c.end_line, "symbol": c.symbol} for c in ctx.chunks]
    outcomes, usages = verify_items(items, req, ctx.chunks, screens=prep.screens, related=prep.related, share_code=share_code)
    log = dict(sel.log)
    if prep.related:
        log["related_requirements"] = [r["id"] for r in prep.related]
    log["context"] = [{"id": i.node_id, "depth": i.depth, "mode": i.mode, "reason": i.reason} for i in ctx.items]
    log["context_tokens"] = ctx.tokens
    # 다시 판정 때 같은 화면·컴포넌트를 다시 쓰려고 최종 선택과 그때의 노드 목록 지문을 남긴다
    log["selected_screens"] = list(sel.screens)
    log["selected_components"] = list(sel.components)
    log["nodes_sig"] = nodes_signature(cm)
    return outcomes, (usages if prep.selection_given else sel.usages + usages), shown, log


def _verify_requirement(
    req: Requirement,
    items: list[ChecklistItem],
    cm: CodeMap,
    all_reqs: list[Requirement] | None = None,
    selection: Selection | None = None,
) -> tuple[list[VerificationOutcome], list[UsageRecord], list[dict], dict]:
    """요구사항 하나: 화면·컴포넌트 선택 → 맥락 확장 → 판정 (verify_one 처럼 하나만 판정할 때).

    all_reqs: 기획서 전체 요구사항 (--only 로 줄이기 전). 금지문의 관련 요구사항을 여기서 찾는다.
    selection: 이전에 고른 화면·컴포넌트를 다시 쓸 때 (verify_one). 주면 선택 LLM 을 부르지 않는다.
    """
    return _judge_requirement(req, items, cm, _prepare_requirement(req, items, cm, all_reqs, selection))


def _verify_all(
    reqs: list[Requirement], items_of: Callable[[str], list[ChecklistItem]], cm: CodeMap, all_reqs: list[Requirement],
    parallel: int, notify: ProgressFn,
) -> list[tuple[list[VerificationOutcome], list[UsageRecord], list[dict], dict]]:
    """여러 요구사항 판정: 코드를 먼저 다 고른 뒤, 똑같은 코드를 보는 요구사항끼리 묶어 판정한다.

    묶음의 첫 요구사항이 코드 블록을 캐시에 넣고(입력 1.25배), 나머지는 그 코드를 10% 단가로 읽는다.
    LLM 에 가는 내용은 묶지 않을 때와 같다 (순서와 캐시 표시만 다르다).
    캐시는 첫 응답이 나와야 읽을 수 있어서 묶음 첫 요구사항들을 먼저 끝낸 뒤 나머지를 돌린다.
    반값 분석(배치)에서는 배치 안 캐시가 운이라 단계를 나누지 않고 한 번에 보낸다.
    """
    total = len(reqs)
    preps = _map_requirements(
        reqs, lambda req: _prepare_requirement(req, items_of(req.id), cm, all_reqs), parallel,
        lambda st, d, t, m: notify("verify", 0, total, f"판정할 코드 고르는 중 {d}/{t}"), "verify",
    )
    prep_of = {r.id: p for r, p in zip(reqs, preps)}
    groups: dict[str, list[Requirement]] = {}
    for r in reqs:
        if key := prep_of[r.id].code_key:
            groups.setdefault(key, []).append(r)
    shared = {r.id for g in groups.values() if len(g) > 1 for r in g}
    leaders = {g[0].id for g in groups.values() if len(g) > 1}

    def judge(req: Requirement):
        return _judge_requirement(req, items_of(req.id), cm, prep_of[req.id], share_code=req.id in shared)

    if batching.current() is not None:
        outputs = _map_requirements(reqs, judge, parallel, notify, "verify")
        return outputs
    first = [r for r in reqs if r.id in leaders or r.id not in shared]
    rest = [r for r in reqs if r.id in shared and r.id not in leaders]
    done_first = _map_requirements(first, judge, parallel, notify, "verify", warm_first=True)
    done_rest = _map_requirements(rest, judge, parallel,
                                  lambda st, d, t, m: notify(st, len(first) + d, total, m), "verify")
    by_id = {r.id: o for r, o in zip(first, done_first)} | {r.id: o for r, o in zip(rest, done_rest)}
    return [by_id[r.id] for r in reqs]


def _previous_selection(log: dict, cm: CodeMap) -> Selection | None:
    """저장된 선택 기록에서 화면·컴포넌트를 되살린다. 노드가 없어졌거나 기록이 모자라면 None (새로 고른다)."""
    screens = log.get("selected_screens") or [s["id"] for s in log.get("screens", []) if isinstance(s, dict)]
    components = log.get("selected_components")
    if components is None:   # 예전 기록: 고른 컴포넌트 + 화면 기본 코드. 전부 쓰기(fallback)였으면 되살릴 수 없다
        if log.get("fallback"):
            return None
        components = [c["id"] for c in log.get("components", []) if isinstance(c, dict)] + list(log.get("added_screen_roots", []))
    if not screens or not components:
        return None
    if any(s not in cm.screens for s in screens) or any(c not in cm.nodes for c in components):
        return None
    keep = ("screens", "components", "fallback", "added_screen_roots")
    sel = Selection(screens=list(screens), components=list(components), log={k: log[k] for k in keep if k in log})
    sel.log["reused"] = True
    return sel


def _load_saved_codemap(code_root: str | Path, scope_paths: list[str] | None) -> CodeMap | None:
    path = codemap_path(code_root, scope_paths)
    try:
        return CodeMap.load(path) if path.exists() else None
    except (OSError, ValueError, TypeError, KeyError):
        return None


def _fill_stale_summaries(cm: CodeMap, saved: CodeMap) -> None:
    """내용이 바뀌어 요약이 비워진 노드·화면에 예전 요약을 임시로 채운다 (화면 고르기에만 쓰고 저장하지 않는다).

    요약은 어느 화면·컴포넌트를 볼지 고르는 데만 쓰이고, 판정은 실제 코드를 본다. 그래서 작은 수정에는 예전 요약으로 충분하다.
    """
    for nid, node in cm.nodes.items():
        old = saved.nodes.get(nid)
        if not node.summary and old is not None and old.summary:
            node.summary = old.summary
    for sid, sc in cm.screens.items():
        old = saved.screens.get(sid)
        if not sc.summary and old is not None and old.summary:
            sc.summary = old.summary


def refresh_codemap_summaries(code_root: str | Path, scope_paths: list[str] | None = None,
                              parallel: int = DEFAULT_PARALLEL) -> list[UsageRecord]:
    """코드가 바뀐 뒤 바뀐 노드만 다시 요약해 저장한다 (코드 저장·다시 올리기 뒤 백그라운드로)."""
    cm = load_or_build(code_root, scope_paths)
    usages = list(summarize_codemap(cm, parallel))
    cm.save(codemap_path(code_root, scope_paths))
    return usages


def verify_one(
    result: RunResult,
    req_id: str,
    code_root: str | Path,
    scope_paths: list[str] | None = None,
    parallel: int = DEFAULT_PARALLEL,
) -> list[UsageRecord]:
    """요구사항 하나만 지금 코드로 다시 판정해 result 안의 그 요구사항 판정만 바꾼다 (코드 검토 탭의 '다시 판정').

    빠르게 하려고 판정(LLM 1번) 말고는 되도록 건너뛴다:
    - 요약: 바뀐 노드의 요약을 기다리지 않고 예전 요약을 쓴다. 새 요약은 코드를 저장할 때 백그라운드로 만든다
      (refresh_codemap_summaries). 저장된 코드 지도가 아예 없을 때만 여기서 요약한다.
    - 화면·컴포넌트 선택: 지난번에 고른 것을 다시 쓰고, 그 코드는 지금 파일에서 새로 읽는다.
      노드가 생기거나 없어졌으면(새 파일·새 함수) 새 코드를 놓치지 않게 다시 고른다. 지난 판정이 미구현 후보여도 다시 고른다.
    다른 요구사항의 판정·테스트 케이스는 그대로 둔다. 쓴 LLM 호출 기록을 돌려준다.
    """
    req = next((r for r in result.requirements if r.id == req_id), None)
    if req is None:
        raise KeyError(req_id)
    items = result.items_of(req_id)
    if not items:
        raise ValueError(f"{req_id} 의 체크리스트가 없습니다. 요구사항 분석을 먼저 실행하세요")

    saved = _load_saved_codemap(code_root, scope_paths)
    cm = load_or_build(code_root, scope_paths)
    usages: list[UsageRecord] = []
    if saved is None:
        usages += summarize_codemap(cm, parallel)
        cm.save(codemap_path(code_root, scope_paths))
    else:
        _fill_stale_summaries(cm, saved)   # 저장하지 않는다 — 백그라운드 갱신이 진짜 요약을 쓴다

    prev_log = result.code_selection.get(req_id) or {}
    before = requirement_status(req.id, result.verifications_of(req.id), spec_review_reason(req))
    same_nodes = prev_log.get("nodes_sig") == nodes_signature(cm) if "nodes_sig" in prev_log else (
        saved is not None and set(saved.nodes) == set(cm.nodes))
    reuse = same_nodes and before.status != Status.NOT_FOUND
    selection = _previous_selection(prev_log, cm) if reuse else None
    outcomes, verify_usages, shown, selection_log = _verify_requirement(req, items, cm, result.requirements, selection)
    for u in verify_usages:   # 코드 요약은 프로젝트 공통이라 요구사항 ID 를 붙이지 않는다
        u.requirement_id = u.requirement_id or req_id

    item_ids = {it.id for it in items}
    result.verifications = [v for v in result.verifications if v.checklist_item_id not in item_ids]
    for item_id in item_ids:
        result.grounding_problems.pop(item_id, None)
    for outcome in outcomes:
        result.verifications.append(outcome.verification)
        if outcome.grounding_problems:
            result.grounding_problems[outcome.verification.checklist_item_id] = outcome.grounding_problems
    result.shown_code[req_id] = shown
    result.code_selection[req_id] = selection_log
    return usages + verify_usages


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
    batch_store: batching.BatchStore | None = None,
    on_batch_status: Callable[[batching.BatchStatus], None] | None = None,
) -> RunResult:
    """only_prefixes: 예 ["LOGIN-001", "NOTICE-002-7"] -> 그 ID 로 시작하는 요구사항만 뒤 단계에 태운다 (실험용, 비용 절약).
    batch: 반값 분석. 모든 LLM 호출을 Message Batches API 로 모아 보낸다 (단가 50%, 단계마다 보통 수 분~1시간).
        batch_store 에 보낸 배치를 남기면, 중간에 끊겨 다시 돌릴 때 같은 요청은 예전 배치 결과를 쓴다 (llm/batching.py).
    on_stage_done: 단계가 하나 끝날 때마다 부른다. API 는 여기서 DB 에 저장해, 전체가 끝나기 전에 앞 단계 결과를 화면에 보여 준다.
    """
    if batch:
        collector = batching.BatchCollector(store=batch_store, on_status=on_batch_status)
        with collector.active():
            return _run_body(spec_text, code_root, stages=stages, scope_paths=scope_paths, existing=existing,
                                 progress=progress, parallel=parallel, source_document=source_document,
                                 only_prefixes=only_prefixes, on_stage_done=on_stage_done)
    return _run_body(spec_text, code_root, stages=stages, scope_paths=scope_paths, existing=existing,
                         progress=progress, parallel=parallel, source_document=source_document,
                         only_prefixes=only_prefixes, on_stage_done=on_stage_done)


def _run_body(
    spec_text, code_root, *, stages, scope_paths, existing, progress, parallel, source_document, only_prefixes, on_stage_done,
) -> RunResult:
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
        if config.CHECKLIST_MODE == "rule":
            # 프로그램으로 만든다 (AI 호출 없음). 같은 기획서 행의 요구사항을 함께 보므로 한꺼번에 만든다
            notify("checklist", 0, len(result.requirements), "체크리스트 만드는 중 (AI 없이)")
            result.checklist, _ = make_rule_checklist(result.requirements)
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
        outputs = _verify_all(result.requirements, result.items_of, cm, all_requirements, parallel, notify)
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
    # 1층: 기획서만 보고 (판정 무관). 2층 (0.3.14): 판정이 불일치·부분구현인 항목만, 판정 이유가 말하는 차이를 겨냥.
    if "tests" in stages:
        result.test_cases = []

        def _gen(req: Requirement) -> tuple[list[TestCase], list[TestCase], list[UsageRecord]]:
            items, vers = result.items_of(req.id), result.verifications_of(req.id)
            base, usage = generate_tests(req, items, vers)
            diffs, diff_usage = generate_diff_tests(req, items, vers, base)
            return base, diffs, [usage] + ([diff_usage] if diff_usage else [])

        outputs = _map_requirements(result.requirements, _gen, parallel, notify, "tests")
        diffs_of: dict[str, list[TestCase]] = {}
        for req, (base, diffs, usages) in zip(result.requirements, outputs):
            result.test_cases.extend(base)
            diffs_of[req.id] = diffs
            _track(usages, req.id)
        # 0.3.10: 같은 화면에서 요구사항마다 반복된 서버 오류·권한 등 기획 질문을 화면당 하나로 합친다 (1층만)
        result.test_cases, merged = merge_screen_questions(
            result.test_cases, {r.id: getattr(r, "screen", "") or "" for r in result.requirements})
        if merged:
            log.info("[tests] 화면 공통 기획 질문 %d개 합침", merged)
        # 2층은 각 요구사항의 1층 테스트 바로 뒤에 둔다
        ordered: list[TestCase] = []
        for req in result.requirements:
            ordered += [t for t in result.test_cases if t.requirement_id == req.id] + diffs_of.get(req.id, [])
        ordered += [t for t in result.test_cases if t.requirement_id not in diffs_of]
        result.test_cases = ordered
        notify("tests", len(result.requirements), len(result.requirements), f"테스트 {len(result.test_cases)}개")
        stage_done("tests", result)

    return result
