"""1단계 사전 인덱싱: 라우트 → 화면 → 컴포넌트 → 의존 코드 트리 (CodeMap).

LLM 을 부르지 않는 부분만 여기 있다 (요약은 summarizer.py).

노드 ID 는 "파일경로#이름" (예: client/src/pages/auth/LoginPage.jsx#LoginPage).
서버 라우트 노드는 "파일경로#POST /login" 이다.

흐름:
  1. 저장소의 JS/TS 파일을 tree-sitter 로 읽는다 (js_parser).
  2. import 를 실제 파일로 풀어 "이 파일에서 Foo 라고 부르는 것이 어느 노드인지" 표를 만든다.
  3. 라우팅 방식을 감지하고 (react-router / Next.js / 폴더 규칙) 라우트마다 화면 컴포넌트를 정한다.
  4. 화면에서 렌더하는 컴포넌트를 따라 내려가 화면별 컴포넌트 목록을 만든다.
  5. 노드마다 1단계 의존(훅·API 함수·컨텍스트·유틸·같은 파일 함수/상수)을 기록한다.
  6. 클라이언트 HTTP 호출(POST /auth/login)을 서버 라우트(app.use("/api/auth") + router.post("/login"))에 잇는다.
"""
from __future__ import annotations

import json
import os
import posixpath
import re
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path

from specpilot.code.loader import load_repo
from specpilot.codemap.js_parser import ParsedFile, Symbol, parse_js

JS_SUFFIXES = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")
_RESOLVE_TRY = ("", ".js", ".jsx", ".ts", ".tsx", "/index.js", "/index.jsx", "/index.ts", "/index.tsx")


@dataclass
class CodeNode:
    id: str
    file: str
    name: str
    kind: str              # component | hook | function | class | value | server_route | header | style
    start_line: int
    end_line: int
    file_sha256: str
    role: str = ""         # page | guard | layout | component | hook | api | store | util | server_route | server_logic
    exported: bool = False
    renders: list[str] = field(default_factory=list)      # 노드 ID (프로젝트 안 컴포넌트만)
    deps: list[str] = field(default_factory=list)         # 1단계 의존 노드 ID (훅·API·컨텍스트·유틸·같은 파일 함수)
    http_calls: list[str] = field(default_factory=list)   # "POST /api/auth/login" (baseURL 붙인 것)
    server_routes: list[str] = field(default_factory=list)  # 이어진 서버 라우트 노드 ID
    handlers: list[str] = field(default_factory=list)
    hooks: list[str] = field(default_factory=list)
    ui_texts: list[str] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)      # 화면 코드가 쓰는 CSS 클래스 (styles.add_style_nodes)
    summary: str = ""      # 2단계에서 채움 (저렴한 모델)

    @property
    def line_count(self) -> int:
        return self.end_line - self.start_line + 1


@dataclass
class Screen:
    id: str                         # 화면 컴포넌트 노드 ID
    routes: list[str]               # 이 화면을 여는 경로들
    guards: list[str]               # 감싸는 가드/레이아웃 노드 ID
    components: list[str]           # 화면 컴포넌트 + 렌더하는 하위 컴포넌트 (자기 자신 포함)
    summary: str = ""


@dataclass
class CodeMap:
    root: str
    router: str                     # react-router | next-pages | next-app | folder | none
    files: dict[str, str]           # 경로 -> sha256
    nodes: dict[str, CodeNode]
    screens: dict[str, Screen]
    routes: list[dict]              # [{"path", "screen", "guards", "file", "line"}]
    shared: list[str]               # 화면에 속하지 않지만 앱 전체에 쓰이는 노드 (진입점, Provider, 레이아웃)
    warnings: list[str] = field(default_factory=list)
    summary_key: str = ""           # 요약을 만든 지시문·모델의 지문. 바뀌면 저장된 요약을 버린다 (build.load_or_build)

    def to_json(self) -> dict:
        return {
            "root": self.root, "router": self.router, "files": self.files,
            "nodes": {k: asdict(v) for k, v in self.nodes.items()},
            "screens": {k: asdict(v) for k, v in self.screens.items()},
            "routes": self.routes, "shared": self.shared, "warnings": self.warnings, "summary_key": self.summary_key,
        }

    def save(self, path: str | Path) -> None:
        # 임시 파일에 다 쓴 뒤 바꿔 끼운다. 백그라운드 요약 갱신과 다시 판정이 겹쳐도 반쯤 쓴 파일을 읽지 않게.
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(self.to_json(), ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)

    @classmethod
    def load(cls, path: str | Path) -> "CodeMap":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(root=d["root"], router=d["router"], files=d["files"],
                   nodes={k: CodeNode(**v) for k, v in d["nodes"].items()},
                   screens={k: Screen(**v) for k, v in d["screens"].items()},
                   routes=d["routes"], shared=d["shared"], warnings=d.get("warnings", []),
                   summary_key=d.get("summary_key", ""))


