"""Java 파일 하나를 tree-sitter 로 읽어 구조 정보(JavaFile)를 뽑는다.

뽑는 것:
- 클래스/인터페이스/enum/record 와 클래스 어노테이션 (@Controller, @Service, @RequestMapping("/x") ...)
- 필드 (이름 -> 타입). 서비스 호출을 따라갈 때 "memberService 는 MemberService" 를 알기 위해서다.
- 메서드마다: 줄 범위, 매핑(GET /login), 반환하는 뷰 이름("auth/login"), 부르는 메서드(obj.method / Class.method / 같은 클래스),
  파라미터 타입(@Valid SignupForm), 한글 문자열(에러 메시지)
- 클래스 머리(선언 ~ 첫 메서드 전): 필드·상수·검증 어노테이션(@Email(message=...))이 있는 곳

LLM 을 부르지 않는다.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from functools import lru_cache

MAPPING_ANNOTATIONS = {
    "GetMapping": "GET", "PostMapping": "POST", "PutMapping": "PUT",
    "DeleteMapping": "DELETE", "PatchMapping": "PATCH", "RequestMapping": "ANY",
}
_HANGUL = re.compile(r"[가-힣]")


@dataclass
class JavaMethod:
    name: str
    start_line: int
    end_line: int
    mappings: list[str] = field(default_factory=list)     # ["GET /login"] (클래스 접두사 포함)
    views: list[str] = field(default_factory=list)        # return "auth/login" 의 뷰 이름 (redirect: 제외)
    redirects: list[str] = field(default_factory=list)    # return "redirect:/login"
    calls: list[tuple[str, str]] = field(default_factory=list)   # (받는 쪽 이름 또는 "", 메서드 이름)
    param_types: list[str] = field(default_factory=list)
    locals: dict[str, str] = field(default_factory=dict)  # 메서드 안의 변수·파라미터 이름 -> 타입 (notice -> Notice)
    handles: list[str] = field(default_factory=list)      # @ExceptionHandler 가 받는 예외 타입
    strings: list[str] = field(default_factory=list)      # 한글 문자열 (메시지)
    annotations: list[str] = field(default_factory=list)
    response_body: bool = False


@dataclass
class JavaClass:
    name: str
    kind: str                       # class | interface | enum | record
    start_line: int
    end_line: int
    header_end: int                 # 첫 메서드 직전 줄 (필드·상수·검증 어노테이션 구간)
    annotations: list[str] = field(default_factory=list)
    prefix: str = ""                # 클래스 @RequestMapping 경로
    fields: dict[str, str] = field(default_factory=dict)   # 필드 이름 -> 타입
    methods: list[JavaMethod] = field(default_factory=list)
    header_strings: list[str] = field(default_factory=list)
    extends: list[str] = field(default_factory=list)


@dataclass
class JavaFile:
    path: str
    sha256: str
    line_count: int
    package: str = ""
    imports: list[str] = field(default_factory=list)
    classes: list[JavaClass] = field(default_factory=list)
    strings: list[str] = field(default_factory=list)       # 파일 안 모든 문자열 (경로 참조 찾기용)
    errors: int = 0


@lru_cache(maxsize=1)
def _parser():
    import tree_sitter_java as tsj
    from tree_sitter import Language, Parser

    return Parser(Language(tsj.language()))


def _text(node, src: bytes) -> str:
    return src[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _walk(node):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


def _string(node, src: bytes) -> str | None:
    if node is None or node.type != "string_literal":
        return None
    t = _text(node, src)
    return t[3:-3] if t.startswith('"""') else t[1:-1]


def _annotation_info(node, src: bytes) -> tuple[str, list[str], dict[str, str]]:
    """(이름, 위치 인자 문자열들, 이름 있는 인자 원문)"""
    name_node = node.child_by_field_name("name")
    name = _text(name_node, src).split(".")[-1] if name_node is not None else ""
    positional: list[str] = []
    named: dict[str, str] = {}
    args = node.child_by_field_name("arguments")
    if args is not None:
        for a in args.children:
            if a.type == "element_value_pair":
                k = a.child_by_field_name("key")
                v = a.child_by_field_name("value")
                if k is not None and v is not None:
                    named[_text(k, src)] = _text(v, src)
                    if _text(k, src) in ("value", "path"):
                        positional += [s for s in (_string(n, src) for n in _walk(v)) if s is not None]
            elif a.is_named:
                positional += [s for s in (_string(n, src) for n in _walk(a)) if s is not None]
    return name, positional, named


