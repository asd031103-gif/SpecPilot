"""계층형 코드 지도(codemap) 파서·인덱서 테스트. LLM 을 부르지 않는다."""
from __future__ import annotations

import re
from pathlib import Path

from specpilot.codemap.build import build_any
from specpilot.codemap.context import expand_context
from specpilot.codemap.java_parser import parse_java
from specpilot.codemap.js_parser import parse_js
from specpilot.codemap.template_parser import parse_template


def test_js_parser_routes_components_and_http_calls():
    router = parse_js("src/AppRouter.jsx", (
        'import { Route, Routes } from "react-router-dom";\n'
        'import LoginPage from "./LoginPage.jsx";\n'
        "export default function AppRouter() {\n"
        '  return <Routes><Route path="/login" element={<Guard><LoginPage /></Guard>} /></Routes>;\n'
        "}\n"
    ))
    assert [(r.path, r.components) for r in router.routes] == [("/login", ["Guard", "LoginPage"])]

    api = parse_js("src/api/authApi.js", (
        "export async function login(c) {\n"
        '  const r = await httpClient.post("/auth/login", c);\n'
        "  return r.data;\n"
        "}\n"
    ))
    assert api.symbols[0].http_calls == ["POST /auth/login"]
    assert api.server_routes == []   # 클라이언트 호출을 서버 라우트로 착각하지 않는다


def test_js_parser_express_router():
    pf = parse_js("server/routes/auth.js", (
        'import { Router } from "express";\n'
        "const router = Router();\n"
        'router.post("/login", (req, res) => { login(req.body); });\n'
    ))
    assert [(r.method, r.path, r.calls) for r in pf.server_routes] == [("POST", "/login", ["login"])]


def test_java_parser_mapping_view_and_calls():
    jf = parse_java("AuthController.java", (
        "@Controller\n"
        '@RequestMapping("/auth")\n'
        "public class AuthController {\n"
        "    private final MemberService memberService;\n"
        '    @PostMapping("/signup")\n'
        "    public String signup(@Valid SignupForm form) {\n"
        "        memberService.signup(form);\n"
        '        return "auth/signup";\n'
        "    }\n"
        "}\n"
    ))
    cls = jf.classes[0]
    assert cls.prefix == "/auth" and cls.fields == {"memberService": "MemberService"}
    m = cls.methods[0]
    assert m.mappings == ["POST /auth/signup"]
    assert m.views == ["auth/signup"]
    assert ("memberService", "signup") in m.calls
    assert m.param_types == ["SignupForm"]


def test_template_parser_forms_scripts_fragments():
    tf = parse_template("templates/notice/detail.html", (
        "<html><head><script defer th:src=\"@{/js/a.js}\"></script></head><body>\n"
        "<header th:replace=\"~{fragments/layout :: appHeader}\"></header>\n"
        "<form method=\"post\" th:action=\"@{/notices/{id}/delete(id=${n.id})}\"><button>삭제</button></form>\n"
        "</body></html>\n"
    ))
    assert tf.scripts == ["/js/a.js"]
    assert tf.forms[0][:2] == ("POST", "/notices/:param/delete")
    assert tf.fragment_refs == [("fragments/layout", "appHeader")]
    assert "삭제" in tf.ui_texts


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


def test_spring_tree_links_template_form_to_service(tmp_path: Path):
    j = "src/main/java/x/"
    _write(tmp_path, {
        "build.gradle": "",
        j + "controller/AuthController.java": (
            "@Controller public class AuthController {\n"
            "  private final MemberService memberService;\n"
            '  @GetMapping("/signup") public String form() { return "auth/signup"; }\n'
            '  @PostMapping("/signup") public String signup(SignupForm f) { memberService.signup(f); return "redirect:/login"; }\n'
            "}\n"),
        j + "service/MemberService.java": (
            "@Service public class MemberService {\n"
            '  public void signup(SignupForm f) { throw new IllegalArgumentException("이미 등록된 이메일입니다."); }\n'
            "}\n"),
        "src/main/resources/templates/auth/signup.html": '<form method="post" th:action="@{/signup}"></form>\n',
    })
    cm = build_any(tmp_path)
    assert cm.router == "spring-mvc"
    tid = "src/main/resources/templates/auth/signup.html#(template)"
    assert cm.screens[tid].routes == ["/signup"]
    ctx = expand_context(cm, cm.screens[tid].components, dep_depth=1)
    shown = {i.node_id.split("#")[1] for i in ctx.items}
    assert {"AuthController.signup", "MemberService.signup"} <= shown


