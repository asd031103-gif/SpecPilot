"""반값 분석: 파이프라인의 LLM 호출을 모아 Message Batches API 로 보낸다 (토큰 단가 50%, 결과가 늦게 옴).

파이프라인 코드는 그대로 두고, call_llm 이 '지금 반값 모드인지'(contextvar)를 보고 호출을 여기로 넘긴다.

    with BatchCollector(store=..., on_status=...).active():
        run_pipeline(...)          # 이 안의 call_llm 은 바로 보내지 않고 모였다가 배치로 나간다

동작
- 각 작업 스레드는 call_llm 에서 요청을 맡기고 결과가 올 때까지 기다린다.
- 새 요청이 IDLE_SECONDS 동안 안 들어오면(=지금 보낼 수 있는 요청이 다 모이면) 모인 것을 배치 하나로 보낸다.
  결과가 오면 기다리던 스레드들이 다음 단계로 넘어가고, 그 다음 호출들이 다시 모여 다음 배치가 된다.
  그래서 화면 고르기 → 컴포넌트 고르기 → 판정처럼 이어지는 단계는 배치가 차례로 여러 번 돈다.
- 보낸 배치 ID 와 요청 키(request_key)를 store 에 남긴다. 서버가 꺼졌다 켜져 같은 분석을 다시 돌리면
  같은 요청은 새로 보내지 않고 예전 배치의 결과를 받아 쓴다 (배치 결과는 29일 동안 받을 수 있다).
- 배치 안에서 실패·만료·스키마 불일치인 요청은 그 자리에서 일반 호출로 다시 부른다.
"""
from __future__ import annotations

import contextvars
import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import Executor, Future
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Protocol

log = logging.getLogger(__name__)

IDLE_SECONDS = 3.0      # 이만큼 새 요청이 없으면 모인 요청을 보낸다
POLL_SECONDS = 20.0     # 배치 상태 확인 간격

_current: contextvars.ContextVar[BatchCollector | None] = contextvars.ContextVar("specpilot_batch_collector", default=None)


def current() -> BatchCollector | None:
    return _current.get()


def submit_with_context(pool: Executor, fn: Callable, *args: Any) -> Future:
    """스레드 풀에 일을 맡길 때 반값 모드(contextvar)를 그대로 넘긴다. ThreadPoolExecutor 는 기본으로 넘기지 않는다."""
    return pool.submit(contextvars.copy_context().run, fn, *args)


def custom_id(key: str) -> str:
    """배치 요청 ID. 요청 키에서 만들어 같은 요청은 언제나 같은 ID (다시 돌릴 때 예전 결과를 찾는다)."""
    return "k" + key[:48]


class BatchStore(Protocol):
    """보낸 배치를 남겨 두는 곳 (API 는 DB, CLI 는 없음)."""

    def find(self, key: str) -> str | None: ...                       # 이 요청이 들어 있는 예전 배치 ID
    def add(self, batch_id: str, stage: str, keys: list[str]) -> None: ...
    def ended(self, batch_id: str) -> None: ...


@dataclass
class _Ticket:
    stage: str
    params: dict[str, Any]
    key: str
    done: threading.Event = field(default_factory=threading.Event)
    message: Any = None           # 배치에서 받은 응답 (실패면 None -> 호출부가 일반 호출로 다시 부른다)
    reused: bool = False          # 예전에 보낸 배치의 결과 (이번에는 돈을 내지 않았다)
    error: BaseException | None = None


@dataclass
class BatchStatus:
    round: int = 0                # 지금까지 보낸 배치 수 (예전 배치를 다시 쓴 것 포함)
    waiting: int = 0              # 배치 결과를 기다리는 요청 수
    stages: list[str] = field(default_factory=list)
    since: float = 0.0            # 지금 기다리는 배치 중 가장 먼저 보낸 시각 (epoch)
    reused: int = 0               # 예전 배치 결과를 다시 쓴 요청 수


