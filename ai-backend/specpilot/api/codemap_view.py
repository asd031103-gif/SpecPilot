"""코드 분석 탭(화면)에 보여줄 코드 지도 형태.

판정 단계가 저장해 둔 코드 지도(요약 포함)가 있으면 그걸 쓰고, 없으면 트리만 새로 만든다.
트리는 tree-sitter 로만 만들기 때문에 LLM 을 부르지 않는다 (비용 0, 수백 ms).
"""
from __future__ import annotations

from pathlib import PurePosixPath

from specpilot.codemap.build import UnsupportedProjectError, build_any, codemap_path
from specpilot.codemap.context import expand_context
from specpilot.codemap.indexer import CodeMap, CodeNode
from specpilot.config import CONTEXT_DEP_DEPTH, CONTEXT_TOKEN_CAP, STYLE_TOKEN_CAP


def load_codemap(code_root: str, scope_paths: list[str] | None) -> tuple[CodeMap, bool]:
    """(코드 지도, 요약이 들어 있는지). 지원하지 않는 프로젝트면 UnsupportedProjectError."""
    path = codemap_path(code_root, scope_paths)
    if path.exists():
        try:
            cm = CodeMap.load(path)
            return cm, any(n.summary for n in cm.nodes.values()) or any(s.summary for s in cm.screens.values())
        except (OSError, ValueError, TypeError, KeyError):
            pass   # 형식이 바뀐 옛 파일이면 트리만 새로 만든다
    return build_any(code_root, None, scope_paths), False


def _label(node: CodeNode) -> str:
    """Spring 템플릿 노드는 이름이 "(template)" 이라 파일 이름을 대신 쓴다."""
    if node.name.startswith("("):
        return PurePosixPath(node.file).name
    return node.name


def _node_view(node: CodeNode) -> dict:
    return {
        "id": node.id,
        "name": _label(node),
        "file": node.file,
        "kind": node.kind,
        "role": node.role or node.kind,
        "start_line": node.start_line,
        "end_line": node.end_line,
        "summary": node.summary,
        "renders": node.renders,
        "deps": node.deps,
        "http_calls": node.http_calls,
        "server_routes": node.server_routes,
    }


def _screen_context(cm: CodeMap, components: list[str]) -> dict:
    """이 화면을 통째로 골랐을 때 판정 LLM 이 보게 되는 코드.
    판정 단계(pipeline.runner)와 같은 함수·같은 설정으로 계산해서, 화면에 보이는 것과 실제 판정이 어긋나지 않게 한다."""
    selected = list(components) + [n for n in cm.shared if cm.nodes[n].kind == "config"]
    ctx = expand_context(cm, selected, dep_depth=CONTEXT_DEP_DEPTH, token_cap=CONTEXT_TOKEN_CAP, style_cap=STYLE_TOKEN_CAP)
    return {
        "tokens": ctx.tokens,
        "items": [{"id": it.node_id, "depth": it.depth, "mode": it.mode, "reason": it.reason}
                  for it in ctx.items if it.node_id not in components],
    }


def codemap_view(cm: CodeMap, summarized: bool) -> dict:
    screens = []
    for screen in cm.screens.values():
        node = cm.nodes.get(screen.id)
        screens.append({
            "id": screen.id,
            "name": _label(node) if node else screen.id,
            "file": node.file if node else "",
            "routes": screen.routes,
            "guards": screen.guards,
            "components": screen.components,
            "summary": screen.summary or (node.summary if node else ""),
            "context": _screen_context(cm, screen.components),
        })
    screens.sort(key=lambda s: (s["routes"][0] if s["routes"] else "~", s["name"]))

    roles: dict[str, int] = {}
    for node in cm.nodes.values():
        role = node.role or node.kind
        roles[role] = roles.get(role, 0) + 1

    return {
        "supported": True,
        "router": cm.router,
        "summarized": summarized,
        "counts": {"screens": len(cm.screens), "routes": len(cm.routes), "nodes": len(cm.nodes), "files": len(cm.files)},
        "roles": roles,
        "screens": screens,
        "routes": cm.routes,
        "shared": cm.shared,
        "nodes": {node_id: _node_view(node) for node_id, node in cm.nodes.items()},
        "warnings": cm.warnings,
    }


def project_codemap(code_root: str, scope_paths: list[str] | None) -> dict:
    try:
        cm, summarized = load_codemap(code_root, scope_paths)
    except UnsupportedProjectError as err:
        return {"supported": False, "message": str(err)}
    return codemap_view(cm, summarized)


def _describe(cm: CodeMap | None, node_id: str) -> dict:
    """노드 ID 에 사람이 읽을 이름·파일·줄·역할을 붙인다. 코드 지도가 없으면 ID 에서 뽑는다."""
    node = cm.nodes.get(node_id) if cm else None
    if node is None:
        file, _, name = node_id.partition("#")
        return {"id": node_id, "name": name if name and not name.startswith("(") else PurePosixPath(file).name,
                "file": file, "role": "", "start_line": None, "end_line": None}
    return {"id": node_id, "name": _label(node), "file": node.file, "role": node.role or node.kind,
            "start_line": node.start_line, "end_line": node.end_line}


def describe_selection(cm: CodeMap | None, selection: dict | None) -> dict | None:
    """판정 때 고른 화면·컴포넌트와 함께 본 코드(RunResult.code_selection 한 건)를 화면용으로 풀어 쓴다."""
    if not selection:
        return None
    chosen = {c["id"] for c in selection.get("components", [])}
    screens = []
    for s in selection.get("screens", []):
        info = _describe(cm, s["id"])
        info["routes"] = cm.screens[s["id"]].routes if cm and s["id"] in cm.screens else []
        info["reason"] = s.get("reason", "")
        screens.append(info)
    return {
        "found_screen": bool(screens),
        "screens": screens,
        "components": [{**_describe(cm, c["id"]), "reason": c.get("reason", "")} for c in selection.get("components", [])],
        "context": [{**_describe(cm, c["id"]), "depth": c.get("depth", 0), "mode": c.get("mode", "full"), "reason": c.get("reason", "")}
                    for c in selection.get("context", []) if c["id"] not in chosen],
        "context_tokens": selection.get("context_tokens", 0),
    }


def try_load_codemap(code_root: str, scope_paths: list[str] | None) -> CodeMap | None:
    """요구사항 화면에 이름을 붙이는 용도. 지원하지 않는 프로젝트·코드가 없으면 None (ID 로만 표시)."""
    try:
        return load_codemap(code_root, scope_paths)[0]
    except (UnsupportedProjectError, OSError, ValueError):
        return None