def test_react_tree_follows_hook_provider_api_server(tmp_path: Path):
    _write(tmp_path, {
        "client/package.json": '{"dependencies": {"react": "18", "react-router-dom": "6"}}',
        "client/src/AppRouter.jsx": (
            'import { Route } from "react-router-dom";\nimport LoginPage from "./pages/LoginPage.jsx";\n'
            'export default function AppRouter() { return <Route path="/login" element={<LoginPage />} />; }\n'),
        "client/src/pages/LoginPage.jsx": (
            'import { useAuth } from "../contexts/AuthContext.jsx";\n'
            "export default function LoginPage() { const { signIn } = useAuth(); return <form onSubmit={signIn} />; }\n"),
        "client/src/contexts/AuthContext.jsx": (
            'import { createContext, useContext } from "react";\nimport { login } from "../api/authApi.js";\n'
            "const AuthContext = createContext(null);\n"
            "export function AuthProvider({ children }) {\n"
            "  return <AuthContext.Provider value={{ signIn: login }}>{children}</AuthContext.Provider>;\n}\n"
            "export function useAuth() { return useContext(AuthContext); }\n"),
        "client/src/api/authApi.js": (
            'import httpClient from "./httpClient.js";\n'
            'export async function login(c) { return httpClient.post("/auth/login", c); }\n'),
        "client/src/api/httpClient.js": 'const httpClient = axios.create({ baseURL: "/api" });\nexport default httpClient;\n',
        "server/src/app.js": 'import authRoutes from "./routes/authRoutes.js";\nconst app = express();\napp.use("/api/auth", authRoutes);\n',
        "server/src/routes/authRoutes.js": (
            'import { Router } from "express";\nconst router = Router();\n'
            'router.post("/login", (req, res) => { res.json({}); });\nexport default router;\n'),
    })
    cm = build_any(tmp_path)
    assert cm.router == "react-router"
    sid = "client/src/pages/LoginPage.jsx#LoginPage"
    ctx = expand_context(cm, cm.screens[sid].components, dep_depth=2)
    shown = {i.node_id for i in ctx.items}
    assert "client/src/contexts/AuthContext.jsx#AuthProvider" in shown
    assert "client/src/api/authApi.js#login" in shown
    assert "server/src/routes/authRoutes.js#POST /login" in shown


def test_screen_roots_are_kept_when_component_step_skips_them(fake_llm, monkeypatch, tmp_path: Path):
    """화면은 골랐는데 컴포넌트 단계가 그 화면 코드를 안 골라도, 화면 자체와 화면을 여는 GET 핸들러는 들어간다."""
    from specpilot.codemap.navigator import select_code
    from specpilot.schemas import ChecklistItem, Requirement

    j = "src/main/java/x/"
    _write(tmp_path, {
        "build.gradle": "",
        j + "NoticeController.java": (
            "@Controller public class NoticeController {\n"
            "  private final NoticeService noticeService;\n"
            '  @GetMapping("/notices") public String list() { return "notice/list"; }\n'
            '  @GetMapping("/notices/{id}") public String detail() { noticeService.findDetail(); return "notice/detail"; }\n'
            "}\n"),
        j + "NoticeService.java": "@Service public class NoticeService {\n  public void findDetail() { increaseViewCount(); }\n}\n",
        "src/main/resources/templates/notice/list.html": '<script th:src="@{/js/list.js}"></script>\n',
        "src/main/resources/templates/notice/detail.html": "<p>상세</p>\n",
        "src/main/resources/static/js/list.js": 'fetch("/api/notices");\n',
    })
    cm = build_any(tmp_path)
    detail = "src/main/resources/templates/notice/detail.html#(template)"
    listing = "src/main/resources/templates/notice/list.html#(template)"

    def answer(schema, text):
        if schema == "ScreenSelection":   # 목록·상세 두 화면을 고른다
            keys = re.findall(r"^\[(S\d+)\]", text, flags=re.M)
            return {"screens": [{"key": k, "reason": "관련"} for k in keys]}
        if schema == "ComponentSelection":   # 목록 스크립트 하나만 고른다
            key = next(k for k, line in re.findall(r"^\[(C\d+)\](.*)$", text, flags=re.M) if "list.js" in line)
            return {"components": [{"key": key, "reason": "목록 컬럼"}]}
        raise AssertionError(schema)

    monkeypatch.setattr(fake_llm, "_answer", answer)
    req = Requirement(id="NOTICE-001-1-2", feature="조회수", condition="", action="", expected_result="", original_text="조회수는 유저당 +1")
    sel = select_code(req, [ChecklistItem(id="C1", requirement_id=req.id, category="LOGIC", description="조회수", keywords=[])], cm)

    assert set(sel.screens) == {listing, detail}
    assert "src/main/java/x/NoticeController.java#NoticeController.detail" in sel.components   # 상세 화면을 여는 핸들러
    assert detail in sel.components and listing in sel.components
    assert sel.log["added_screen_roots"]