class BatchCollector:
    def __init__(self, *, store: BatchStore | None = None, on_status: Callable[[BatchStatus], None] | None = None,
                 idle_seconds: float | None = None, poll_seconds: float | None = None):
        self.store = store
        self.on_status = on_status or (lambda s: None)
        self.idle_seconds = IDLE_SECONDS if idle_seconds is None else idle_seconds
        self.poll_seconds = POLL_SECONDS if poll_seconds is None else poll_seconds
        self._lock = threading.Condition()
        self._queue: list[_Ticket] = []
        self._last_submit = 0.0
        self._closed = False
        self._inflight: dict[str, tuple[list[_Ticket], float, str]] = {}   # batch_id -> (요청들, 보낸 시각, 단계)
        self._rounds = 0
        self._reused = 0
        self._flusher: threading.Thread | None = None

    # ------------------------------------------------------------ 사용
    @contextmanager
    def active(self):
        token = _current.set(self)
        try:
            yield self
        finally:
            _current.reset(token)
            with self._lock:
                self._closed = True
                self._lock.notify_all()

    def request(self, stage: str, params: dict[str, Any], key: str) -> tuple[Any, bool]:
        """요청을 맡기고 배치 결과를 기다린다. (Message 또는 못 받았으면 None, 예전 배치를 다시 쓴 것인지)"""
        ticket = _Ticket(stage, params, key)
        with self._lock:
            self._queue.append(ticket)
            self._last_submit = time.monotonic()
            if self._flusher is None:
                self._flusher = threading.Thread(target=self._flush_loop, name="batch-flusher", daemon=True)
                self._flusher.start()
            self._lock.notify_all()
        self._report()
        ticket.done.wait()
        if ticket.error is not None:
            raise ticket.error
        return ticket.message, ticket.reused

    # ------------------------------------------------------------ 내부
    def _flush_loop(self) -> None:
        while True:
            with self._lock:
                while not self._queue or time.monotonic() - self._last_submit < self.idle_seconds:
                    if self._closed and not self._queue:
                        return
                    wait = self.idle_seconds - (time.monotonic() - self._last_submit) if self._queue else None
                    self._lock.wait(timeout=max(0.05, wait) if wait is not None else 1.0)
                group, self._queue = self._queue, []
            try:
                self._send(group)
            except BaseException as err:   # noqa: BLE001 - 보내기 실패는 기다리는 스레드 모두에게 알린다
                log.exception("배치 보내기 실패")
                for t in group:
                    t.error = err
                    t.done.set()

    def _send(self, group: list[_Ticket]) -> None:
        from specpilot.llm.client import _get_client

        client = _get_client()
        # 예전에 보낸 배치에 같은 요청이 있으면 다시 보내지 않는다 (서버가 다시 켜진 뒤 이어서 돌릴 때)
        by_old: dict[str, list[_Ticket]] = {}
        fresh: dict[str, list[_Ticket]] = {}       # custom_id -> 같은 요청들 (한 배치 안에서 같은 요청은 한 번만)
        for t in group:
            old = self.store.find(t.key) if self.store else None
            if old:
                by_old.setdefault(old, []).append(t)
            else:
                fresh.setdefault(custom_id(t.key), []).append(t)

        for batch_id, tickets in by_old.items():
            self._reused += len(tickets)
            for t in tickets:
                t.reused = True
            self._start_waiter(client, batch_id, tickets, tickets[0].stage)
        if fresh:
            requests = [{"custom_id": cid, "params": ts[0].params} for cid, ts in fresh.items()]
            batch = client.messages.batches.create(requests=requests)
            stages = sorted({ts[0].stage for ts in fresh.values()})
            log.info("배치 %s 보냄: 요청 %d개 (%s)", batch.id, len(requests), ", ".join(stages))
            if self.store:
                self.store.add(batch.id, ",".join(stages), [ts[0].key for ts in fresh.values()])
            self._start_waiter(client, batch.id, [t for ts in fresh.values() for t in ts], ",".join(stages))

    def _start_waiter(self, client: Any, batch_id: str, tickets: list[_Ticket], stage: str) -> None:
        with self._lock:
            self._rounds += 1
            self._inflight[batch_id] = (tickets, time.time(), stage)
        self._report()
        threading.Thread(target=self._wait_batch, args=(client, batch_id), name=f"batch-{batch_id[-6:]}", daemon=True).start()

    def _wait_batch(self, client: Any, batch_id: str) -> None:
        tickets = self._inflight[batch_id][0]
        try:
            batch = client.messages.batches.retrieve(batch_id)
            while batch.processing_status != "ended":
                time.sleep(self.poll_seconds)
                batch = client.messages.batches.retrieve(batch_id)
            got: dict[str, Any] = {}
            for item in client.messages.batches.results(batch_id):
                if item.result.type == "succeeded":
                    got[item.custom_id] = item.result.message
            for t in tickets:
                t.message = got.get(custom_id(t.key))   # 없으면(실패·만료) 호출부가 일반 호출로 다시 부른다
            if self.store:
                self.store.ended(batch_id)
        except BaseException as err:   # noqa: BLE001
            log.exception("배치 %s 결과를 받지 못함", batch_id)
            for t in tickets:
                t.error = err
        finally:
            with self._lock:
                self._inflight.pop(batch_id, None)
            for t in tickets:
                t.done.set()
            self._report()

    def status(self) -> BatchStatus:
        with self._lock:
            inflight = list(self._inflight.values())
            return BatchStatus(
                round=self._rounds,
                waiting=sum(len(ts) for ts, _, _ in inflight) + len(self._queue),
                stages=sorted({s for _, _, s in inflight}),
                since=min((at for _, at, _ in inflight), default=0.0),
                reused=self._reused,
            )

    def _report(self) -> None:
        try:
            self.on_status(self.status())
        except Exception:  # noqa: BLE001 - 진행 표시 실패가 분석을 멈추면 안 된다
            log.exception("반값 분석 진행 표시 실패")