def _modifiers_annotations(decl, src: bytes) -> list:
    out = []
    for c in decl.children:
        if c.type == "modifiers":
            out += [m for m in c.children if m.type in ("annotation", "marker_annotation")]
    return out


def _type_name(node, src: bytes) -> str:
    t = _text(node, src)
    t = re.sub(r"<.*>", "", t).strip()
    return t.split(".")[-1].replace("[]", "")


def _collect_locals(body, src: bytes, out: dict[str, str]) -> None:
    """메서드 안의 지역 변수 이름 -> 타입. `Notice notice = ...`, `for (Member m : members)`, `var x = new Foo()`."""
    for n in _walk(body):
        if n.type == "local_variable_declaration":
            t = n.child_by_field_name("type")
            if t is None:
                continue
            tname = _type_name(t, src)
            for d in n.children:
                if d.type != "variable_declarator":
                    continue
                name = d.child_by_field_name("name")
                if name is None:
                    continue
                vtype = tname
                if tname == "var":            # var x = new Foo() 면 Foo, 그 밖의 var 는 타입을 알 수 없다
                    value = d.child_by_field_name("value")
                    ctype = value.child_by_field_name("type") if value is not None and value.type == "object_creation_expression" else None
                    if ctype is None:
                        continue
                    vtype = _type_name(ctype, src)
                out.setdefault(_text(name, src), vtype)
        elif n.type == "enhanced_for_statement":
            t, name = n.child_by_field_name("type"), n.child_by_field_name("name")
            if t is not None and name is not None and _type_name(t, src) != "var":
                out.setdefault(_text(name, src), _type_name(t, src))


def _parse_method(m, src: bytes, prefix: str) -> JavaMethod:
    name_node = m.child_by_field_name("name")
    jm = JavaMethod(name=_text(name_node, src) if name_node else "<init>",
                    start_line=m.start_point[0] + 1, end_line=m.end_point[0] + 1)
    # 어노테이션이 선언보다 위 줄에 있으면 그 줄부터 (tree-sitter 는 modifiers 를 선언에 포함하므로 이미 포함됨)
    for ann in _modifiers_annotations(m, src):
        name, positional, named = _annotation_info(ann, src)
        jm.annotations.append(name)
        if name == "ExceptionHandler":   # @ExceptionHandler(X.class) / ({A.class, B.class})
            args = ann.child_by_field_name("arguments")
            if args is not None:
                for lit in (n for n in _walk(args) if n.type == "class_literal"):
                    t = next((c for c in lit.children if c.is_named), None)
                    if t is not None:
                        jm.handles.append(_type_name(t, src))
        if name == "ResponseBody":
            jm.response_body = True
        if name in MAPPING_ANNOTATIONS:
            method = MAPPING_ANNOTATIONS[name]
            if name == "RequestMapping" and "method" in named:
                found = re.findall(r"RequestMethod\.(\w+)", named["method"])
                method = found[0] if found else "ANY"
            paths = positional or [""]
            for p in paths:
                full = (prefix.rstrip("/") + "/" + p.lstrip("/")).rstrip("/") if p else prefix
                jm.mappings.append(f"{method} {full or '/'}")
    params = m.child_by_field_name("parameters")
    if params is not None:
        for p in params.children:
            if p.type == "formal_parameter":
                t = p.child_by_field_name("type")
                if t is not None:
                    jm.param_types.append(_type_name(t, src))
                    pn = p.child_by_field_name("name")
                    if pn is not None:
                        jm.locals[_text(pn, src)] = _type_name(t, src)
    if "ExceptionHandler" in jm.annotations and not jm.handles:
        jm.handles = [t for t in jm.param_types if t.endswith(("Exception", "Error", "Throwable"))]
    body = m.child_by_field_name("body")
    if body is None:
        return jm
    _collect_locals(body, src, jm.locals)
    for n in _walk(body):
        if n.type == "return_statement":
            for c in n.children:
                s = _string(c, src)
                if s is None and c.type == "binary_expression":   # "redirect:/notices/" + id
                    left = c.child_by_field_name("left")
                    s = _string(left, src)
                if s is None:
                    continue
                if s.startswith("redirect:") or s.startswith("forward:"):
                    jm.redirects.append(s.split(":", 1)[1])
                elif not s.startswith("/") and " " not in s:
                    jm.views.append(s)
        elif n.type == "method_invocation":
            obj = n.child_by_field_name("object")
            name = n.child_by_field_name("name")
            if name is None:
                continue
            recv = ""
            if obj is not None:
                recv = _text(obj, src)
                recv = recv[len("this."):] if recv.startswith("this.") else recv
                if not re.fullmatch(r"[A-Za-z_]\w*", recv):
                    recv = "?"   # 체인 호출 등. 이름만 남긴다
            jm.calls.append((recv, _text(name, src)))
        elif n.type == "object_creation_expression":
            t = n.child_by_field_name("type")
            if t is not None:
                jm.calls.append((_type_name(t, src), "<new>"))
        elif n.type == "method_reference":
            # NoticeListResponse::new, NoticeListResponse::from, memberService::signup
            parts = [c for c in n.children if c.is_named or c.type == "new"]
            if len(parts) >= 2:
                recv = _text(parts[0], src)
                recv = recv[len("this."):] if recv.startswith("this.") else recv
                target = parts[-1]
                name = "<new>" if target.type == "new" else _text(target, src)
                if re.fullmatch(r"[A-Za-z_]\w*", recv):
                    jm.calls.append((_type_name(parts[0], src) if name == "<new>" else recv, name))
        elif n.type == "string_literal":
            s = _string(n, src)
            if s and _HANGUL.search(s):
                jm.strings.append(s)
    jm.calls = list(dict.fromkeys(jm.calls))
    jm.strings = list(dict.fromkeys(jm.strings))
    return jm