def test_object_creation_links_constructor_and_method_refs(tmp_path: Path):
    """new X(...) 와 X::new 는 X 의 필드뿐 아니라 생성자까지 잇는다 (값 변환·날짜 포맷이 생성자에 있는 경우)."""
    j = "src/main/java/x/"
    _write(tmp_path, {
        "build.gradle": "",
        j + "NoticeController.java": (
            "@Controller public class NoticeController {\n"
            "  private final NoticeService noticeService;\n"
            '  @GetMapping("/notices") public String list() { noticeService.findList(); return "notice/list"; }\n'
            "}\n"),
        j + "NoticeService.java": (
            "@Service public class NoticeService {\n"
            "  public List<Row> findList() { return xs.stream().map(n -> new Row(n)).toList(); }\n"
            "  public List<Row> findList2() { return xs.stream().map(Row::from).toList(); }\n"
            "}\n"),
        j + "dto/Row.java": (
            "public class Row {\n"
            "  private final String postedAt;\n"
            '  public Row(Notice n) { this.postedAt = n.getCreatedAt().format(DateTimeFormatter.ofPattern("yyyy.MM.dd")); }\n'
            "  public static Row from(Notice n) { return new Row(n); }\n"
            "}\n"),
        "src/main/resources/templates/notice/list.html": "<p>목록</p>\n",
    })
    cm = build_any(tmp_path)
    deps = {d.split("#")[1] for d in cm.nodes["src/main/java/x/NoticeService.java#NoticeService.findList"].deps}
    assert {"Row", "Row.Row"} <= deps                      # 필드 + 생성자
    deps2 = {d.split("#")[1] for d in cm.nodes["src/main/java/x/NoticeService.java#NoticeService.findList2"].deps}
    assert "Row.from" in deps2                              # 메서드 참조


def test_security_role_rules_are_linked_to_matching_screens(tmp_path: Path):
    """권한 제한 규칙(requestMatchers(...).hasRole)의 경로와 맞는 폼·화면에 Security 설정을 잇는다. 방식(POST 등)이 적혀 있으면 그 방식만."""
    j = "src/main/java/x/"
    _write(tmp_path, {
        "build.gradle": "",
        j + "SecurityConfig.java": (
            "@Configuration public class SecurityConfig {\n"
            "  SecurityFilterChain chain(HttpSecurity http) {\n"
            '    http.authorizeHttpRequests(a -> a.requestMatchers("/login").permitAll()\n'
            '        .requestMatchers(HttpMethod.POST, "/notices").hasRole("ADMIN")\n'
            '        .requestMatchers("/notices/*/delete").hasRole("ADMIN"));\n'
            "    return http.build();\n"
            "  }\n"
            "}\n"),
        j + "NoticeController.java": (
            "@Controller public class NoticeController {\n"
            '  @GetMapping("/notices") public String list() { return "notice/list"; }\n'
            '  @GetMapping("/notices/{id}") public String detail() { return "notice/detail"; }\n'
            '  @PostMapping("/notices/{id}/delete") public String delete() { return "redirect:/notices"; }\n'
            "}\n"),
        "src/main/resources/templates/notice/list.html": "<p>목록</p>\n",
        "src/main/resources/templates/notice/detail.html": (
            '<form method="post" th:action="@{/notices/{id}/delete(id=${n.id})}"><button>삭제</button></form>\n'),
    })
    cm = build_any(tmp_path)
    detail = cm.nodes["src/main/resources/templates/notice/detail.html#(template)"]
    listing = cm.nodes["src/main/resources/templates/notice/list.html#(template)"]
    sec = "src/main/java/x/SecurityConfig.java#SecurityConfig.chain"
    assert sec in detail.server_routes                     # 삭제 폼 -> 관리자 규칙
    assert "src/main/java/x/NoticeController.java#NoticeController.delete" in detail.server_routes   # 핸들러 연결은 그대로
    assert sec not in listing.server_routes                # GET /notices 는 POST 전용 규칙과 무관


