"""파이프라인 오케스트레이터.

    spec_text ─▶ [extract] ─▶ requirements
                 [checklist] ─▶ checklist items
    code_root ─▶ chunk/index ─▶ [verify] ─▶ verifications (+ 요구사항별 집계)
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

from specpilot.code.chunker import chunk_repo
from specpilot.code.formatting import format_chunks
from specpilot.code.loader import load_repo
from specpilot.code.retriever import ChunkIndex
from specpilot.config import DEFAULT_PARALLEL
from specpilot.llm.usage import UsageRecord, UsageTracker
from specpilot.requirements.checklist import make_checklist
from specpilot.requirements.extractor import extract_requirements
from specpilot.schemas import ChecklistItem, Requirement, RequirementStatus, TestCase, Verification
from specpilot.testgen.generator import generate_tests
from specpilot.verification.aggregate import requirement_status
from specpilot.verification.verifier import VerificationOutcome, select_code_for_requirement, verify_item

log = logging.getLogger(__name__)

ALL_STAGES = ("extract", "checklist", "verify", "tests")
# 유빈 담당 1단계만 독립 실행할 때 쓰는 단계 묶음이다.
# ALL_STAGES를 바꾸지 않으므로 이후 코드 분석·검증·테스트 생성은 그대로 유지된다.
STAGE1_STAGES = ("extract", "checklist")
ProgressFn = Callable[[str, int, int, str], None]   # (stage, done, total, message)
T = TypeVar("T")


@dataclass
class RunResult:
    requirements: list[Requirement] = field(default_factory=list)
    checklist: list[ChecklistItem] = field(default_factory=list)
    verifications: list[Verification] = field(default_factory=list)
    test_cases: list[TestCase] = field(default_factory=list)
    shown_code: dict[str, list[dict]] = field(default_factory=dict)   # req_id -> 보여준 조각 [{file,start,end}]
    grounding_problems: dict[str, list[str]] = field(default_factory=dict)  # item_id -> 문제들
    usage: UsageTracker = field(default_factory=UsageTracker)

    # ----- 조회 헬퍼 -----
    def items_of(self, req_id: str) -> list[ChecklistItem]:
        return [it for it in self.checklist if it.requirement_id == req_id]

    def verifications_of(self, req_id: str) -> list[Verification]:
        ids = {it.id for it in self.items_of(req_id)}
        return [v for v in self.verifications if v.checklist_item_id in ids]

    def requirement_statuses(self) -> list[RequirementStatus]:
        return [requirement_status(r.id, self.verifications_of(r.id)) for r in self.requirements]

    # ----- 저장/복원 -----
    def to_dict(self) -> dict:
        return {
            "requirements": [r.model_dump(mode="json") for r in self.requirements],
            "checklist": [c.model_dump(mode="json") for c in self.checklist],
            "verifications": [v.model_dump(mode="json") for v in self.verifications],
            "test_cases": [t.model_dump(mode="json") for t in self.test_cases],
            "shown_code": self.shown_code,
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
) -> list[T]:
    """요구사항마다 fn 을 실행하고 결과를 요구사항 순서대로 돌려준다.

    parallel > 1 이면 스레드 풀로 동시에 돌린다. 진행 알림(notify)은 완료 순서대로 메인 스레드에서만 부른다.
    하나라도 실패하면 나머지를 취소하고 예외를 올린다.
    """
    total = len(reqs)
    results: dict[str, T] = {}
    if parallel <= 1 or total <= 1:
        for i, req in enumerate(reqs, start=1):
            notify(stage, i - 1, total, f"{req.id} 처리 중")
            results[req.id] = fn(req)
        return [results[r.id] for r in reqs]

    pool = ThreadPoolExecutor(max_workers=min(parallel, total))
    try:
        futures = {pool.submit(fn, req): req for req in reqs}
        done = 0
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
    index: ChunkIndex,
) -> tuple[list[VerificationOutcome], list[UsageRecord], list[dict]]:
    """요구사항 하나: 코드 검색 1번 + 항목 수만큼 LLM 호출 (항목은 순서대로: 캐시 재사용)."""
    chunks = select_code_for_requirement(req, items, index)
    shown = [{"file": c.file, "start_line": c.start_line, "end_line": c.end_line, "symbol": c.symbol} for c in chunks]
    code_block = "소스코드 (각 줄 앞의 '파일:줄번호' 를 근거로 그대로 인용할 것):\n" + format_chunks(chunks)
    outcomes: list[VerificationOutcome] = []
    usages: list[UsageRecord] = []
    for item in items:
        outcome, usage = verify_item(item, req, chunks, code_block)
        outcomes.append(outcome)
        if usage is not None:
            usages.append(usage)
    return outcomes, usages, shown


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
) -> RunResult:
    """only_prefixes: 예 ["LOGIN-001", "NOTICE-002-7"] -> 그 ID 로 시작하는 요구사항만 뒤 단계에 태운다 (실험용, 비용 절약)."""
    result = existing or RunResult()
    notify = progress or (lambda stage, done, total, msg: log.info("[%s] %d/%d %s", stage, done, total, msg))

    def _track(u: UsageRecord | list[UsageRecord] | None) -> None:
        if u is None:
            return
        for rec in (u if isinstance(u, list) else [u]):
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
    elif not result.requirements:
        raise ValueError("요구사항이 없습니다. extract 단계를 먼저 실행하세요")

    if only_prefixes:
        keep = [r for r in result.requirements if any(r.id.startswith(p) for p in only_prefixes)]
        if not keep:
            raise ValueError(f"--only 에 해당하는 요구사항이 없습니다: {only_prefixes}")
        result = _subset(result, {r.id for r in keep})
        notify("filter", len(keep), len(keep), f"요구사항 {len(keep)}개만 처리 ({', '.join(only_prefixes)})")

    # ---- 2. 체크리스트 (요구사항별 병렬) ----
    if "checklist" in stages:
        result.checklist, result.verifications, result.test_cases = [], [], []
        outputs = _map_requirements(result.requirements, make_checklist, parallel, notify, "checklist")
        for items, usage in outputs:
            result.checklist.extend(items)
            _track(usage)
        notify("checklist", len(result.requirements), len(result.requirements), f"항목 {len(result.checklist)}개")
    elif ("verify" in stages or "tests" in stages) and not result.checklist:
        raise ValueError("체크리스트가 없습니다. checklist 단계를 먼저 실행하세요")

    # ---- 3. 판정 (요구사항별 병렬, 항목은 순서대로) ----
    if "verify" in stages:
        if code_root is None:
            raise ValueError("verify 단계에는 code_root 가 필요합니다")
        files = load_repo(code_root, scope_paths)
        index = ChunkIndex.build(chunk_repo(files))
        notify("verify", 0, len(result.requirements), f"코드 {len(files)}개 파일, 조각 {len(index.chunks)}개")

        result.verifications, result.shown_code, result.grounding_problems = [], {}, {}
        outputs = _map_requirements(
            result.requirements,
            lambda req: _verify_requirement(req, result.items_of(req.id), index),
            parallel, notify, "verify",
        )
        for req, (outcomes, usages, shown) in zip(result.requirements, outputs):
            result.shown_code[req.id] = shown
            _track(usages)
            for outcome in outcomes:
                result.verifications.append(outcome.verification)
                if outcome.grounding_problems:
                    result.grounding_problems[outcome.verification.checklist_item_id] = outcome.grounding_problems
        notify("verify", len(result.requirements), len(result.requirements), f"항목 {len(result.verifications)}개 판정")

    # ---- 4. 테스트 생성 (요구사항별 병렬) ----
    if "tests" in stages:
        result.test_cases = []
        outputs = _map_requirements(
            result.requirements,
            lambda req: generate_tests(req, result.items_of(req.id), result.verifications_of(req.id)),
            parallel, notify, "tests",
        )
        for tests, usage in outputs:
            result.test_cases.extend(tests)
            _track(usage)
        notify("tests", len(result.requirements), len(result.requirements), f"테스트 {len(result.test_cases)}개")

    return result
