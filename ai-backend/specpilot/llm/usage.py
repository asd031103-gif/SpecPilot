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

    @property
    def cost_usd(self) -> float:
        p = PRICES.get(self.model)
        if not p:
            return 0.0
        return (
            self.input_tokens * p["input"]
            + self.output_tokens * p["output"]
            + self.cache_read_tokens * p["cache_read"]
            + self.cache_write_tokens * p["cache_write"]
        ) / 1_000_000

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
        by_stage: dict[str, dict] = defaultdict(lambda: {"calls": 0, "input_tokens": 0, "output_tokens": 0,
                                                         "cache_read_tokens": 0, "cost_usd": 0.0})
        for r in self.records:
            s = by_stage[r.stage]
            s["calls"] += 1
            s["input_tokens"] += r.input_tokens
            s["output_tokens"] += r.output_tokens
            s["cache_read_tokens"] += r.cache_read_tokens
            s["cost_usd"] += r.cost_usd
        for s in by_stage.values():
            s["cost_usd"] = round(s["cost_usd"], 4)
        return {
            "calls": len(self.records),
            "total_cost_usd": round(self.total_cost_usd, 4),
            "by_stage": dict(by_stage),
        }