def test_local_variables_and_params_are_followed(tmp_path: Path):
    """메서드 안의 변수(Notice notice = ...)·파라미터·for 변수로 부르는 메서드도 그 클래스까지 따라간다."""
    j = "src/main/java/x/"
    _write(tmp_path, {
        "build.gradle": "",
        j + "NoticeController.java": (
            "@Controller public class NoticeController {\n"
            "  private final NoticeService noticeService;\n"
            '  @GetMapping("/notices/{id}") public String detail(Long id) { noticeService.findDetail(id); return "notice/detail"; }\n'
            "}\n"),
        j + "NoticeService.java": (
            "@Service public class NoticeService {\n"
            "  public void findDetail(Long id) {\n"
            "    Notice notice = repo.findById(id).orElseThrow();\n"
            "    notice.increaseViewCount();\n"
            "    for (Attachment a : notice.getFiles()) { a.check(); }\n"
            "  }\n"
            "  public void change(PasswordChangeForm form) { form.isPasswordMatched(); }\n"
            "}\n"),
        j + "Notice.java": "public class Notice {\n  public void increaseViewCount() { this.viewCount++; }\n}\n",
        j + "Attachment.java": "public class Attachment {\n  public void check() {}\n}\n",
        j + "PasswordChangeForm.java": "public class PasswordChangeForm {\n  public boolean isPasswordMatched() { return true; }\n}\n",
        "src/main/resources/templates/notice/detail.html": "<p>상세</p>\n",
    })
    cm = build_any(tmp_path)
    deps = {d.split("#")[1] for d in cm.nodes["src/main/java/x/NoticeService.java#NoticeService.findDetail"].deps}
    assert {"Notice.increaseViewCount", "Attachment.check"} <= deps            # 지역 변수, for 변수
    deps2 = {d.split("#")[1] for d in cm.nodes["src/main/java/x/NoticeService.java#NoticeService.change"].deps}
    assert "PasswordChangeForm.isPasswordMatched" in deps2                     # 파라미터


def test_controller_advice_is_linked_to_methods_that_throw(tmp_path: Path):
    """예외를 던지는 메서드에 그 예외를 처리하는 @ExceptionHandler 를 잇는다. 모든 예외를 받는 처리기는 어떤 예외에도."""
    j = "src/main/java/x/"
    _write(tmp_path, {
        "build.gradle": "",
        j + "GlobalExceptionHandler.java": (
            "@ControllerAdvice public class GlobalExceptionHandler {\n"
            "  @ExceptionHandler(IllegalArgumentException.class)\n"
            '  public String bad(IllegalArgumentException e, Model m) { m.addAttribute("message", e.getMessage()); return "error"; }\n'
            "  @ExceptionHandler\n"
            '  public String upload(MaxUploadSizeExceededException e) { return "error"; }\n'
            "}\n"),
        j + "NoticeController.java": (
            "@Controller public class NoticeController {\n"
            "  private final NoticeService noticeService;\n"
            '  @GetMapping("/notices") public String list() { noticeService.find(); return "notice/list"; }\n'
            "}\n"),
        j + "NoticeService.java": (
            "@Service public class NoticeService {\n"
            '  public void find() { throw new IllegalArgumentException("없음"); }\n'
            "  public void quiet() { }\n"
            "}\n"),
        "src/main/resources/templates/notice/list.html": "<p>목록</p>\n",
    })
    cm = build_any(tmp_path)
    find = {d.split("#")[1] for d in cm.nodes["src/main/java/x/NoticeService.java#NoticeService.find"].deps}
    assert "GlobalExceptionHandler.bad" in find and "GlobalExceptionHandler.upload" not in find
    assert not cm.nodes["src/main/java/x/NoticeService.java#NoticeService.quiet"].deps   # 예외를 안 던지면 안 붙인다


