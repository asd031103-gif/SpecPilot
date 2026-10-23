"""CSS 규칙을 코드 지도에 넣고, 판정 때 고른 화면이 쓰는 클래스의 규칙만 골라 붙인다. LLM 을 부르지 않는다.

토글 노브가 체크 상태에서 어느 쪽에 있는지, 어떤 상태에서 요소를 숨기는지처럼 화면 상태에 따른 표시는
템플릿·JS 가 아니라 CSS 에만 있는 경우가 있다. CSS 파일은 수백~수천 줄이라 통째로 보여주지 않고
규칙(선택자 { ... }) 하나를 노드 하나로 만든다.

- 노드 ID: "경로#style:시작줄", kind="style", name=선택자. 화면 컴포넌트가 아니므로 화면·컴포넌트 선택 대상도, 요약 대상도 아니다.
- 화면 쪽 노드(템플릿·조각·React 컴포넌트·정적 JS)는 쓰는 클래스 이름을 classes 에 기록한다.
- 판정 때(context.expand_context) 고른 노드의 클래스를 꾸미는 규칙 중 상태 선택자(:checked, .active 등)가 있는 묶음만 붙인다.
  묶음 = 같은 대상 클래스의 규칙 전부(기본 상태 + 상태별). 여러 화면이 함께 쓰는 클래스는 뒤로 미루고, STYLE_TOKEN_CAP 안에서 자른다.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from specpilot.code.chunk import estimate_tokens
from specpilot.code.loader import load_repo
from specpilot.codemap.indexer import CodeMap, CodeNode

STYLE_SUFFIXES = (".css", ".scss")
UI_KINDS = ("template", "fragment", "component", "script")

_CLASS_ATTR = re.compile(
    r"(?<![\w-])(?:class|className|th:class|th:classappend|:class|\[ngClass\])\s*=\s*"
    r"(?:\"([^\"]*)\"|'([^']*)'|\{\s*`([^`]*)`\s*\}|\{([^}]*)\})")
_CLASS_CALL = re.compile(r"classList\.(?:add|remove|toggle|contains|replace)\(\s*([^)]*)\)")
_QUOTED = re.compile(r"['\"`]([\w\- ]+)['\"`]")
_WORD = re.compile(r"^-?[A-Za-z_][\w-]*$")
_COMMENT = re.compile(r"/\*.*?\*/", re.S)
# 상태 선택자: 체크·비활성·선택·펼침 같은 상태에 따라 다르게 보이게 하는 규칙. :hover·:focus 같은 순간 효과는 넣지 않는다.
_STATE = re.compile(
    r":(?:checked|disabled|enabled|indeterminate|invalid|valid|required|read-only|placeholder-shown|empty|open)\b"
    r"|\[(?:aria-(?:checked|selected|expanded|pressed|disabled|hidden|current)|checked|disabled|hidden|open|selected)\b"
    r"|\.(?:active|selected|checked|disabled|open|opened|closed|expanded|collapsed|hidden|show|on|off|is-[\w-]+|has-[\w-]+)(?![\w-])"
    r"|-(?:active|selected|checked|disabled|open|collapsed|expanded|hidden)(?![\w-])")


@dataclass
class CssRule:
    selector: str
    start_line: int
    end_line: int


def parse_css(text: str) -> list[CssRule]:
    """선택자 { ... } 규칙 목록. @media 등 블록 안의 규칙도 각각 꺼낸다. @font-face·@keyframes 처럼 선택자가 없는 블록은 뺀다."""
    text = _COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)   # 줄 번호를 지키며 주석 제거
    rules: list[CssRule] = []
    stack: list[tuple[str, int]] = []      # (선택자, 시작 줄)
    buf: list[str] = []
    line = 1
    for ch in text:
        if ch == "{":
            sel = " ".join("".join(buf).split())
            stack.append((sel, line))
            buf = []
        elif ch == "}":
            if stack:
                sel, start = stack.pop()
                if sel and not sel.startswith("@") and not (stack and stack[-1][0].startswith("@keyframes")):
                    rules.append(CssRule(sel, start, line))
            buf = []
        elif ch == ";" and stack:
            buf = []                       # 속성 선언은 선택자가 아니다
        else:
            buf.append(ch)
        if ch == "\n":
            line += 1
    rules.sort(key=lambda r: r.start_line)
    return rules


def class_names(text: str) -> list[str]:
    """화면 코드에서 쓰는 클래스 이름. class="a b", className="a", th:classappend="' active'", classList.add('x')."""
    out: dict[str, None] = {}
    for m in _CLASS_ATTR.finditer(text):
        value = next(g for g in m.groups() if g is not None)
        if m.group(3) is not None:          # className={`card ${x}`}: ${...} 를 뺀 글자
            words = re.sub(r"\$\{[^}]*\}", " ", value).split()
        elif m.group(4) is not None or any(ch in value for ch in "'`$"):
            # 식이 섞인 값(th:classappend="${a} ? ' active'", className={cond ? "a" : "b"})은 따옴표 안 단어만
            words = [w for q in _QUOTED.findall(value) for w in q.split()]
        else:
            words = value.split()
        for w in words:
            if _WORD.match(w) and "$" not in w:
                out.setdefault(w, None)
    for m in _CLASS_CALL.finditer(text):
        for q in _QUOTED.findall(m.group(1)):
            for w in q.split():
                if _WORD.match(w):
                    out.setdefault(w, None)
    return list(out)


def selector_classes(selector: str) -> set[str]:
    return set(re.findall(r"\.(-?[A-Za-z_][\w-]*)", selector))


def subject_classes(selector: str) -> set[str]:
    """선택자(쉼표로 여럿)마다 꾸미는 대상 클래스 = 마지막에 나오는 클래스. `.a input:checked + .b::after` -> b"""
    out = set()
    for part in selector.split(","):
        found = re.findall(r"\.(-?[A-Za-z_][\w-]*)", part)
        if found:
            out.add(found[-1])
    return out


def add_style_nodes(cm: CodeMap, root: str | Path, scope_paths: list[str] | None = None) -> None:
    """CSS 규칙 노드를 만들고, 화면 쪽 노드에 쓰는 클래스를 기록한다 (cm 을 고친다)."""
    root = Path(root)
    files = load_repo(root, scope_paths)
    texts = {f.path: f.lines for f in files}
    for f in files:
        if not f.path.endswith(STYLE_SUFFIXES):
            continue
        text = "\n".join(f.lines)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        cm.files[f.path] = digest
        for r in parse_css(text):
            if not selector_classes(r.selector):
                continue                   # 태그·전체 선택자(body, *, h1)는 화면을 가리지 않아 붙일 기준이 없다
            nid = f"{f.path}#style:{r.start_line}"
            cm.nodes[nid] = CodeNode(id=nid, file=f.path, name=r.selector, kind="style", start_line=r.start_line,
                                     end_line=r.end_line, file_sha256=digest, role="style")
    for node in cm.nodes.values():
        if node.kind in UI_KINDS and node.file in texts:
            node.classes = class_names("\n".join(texts[node.file][node.start_line - 1:node.end_line]))


def pick_style_nodes(cm: CodeMap, node_ids: list[str], token_cap: int) -> list[str]:
    """node_ids(고른 화면 노드)가 쓰는 클래스의 CSS 규칙. 적은 화면에서만 쓰는 클래스의 규칙부터 token_cap 까지."""
    used = {c for nid in node_ids if nid in cm.nodes for c in cm.nodes[nid].classes}
    if not used or token_cap <= 0:
        return []
    screens_using: dict[str, int] = {}
    for sc in cm.screens.values():
        for c in {c for nid in sc.components if nid in cm.nodes for c in cm.nodes[nid].classes}:
            screens_using[c] = screens_using.get(c, 0) + 1
    # 규칙을 "꾸미는 대상 클래스"(선택자 마지막 클래스)로 묶어 묶음째 넣거나 뺀다. 일부만 넣으면 기본 상태(.x::after { left: 22px })는
    # 빠지고 체크 상태(.y input:checked + .x::after { left: 0 })만 보여 상태별 위치를 비교할 수 없다.
    by_class: dict[str, list[str]] = {}
    for node in cm.nodes.values():
        if node.kind == "style" and selector_classes(node.name) & used:
            for c in subject_classes(node.name):
                by_class.setdefault(c, []).append(node.id)
    # 상태에 따라 표시가 바뀌는 묶음만 넣는다. 위치·색상 같은 꾸밈은 판정에서 제외하므로(verify.md 5 단계) 보여줄 이유가 없고,
    # 꾸밈 규칙이 상한을 먼저 채우면 정작 상태 규칙이 빠진다.
    stateful = [c for c in by_class if any(_STATE.search(cm.nodes[n].name) for n in by_class[c])]
    out: list[str] = []
    spent = 0
    for c in sorted(stateful, key=lambda c: (screens_using.get(c, 0), c)):
        unit = sorted((n for n in by_class[c] if n not in out), key=lambda n: (cm.nodes[n].file, cm.nodes[n].start_line))
        cost = sum(estimate_tokens(cm.nodes[n].name) + 6 * cm.nodes[n].line_count for n in unit)   # 속성 한 줄 ≈ 6토큰
        if not unit or spent + cost > token_cap:
            continue
        out += unit
        spent += cost
    return out
