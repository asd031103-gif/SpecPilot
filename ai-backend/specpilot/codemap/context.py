"""3단계 맥락 확장: 고른 컴포넌트 + 의존 코드를 판정용 코드 조각(CodeChunk) 목록으로 만든다.

- 고른 노드는 원문 전체.
- 의존(deps)은 dep_depth 단계까지. 아래 연결은 "같은 기능의 연장"이라 깊이를 세지 않는다:
    * 같은 파일의 함수·상수 (validateSignup, PASSWORD_PATTERN)
    * 훅 → 그 컨텍스트를 내려주는 Provider (useAuth → AuthProvider)
    * 클라이언트 API 함수 → 이어진 서버 라우트 (authApi.login → POST /login)   [follow_server 일 때만]
    * 서버 라우트 → 핸들러가 부르는 서비스 함수 (POST /login → authService.login)  [follow_server 일 때만]
- 합계가 token_cap 을 넘으면 깊은 의존부터 시그니처(첫 줄들)나 요약으로 줄인다.
- 고른 화면 노드가 쓰는 클래스의 CSS 규칙을 style_cap 안에서 따로 붙인다 (styles.pick_style_nodes).

결과는 기존 판정 코드(format_chunks, grounding)를 그대로 쓸 수 있도록 CodeChunk 로 돌려준다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from specpilot.code.chunk import CodeChunk, estimate_tokens
from specpilot.codemap.indexer import CodeMap, CodeNode
from specpilot.codemap.styles import pick_style_nodes

SIGNATURE_LINES = 3


@dataclass
class ContextItem:
    node_id: str
    depth: int
    mode: str          # full | signature | summary
    reason: str        # selected | dep | provider | server | same_file


@dataclass
class ContextResult:
    chunks: list[CodeChunk]
    items: list[ContextItem]
    tokens: int
    truncated: list[str] = field(default_factory=list)   # 시그니처/요약으로 줄인 노드


class _Source:
    """파일 줄 캐시."""

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self._lines: dict[str, list[str]] = {}

    def lines(self, path: str) -> list[str]:
        if path not in self._lines:
            self._lines[path] = (self.root / path).read_text(encoding="utf-8", errors="replace").split("\n")
        return self._lines[path]

    def chunk(self, node: CodeNode, mode: str) -> CodeChunk:
        lines = self.lines(node.file)
        end = node.end_line if mode == "full" else min(node.end_line, node.start_line + SIGNATURE_LINES - 1)
        text = "\n".join(lines[node.start_line - 1:end])
        if mode == "summary" and node.summary:
            text = f"// (요약) {node.summary}"
            end = node.start_line
        return CodeChunk(file=node.file, start_line=node.start_line, end_line=end, symbol=node.name, text=text)


def _edges(cm: CodeMap, node: CodeNode, follow_server: bool) -> list[tuple[str, int, str]]:
    """(다음 노드, 깊이 증가, 이유)"""
    out: list[tuple[str, int, str]] = []
    for d in node.deps:
        dn = cm.nodes.get(d)
        if dn is None:
            continue
        if dn.file == node.file:
            out.append((d, 0, "same_file"))
        elif node.kind == "hook" and dn.kind == "component" and dn.role == "store":
            out.append((d, 0, "provider"))
        elif node.kind == "server_route":
            if follow_server:
                out.append((d, 0, "server"))
        elif dn.role == "server_logic" and not follow_server:
            continue
        else:
            out.append((d, 1, "dep"))
    if follow_server:
        out += [(s, 0, "server") for s in node.server_routes]
    return out


def expand_context(
    cm: CodeMap,
    selected: list[str],
    *,
    dep_depth: int = 1,
    follow_server: bool = True,
    token_cap: int = 12000,
    style_cap: int = 0,
) -> ContextResult:
    src = _Source(cm.root)
    best_depth: dict[str, tuple[int, str]] = {}
    frontier = [(nid, 0, "selected") for nid in selected if nid in cm.nodes]
    # 0-1 BFS: 깊이 0 연결을 먼저 따라간다
    while frontier:
        nid, depth, reason = frontier.pop(0)
        if nid in best_depth and best_depth[nid][0] <= depth:
            continue
        best_depth[nid] = (depth, reason)
        if cm.nodes[nid].role == "guard":
            # React 가드·라우터는 그 파일만 본다. 따라가면 로그인 상태 확인용 useAuth → AuthProvider → 로그인 API 처럼
            # 요구사항과 상관없는 코드가 줄줄이 붙는다 (회원가입 화면에 로그인 처리 코드 약 1,400토큰).
            continue
        for nxt, cost, why in _edges(cm, cm.nodes[nid], follow_server):
            nd = depth + cost
            if nd > dep_depth:
                continue
            item = (nxt, nd, why)
            if cost == 0:
                frontier.insert(0, item)
            else:
                frontier.append(item)

    order = sorted(best_depth.items(), key=lambda kv: (kv[1][0], kv[1][1] != "selected", kv[0]))
    items: list[ContextItem] = []
    chunks: list[CodeChunk] = []
    truncated: list[str] = []
    used = 0
    for nid, (depth, reason) in order:
        node = cm.nodes[nid]
        if node.kind == "value" and node.line_count > 40 and reason != "selected":
            mode = "signature"           # 큰 설정 객체·데이터 상수는 앞부분만
        else:
            mode = "full"
        chunk = src.chunk(node, mode)
        cost = estimate_tokens(chunk.text)
        if reason != "selected" and used + cost > token_cap:
            mode = "summary" if node.summary else "signature"
            chunk = src.chunk(node, mode)
            cost = estimate_tokens(chunk.text)
            truncated.append(nid)
        items.append(ContextItem(node_id=nid, depth=depth, mode=mode, reason=reason))
        chunks.append(chunk)
        used += cost
    # 고른 화면 노드가 쓰는 클래스의 CSS 규칙 (token_cap 과 따로 style_cap 안에서)
    for nid in pick_style_nodes(cm, [n for n in selected if n in cm.nodes], style_cap):
        chunk = src.chunk(cm.nodes[nid], "full")
        items.append(ContextItem(node_id=nid, depth=0, mode="full", reason="style"))
        chunks.append(chunk)
        used += estimate_tokens(chunk.text)
    return ContextResult(chunks=_merge(chunks), items=items, tokens=used, truncated=truncated)


def _merge(chunks: list[CodeChunk]) -> list[CodeChunk]:
    """같은 파일에서 겹치는 조각을 합친다 (서버 라우트 노드는 파일 안 다른 노드와 겹치지 않지만 안전하게)."""
    out: list[CodeChunk] = []
    for c in sorted(chunks, key=lambda c: (c.file, c.start_line, -c.end_line)):
        if out and out[-1].file == c.file and c.start_line <= out[-1].end_line:
            continue   # 이미 더 큰 조각에 포함
        out.append(c)
    return out