def test_react_screen_roots_include_guard_and_router(tmp_path: Path):
    """React 화면을 고르면 그 화면을 감싸는 가드와 <Route> 를 정의한 라우터도 항상 판정 코드에 넣는다."""
    from specpilot.codemap.navigator import screen_roots

    _write(tmp_path, {
        "package.json": '{"dependencies": {"react": "18", "react-router-dom": "6"}}',
        "src/AppRouter.jsx": (
            'import { Route } from "react-router-dom";\nimport FormPage from "./pages/FormPage.jsx";\n'
            'import ProtectedRoute from "./guards/ProtectedRoute.jsx";\n'
            "export default function AppRouter() {\n"
            '  return <Route path="/notices/new" element={<ProtectedRoute adminOnly><FormPage /></ProtectedRoute>} />;\n'
            "}\n"),
        "src/guards/ProtectedRoute.jsx": (
            "export default function ProtectedRoute({ children, adminOnly }) {\n"
            "  return adminOnly ? <div /> : children;\n}\n"),
        "src/pages/FormPage.jsx": "export default function FormPage() { return <form />; }\n",
    })
    cm = build_any(tmp_path)
    roots = set(screen_roots(cm, "src/pages/FormPage.jsx#FormPage"))
    assert {"src/guards/ProtectedRoute.jsx#ProtectedRoute", "src/AppRouter.jsx#AppRouter"} <= roots


def test_summaries_are_dropped_when_summary_prompt_changes(tmp_path: Path, monkeypatch):
    """요약 지시문이 바뀌면 파일이 그대로여도 저장된 요약을 버리고 다시 만든다."""
    import specpilot.codemap.build as build_module

    j = "src/main/java/x/"
    _write(tmp_path / "proj", {
        "build.gradle": "",
        j + "C.java": '@Controller public class C {\n  @GetMapping("/a") public String a() { return "a"; }\n}\n',
        "src/main/resources/templates/a.html": "<p>화면</p>\n",
    })
    root = tmp_path / "proj"
    cm = build_module.load_or_build(root)
    tid = "src/main/resources/templates/a.html#(template)"
    cm.nodes[tid].summary = "예전 요약"
    cm.save(build_module.codemap_path(root))
    assert build_module.load_or_build(root).nodes[tid].summary == "예전 요약"          # 그대로면 재사용
    monkeypatch.setattr(build_module, "summary_key", lambda: "changed")
    assert build_module.load_or_build(root).nodes[tid].summary == ""                 # 지시문이 바뀌면 버림


def test_llm_keys_with_brackets_are_accepted():
    """LLM 이 키를 "[S1]" 처럼 대괄호째 돌려줘도 S1 로 맞춘다 (화면 요약 11개가 전부 버려진 적이 있음)."""
    from specpilot.codemap.navigator import clean_key

    assert [clean_key(k) for k in ["[S1]", " S1 ", "S1.", "(C12)", "N3"]] == ["S1", "S1", "S1", "C12", "N3"]


def _layout_project(tmp_path: Path) -> None:
    """공통 헤더(로그아웃 폼)를 두 화면이 쓰고, 토글 방향이 CSS 에만 있는 Spring 프로젝트."""
    j = "src/main/java/x/"
    t = "src/main/resources/templates/"
    _write(tmp_path, {
        "build.gradle": "",
        j + "SecurityConfig.java": (
            "@Configuration public class SecurityConfig {\n"
            "  SecurityFilterChain chain(HttpSecurity http) {\n"
            '    http.logout(l -> l.logoutUrl("/logout"));\n'
            "    return http.build();\n"
            "  }\n"
            "}\n"),
        j + "NoticeController.java": (
            "@Controller public class NoticeController {\n"
            '  @GetMapping("/notices") public String list() { return "notice/list"; }\n'
            '  @GetMapping("/notices/new") public String form() { return "notice/form"; }\n'
            "}\n"),
        t + "fragments/layout.html": (
            '<header class="app-header" th:fragment="appHeader">\n'
            '  <form method="post" th:action="@{/logout}"><button class="logout-button">로그아웃</button></form>\n'
            "</header>\n"),
        t + "notice/list.html": '<header th:replace="~{fragments/layout :: appHeader}"></header>\n<p class="grid">목록</p>\n',
        t + "notice/form.html": (
            '<header th:replace="~{fragments/layout :: appHeader}"></header>\n'
            '<label class="notice-switch"><input type="checkbox"><span class="switch-ui"></span></label>\n'),
        "src/main/resources/static/css/style.css": (
            "/* 공통 */\n"
            "body { margin: 0; }\n"
            ".app-header { height: 60px; }\n"
            ".switch-ui::after {\n  left: 22px;\n}\n"
            "@media (max-width: 600px) {\n  .notice-switch input:checked + .switch-ui::after { left: 0; }\n}\n"
            "@keyframes spin { from { opacity: 0; } to { opacity: 1; } }\n"),
    })


