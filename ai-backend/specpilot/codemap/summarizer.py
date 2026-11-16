"""1단계 후반: 컴포넌트·화면 한국어 요약 (저렴한 모델).

- 요약 대상은 2단계에서 LLM 이 고를 수 있는 노드, 즉 화면에 속한 컴포넌트(화면 컴포넌트·하위 컴포넌트·템플릿·
  정적 스크립트·화면을 여는 핸들러)뿐이다. 의존 코드(API·서비스·레포지토리)는 고르는 대상이 아니라 자동으로 따라오므로 요약하지 않는다.
- 이미 요약이 있는 노드(파일 해시가 같아 이전 코드 지도에서 이어받은 것)는 다시 요약하지 않는다.
- 코드 조각 여러 개를 SUMMARY_BATCH_TOKENS 안에서 묶어 한 번에 보낸다. 묶음끼리는 병렬로 돈다.
- 화면 요약은 컴포넌트 요약을 모아 만든다 (코드를 다시 보내지 않으므로 싸다).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import BaseModel

from specpilot.llm import batching
from specpilot.code.chunk import estimate_tokens
from specpilot.codemap.indexer import CodeMap, CodeNode
from specpilot.codemap.navigator import clean_key
from specpilot.config import DEFAULT_PARALLEL, SUMMARY_BATCH_TOKENS
from specpilot.llm.client import call_llm
from specpilot.llm.usage import UsageRecord

# 한 노드 원문이 너무 길면 앞부분만 보낸다 (요약용이므로 충분하다)
MAX_NODE_TOKENS = 6000


class NodeSummary(BaseModel):
    key: str
    summary: str


class NodeSummaryList(BaseModel):
    summaries: list[NodeSummary]


class ScreenSummary(BaseModel):
    key: str
    summary: str


class ScreenSummaryList(BaseModel):
    summaries: list[ScreenSummary]


def selectable_nodes(cm: CodeMap) -> list[str]:
    """화면에 속한 노드 (2단계에서 고를 수 있는 것). 여러 화면이 같이 쓰는 노드는 한 번만."""
    out: dict[str, None] = {}
    for sc in cm.screens.values():
        for nid in sc.components:
            out.setdefault(nid, None)
    return list(out)


def _node_source(root: Path, node: CodeNode, cache: dict[str, list[str]]) -> str:
    if node.file not in cache:
        cache[node.file] = (root / node.file).read_text(encoding="utf-8", errors="replace").split("\n")
    text = "\n".join(cache[node.file][node.start_line - 1:node.end_line])
    if estimate_tokens(text) > MAX_NODE_TOKENS:
        # 대략 비율로 자른다
        text = text[: int(len(text) * MAX_NODE_TOKENS / estimate_tokens(text))] + "\n... (이하 생략)"
    return text


def _batches(nodes: list[CodeNode], sources: dict[str, str]) -> list[list[CodeNode]]:
    out: list[list[CodeNode]] = []
    cur: list[CodeNode] = []
    used = 0
    for n in nodes:
        cost = estimate_tokens(sources[n.id])
        if cur and used + cost > SUMMARY_BATCH_TOKENS:
            out.append(cur)
            cur, used = [], 0
        cur.append(n)
        used += cost
    if cur:
        out.append(cur)
    return out


def _summarize_batch(batch: list[CodeNode], sources: dict[str, str]) -> tuple[dict[str, str], UsageRecord]:
    keys = {f"N{i}": n for i, n in enumerate(batch, start=1)}
    parts = []
    for key, n in keys.items():
        parts.append(f"[{key}] 종류: {n.kind} | 이름: {n.name} | 파일: {n.file} (lines {n.start_line}-{n.end_line})\n"
                     f"```\n{sources[n.id]}\n```")
    result, usage = call_llm("summarize_components", ["\n\n".join(parts)], NodeSummaryList)
    got = {clean_key(s.key): s.summary.strip() for s in result.summaries}
    return {keys[k].id: v for k, v in got.items() if k in keys and v}, usage


def _screen_line(cm: CodeMap, sid: str) -> str:
    sc = cm.screens[sid]
    node = cm.nodes[sid]
    comps = "\n".join(f"  - {cm.nodes[c].name} ({cm.nodes[c].kind}): {cm.nodes[c].summary or '(요약 없음)'}"
                      for c in sc.components)
    return f"경로: {', '.join(sc.routes) or '(경로 없음)'} | 화면: {node.name} ({node.file})\n{comps}"


def summarize_codemap(cm: CodeMap, parallel: int = DEFAULT_PARALLEL) -> list[UsageRecord]:
    """요약이 없는 컴포넌트·화면만 요약해 cm 에 채운다. 사용량 기록을 돌려준다."""
    usages: list[UsageRecord] = []
    root = Path(cm.root)
    file_cache: dict[str, list[str]] = {}
    todo = [cm.nodes[n] for n in selectable_nodes(cm) if not cm.nodes[n].summary]
    if todo:
        sources = {n.id: _node_source(root, n, file_cache) for n in todo}
        batches = _batches(todo, sources)
        workers = max(1, len(batches) if batching.current() is not None else min(parallel, len(batches)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [batching.submit_with_context(pool, _summarize_batch, b, sources) for b in batches]
            for summaries, usage in (f.result() for f in futures):
                usages.append(usage)
                for nid, text in summaries.items():
                    cm.nodes[nid].summary = text
        missing = [n.id for n in todo if not n.summary]
        if missing:
            cm.warnings.append(f"요약을 받지 못한 컴포넌트 {len(missing)}개: {missing[:5]}")

    screens = [sid for sid, sc in cm.screens.items() if not sc.summary]
    if screens:
        keys = {f"S{i}": sid for i, sid in enumerate(screens, start=1)}
        text = "\n\n".join(f"[{k}] {_screen_line(cm, sid)}" for k, sid in keys.items())
        result, usage = call_llm("summarize_screens", [text], ScreenSummaryList)
        usages.append(usage)
        for s in result.summaries:
            sid = keys.get(clean_key(s.key))
            if sid:
                cm.screens[sid].summary = s.summary.strip()
    return usages
