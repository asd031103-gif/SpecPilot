"""서버 렌더링 템플릿(Thymeleaf HTML) 하나에서 화면 구조를 뽑는다. LLM 을 부르지 않는다.

- 불러오는 스크립트 (<script th:src="@{/js/auth.js}">)
- 폼 제출 대상 (<form method="post" th:action="@{/signup}">)
- 조각 정의/사용 (th:fragment="appHeader" / th:replace="~{fragments/layout :: appHeader}")
- 화면 문구 (텍스트, placeholder/title/alt/aria-label, th:text 의 '문자열')
- 인라인 스크립트의 fetch("/api/...")
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
TEXT_ATTRS = {"placeholder", "title", "alt", "aria-label", "value"}
_URL_EXPR = re.compile(r"@\{(.*)\}")
_FRAG_REF = re.compile(r"~?\{?\s*([\w/\-.]+)\s*::\s*([\w\-]+)")
_FETCH = re.compile(r"fetch\(\s*[`'\"]([^`'\"]+)")


@dataclass
class Fragment:
    name: str
    start_line: int
    end_line: int


@dataclass
class TemplateFile:
    path: str
    sha256: str
    line_count: int
    scripts: list[str] = field(default_factory=list)          # "/js/auth.js"
    forms: list[tuple[str, str, int]] = field(default_factory=list)   # (METHOD, "/signup", 줄)
    fragments: list[Fragment] = field(default_factory=list)
    fragment_refs: list[tuple[str, str]] = field(default_factory=list)  # ("fragments/layout", "appHeader")
    http_calls: list[str] = field(default_factory=list)        # 인라인 스크립트 fetch
    ui_texts: list[str] = field(default_factory=list)
    conditions: list[str] = field(default_factory=list)        # th:if / th:unless 식


def _url(value: str) -> str:
    m = _URL_EXPR.search(value)
    url = m.group(1) if m else value
    url = re.sub(r"\(.*\)$", "", url)         # @{/notices/{id}(id=${notice.id})}
    url = re.sub(r"\$\{[^}]*\}", ":param", url)
    url = re.sub(r"\{[^}]*\}", ":param", url)          # /notices/{id}/delete
    return url.strip()


class _Collector(HTMLParser):
    def __init__(self, tf: TemplateFile):
        super().__init__(convert_charrefs=True)
        self.tf = tf
        self.stack: list[tuple[str, str | None, int]] = []   # (태그, 정의한 fragment 이름, 시작 줄)
        self.in_script = False

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        line = self.getpos()[0]
        if tag == "script":
            src = a.get("th:src") or a.get("src")
            if src:
                url = _url(src)
                if url.startswith("/"):
                    self.tf.scripts.append(url)
            else:
                self.in_script = True
        if tag == "form":
            action = a.get("th:action") or a.get("action")
            if action:
                self.tf.forms.append(((a.get("method") or "GET").upper(), _url(action), line))
        for key in ("th:replace", "th:insert", "th:include"):
            if key in a:
                m = _FRAG_REF.search(a[key])
                if m:
                    self.tf.fragment_refs.append((m.group(1), m.group(2)))
        for key in ("th:if", "th:unless"):
            if key in a:
                self.tf.conditions.append(f"{key}={a[key]}")
        for key in TEXT_ATTRS:
            v = a.get(key, "").strip()
            if v and not v.startswith(("${", "@{", "#{")) and any(ch.isalpha() for ch in v):
                self.tf.ui_texts.append(v)
        th_text = a.get("th:text", "")
        self.tf.ui_texts += re.findall(r"'([^']*[가-힣][^']*)'", th_text)
        frag = a.get("th:fragment")
        frag_name = re.match(r"[\w\-]+", frag).group(0) if frag else None
        if tag in VOID:
            if frag_name:
                self.tf.fragments.append(Fragment(frag_name, line, line))
            return
        self.stack.append((tag, frag_name, line))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack and self.stack[-1][0] == tag:
            _, frag_name, line = self.stack.pop()
            if frag_name:
                self.tf.fragments.append(Fragment(frag_name, line, line))

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False
        # 짝이 맞는 가장 가까운 시작 태그까지 닫는다 (느슨한 HTML 대비)
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                for _ in range(len(self.stack) - i):
                    t, frag_name, line = self.stack.pop()
                    if frag_name:
                        self.tf.fragments.append(Fragment(frag_name, line, self.getpos()[0]))
                break

    def handle_data(self, data):
        if self.in_script:
            self.tf.http_calls += [f"GET {_url(u)}" for u in _FETCH.findall(data)]
            return
        s = " ".join(data.split())
        if s and any(ch.isalpha() for ch in s):
            self.tf.ui_texts.append(s)


def parse_template(path: str, text: str) -> TemplateFile:
    tf = TemplateFile(path=path, sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(), line_count=text.count("\n") + 1)
    _Collector(tf).feed(text)
    tf.ui_texts = list(dict.fromkeys(tf.ui_texts))
    tf.scripts = list(dict.fromkeys(tf.scripts))
    return tf
