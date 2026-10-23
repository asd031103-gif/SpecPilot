"""Spring MVC + 서버 렌더링 템플릿(Thymeleaf) 프로젝트용 1단계 트리. React 용 indexer.py 와 같은 CodeMap 을 만든다.

트리:
  GET 매핑 (@GetMapping("/login") → return "auth/login")
    └ 화면 = 템플릿 auth/login.html
        ├ 템플릿이 쓰는 조각 (th:replace="~{fragments/layout :: appHeader}")
        ├ 템플릿이 불러오는 정적 JS (static/js/auth.js)
        └ 화면을 여는 GET 핸들러
  폼 제출/JS fetch → POST·API 핸들러 (server_routes 로 연결, 깊이 0)
      └ 서비스 메서드 (필드 타입으로 따라감) → 레포지토리 / 유틸 / DTO(검증 어노테이션)

노드 ID:
  Java 메서드      "경로#Class.method"      (오버로드는 "경로#Class.method@줄")
  Java 클래스 머리  "경로#Class"             (필드·상수·검증 어노테이션)
  템플릿          "경로#(template)"
  템플릿 조각      "경로#fragment:이름"
  정적 JS         "경로#(script)"
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from specpilot.code.loader import load_repo
from specpilot.codemap.indexer import CodeMap, CodeNode, Screen, _descendants, _url_matches
from specpilot.codemap.java_parser import JavaClass, JavaFile, parse_java
from specpilot.codemap.js_parser import scan_module
from specpilot.codemap.template_parser import TemplateFile, parse_template

TEMPLATE_DIR_MARKERS = ("/templates/", "templates/")
STATIC_DIR_MARKERS = ("/static/", "/public/", "/resources/")


def is_spring_project(root: Path) -> bool:
    for name in ("pom.xml", "build.gradle", "build.gradle.kts"):
        if any(p for p in root.rglob(name) if "node_modules" not in p.parts):
            return True
    return False


def _template_name(path: str) -> str | None:
    """src/main/resources/templates/auth/login.html -> auth/login"""
    p = "/" + path
    if "/templates/" not in p:
        return None
    return re.sub(r"\.html?$", "", p.split("/templates/", 1)[1])


def _role_for_class(jc: JavaClass, path: str) -> str:
    anns = set(jc.annotations)
    p = path.lower()
    if anns & {"Controller", "RestController", "ControllerAdvice", "RestControllerAdvice"}:
        return "controller"
    if "Service" in anns or "/service" in p:
        return "service"
    if "Repository" in anns or "/repository" in p or any(e.endswith("Repository") for e in jc.extends):
        return "repository"
    if anns & {"Configuration", "EnableWebSecurity"} or "/config" in p or "/security" in p:
        return "config"
    if "/dto" in p or jc.name.endswith(("Form", "Request", "Response", "Dto", "DTO")):
        return "dto"
    if "/domain" in p or "/entity" in p or "Entity" in anns:
        return "domain"
    return "util"


CONFIG_FILE = re.compile(r"(^|/)application[\w\-]*\.(ya?ml|properties)$")


_RULE = re.compile(
    r"(?:requestMatchers|antMatchers|mvcMatchers|regexMatchers)\s*\(([^)]*)\)\s*"
    r"\.\s*(hasRole|hasAnyRole|hasAuthority|hasAnyAuthority|access|denyAll|hasIpAddress)\b",
    re.S,
)


def _ant_to_regex(pattern: str) -> re.Pattern[str]:
    """Spring 경로 패턴(/notices/*/delete, /admin/**, /notices/{id}) -> 정규식. 우리 URL 의 :param 도 한 칸으로 맞는다."""
    out = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]+")
            i += 1
        elif pattern[i] == "{":
            j = pattern.find("}", i)
            out.append("[^/]+")
            i = j + 1 if j > 0 else len(pattern)
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("^" + "".join(out).rstrip("/") + "/?$")


def _security_rules(
    java: dict[str, JavaFile], texts: dict[str, str], nodes: dict[str, CodeNode],
) -> list[tuple[str | None, re.Pattern[str], str]]:
    """권한을 제한하는 규칙(requestMatchers(...).hasRole(...) 등)의 (HTTP 방식 또는 None, 경로 패턴, 규칙이 있는 메서드 노드).

    permitAll·authenticated 처럼 제한이 없거나 모두에게 같은 규칙은 넣지 않는다 (거의 모든 화면에 붙어 쓸모없는 코드만 늘어난다).
    """
    rules: list[tuple[str | None, re.Pattern[str], str]] = []
    for path in java:
        text = texts[path]
        if "Matchers" not in text:
            continue
        for m in _RULE.finditer(text):
            line = text.count("\n", 0, m.start()) + 1
            owner = [n for n in nodes.values() if n.file == path and n.kind in ("method", "server_route")
                     and n.start_line <= line <= n.end_line]
            if not owner:
                continue
            method = re.search(r"HttpMethod\.(\w+)", m.group(1))
            for pat in re.findall(r'"(/[^"]*)"', m.group(1)):
                rules.append((method.group(1) if method else None, _ant_to_regex(pat), owner[0].id))
    return rules


def build_spring_codemap(root: str | Path, previous: CodeMap | None = None, scope_paths: list[str] | None = None) -> CodeMap:
    root = Path(root)
    files = load_repo(root, scope_paths)
    texts = {f.path: "\n".join(f.lines) for f in files}
    java: dict[str, JavaFile] = {p: parse_java(p, t) for p, t in texts.items() if p.endswith(".java")}
    templates: dict[str, TemplateFile] = {p: parse_template(p, t) for p, t in texts.items()
                                          if p.endswith((".html", ".htm")) and _template_name(p) is not None}
    scripts = {p: scan_module(p, t) for p, t in texts.items()
               if p.endswith(".js") and any(m in "/" + p for m in STATIC_DIR_MARKERS)}
    warnings: list[str] = []
    for jf in java.values():
        if jf.errors:
            warnings.append(f"{jf.path}: tree-sitter 가 읽지 못한 구간 {jf.errors}곳")

    nodes: dict[str, CodeNode] = {}
    sha = {p: (java.get(p) or templates.get(p)) for p in texts}

    # ---- Java 노드
    class_index: dict[str, tuple[str, JavaClass]] = {}       # 클래스 이름 -> (경로, 클래스)
    method_index: dict[tuple[str, str], list[str]] = {}       # (클래스, 메서드) -> 노드 ID 들
    for path, jf in java.items():
        for jc in jf.classes:
            class_index.setdefault(jc.name, (path, jc))
            role = _role_for_class(jc, path)
            hid = f"{path}#{jc.name}"
            nodes[hid] = CodeNode(id=hid, file=path, name=jc.name, kind="class_header", start_line=jc.start_line,
                                  end_line=max(jc.start_line, jc.header_end), file_sha256=jf.sha256, role=role,
                                  ui_texts=jc.header_strings)
            seen: dict[str, int] = {}
            for m in jc.methods:
                seen[m.name] = seen.get(m.name, 0) + 1
                nid = f"{path}#{jc.name}.{m.name}" + (f"@{m.start_line}" if seen[m.name] > 1 else "")
                if seen[m.name] == 2:   # 첫 번째 것도 줄 번호를 붙여 구분
                    first = f"{path}#{jc.name}.{m.name}"
                    if first in nodes:
                        renamed = nodes.pop(first)
                        renamed.id = f"{first}@{renamed.start_line}"
                        nodes[renamed.id] = renamed
                        method_index[(jc.name, m.name)] = [renamed.id]
                kind = "server_route" if m.mappings else "method"
                nodes[nid] = CodeNode(id=nid, file=path, name=f"{jc.name}.{m.name}", kind=kind,
                                      start_line=m.start_line, end_line=m.end_line, file_sha256=jf.sha256,
                                      role="server_route" if m.mappings else role, ui_texts=m.strings,
                                      http_calls=list(m.mappings))
                method_index.setdefault((jc.name, m.name), []).append(nid)

    # 인터페이스 → 구현 클래스
    implementors: dict[str, list[str]] = {}
    for name, (_, jc) in class_index.items():
        for parent in jc.extends:
            implementors.setdefault(parent, []).append(name)

    def _methods_of(cls: str, name: str) -> list[str]:
        out = list(method_index.get((cls, name), []))
        for impl in implementors.get(cls, []):
            out += method_index.get((impl, name), [])
        return out

    # Java 의존 엮기
    for path, jf in java.items():
        lines = texts[path].split("\n")
        for jc in jf.classes:
            hid = f"{path}#{jc.name}"
            for m in jc.methods:
                nid = next(n for n in method_index[(jc.name, m.name)] if nodes[n].start_line == m.start_line)
                deps: list[str] = []
                for recv, name in m.calls:
                    targets: list[str] = []
                    if recv == "":                                   # 같은 클래스 메서드
                        targets = [t for t in method_index.get((jc.name, name), []) if t != nid]
                    elif name == "<new>" and recv in class_index:     # new SignupForm(), SignupForm::new
                        # 필드(클래스 머리)와 생성자 둘 다. 값 변환(날짜 포맷 등)이 생성자에 있는 경우가 많다.
                        targets = [f"{class_index[recv][0]}#{recv}"] + method_index.get((recv, recv), [])
                    elif recv in m.locals and m.locals[recv] in class_index:   # 메서드 안의 변수 (필드보다 우선)
                        targets = _methods_of(m.locals[recv], name)
                    elif recv in jc.fields and jc.fields[recv] in class_index:
                        targets = _methods_of(jc.fields[recv], name)
                    elif recv in class_index:                         # 정적 호출 PasswordValidator.isValid
                        targets = _methods_of(recv, name)
                    for t in targets:
                        if t not in deps:
                            deps.append(t)
                for ptype in m.param_types:                           # @Valid SignupForm → DTO 검증 어노테이션
                    if ptype in class_index and _role_for_class(class_index[ptype][1], class_index[ptype][0]) == "dto":
                        t = f"{class_index[ptype][0]}#{ptype}"
                        if t not in deps:
                            deps.append(t)
                body = "\n".join(lines[m.start_line - 1:m.end_line])
                if jc.fields and any(re.search(rf"\b{re.escape(f)}\b", body) for f in jc.fields
                                     if f.isupper() or f.startswith("MAX") or f.startswith("PATTERN")):
                    deps.append(hid)                                   # 같은 클래스 상수 (PASSWORD_PATTERN)
                nodes[nid].deps = deps

    # ---- 전역 예외 처리(@ControllerAdvice): 예외를 던지는 메서드에 그 예외를 처리하는 @ExceptionHandler 메서드를 잇는다.
    # 오류 메시지가 화면에 어떻게 전달되는지(model 에 담아 어느 화면으로 보내는지)가 여기 있다.
    advice: dict[str, list[str]] = {}       # 예외 타입 -> 처리 메서드 노드 ID
    for path, jf in java.items():
        for jc in jf.classes:
            if not set(jc.annotations) & {"ControllerAdvice", "RestControllerAdvice"}:
                continue
            for m in jc.methods:
                for exc in m.handles:
                    nid = next(n for n in method_index[(jc.name, m.name)] if nodes[n].start_line == m.start_line)
                    advice.setdefault(exc, []).append(nid)
    if advice:
        catch_all = [n for exc in ("Exception", "RuntimeException", "Throwable") for n in advice.get(exc, [])]
        for path, jf in java.items():
            for jc in jf.classes:
                for m in jc.methods:
                    thrown = {recv for recv, name in m.calls if name == "<new>" and recv.endswith(("Exception", "Error"))}
                    if not thrown:
                        continue
                    nid = next(n for n in method_index[(jc.name, m.name)] if nodes[n].start_line == m.start_line)
                    for t in [h for exc in sorted(thrown) for h in advice.get(exc, [])] + catch_all:
                        if t != nid and t not in nodes[nid].deps:
                            nodes[nid].deps.append(t)

    # ---- 템플릿·스크립트 노드
    template_by_name: dict[str, str] = {}
    fragment_index: dict[tuple[str, str], str] = {}
    for path, tf in templates.items():
        tname = _template_name(path)
        tid = f"{path}#(template)"
        nodes[tid] = CodeNode(id=tid, file=path, name=tname or path, kind="template", start_line=1,
                              end_line=tf.line_count, file_sha256=tf.sha256, role="page", ui_texts=tf.ui_texts,
                              http_calls=[f"{m} {u}" for m, u, _ in tf.forms] + tf.http_calls)
        template_by_name[tname] = tid
        for fr in tf.fragments:
            fid = f"{path}#fragment:{fr.name}"
            nodes[fid] = CodeNode(id=fid, file=path, name=f"{tname} :: {fr.name}", kind="fragment",
                                  start_line=fr.start_line, end_line=fr.end_line, file_sha256=tf.sha256, role="layout")
            fragment_index[(tname, fr.name)] = fid
    script_by_url: dict[str, str] = {}
    for path, sym in scripts.items():
        sid = f"{path}#(script)"
        digest = hashlib.sha256(texts[path].encode("utf-8")).hexdigest()
        nodes[sid] = CodeNode(id=sid, file=path, name=Path(path).name, kind="script", start_line=1,
                              end_line=sym.end_line, file_sha256=digest, role="component", handlers=sym.handlers,
                              ui_texts=sym.ui_texts, http_calls=list(sym.http_calls))
        for marker in STATIC_DIR_MARKERS:
            if marker in "/" + path:
                script_by_url["/" + ("/" + path).split(marker, 1)[1]] = sid

    # ---- 요청 → 핸들러 연결 (폼 action, fetch)
    handlers: list[tuple[str, str, str]] = []   # (METHOD, 경로, 노드 ID)
    for nid, node in nodes.items():
        if node.kind == "server_route":
            for mp in node.http_calls:
                method, path = mp.split(" ", 1)
                handlers.append((method, re.sub(r"\{[^}]+\}", ":p", path), nid))

    def _link(method: str, url: str) -> list[str]:
        url = url.split("?", 1)[0]
        hit = [nid for m, p, nid in handlers if (m == method or m == "ANY") and _url_matches(url, p)]
        if hit:
            return hit
        # 컨트롤러가 없는 경로(Spring Security 의 /login 처리 등): 그 경로 문자열이 들어 있는 Java 메서드
        out = []
        for path, jf in java.items():
            if url in jf.strings:
                lines = texts[path].split("\n")
                for i, line in enumerate(lines, 1):
                    if f'"{url}"' in line or f'"{url}?' in line:
                        # 매핑 메서드는 위에서 HTTP 메서드까지 맞춰 봤으므로 여기서는 일반 메서드만 (GET /login 핸들러 제외)
                        owner = [n for n in nodes.values() if n.file == path and n.kind == "method"
                                 and n.start_line <= i <= n.end_line]
                        out += [o.id for o in owner if o.id not in out]
        return out

    for path, tf in templates.items():
        tid = f"{path}#(template)"
        for method, url, _ in tf.forms:
            nodes[tid].server_routes += [h for h in _link(method, url) if h not in nodes[tid].server_routes]
        for call in tf.http_calls:
            method, url = call.split(" ", 1)
            nodes[tid].server_routes += [h for h in _link(method, url) if h not in nodes[tid].server_routes]
        nodes[tid].deps = [script_by_url[s] for s in tf.scripts if s in script_by_url]
        nodes[tid].renders = [fragment_index[r] for r in tf.fragment_refs if r in fragment_index]
        # 조각 안의 폼(공통 헤더의 로그아웃 등)은 조각 노드에도 잇는다. 화면이 쓰는 것은 조각이지 조각 파일 전체가 아니다.
        for fr in tf.fragments:
            fnode = nodes[f"{path}#fragment:{fr.name}"]
            for method, url, line in tf.forms:
                if fr.start_line <= line <= fr.end_line:
                    fnode.http_calls.append(f"{method} {url}")
                    fnode.server_routes += [h for h in _link(method, url) if h not in fnode.server_routes]
        for s in tf.scripts:
            if s not in script_by_url and not s.startswith("http"):
                warnings.append(f"{path}: 스크립트 {s} 파일을 찾지 못함")
    for path, sym in scripts.items():
        sid = f"{path}#(script)"
        for call in sym.http_calls:
            method, url = call.split(" ", 1)
            nodes[sid].server_routes += [h for h in _link(method, url) if h not in nodes[sid].server_routes]
        if sym.http_calls and not nodes[sid].server_routes:
            warnings.append(f"{sid}: {sym.http_calls} 에 맞는 핸들러를 못 찾음")

    # ---- 화면: GET 핸들러가 반환하는 템플릿
    screens: dict[str, Screen] = {}
    routes: list[dict] = []
    for nid, node in nodes.items():
        if node.kind != "server_route":
            continue
        jf = java[node.file]
        cls_name, m_name = node.name.split(".", 1)
        jm = next(m for c in jf.classes if c.name == cls_name for m in c.methods
                  if m.name == m_name and m.start_line == node.start_line)
        gets = [mp.split(" ", 1)[1] for mp in jm.mappings if mp.startswith(("GET ", "ANY "))]
        for view in jm.views:
            tid = template_by_name.get(view)
            if tid is None:
                warnings.append(f"{nid}: 뷰 '{view}' 템플릿을 찾지 못함")
                continue
            sc = screens.setdefault(tid, Screen(id=tid, routes=[], guards=[], components=[]))
            if gets:
                for g in gets:
                    if g not in sc.routes:
                        sc.routes.append(g)
                        routes.append({"path": g, "screen": tid, "guards": [], "file": node.file, "line": node.start_line})
                if nid not in sc.guards:
                    sc.guards.append(nid)        # 화면을 여는 GET 핸들러 (React 의 가드 자리에 기록)
    for tid, node in nodes.items():
        if node.kind == "template" and tid not in screens and not node.name.startswith(("error/", "fragments/")):
            screens[tid] = Screen(id=tid, routes=[], guards=[], components=[])
            warnings.append(f"{node.name}: 이 템플릿을 반환하는 GET 핸들러가 없음 (화면으로만 등록)")

    # ---- 권한 규칙: 화면 주소·폼 제출·JS 요청 주소가 Security 설정의 권한 제한 경로와 맞으면 그 설정 메서드도 잇는다.
    # 핸들러가 있는 주소라도 "누가 쓸 수 있는지" 는 컨트롤러가 아니라 이 설정에 있기 때문이다 (예: /notices/*/delete 는 관리자만).
    rules = _security_rules(java, texts, nodes)
    if rules:
        def _guarded(method: str, url: str) -> list[str]:
            url = url.split("?", 1)[0]
            return list(dict.fromkeys(nid for m, rx, nid in rules if (m is None or m == method) and rx.match(url)))

        for path, tf in templates.items():
            tid = f"{path}#(template)"
            reqs = [(m, u) for m, u, _ in tf.forms] + [tuple(c.split(" ", 1)) for c in tf.http_calls]
            reqs += [("GET", r) for r in screens[tid].routes] if tid in screens else []
            for nid in (n for m, u in reqs for n in _guarded(m, u)):
                if nid not in nodes[tid].server_routes:
                    nodes[tid].server_routes.append(nid)
            for fr in tf.fragments:
                fnode = nodes[f"{path}#fragment:{fr.name}"]
                for nid in (n for c in fnode.http_calls for n in _guarded(*c.split(" ", 1))):
                    if nid not in fnode.server_routes:
                        fnode.server_routes.append(nid)
        for path, sym in scripts.items():
            sid = f"{path}#(script)"
            for nid in (n for c in sym.http_calls for n in _guarded(*c.split(" ", 1))):
                if nid not in nodes[sid].server_routes:
                    nodes[sid].server_routes.append(nid)

    for sc in screens.values():
        comps = _descendants(sc.id, nodes)                 # 템플릿 + 조각
        comps += [d for d in nodes[sc.id].deps if d not in comps]   # 정적 JS
        comps += [g for g in sc.guards if g not in comps]          # 화면을 여는 GET 핸들러
        sc.components = comps

    # 설정 파일 (업로드 크기 제한, 세션 시간 같은 값이 코드가 아니라 여기 있다). 판정 때 항상 함께 보여준다.
    shared = []
    for path, text in texts.items():
        if CONFIG_FILE.search(path):
            cid = f"{path}#(config)"
            nodes[cid] = CodeNode(id=cid, file=path, name=Path(path).name, kind="config", start_line=1,
                                  end_line=text.count("\n") + 1, file_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
                                  role="config")
            shared.append(cid)

    if previous is not None:
        for nid, node in nodes.items():
            old = previous.nodes.get(nid)
            if old is not None and old.file_sha256 == node.file_sha256 and old.summary:
                node.summary = old.summary
        for sid, sc in screens.items():
            old_sc = previous.screens.get(sid)
            if old_sc is not None and old_sc.summary and all(
                previous.nodes.get(c) is not None and previous.nodes[c].file_sha256 == nodes[c].file_sha256 for c in sc.components
            ):
                sc.summary = old_sc.summary

    return CodeMap(root=str(root), router="spring-mvc", files={p: (getattr(sha[p], "sha256", "") if sha.get(p) else "") for p in texts},
                   nodes=nodes, screens=screens, routes=routes, shared=shared, warnings=warnings)
