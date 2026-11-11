"""[실험] 요구사항 ID 를 기획서 원문 표와 대조해 확인·보정한다 (LLM 없이).

화면설계서는 슬라이드마다 화면 ID(LOGIN-001)와 표 두 개가 있다.
  번호 표:   [표 행 4]\t3\t비밀번호 …      -> 첫 칸 '3' 이 항목 번호
  버튼 표:   [표 행 4]\tC\t클릭 시마다 …  -> 첫 칸 'C' 가 버튼 기호
[표 행 N] 은 문서 변환기가 붙인 줄 순서라 항목 번호와 1씩 어긋난다. 모델이 이걸 번호로 쓰면 ID 가 밀린다 (Qwen3.8 27B, 2026-11-10).

보정: 요구사항의 source_location 에 'slide S … 표 행 N' 이 있으면 그 줄의 첫 칸을 읽어,
      ID 의 번호(또는 버튼 기호)와 다르면 첫 칸 값으로 바꾼다. 뒤의 세부 번호(-1, -2)는 유지한다.
검사: 고친 뒤에도 ID 의 번호/기호가 그 화면 표에 없는 값이면 '확인 필요' 로 기록만 한다 (바꾸지 않음).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_SLIDE_SPLIT = re.compile(r"(?m)^--- slide (\d+) ---\s*$")
_SCREEN_ID = re.compile(r"(?m)^\s*([A-Z]+-\d{3}(?:-\d+)*)\s*$")
_ROW = re.compile(r"^\[표 행 (\d+)\]\t([^\t]*)")
_TOKEN = re.compile(r"\d+|[A-Z]")
_LOC_SLIDE = re.compile(r"slide\s*(\d+)", re.IGNORECASE)
_LOC_ROW = re.compile(r"표\s*행\s*(\d+)")


@dataclass
class SlideTables:
    screens: list[str] = field(default_factory=list)
    numbers: dict[int, str] = field(default_factory=dict)   # 표 행 N -> 항목 번호
    buttons: dict[int, str] = field(default_factory=dict)   # 표 행 N -> 버튼 기호


def parse_spec(text: str) -> dict[int, SlideTables]:
    parts = _SLIDE_SPLIT.split(text)
    slides: dict[int, SlideTables] = {}
    for num, body in zip(parts[1::2], parts[2::2]):
        st = SlideTables(screens=sorted(set(_SCREEN_ID.findall(body))))
        tables: list[dict[int, str]] = []
        for line in body.splitlines():
            if line.strip() == "[표]":
                tables.append({})
                continue
            m = _ROW.match(line)
            if m and tables and _TOKEN.fullmatch(m.group(2).strip()):
                tables[-1][int(m.group(1))] = m.group(2).strip()
        for t in tables:
            target = st.numbers if all(v.isdigit() for v in t.values()) else st.buttons
            target.update(t)
        slides[int(num)] = st
    return slides


def _split_id(rid: str, screens: list[str]) -> tuple[str, str, str] | None:
    """'LOGIN-001-4-3' -> ('LOGIN-001', '4', '-3'). 화면 ID 로 시작하지 않으면 None."""
    for s in sorted(screens, key=len, reverse=True):
        if rid.startswith(s + "-"):
            token, sep, rest = rid[len(s) + 1:].partition("-")
            return s, token, sep + rest
    return None


def fix_ids(requirements: list, spec_text: str) -> tuple[list[dict], list[dict]]:
    """requirements(Requirement 객체)의 id 를 제자리에서 고친다. (고친 목록, 확인 필요 목록) 반환."""
    slides = parse_spec(spec_text)
    all_screens = sorted({s for st in slides.values() for s in st.screens})
    allowed: dict[str, set[str]] = {}
    for st in slides.values():
        for s in st.screens:
            allowed.setdefault(s, set()).update(st.numbers.values(), st.buttons.values())

    fixes, invalid = [], []
    for req in requirements:
        parsed = _split_id(req.id, all_screens)
        if not parsed:
            continue
        screen, token, rest = parsed
        loc = req.source_location or ""
        ms, mr = _LOC_SLIDE.search(loc), _LOC_ROW.search(loc)
        if ms and mr and int(ms.group(1)) in slides:
            st = slides[int(ms.group(1))]
            table = st.numbers if token.isdigit() else st.buttons
            expected = table.get(int(mr.group(1)))
            if expected and expected != token and screen in st.screens:
                new_id = f"{screen}-{expected}{rest}"
                fixes.append({"from": req.id, "to": new_id, "source_location": loc})
                req.id, token = new_id, expected
        if token not in allowed.get(screen, set()):
            invalid.append({"id": req.id, "reason": f"{screen} 표에 '{token}' 번호/기호가 없음", "source_location": loc})
    return fixes, invalid
