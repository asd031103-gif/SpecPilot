"""JS/JSX/TS/TSX 파일 하나를 tree-sitter 로 읽어 구조 정보(ParsedFile)를 뽑는다.

뽑는 것:
- import (어떤 파일의 어떤 이름을 가져오는지)
- 최상위 선언 (컴포넌트·훅·함수·클래스·상수) 과 그 줄 범위. 청킹은 이 경계를 그대로 쓴다.
- 선언마다: 렌더하는 컴포넌트(<Foo/>), 부르는 훅(useX), 이벤트 핸들러(onClick=...), 화면 문구, HTTP 호출
- react-router 라우트 (<Route path element/> 와 createBrowserRouter([{path, element}]))
- Express 라우트 (router.post("/login") 와 app.use("/api/auth", authRoutes))

LLM 을 부르지 않는다.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from functools import lru_cache

HTTP_METHODS = {"get", "post", "put", "delete", "patch"}
# 화면 문구로 볼 JSX 속성
TEXT_ATTRS = {"placeholder", "title", "alt", "label", "aria-label", "helperText", "message"}
_HANGUL = re.compile(r"[가-힣]")


@dataclass
class Import:
    source: str                      # import 문자열 그대로 ("../api/authApi.js", "react")
    names: dict[str, str]            # 로컬 이름 -> 원래 이름 (default 는 "default", namespace 는 "*")
    line: int


@dataclass
class Symbol:
    name: str
    kind: str                        # component | hook | function | class | value
    start_line: int
    end_line: int
    exported: bool = False
    is_default: bool = False
    renders: list[str] = field(default_factory=list)       # 렌더하는 대문자 JSX 태그
    hooks: list[str] = field(default_factory=list)         # 부르는 useX
    calls: list[str] = field(default_factory=list)         # 부르는 함수 이름 (식별자, obj.method)
    handlers: list[str] = field(default_factory=list)      # "onClick=handleSubmit"
    ui_texts: list[str] = field(default_factory=list)      # JSX 텍스트, 문구 속성, 한글 문자열
    http_calls: list[str] = field(default_factory=list)    # "POST /auth/login"

    @property
    def line_count(self) -> int:
        return self.end_line - self.start_line + 1


@dataclass
class RouteDef:
    path: str
    components: list[str]            # element 안의 대문자 태그를 바깥→안 순서로 (가드·레이아웃 포함)
    line: int


@dataclass
class ServerRoute:
    method: str                      # GET, POST ...
    path: str                        # 라우터 기준 경로 ("/login")
    router: str                      # 라우터 변수 이름 ("router")
    start_line: int
    end_line: int
    calls: list[str] = field(default_factory=list)


@dataclass
class Mount:
    prefix: str                      # "/api/auth"
    target: str                      # 연결한 라우터 로컬 이름 ("authRoutes")
    line: int


@dataclass
class ParsedFile:
    path: str
    sha256: str
    line_count: int
    imports: list[Import] = field(default_factory=list)
    symbols: list[Symbol] = field(default_factory=list)
    routes: list[RouteDef] = field(default_factory=list)
    server_routes: list[ServerRoute] = field(default_factory=list)
    mounts: list[Mount] = field(default_factory=list)
    base_urls: list[str] = field(default_factory=list)    # axios.create({baseURL: "/api"})
    errors: int = 0                                       # tree-sitter 가 못 읽은 구간 수


@lru_cache(maxsize=2)
def _parser(dialect: str):
    import tree_sitter_typescript as tst
    from tree_sitter import Language, Parser

    lang = tst.language_typescript() if dialect == "ts" else tst.language_tsx()
    return Parser(Language(lang))


def _text(node, src: bytes) -> str:
    return src[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _string_value(node, src: bytes) -> str | None:
    """문자열·템플릿 리터럴의 값. 템플릿의 ${...} 는 :param 으로 바꾼다."""
    if node is None:
        return None
    if node.type == "string":
        return _text(node, src)[1:-1]
    if node.type == "template_string":
        out = []
        for ch in node.children:
            if ch.type == "string_fragment":
                out.append(_text(ch, src))
            elif ch.type == "template_substitution":
                out.append(":param")
        return "".join(out)
    return None


def _walk(node):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


def _jsx_name(node, src: bytes) -> str:
    name = node.child_by_field_name("name")
    return _text(name, src) if name is not None else ""


def _first_arg(call):
    args = call.child_by_field_name("arguments")
    if args is None:
        return None
    named = [c for c in args.children if c.is_named]
    return named[0] if named else None


def _uniq(items: list[str]) -> list[str]:
    seen: dict[str, None] = {}
    for it in items:
        if it and it not in seen:
            seen[it] = None
    return list(seen)


def _collect(sym: Symbol, node, src: bytes) -> bool:
    """선언 노드 안을 훑어 sym 을 채운다. JSX 가 있으면 True."""
    has_jsx = False
    for n in _walk(node):
        t = n.type
        if t in ("jsx_opening_element", "jsx_self_closing_element"):
            has_jsx = True
            name = _jsx_name(n, src)
            if name[:1].isupper():
                sym.renders.append(name)
        elif t == "jsx_attribute":
            parts = [c for c in n.children if c.is_named]
            if not parts:
                continue
            attr = _text(parts[0], src)
            value = parts[1] if len(parts) > 1 else None
            if attr.startswith("on") and attr[2:3].isupper() and value is not None:
                expr = _text(value, src).strip("{}").strip()
                sym.handlers.append(f"{attr}={expr[:60]}")
            elif attr in TEXT_ATTRS and value is not None:
                s = _string_value(value, src)
                if s:
                    sym.ui_texts.append(s)
        elif t == "jsx_text":
            s = " ".join(_text(n, src).split())
            if s and any(ch.isalnum() for ch in s):
                sym.ui_texts.append(s)
        elif t in ("string", "template_string") and n.parent is not None and n.parent.type != "import_statement":
            s = _string_value(n, src)
            if s and _HANGUL.search(s):
                sym.ui_texts.append(s)
        elif t == "call_expression":
            fn = n.child_by_field_name("function")
            if fn is None:
                continue
            if fn.type == "identifier":
                name = _text(fn, src)
                sym.calls.append(name)
                if name.startswith("use") and name[3:4].isupper():
                    sym.hooks.append(name)
                elif name == "fetch":
                    url = _string_value(_first_arg(n), src)
                    if url:
                        sym.http_calls.append(f"GET {url}")
            elif fn.type == "member_expression":
                obj = fn.child_by_field_name("object")
                prop = fn.child_by_field_name("property")
                if obj is None or prop is None:
                    continue
                prop_name = _text(prop, src)
                obj_name = _text(obj, src)
                sym.calls.append(f"{obj_name}.{prop_name}" if obj.type == "identifier" else prop_name)
                if prop_name in HTTP_METHODS and obj.type == "identifier":
                    url = _string_value(_first_arg(n), src)
                    if url is not None and (url.startswith("/") or url.startswith("http")):
                        sym.http_calls.append(f"{prop_name.upper()} {url}")
    sym.renders = _uniq(sym.renders)
    sym.hooks = _uniq(sym.hooks)
    sym.calls = _uniq(sym.calls)
    sym.handlers = _uniq(sym.handlers)
    sym.ui_texts = _uniq(sym.ui_texts)
    sym.http_calls = _uniq(sym.http_calls)
    return has_jsx


def _kind(name: str, value_node, has_jsx: bool) -> str:
    is_fn = value_node is not None and value_node.type in (
        "function_declaration", "arrow_function", "function_expression", "function", "generator_function_declaration",
    )
    if name.startswith("use") and name[3:4].isupper() and is_fn:
        return "hook"
    if name[:1].isupper() and has_jsx:
        return "component"
    if value_node is not None and value_node.type in ("class_declaration", "class"):
        return "class"
    if is_fn:
        return "function"
    # memo(...), forwardRef(...) 로 감싼 컴포넌트
    if name[:1].isupper() and has_jsx:
        return "component"
    return "value"


def _declarations(stmt, src: bytes):
    """최상위 문장 하나에서 (이름, 값 노드, 전체 노드, exported, default) 를 낸다."""
    exported = is_default = False
    node = stmt
    if stmt.type == "export_statement":
        exported = True
        is_default = any(c.type == "default" for c in stmt.children)
        decl = stmt.child_by_field_name("declaration")
        if decl is None:
            value = stmt.child_by_field_name("value")
            if value is not None and is_default:
                # export default memo(Foo) / export default () => ...
                name = _text(value, src) if value.type == "identifier" else "default"
                if value.type != "identifier":
                    yield name, value, stmt, exported, is_default
            return
        node = decl
    if node.type in ("function_declaration", "generator_function_declaration", "class_declaration", "abstract_class_declaration"):
        name_node = node.child_by_field_name("name")
        yield (_text(name_node, src) if name_node else "default"), node, stmt, exported, is_default
    elif node.type in ("lexical_declaration", "variable_declaration"):
        for d in node.children:
            if d.type == "variable_declarator":
                name_node = d.child_by_field_name("name")
                if name_node is None or name_node.type != "identifier":
                    continue
                yield _text(name_node, src), d.child_by_field_name("value"), stmt, exported, is_default


def _parse_import(stmt, src: bytes) -> Import | None:
    source = _string_value(stmt.child_by_field_name("source"), src)
    if source is None:
        return None
    names: dict[str, str] = {}
    for n in _walk(stmt):
        if n.type == "import_clause":
            for c in n.children:
                if c.type == "identifier":
                    names[_text(c, src)] = "default"
        elif n.type == "import_specifier":
            orig = n.child_by_field_name("name")
            alias = n.child_by_field_name("alias")
            if orig is not None:
                names[_text(alias or orig, src)] = _text(orig, src)
        elif n.type == "namespace_import":
            ids = [c for c in n.children if c.type == "identifier"]
            if ids:
                names[_text(ids[0], src)] = "*"
    return Import(source=source, names=names, line=stmt.start_point[0] + 1)


def _jsx_components_outer_to_inner(node, src: bytes) -> list[str]:
    out = []
    for n in _walk(node):
        if n.type in ("jsx_opening_element", "jsx_self_closing_element"):
            name = _jsx_name(n, src)
            if name[:1].isupper():
                out.append(name)
    return out


def _collect_routes(root, src: bytes) -> list[RouteDef]:
    routes: list[RouteDef] = []
    for n in _walk(root):
        # <Route path="/login" element={<Guard><LoginPage/></Guard>} />
        if n.type in ("jsx_opening_element", "jsx_self_closing_element") and _jsx_name(n, src) == "Route":
            path, comps = "", []
            for attr in n.children:
                if attr.type != "jsx_attribute":
                    continue
                parts = [c for c in attr.children if c.is_named]
                if len(parts) < 2:
                    continue
                key = _text(parts[0], src)
                if key == "path":
                    path = _string_value(parts[1], src) or _text(parts[1], src).strip("{}\"'")
                elif key in ("element", "Component", "component"):
                    comps = _jsx_components_outer_to_inner(parts[1], src) or [_text(parts[1], src).strip("{} ")]
            if any(a.type == "jsx_attribute" and _text(a, src) == "index" for a in n.children) and not path:
                path = "(index)"
            if comps:
                routes.append(RouteDef(path=path, components=comps, line=n.start_point[0] + 1))
        # createBrowserRouter([{ path: "/x", element: <X/> }])
        elif n.type == "object":
            path, comps = None, []
            for pair in n.children:
                if pair.type != "pair":
                    continue
                key = _text(pair.child_by_field_name("key"), src).strip("\"'")
                val = pair.child_by_field_name("value")
                if key == "path":
                    path = _string_value(val, src)
                elif key in ("element", "Component", "component") and val is not None:
                    comps = _jsx_components_outer_to_inner(val, src) or [_text(val, src)]
            if path is not None and comps:
                routes.append(RouteDef(path=path, components=comps, line=n.start_point[0] + 1))
    return routes


def _collect_server(root, src: bytes) -> tuple[list[ServerRoute], list[Mount], list[str]]:
    routes: list[ServerRoute] = []
    mounts: list[Mount] = []
    # Router() / express() / express.Router() 로 만든 변수만 서버 라우터로 본다.
    # 그래야 클라이언트의 httpClient.post("/auth/login", body) 를 서버 라우트로 착각하지 않는다.
    routers: set[str] = set()
    for n in _walk(root):
        if n.type == "variable_declarator":
            name, value = n.child_by_field_name("name"), n.child_by_field_name("value")
            if name is not None and value is not None and value.type == "call_expression":
                fn = value.child_by_field_name("function")
                if fn is not None and _text(fn, src) in ("Router", "express", "express.Router", "Fastify", "fastify"):
                    routers.add(_text(name, src))
    if not routers:
        return routes, mounts, _base_urls(root, src)
    for n in _walk(root):
        if n.type != "call_expression":
            continue
        fn = n.child_by_field_name("function")
        if fn is None or fn.type != "member_expression":
            continue
        obj, prop = fn.child_by_field_name("object"), fn.child_by_field_name("property")
        if obj is None or prop is None or obj.type != "identifier" or _text(obj, src) not in routers:
            continue
        method = _text(prop, src)
        args = n.child_by_field_name("arguments")
        named = [c for c in args.children if c.is_named] if args is not None else []
        first = _string_value(named[0], src) if named else None
        if method in HTTP_METHODS and first is not None and first.startswith("/") and len(named) >= 2:
            sym = Symbol(name="", kind="route", start_line=0, end_line=0)
            for a in named[1:]:
                _collect(sym, a, src)
            routes.append(ServerRoute(method=method.upper(), path=first, router=_text(obj, src),
                                      start_line=n.start_point[0] + 1, end_line=n.end_point[0] + 1, calls=sym.calls))
        elif method == "use" and first is not None and len(named) >= 2 and named[-1].type == "identifier":
            mounts.append(Mount(prefix=first, target=_text(named[-1], src), line=n.start_point[0] + 1))
    return routes, mounts, _base_urls(root, src)


def _base_urls(root, src: bytes) -> list[str]:
    out = []
    for n in _walk(root):
        if n.type == "pair" and _text(n.child_by_field_name("key"), src).strip("\"'") in ("baseURL", "baseUrl"):
            v = _string_value(n.child_by_field_name("value"), src)
            if v is not None:
                out.append(v)
    return out


def parse_js(path: str, text: str) -> ParsedFile:
    """파일 하나를 읽는다. path 는 저장소 루트 기준 상대 경로."""
    src = text.encode("utf-8")
    dialect = "ts" if path.endswith(".ts") and not path.endswith(".d.ts") else "tsx"
    tree = _parser(dialect).parse(src)
    root = tree.root_node
    pf = ParsedFile(path=path, sha256=hashlib.sha256(src).hexdigest(), line_count=text.count("\n") + 1)
    pf.errors = sum(1 for n in _walk(root) if n.type == "ERROR" or n.is_missing)

    for stmt in root.children:
        if stmt.type == "import_statement":
            imp = _parse_import(stmt, src)
            if imp:
                pf.imports.append(imp)
            continue
        for name, value, whole, exported, is_default in _declarations(stmt, src):
            sym = Symbol(name=name, kind="value", start_line=whole.start_point[0] + 1, end_line=whole.end_point[0] + 1,
                         exported=exported, is_default=is_default)
            has_jsx = _collect(sym, whole, src)
            sym.kind = _kind(name, value if value is not None else whole, has_jsx)
            pf.symbols.append(sym)

    # export default Foo; 처럼 따로 내보낸 경우
    for stmt in root.children:
        if stmt.type == "export_statement" and any(c.type == "default" for c in stmt.children):
            value = stmt.child_by_field_name("value")
            if value is not None and value.type == "identifier":
                target = _text(value, src)
                for s in pf.symbols:
                    if s.name == target:
                        s.exported = s.is_default = True
        elif stmt.type == "export_statement" and stmt.child_by_field_name("declaration") is None:
            for spec in _walk(stmt):
                if spec.type == "export_specifier":
                    nm = spec.child_by_field_name("name")
                    for s in pf.symbols:
                        if nm is not None and s.name == _text(nm, src):
                            s.exported = True

    pf.routes = _collect_routes(root, src)
    pf.server_routes, pf.mounts, pf.base_urls = _collect_server(root, src)
    return pf


def scan_module(path: str, text: str) -> Symbol:
    """파일 전체를 하나의 Symbol 로 훑는다.

    서버 렌더링 화면의 정적 JS(document.addEventListener(...) 안에 모든 코드가 있는 형태)처럼
    최상위 선언이 없거나 적은 파일용이다.
    """
    src = text.encode("utf-8")
    dialect = "ts" if path.endswith(".ts") and not path.endswith(".d.ts") else "tsx"
    root = _parser(dialect).parse(src).root_node
    sym = Symbol(name="(script)", kind="script", start_line=1, end_line=text.count("\n") + 1)
    _collect(sym, root, src)
    # addEventListener("input", handler) 도 이벤트 핸들러로 본다
    for n in _walk(root):
        if n.type == "call_expression":
            fn = n.child_by_field_name("function")
            if fn is not None and fn.type == "member_expression":
                prop = fn.child_by_field_name("property")
                if prop is not None and _text(prop, src) == "addEventListener":
                    ev = _string_value(_first_arg(n), src)
                    obj = fn.child_by_field_name("object")
                    if ev:
                        sym.handlers.append(f"{_text(obj, src)[:40]}:{ev}")
    sym.handlers = _uniq(sym.handlers)
    return sym
