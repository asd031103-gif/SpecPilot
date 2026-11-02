"""2단계: 요구사항 하나에 대해 화면 → 컴포넌트를 고른다 (저렴한 모델).

  1. 화면 요약 목록을 보여주고 관련 화면을 고른다 (select_screens). 화면 목록은 모든 요구사항에 똑같으므로 캐시한다.
  2. 고른 화면의 컴포넌트 요약 목록을 보여주고 관련 컴포넌트를 고른다 (select_components).
고른 결과와 이유는 Selection.log 에 남겨 결과(JSON·DB)에 저장한다.

화면 고르기는 ScreenSelector 로 바꿔 끼울 수 있다. 나중에 임베딩 유사도로 후보를 좁히는 방식을 넣을 자리다.
고른 화면의 기본 코드(화면 자체 = 템플릿·페이지 컴포넌트, Spring 은 그 화면을 여는 GET 핸들러)는 컴포넌트 선택에서 빠져도 항상 넣는다.
화면은 맞게 골랐는데 컴포넌트 단계에서 그 화면 코드를 하나도 안 고르면, 화면을 열 때 도는 서버 처리(예: 상세 조회 시 조회수 +1)를
판정자가 못 보기 때문이다 (2026-10-06 실측: NOTICE-001-1-2).
LLM 이 화면을 하나도 고르지 않으면 빈 선택을 돌려준다 (판정 단계가 '확인필요' 로 둔다. 코드가 없다고 미구현으로 단정하지 않는다).
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field

from pydantic import BaseModel

from specpilot.codemap.indexer import CodeMap
from specpilot.config import SELECT_MAX_SCREENS
from specpilot.llm.client import call_llm
from specpilot.llm.usage import UsageRecord
from specpilot.schemas import ChecklistItem, Requirement
from specpilot.verification.spec_screens import spec_screen_of


def clean_key(key: str) -> str:
    """LLM 이 돌려준 키를 목록의 키 모양으로. "[S1]", " S1 ", "S1." 처럼 와도 S1 로 본다."""
    return key.strip().strip("[]().:").strip()


def name_index(pairs: list[tuple[str, str]]) -> dict[str, str]:
    """(이름, 노드 ID) 목록 -> 이름으로 찾는 표. 두 노드가 같은 이름이면 어느 쪽인지 모르므로 뺀다."""
    index: dict[str, str] = {}
    ambiguous: set[str] = set()
    for name, nid in pairs:
        if name in index and index[name] != nid:
            ambiguous.add(name)
        index.setdefault(name, nid)
    return {k: v for k, v in index.items() if k not in ambiguous}


def resolve_key(key: str, keys: dict[str, str], names: dict[str, str]) -> str | None:
    """LLM 이 고른 키 -> 노드 ID. 목록 키(S3) 대신 이름·경로(mypage/index, /mypage)로 답한 것도 받는다.
    Haiku 5.5 는 화면 고르기 답의 16% 를 이름으로 썼다 (2026-10-30 실측). 버리면 '화면을 못 찾음' 으로 끝난다."""
    return keys.get(clean_key(key)) or names.get(key.strip())


class Pick(BaseModel):
    key: str
    reason: str


class ScreenSelection(BaseModel):
    screens: list[Pick]


class ComponentSelection(BaseModel):
    components: list[Pick]


@dataclass
class Selection:
    screens: list[str] = field(default_factory=list)       # 화면 노드 ID
    components: list[str] = field(default_factory=list)    # 컴포넌트 노드 ID
    log: dict = field(default_factory=dict)                # {"screens": [{id, reason}], "components": [...], "fallback": ...}
    usages: list[UsageRecord] = field(default_factory=list)


# (요구사항, 항목, 코드 지도) -> (화면 ID 목록, 로그용 [{id, reason}], 사용량)
ScreenSelector = Callable[[Requirement, list[ChecklistItem], CodeMap], tuple[list[str], list[dict], list[UsageRecord]]]


def requirement_block(req: Requirement, items: list[ChecklistItem]) -> str:
    data = {
        "id": req.id,
        "feature": req.feature,
        "original_text": req.original_text,
        "확인할 항목": [it.description for it in items],
    }
    if spec_screen := spec_screen_of(req):
        data["spec_screen"] = spec_screen
    return "요구사항:\n" + json.dumps(data, ensure_ascii=False, indent=2)


def screen_list_block(cm: CodeMap) -> tuple[str, dict[str, str]]:
    """화면 목록 텍스트와 키→화면 ID 표. 화면 순서가 고정이라 모든 요구사항에서 같은 텍스트가 된다 (캐시용)."""
    keys = {f"S{i}": sid for i, sid in enumerate(sorted(cm.screens), start=1)}
    lines = ["화면 목록:"]
    for key, sid in keys.items():
        sc = cm.screens[sid]
        lines.append(f"[{key}] 경로: {', '.join(sc.routes) or '(경로 없음)'} | 화면: {cm.nodes[sid].name} | "
                     f"요약: {sc.summary or '(요약 없음)'}")
    common = shared_areas(cm, keys)
    if common:
        lines += ["", "여러 화면에 함께 들어가는 공통 영역 (헤더·메뉴 등. 화면 요약에는 빠져 있을 수 있음):"]
        lines += [f"- {cm.nodes[nid].name} | 들어가는 화면: {', '.join(ks)} | 요약: {cm.nodes[nid].summary}"
                  for nid, ks in common]
    return "\n".join(lines), keys


def shared_areas(cm: CodeMap, keys: dict[str, str]) -> list[tuple[str, list[str]]]:
    """화면 2개 이상에 들어가는 조각·컴포넌트·가드(요약이 있는 것)와 그것이 들어가는 화면 키.

    화면 요약은 그 화면만의 내용을 쓰느라 공통 헤더의 로그아웃 버튼 같은 것을 빼먹는다.
    그러면 "로그아웃" 요구사항에 고를 화면이 없어 보인다 (화면 선택이 빈 배열).
    """
    where: dict[str, list[str]] = {}
    for key, sid in keys.items():
        sc = cm.screens[sid]
        for nid in dict.fromkeys(sc.components + sc.guards):
            node = cm.nodes.get(nid)
            if nid != sid and node is not None and node.kind in ("fragment", "component", "script") and node.summary:
                where.setdefault(nid, []).append(key)
    return [(nid, ks) for nid, ks in where.items() if len(ks) >= 2]


def llm_screen_selector(req: Requirement, items: list[ChecklistItem], cm: CodeMap):
    listing, keys = screen_list_block(cm)
    question = requirement_block(req, items) + f"\n\n고를 수 있는 화면은 최대 {SELECT_MAX_SCREENS}개입니다."
    result, usage = call_llm("select_screens", [listing, question], ScreenSelection, cache_until_block=1)
    usage.requirement_id = req.id
    names = name_index([(cm.nodes[sid].name, sid) for sid in keys.values()]
                       + [(route, sid) for sid in keys.values() for route in cm.screens[sid].routes])
    picked, log = [], []
    for p in result.screens:
        sid = resolve_key(p.key, keys, names)
        if sid and sid not in picked and len(picked) < SELECT_MAX_SCREENS:
            picked.append(sid)
            log.append({"id": sid, "reason": p.reason})
    return picked, log, [usage]


def _component_list_block(cm: CodeMap, screens: list[str]) -> tuple[str, dict[str, str]]:
    keys: dict[str, str] = {}
    lines = ["컴포넌트 목록:"]
    for sid in screens:
        lines.append(f"# 화면 {cm.nodes[sid].name} ({', '.join(cm.screens[sid].routes) or '경로 없음'})")
        for nid in cm.screens[sid].components:
            if nid in keys.values():
                continue
            key = f"C{len(keys) + 1}"
            keys[key] = nid
            n = cm.nodes[nid]
            lines.append(f"[{key}] 종류: {n.kind} | 이름: {n.name} | 파일: {n.file} | 요약: {n.summary or '(요약 없음)'}")
    return "\n".join(lines), keys


def select_code(
    req: Requirement,
    items: list[ChecklistItem],
    cm: CodeMap,
    screen_selector: ScreenSelector = llm_screen_selector,
) -> Selection:
    sel = Selection()
    sel.screens, screen_log, sel.usages = screen_selector(req, items, cm)
    sel.log["screens"] = screen_log
    if not sel.screens:
        sel.log["components"] = []
        return sel

    listing, keys = _component_list_block(cm, sel.screens)
    result, usage = call_llm("select_components", [listing, requirement_block(req, items)], ComponentSelection)
    usage.requirement_id = req.id
    sel.usages.append(usage)
    names = name_index([(cm.nodes[nid].name, nid) for nid in keys.values()])
    comp_log = []
    for p in result.components:
        nid = resolve_key(p.key, keys, names)
        if nid and nid not in sel.components:
            sel.components.append(nid)
            comp_log.append({"id": nid, "reason": p.reason})
    if not sel.components:
        # 화면은 골랐는데 컴포넌트를 하나도 안 골랐다 -> 그 화면 전부 (빠뜨리는 것보다 낫다)
        sel.components = list(keys.values())
        sel.log["fallback"] = "컴포넌트 선택이 비어 고른 화면의 컴포넌트 전부를 사용"
    added = [nid for sid in sel.screens for nid in screen_roots(cm, sid) if nid not in sel.components]
    sel.components += added
    if added:
        sel.log["added_screen_roots"] = added
    sel.log["components"] = comp_log
    return sel


def screen_roots(cm: CodeMap, sid: str) -> list[str]:
    """화면의 기본 코드. 컴포넌트 선택에서 빠져도 항상 넣는다.

    - 화면 노드 자체
    - Spring: 그 화면을 여는 GET 핸들러
    - React: 화면을 감싸는 가드(ProtectedRoute 등)와, 그 화면의 <Route> 를 정의한 라우터 컴포넌트.
      "관리자만 접근" 같은 권한 처리는 가드 안에, 어느 화면이 관리자 전용인지(adminOnly)는 라우터 줄에 있기 때문이다.
    """
    roots = [sid]
    guards = [g for g in cm.screens[sid].guards if g in cm.nodes]
    if cm.router == "spring-mvc":
        return roots + guards
    roots += guards
    for r in cm.routes:
        if r.get("screen") != sid:
            continue
        owner = [n.id for n in cm.nodes.values()
                 if n.file == r["file"] and n.kind == "component" and n.start_line <= r["line"] <= n.end_line]
        roots += [o for o in owner if o not in roots]
    return roots