def _parse_class(node, src: bytes) -> JavaClass:
    kind = {"class_declaration": "class", "interface_declaration": "interface",
            "enum_declaration": "enum", "record_declaration": "record"}[node.type]
    name_node = node.child_by_field_name("name")
    jc = JavaClass(name=_text(name_node, src) if name_node else "?", kind=kind,
                   start_line=node.start_point[0] + 1, end_line=node.end_point[0] + 1, header_end=node.end_point[0] + 1)
    for ann in _modifiers_annotations(node, src):
        name, positional, _ = _annotation_info(ann, src)
        jc.annotations.append(name)
        if name == "RequestMapping" and positional:
            jc.prefix = "/" + positional[0].strip("/")
    for c in node.children:
        if c.type in ("superclass", "super_interfaces", "extends_interfaces"):
            jc.extends += [_type_name(t, src) for t in _walk(c) if t.type == "type_identifier"]
    body = node.child_by_field_name("body")
    if body is None:
        return jc
    first_method_line = None
    for member in body.children:
        if member.type == "field_declaration":
            t = member.child_by_field_name("type")
            for d in member.children:
                if d.type == "variable_declarator" and t is not None:
                    vn = d.child_by_field_name("name")
                    if vn is not None:
                        jc.fields[_text(vn, src)] = _type_name(t, src)
            for n in _walk(member):
                s = _string(n, src)
                if s and _HANGUL.search(s):
                    jc.header_strings.append(s)
        elif member.type in ("method_declaration", "constructor_declaration", "compact_constructor_declaration"):
            if first_method_line is None:
                first_method_line = member.start_point[0] + 1
            jc.methods.append(_parse_method(member, src, jc.prefix))
    if first_method_line is not None:
        jc.header_end = first_method_line - 1
    return jc


def parse_java(path: str, text: str) -> JavaFile:
    src = text.encode("utf-8")
    root = _parser().parse(src).root_node
    jf = JavaFile(path=path, sha256=hashlib.sha256(src).hexdigest(), line_count=text.count("\n") + 1)
    jf.errors = sum(1 for n in _walk(root) if n.type == "ERROR" or n.is_missing)
    for c in root.children:
        if c.type == "package_declaration":
            jf.package = _text(c, src).replace("package", "").strip(" ;")
        elif c.type == "import_declaration":
            jf.imports.append(_text(c, src).replace("import", "").replace("static", "").strip(" ;"))
    for n in _walk(root):
        if n.type in ("class_declaration", "interface_declaration", "enum_declaration", "record_declaration"):
            jf.classes.append(_parse_class(n, src))
        elif n.type == "string_literal":
            s = _string(n, src)
            if s:
                jf.strings.append(s)
    return jf