# ---------------------------------------------------------------- 라우팅 방식 감지

def detect_router(root: Path) -> str:
    """package.json 의존성과 폴더 구조로 라우팅 방식을 정한다."""
    deps: set[str] = set()
    for pkg in root.rglob("package.json"):
        if "node_modules" in pkg.parts:
            continue
        try:
            d = json.loads(pkg.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for key in ("dependencies", "devDependencies", "peerDependencies"):
            deps.update((d.get(key) or {}).keys())
    if "next" in deps:
        has_app = any(p.name.startswith("page.") for p in root.rglob("app/**/page.*") if "node_modules" not in p.parts)
        return "next-app" if has_app else "next-pages"
    if deps & {"react-router", "react-router-dom", "@tanstack/react-router"}:
        return "react-router"
    if "react" in deps:
        return "folder"
    return "none"


# ---------------------------------------------------------------- 이름 풀기

def _resolve_import(from_file: str, source: str, files: set[str]) -> str | None:
    if not source.startswith("."):
        return None   # 외부 패키지 (react, axios ...) 또는 별칭(@/...) — 별칭은 아직 미지원
    base = posixpath.normpath(posixpath.join(posixpath.dirname(from_file), source))
    for suf in _RESOLVE_TRY:
        if base + suf in files:
            return base + suf
    return None


def _node_id(path: str, name: str) -> str:
    return f"{path}#{name}"


def _role(node: CodeNode, pf: ParsedFile) -> str:
    p = node.file.lower()
    if node.kind == "server_route":
        return "server_route"
    if node.kind == "hook":
        return "hook"
    if node.http_calls or "/api/" in p or p.startswith("api/"):
        return "api"
    if any(k in p for k in ("/context", "/store", "/stores/", "/redux", "/slices/", "/atoms/")):
        return "store"
    if node.kind == "component":
        if any(k in p for k in ("/guards/", "/guard", "route")) and "page" not in p:
            return "guard"
        if "/layout" in p:
            return "layout"
        if any(k in p for k in ("/pages/", "/views/", "/screens/", "/app/")):
            return "page"
        return "component"
    if any(k in p for k in ("server/", "/routes/", "/services/", "/repositories/", "/controllers/", "/middleware/")):
        return "server_logic"
    return "util"


def _norm_url(url: str) -> str:
    url = url.split("?", 1)[0].rstrip("/") or "/"
    return re.sub(r"/:[^/]+", "/:p", url)


def _url_matches(call: str, route: str) -> bool:
    c, r = _norm_url(call), _norm_url(route)
    if c == r:
        return True
    pattern = "^" + re.escape(r).replace(re.escape("/:p"), "/[^/]+") + "$"
    return re.match(pattern, c) is not None


# ---------------------------------------------------------------- 메인

def build_codemap(root: str | Path, previous: CodeMap | None = None, scope_paths: list[str] | None = None) -> CodeMap:
    """저장소 하나의 CodeMap 을 만든다. previous 를 주면 해시가 같은 노드의 요약을 이어받는다."""
    root = Path(root)
    code_files = [f for f in load_repo(root, scope_paths) if f.path.endswith(JS_SUFFIXES)]
    parsed: dict[str, ParsedFile] = {f.path: parse_js(f.path, "\n".join(f.lines)) for f in code_files}
    paths = set(parsed)
    warnings: list[str] = []
    for pf in parsed.values():
        if pf.errors:
            warnings.append(f"{pf.path}: tree-sitter 가 읽지 못한 구간 {pf.errors}곳")

    # 노드 만들기
    nodes: dict[str, CodeNode] = {}
    sym_by_file: dict[str, dict[str, Symbol]] = {}
    for path, pf in parsed.items():
        sym_by_file[path] = {s.name: s for s in pf.symbols}
        for s in pf.symbols:
            nid = _node_id(path, s.name)
            nodes[nid] = CodeNode(
                id=nid, file=path, name=s.name, kind=s.kind, start_line=s.start_line, end_line=s.end_line,
                file_sha256=pf.sha256, exported=s.exported, handlers=s.handlers, hooks=s.hooks,
                ui_texts=s.ui_texts, http_calls=list(s.http_calls),
            )
        for r in pf.server_routes:
            nid = _node_id(path, f"{r.method} {r.path}")
            nodes[nid] = CodeNode(id=nid, file=path, name=f"{r.method} {r.path}", kind="server_route",
                                  start_line=r.start_line, end_line=r.end_line, file_sha256=pf.sha256)

    # 파일별 "로컬 이름 -> 노드 ID" 표
    scope: dict[str, dict[str, str]] = {}
    for path, pf in parsed.items():
        table = {s.name: _node_id(path, s.name) for s in pf.symbols}
        for imp in pf.imports:
            target = _resolve_import(path, imp.source, paths)
            if target is None:
                continue
            tsyms = sym_by_file[target]
            for local, orig in imp.names.items():
                if orig == "default":
                    default = next((s for s in tsyms.values() if s.is_default), None)
                    if default is not None:
                        table[local] = _node_id(target, default.name)
                elif orig in tsyms:
                    table[local] = _node_id(target, orig)
        scope[path] = table

    # 렌더·의존 엮기
    for path, pf in parsed.items():
        table = scope[path]
        lines = None
        for s in pf.symbols:
            node = nodes[_node_id(path, s.name)]
            node.renders = [table[r] for r in s.renders if r in table and table[r] != node.id]
            deps: list[str] = []
            for name in s.hooks + [c.split(".")[0] for c in s.calls]:
                nid = table.get(name)
                if nid and nid != node.id and nid not in node.renders and nid not in deps:
                    deps.append(nid)
            # 호출하지 않고 이름만 쓰는 참조도 의존이다:
            # 같은 파일 상수·함수 (PASSWORD_PATTERN, assertPasswordPolicy), 넘겨주기만 하는 import ({ signIn: login })
            if lines is None:
                lines = [""] + _file_lines(code_files, path)
            body = "\n".join(lines[s.start_line:s.end_line + 1])
            for local, oid in table.items():
                if oid != node.id and oid not in deps and oid not in node.renders and re.search(rf"\b{re.escape(local)}\b", body):
                    deps.append(oid)
            node.deps = deps
        for r in pf.server_routes:
            node = nodes[_node_id(path, f"{r.method} {r.path}")]
            node.deps = [table[c.split(".")[0]] for c in r.calls if c.split(".")[0] in table]

    # 컨텍스트: useAuth() 가 쓰는 AuthContext 를 <AuthContext.Provider> 로 내려주는 컴포넌트(AuthProvider)를
    # 의존에 붙인다. 실제 동작(signIn → API 호출)은 Provider 안에 있기 때문이다.
    providers: dict[str, str] = {}   # 컨텍스트 노드 ID -> Provider 컴포넌트 노드 ID
    for path, pf in parsed.items():
        for s in pf.symbols:
            for r in s.renders:
                if r.endswith(".Provider") and r[: -len(".Provider")] in scope[path]:
                    providers[scope[path][r[: -len(".Provider")]]] = _node_id(path, s.name)
    for node in nodes.values():
        for d in list(node.deps):
            p = providers.get(d)
            if p and p != node.id and p not in node.deps:
                node.deps.append(p)

    # baseURL 붙이기 + 서버 라우트 잇기
    base_urls = [u for pf in parsed.values() for u in pf.base_urls]
    base = base_urls[0].rstrip("/") if len(set(base_urls)) == 1 else ""
    if len(set(base_urls)) > 1:
        warnings.append(f"baseURL 이 여러 개입니다 {sorted(set(base_urls))}: 서버 라우트 연결이 일부 빠질 수 있음")
    server_full: list[tuple[str, str, str]] = []   # (method, full path, node id)
    mount_prefix: dict[str, str] = {}               # 라우터 파일 -> 접두사
    for path, pf in parsed.items():
        for m in pf.mounts:
            target = scope[path].get(m.target)
            if target:
                mount_prefix[target.split("#")[0]] = m.prefix
    for path, pf in parsed.items():
        for r in pf.server_routes:
            prefix = mount_prefix.get(path, "")
            full = (prefix.rstrip("/") + r.path) if r.path != "/" or not prefix else prefix
            server_full.append((r.method, full, _node_id(path, f"{r.method} {r.path}")))
    for node in nodes.values():
        if not node.http_calls:
            continue
        node.http_calls = [f"{c.split(' ', 1)[0]} {base + c.split(' ', 1)[1] if c.split(' ', 1)[1].startswith('/') else c.split(' ', 1)[1]}"
                           for c in node.http_calls]
        for call in node.http_calls:
            method, url = call.split(" ", 1)
            for smethod, spath, sid in server_full:
                if smethod == method and _url_matches(url, spath):
                    node.server_routes.append(sid)
        if not node.server_routes and server_full:
            warnings.append(f"{node.id}: {node.http_calls} 에 맞는 서버 라우트를 못 찾음")

    for node in nodes.values():
        node.role = _role(node, parsed[node.file])

    # 라우트 → 화면
    router = detect_router(root)
    routes: list[dict] = []
    screens: dict[str, Screen] = {}
    if router == "react-router":
        for path, pf in parsed.items():
            for r in pf.routes:
                resolved = [scope[path][c] for c in r.components if c in scope[path]]
                if not resolved:
                    continue   # <Navigate> 처럼 프로젝트 컴포넌트가 없는 리다이렉트
                screen_id, guards = resolved[-1], resolved[:-1]
                routes.append({"path": r.path, "screen": screen_id, "guards": guards, "file": path, "line": r.line})
                sc = screens.setdefault(screen_id, Screen(id=screen_id, routes=[], guards=[], components=[]))
                sc.routes.append(r.path)
                sc.guards = list(dict.fromkeys(sc.guards + guards))
        if not routes:
            warnings.append("react-router 를 쓰지만 <Route>/createBrowserRouter 를 찾지 못함: 폴더 규칙으로 대체")
            router = "folder"
    if router in ("next-pages", "next-app", "folder"):
        for node in nodes.values():
            if node.kind == "component" and node.exported and node.role == "page":
                route = _route_from_path(node.file, router)
                if route is None:
                    continue
                routes.append({"path": route, "screen": node.id, "guards": [], "file": node.file, "line": node.start_line})
                screens[node.id] = Screen(id=node.id, routes=[route], guards=[], components=[])

    for sc in screens.values():
        sc.components = _descendants(sc.id, nodes)
        nodes[sc.id].role = "page"
    for g in {g for sc in screens.values() for g in sc.guards}:
        nodes[g].role = "guard"

    # 화면 어디에도 안 속한 컴포넌트 중 진입점·Provider·레이아웃 = 공통
    in_screen = {c for sc in screens.values() for c in sc.components} | {g for sc in screens.values() for g in sc.guards}
    shared = [n.id for n in nodes.values()
              if n.kind == "component" and n.id not in in_screen and n.role in ("layout", "store", "component", "guard")]

    if previous is not None:
        for nid, node in nodes.items():
            old = previous.nodes.get(nid)
            if old is not None and old.file_sha256 == node.file_sha256 and old.summary:
                node.summary = old.summary
        for sid, sc in screens.items():
            old = previous.screens.get(sid)
            if old is not None and old.summary and all(
                previous.nodes.get(c) is not None and previous.nodes[c].file_sha256 == nodes[c].file_sha256 for c in sc.components
            ):
                sc.summary = old.summary

    return CodeMap(root=str(root), router=router, files={p: pf.sha256 for p, pf in parsed.items()},
                   nodes=nodes, screens=screens, routes=routes, shared=shared, warnings=warnings)


def _file_lines(code_files, path: str) -> list[str]:
    for f in code_files:
        if f.path == path:
            return f.lines
    return []


def _descendants(start: str, nodes: dict[str, CodeNode]) -> list[str]:
    out, stack = [], [start]
    while stack:
        nid = stack.pop()
        if nid in out or nid not in nodes:
            continue
        out.append(nid)
        stack.extend(reversed(nodes[nid].renders))
    return out


def _route_from_path(file: str, router: str) -> str | None:
    """Next.js / 폴더 규칙에서 파일 경로를 URL 로 바꾼다."""
    p = file
    for marker in ("/pages/", "/app/", "/views/", "/screens/"):
        if marker in "/" + p:
            p = ("/" + p).split(marker, 1)[1]
            break
    else:
        return None
    p = re.sub(r"\.(jsx?|tsx?)$", "", p)
    if router == "next-app":
        if not p.endswith("page"):
            return None
        p = p[: -len("page")]
    p = re.sub(r"/?index$", "", p)
    p = re.sub(r"\[(\.\.\.)?([^\]]+)\]", r":\2", p)
    return "/" + p.strip("/")