def test_llm_answers_with_screen_name_instead_of_key_are_accepted():
    """목록 키(S1) 대신 화면 이름·경로로 답해도 그 화면을 고른 것으로 본다. 이름이 겹치면 고르지 않는다."""
    from specpilot.codemap.navigator import name_index, resolve_key

    keys = {"S1": "a.html#(template)", "S2": "b.html#(template)"}
    names = name_index([("mypage/index", "a.html#(template)"), ("/mypage", "a.html#(template)"),
                        ("list", "b.html#(template)"), ("list", "c.html#(template)")])
    assert resolve_key("[S2]", keys, names) == "b.html#(template)"
    assert resolve_key(" mypage/index ", keys, names) == "a.html#(template)"
    assert resolve_key("/mypage", keys, names) == "a.html#(template)"
    assert resolve_key("list", keys, names) is None   # 두 노드가 같은 이름
    assert resolve_key("auth.js", keys, names) is None


def test_css_rules_are_parsed_with_lines():
    from specpilot.codemap.styles import parse_css

    rules = parse_css("/* a { } */\n.a { color: red; }\n@media (x) {\n  .b, .c:hover { top: 0; }\n}\n"
                      "@keyframes k { from { top: 0; } }\n")
    assert [(r.selector, r.start_line, r.end_line) for r in rules] == [(".a", 2, 2), (".b, .c:hover", 4, 4)]


def test_class_names_from_templates_and_scripts():
    from specpilot.codemap.styles import class_names

    text = ('<a class="side-nav-link big" th:classappend="${m == \'notice\'} ? \' active\'">\n'
            '<div className={`card ${x}`} />\nel.classList.toggle("sidebar-collapsed");\n')
    assert set(class_names(text)) == {"side-nav-link", "big", "notice", "active", "card", "sidebar-collapsed"}


def test_css_state_rules_for_selected_screen_are_added_in_pairs(tmp_path: Path):
    """고른 화면이 쓰는 클래스의 상태 규칙 묶음(기본 상태 + :checked)만 붙인다. 꾸밈뿐인 규칙(.app-header, body)은 넣지 않는다."""
    _layout_project(tmp_path)
    cm = build_any(tmp_path)
    form = "src/main/resources/templates/notice/form.html#(template)"
    ctx = expand_context(cm, cm.screens[form].components, dep_depth=1, style_cap=1000)
    styles = [cm.nodes[i.node_id].name for i in ctx.items if i.reason == "style"]
    assert styles[:2] == [".switch-ui::after", ".notice-switch input:checked + .switch-ui::after"]
    assert ".app-header" not in styles and "body" not in styles
    assert any(c.file.endswith("style.css") and c.start_line == 4 and c.end_line == 6 for c in ctx.chunks)

    # 상한이 빠듯해도 같은 대상(.switch-ui)의 기본 상태·체크 상태 규칙은 함께 넣거나 함께 뺀다
    for cap in range(10, 80, 5):
        names = {cm.nodes[i.node_id].name for i in expand_context(cm, cm.screens[form].components, dep_depth=1,
                                                                    style_cap=cap).items if i.reason == "style"}
        switch = {".switch-ui::after", ".notice-switch input:checked + .switch-ui::after"}
        assert switch <= names or not (switch & names), (cap, names)
    assert not [i for i in expand_context(cm, cm.screens[form].components, dep_depth=1).items if i.reason == "style"]


def test_shared_fragment_form_and_listing(tmp_path: Path):
    """공통 헤더 조각 안의 로그아웃 폼은 조각 노드에도 잇고, 화면 목록에 공통 영역으로 보여준다."""
    from specpilot.codemap.navigator import screen_list_block

    _layout_project(tmp_path)
    cm = build_any(tmp_path)
    hdr = cm.nodes["src/main/resources/templates/fragments/layout.html#fragment:appHeader"]
    assert hdr.http_calls == ["POST /logout"]
    assert "src/main/java/x/SecurityConfig.java#SecurityConfig.chain" in hdr.server_routes
    ctx = expand_context(cm, [hdr.id], dep_depth=1)
    assert any(i.node_id.endswith("SecurityConfig.chain") for i in ctx.items)

    hdr.summary = "로그아웃 버튼이 있는 헤더"
    listing, keys = screen_list_block(cm)
    line = next(ln for ln in listing.splitlines() if "로그아웃 버튼이 있는 헤더" in ln)
    assert all(k in line for k in keys)          # 두 화면 모두
