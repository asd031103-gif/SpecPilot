"""LLM 호출별 토큰 사용량과 비용 추적.

모든 호출은 UsageRecord 하나를 남기고, 한 번의 파이프라인 실행은 UsageTracker 에 모은다.
"이번 실행에 얼마 들었나", "어느 단계가 비싼가" 를 여기서 본다.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, field

from specpilot.config import PRICES


@dataclass
class UsageRecord:
    stage: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    requirement_id: str = ""     # 요구사항 하나에 쓰인 호출이면 그 ID (코드 요약처럼 프로젝트 공통이면 빈 값)
    from_cache: bool = False     # 응답 재사용 캐시에서 꺼냄 (API 호출 없음, 비용 0)
    batch: bool = False          # Message Batches API 로 처리 (단가 50%)
    seconds: float = 0.0         # API 요청을 보내고 응답을 받기까지 걸린 시간. 재사용·배치는 0 (배치는 요청별 시간이 없다)

    @property
    def cost_usd(self) -> float:
        p = PRICES.get(self.model)
        if not p:
            return 0.0
        cost = (
            self.input_tokens * p["input"]
            + self.output_tokens * p["output"]
            + self.cache_read_tokens * p["cache_read"]
            + self.cache_write_tokens * p["cache_write"]
        ) / 1_000_000
        return cost * 0.5 if self.batch else cost

    def to_dict(self) -> dict:
        d = asdict(self)
        d["cost_usd"] = round(self.cost_usd, 6)
        return d


@dataclass
class UsageTracker:
    records: list[UsageRecord] = field(default_factory=list)

    def add(self, record: UsageRecord) -> None:
        self.records.append(record)

    @property
    def total_cost_usd(self) -> float:
        return sum(r.cost_usd for r in self.records)

    def summary(self) -> dict:
        by_stage: dict[str, dict] = defaultdict(lambda: {"calls": 0, "reused": 0, "batch_calls": 0, "input_tokens": 0,
                                                         "output_tokens": 0, "cache_read_tokens": 0,
                                                         "cache_write_tokens": 0, "cost_usd": 0.0, "seconds": 0.0})
        for r in self.records:
            s = by_stage[r.stage]
            if r.from_cache:
                s["reused"] += 1
                continue
            s["calls"] += 1
            s["batch_calls"] += r.batch
            s["input_tokens"] += r.input_tokens
            s["output_tokens"] += r.output_tokens
            s["cache_read_tokens"] += r.cache_read_tokens
            s["cache_write_tokens"] += r.cache_write_tokens
            s["cost_usd"] += r.cost_usd
            s["seconds"] += r.seconds
        by_req: dict[str, dict] = {}
        for r in self.records:
            if not r.requirement_id or r.from_cache:
                continue
            q = by_req.setdefault(r.requirement_id, {"calls": 0, "cost_usd": 0.0, "seconds": 0.0, "stages": {}})
            q["calls"] += 1
            q["cost_usd"] += r.cost_usd
            q["seconds"] += r.seconds
            st = q["stages"].setdefault(r.stage, {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0})
            st["input_tokens"] += r.input_tokens
            st["output_tokens"] += r.output_tokens
            st["cache_read_tokens"] += r.cache_read_tokens
        # seconds 는 호출 시간의 합이다. 병렬로 돌면 실제 걸린 시간(벽시계)보다 크다.
        for s in by_stage.values():
            s["cost_usd"] = round(s["cost_usd"], 4)
            s["seconds"] = round(s["seconds"], 1)
        for q in by_req.values():
            q["cost_usd"] = round(q["cost_usd"], 4)
            q["seconds"] = round(q["seconds"], 1)
        return {
            "calls": sum(not r.from_cache for r in self.records),     # 실제 API 호출 수
            "reused": sum(r.from_cache for r in self.records),        # 응답 재사용으로 건너뛴 호출 수
            "total_cost_usd": round(self.total_cost_usd, 4),
            "by_stage": dict(by_stage),
            "by_requirement": by_req,
        }
