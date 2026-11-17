"""테스트 케이스 후처리와 품질 점검 (0.3.6, 0.3.7·0.3.8 보강).

후처리(postprocess)는 LLM 이 만든 테스트를 판정 결과에 맞춰 정리한다. LLM 호출 없음.
  - 판정이 '구현' 인 항목의 테스트 비고는 '검토 메모' 로 옮긴다. 비고(=판정 근거)와 판정이 서로 모순되지 않게 하고,
    테스트 단계가 찾은 차이는 버리지 않고 판정 재검토 후보로 남긴다. 추측성 문구(브라우저에 따라 다를 수 있음)는 지운다.
  - 미구현 후보·불일치·부분구현인데 비고가 비면 판정 이유를 옮긴다.
  - 판정 확신도가 low 면 비고에 표시한다 (틀린 판정이 사양서로 퍼지는 것을 사람에게 알린다).
  - 같은 입력·같은 기대 결과의 중복 테스트를 지운다. 0.3.7: 표현만 다른 것(따옴표 안 문구가 같음)과 같은 기획 질문도.
    단, 다른 체크리스트 항목을 확인하는 테스트는 남긴다 (항목 커버리지 보호).
  - 0.3.7: 기대 결과가 오류 처리가 아닌 '오류' 테스트는 '정상' 으로, 틀린 항목 ID 는 낱말이 겹치는 항목으로, 요구사항당 5개 상한.

품질 점검(quality_report)은 result.json 하나의 테스트 품질 지표를 센다. 예전(0.3.5) 결과에도 쓸 수 있다.
"""
from __future__ import annotations

import re
from collections import Counter

from specpilot.schemas import PERSPECTIVES, TEST_TYPES, ChecklistItem, TestCase, TestCaseDraft, Verification

VAGUE = re.compile(r"정상적으로|올바르게|제대로|적절(히|한)|문제\s?없이|원활(히|하게)|정상 동작")
PLACEHOLDER = re.compile(r"\d+\s*자 길이의|임의의|길이의 (문자열|텍스트)")
FIXED_YEAR = re.compile(r"20\d\d[-/.]\d{1,2}[-/.]\d{1,2}")
# 오류 유형의 기대 결과라면 보통 이런 말이 들어간다
ERROR_WORDS = re.compile(
    r"메시지|문구|오류|에러|거부|불가|차단|실패|비활성|되지 않|않는다|않아야|않습니다|올바르지|잘못|막|제한|경고|팝업|안내|초과|미만"
)
_SCREEN_PREFIX = re.compile(r"^\[판정 대상 화면:[^\]]*\]\s*")
_TYPE_ALIASES = {"정상": "정상", "positive": "정상", "오류": "오류", "에러": "오류", "예외": "오류", "negative": "오류",
                 "경계": "경계", "경계값": "경계", "boundary": "경계", "기획확인": "기획확인", "기획 확인": "기획확인"}
NOT_IMPLEMENTED_NOTE = "현재 코드에 구현 없음"
LOW_CONFIDENCE_NOTE = "(판정 확신도 낮음 — 코드 직접 확인 필요)"
BASIS_DIFF = "판정 차이"   # 0.3.14: 2층 테스트 (판정 이유를 보고 차이를 겨냥). 1층은 빈 값(= 기획서)
DIFF_VERDICTS = ("불일치", "부분구현")
STALE_DIFF_NOTE = "판정이 바뀌어 이 테스트의 근거가 없어짐 — 판정 차이 테스트 다시 생성 필요"
SPEC_REVIEW_EXPECTED = "기획서에 기준이 없어 판정 불가 — 기획 확정 후 기대 결과 작성"
# 화면 공통으로 한 번만 물으면 되는 상황 (0.3.10). 같은 화면의 요구사항마다 같은 질문이 반복되던 문제 (11/17: 서버 오류 질문 46개)
SCREEN_LEVEL_PERSPECTIVES = ("API·서버 실패", "외부 서비스·네트워크 실패", "권한 없는 접근", "조회 결과 없음", "첨부파일 용량 초과")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def _reason(v: Verification) -> str:
    return _SCREEN_PREFIX.sub("", v.reason or "").strip()[:300]


_PERSPECTIVE_ALIASES = {
    "정상": "정상 입력", "정상입력": "정상 입력", "표시": "화면 표시", "ui": "화면 표시", "화면": "화면 표시",
    "잘못된입력": "잘못된 입력", "형식 오류": "잘못된 입력", "필수값": "필수값 누락", "필수 입력 누락": "필수값 누락",
    "경계값": "최솟값·최댓값", "최솟값/최댓값": "최솟값·최댓값", "최소/최대": "최솟값·최댓값", "권한": "권한 없는 접근",
    "조회 결과 없음(빈 목록)": "조회 결과 없음", "빈 목록": "조회 결과 없음", "중복": "중복 입력", "api 호출 실패": "API·서버 실패",
    "서버 오류": "API·서버 실패", "api 실패": "API·서버 실패", "용량 초과": "첨부파일 용량 초과", "첨부 용량 초과": "첨부파일 용량 초과",
    "네트워크 실패": "외부 서비스·네트워크 실패", "외부 서비스 실패": "외부 서비스·네트워크 실패", "네트워크": "외부 서비스·네트워크 실패",
}


def normalize_perspective(raw: str) -> str:
    r = (raw or "").strip()
    if r in PERSPECTIVES:
        return r
    key = r.lower().replace(" ", "")
    for alias, value in _PERSPECTIVE_ALIASES.items():
        if key == alias.lower().replace(" ", ""):
            return value
    for p in PERSPECTIVES:   # 앞부분만 맞는 경우 (예: "최솟값·최댓값(50자)")
        if r.startswith(p):
            return p
    return ""


# 0.3.12: 관점이 비면 글로 추정한다 (자동 추가 기획확인, LLM 이 비운 경우). 앞에 있는 것이 먼저.
_PERSPECTIVE_GUESS: tuple[tuple[str, re.Pattern], ...] = (
    ("첨부파일 용량 초과", re.compile(r"용량|MB|파일 ?크기")),
    ("권한 없는 접근", re.compile(r"권한|비로그인|로그인하지 않|관리자만")),
    ("API·서버 실패", re.compile(r"서버 ?오류|API 실패|500|저장 실패")),
    ("외부 서비스·네트워크 실패", re.compile(r"네트워크|외부 서비스|소셜 로그인 실패|OAuth")),
    ("조회 결과 없음", re.compile(r"결과 없|목록이 없|0건|비어 있는 목록")),
    ("중복 입력", re.compile(r"중복|이미 (가입|등록|사용)")),
    ("필수값 누락", re.compile(r"필수|미입력|빈 값|비워")),
    ("최솟값·최댓값", re.compile(r"최소|최대|자리|글자 ?수|\d+ ?자|이상|이하|초과|미만")),
    ("잘못된 입력", re.compile(r"형식|유효성|올바르지|잘못|규칙")),
    ("화면 표시", re.compile(r"표시|문구|버튼|아이콘|레이아웃|컬럼|노출|색")),
)


def guess_perspective(text: str, test_type: str = "") -> str:
    for name, pat in _PERSPECTIVE_GUESS:
        if pat.search(text or ""):
            return name
    return {"오류": "잘못된 입력", "경계": "최솟값·최댓값"}.get(test_type, "정상 입력")


def normalize_type(raw: str) -> str:
    t = _TYPE_ALIASES.get((raw or "").strip().lower(), (raw or "").strip())
    return t if t in TEST_TYPES else ""


MAX_PER_REQUIREMENT = 5   # 단, 체크리스트 항목이 더 많으면 항목 수까지 (0.3.9)
_QUOTED = re.compile(r"['‘’\"“”]([^'‘’\"“”]{4,})['‘’\"“”]")
_TOKEN = re.compile(r"[가-힣A-Za-z0-9]{2,}")
_STEM_NOISE = re.compile(r"포커스 ?아웃 ?(시|즉시|후)?|즉시|화면에|입력란에|해당|된다|한다|표시된다|표시됨")


def _similar_expected(a: str, b: str) -> bool:
    """같은 입력에서 기대 결과가 사실상 같은가: 따옴표 안 문구(메시지)가 같거나, 군더더기 말을 뺀 문장이 같다.
    문장 유사도는 쓰지 않는다 — '감은 눈→뜬 눈' 과 '뜬 눈→감은 눈' 처럼 반대 동작이 거의 같은 문장이 되기 때문."""
    qa, qb = set(_QUOTED.findall(a)), set(_QUOTED.findall(b))
    if qa and qa == qb:
        return True
    na, nb = _norm(_STEM_NOISE.sub("", a)), _norm(_STEM_NOISE.sub("", b))
    return bool(na) and na == nb


def _guess_item(d: TestCaseDraft, items: list[ChecklistItem]) -> str:
    """항목 ID 가 틀렸을 때: 테스트 제목·기대 결과와 낱말이 가장 많이 겹치는 항목 (2개 이상 겹칠 때만)."""
    words = set(_TOKEN.findall(f"{d.title} {d.expected}"))
    best, score = "", 1
    for it in items:
        n = len(words & set(_TOKEN.findall(it.description)))
        if n > score:
            best, score = it.id, n
    return best


def _cap(tests: list[TestCase], stats: Counter, n_items: int = 0) -> list[TestCase]:
    """요구사항당 max(MAX_PER_REQUIREMENT, 항목 수) 개까지. 다른 테스트가 이미 확인하는 항목의 정상 테스트부터, 뒤에서부터 뺀다.
    기획확인 테스트와, 그 항목의 마지막 하나 남은 테스트는 빼지 않는다."""
    order = {"정상": 0, "경계": 1, "오류": 2, "": 0}
    limit = max(MAX_PER_REQUIREMENT, n_items)
    while len(tests) > limit:
        count = Counter(t.checklist_item_id for t in tests)
        cands = [i for i, t in enumerate(tests)
                 if t.test_type != "기획확인" and (not t.checklist_item_id or count[t.checklist_item_id] > 1)]
        if not cands:
            break
        drop = min(reversed(cands), key=lambda i: order.get(tests[i].test_type, 0))
        tests.pop(drop)
        stats["개수 상한으로 제외"] += 1
    return tests


def verdict_note(v: Verification | None) -> str:
    """0.3.13: 테스트 비고는 판정에서 코드로 만든다 (LLM 은 판정을 보지 않는다)."""
    if v is None:
        return ""
    verdict = v.status.value
    if verdict == "구현":
        return ""
    note = f"{NOT_IMPLEMENTED_NOTE}. {_reason(v)}".rstrip(". ") if verdict == "미구현 후보" else f"판정 {verdict}: {_reason(v)}"
    if v.confidence == "low":
        note = f"{note} {LOW_CONFIDENCE_NOTE}"
    return note


# 0.3.15: 강조만 하는 말. 2층 테스트가 1층과 같은 문구를 이 말들만 덧붙여 다시 확인하면 군더더기다
_EMPHASIS = frozenset("""정확히 그대로 화면에 화면 화면상 문구가 문구로 메시지가 메시지로 라는 이라는 표시된다 표시되어야 출력된다 출력
나타난다 보인다 아님 아닌 같은 통합 다른 상에 수정 에러 오류 메시지 문구 해당 반드시 한다""".split())
_WORD = re.compile(r"[가-힣A-Za-z0-9]{2,}")


def redundant_diff(diff: TestCase, base: list[TestCase]) -> bool:
    """0.3.15: 2층 테스트가 같은 항목·같은 유형의 1층 테스트와 같은 인용 문구를 확인하고, 기대 결과에 강조 말 말고 새 조건이 없으면 True.

    11/17 0.3.14: 판정 이유가 '문구가 다름' 이면 1층이 이미 그 문구를 확인하는데 2층이 '정확히 …' 로 다시 쓴 것이 6건.
    '포커스 아웃 즉시', '사용자 눈에 보이는 영역' 처럼 조건이 붙은 것은 남긴다.
    """
    quoted = set(_QUOTED.findall(diff.expected))
    if not quoted:
        return False
    same = [t for t in base if t.checklist_item_id == diff.checklist_item_id and t.test_type == diff.test_type
            and quoted & set(_QUOTED.findall(t.expected))]
    if not same:
        return False
    seen = set().union(*(set(_WORD.findall(_QUOTED.sub(" ", t.expected))) for t in same))
    extra = set(_WORD.findall(_QUOTED.sub(" ", diff.expected))) - seen - _EMPHASIS
    return not extra


def attach_verdicts(tests: list[TestCase], verifications: list[Verification], stats: Counter | None = None) -> list[TestCase]:
    """0.3.13: 테스트에 지금의 판정과 비고를 붙인다. 테스트 생성 때, 그리고 판정이 바뀐 뒤 불러올 때·엑셀로 낼 때 부른다.

    테스트 내용(기대 결과 등)은 기획서만 보고 만들었으므로 판정을 다시 해도 테스트를 다시 만들 필요가 없다.
    기획확인 테스트의 비고는 건드리지 않는다 (예전 결과에서 기획서 문제를 설명한 비고).
    """
    by_item = {v.checklist_item_id: v for v in verifications}
    for t in tests:
        v = by_item.get(t.checklist_item_id)
        t.verdict = v.status.value if v else ""
        if getattr(t, "basis", "") == BASIS_DIFF and t.verdict and t.verdict not in DIFF_VERDICTS:
            t.note = STALE_DIFF_NOTE   # 0.3.14: 다시 판정해 차이가 없어졌다 (1층은 그대로 유효)
        elif t.test_type != "기획확인" or getattr(t, "basis", "") == BASIS_DIFF:
            t.note = verdict_note(v)   # 0.3.15: 2층 기획확인도 왜 생겼는지(판정 이유)를 비고에 남긴다
        if stats is not None and t.note:
            stats["판정 비고 붙임"] += 1
    return tests


def _own_perspective(spec_review: str) -> str:
    """자동 추가 기획확인의 관점. 화면 공통 관점이면 화면 단위로 합쳐져 사라지므로 피한다 (0.3.11 보장 유지)."""
    p = guess_perspective(spec_review, "기획확인")
    return "정상 입력" if p in SCREEN_LEVEL_PERSPECTIVES else p


def _input_or_none(raw: str) -> str:
    """0.3.12: 입력이 없는 테스트(화면 표시 등)는 빈칸 대신 '없음' 으로 적는다."""
    r = (raw or "").strip()
    return "없음" if r in ("", "-", "N/A", "n/a", "해당 없음") else raw


def postprocess(
    drafts: list[TestCaseDraft],
    requirement_id: str,
    items: list[ChecklistItem],
    verifications: list[Verification],
    spec_review: str = "",
) -> tuple[list[TestCase], Counter]:
    """LLM 초안 -> 저장할 TestCase. 바꾼 내용을 Counter 로 돌려준다 (로그·실험용).

    0.3.13: LLM 은 판정을 보지 않고 기획서만으로 테스트를 쓴다. 판정·비고는 마지막에 attach_verdicts 가 코드로 붙인다
    (verifications 가 비어 있으면 빈 채로 두고, 판정 뒤 불러올 때 붙는다).

    spec_review (0.3.8): 추출 단계의 '기획서 확인 필요' 이유. 있는데 LLM 이 기획확인 테스트를 하나도 만들지 않았으면
    그 이유로 기획확인 테스트를 하나 붙인다 — 프롬프트만으로는 실행마다 흔들려서(11/17 NOTICE-002-D) 코드로 보장한다.
    """
    item_ids = [it.id for it in items]
    stats: Counter = Counter()
    out: list[TestCase] = []
    questions: set[tuple[str, str]] = set()
    for d in drafts:
        test_type = normalize_type(d.test_type)
        if not test_type:   # 0.3.11: 빈 유형은 기대 결과로 채운다 (오류 처리 말이 있으면 오류, 아니면 정상)
            test_type = "오류" if ERROR_WORDS.search(d.expected) else "정상"
            stats["유형 없음 → 채움"] += 1
        # 0.3.7: 같은 입력에 사실상 같은 기대 결과면 중복 (문장이 조금 달라도), 같은 기획 질문도 한 번만
        # 단, 다른 체크리스트 항목을 확인하는 테스트면 남긴다 (항목 커버리지를 깎지 않는다)
        item_hint = d.checklist_item_id.strip()
        if any(_norm(d.input) == _norm(t.input)
               and (_norm(d.expected) == _norm(t.expected) or _similar_expected(d.expected, t.expected))
               and (not item_hint or item_hint not in item_ids or item_hint == t.checklist_item_id)
               for t in out):
            stats["중복 제거"] += 1
            continue
        q = _norm(d.spec_question)
        if test_type == "기획확인" and q:
            key = (q, item_hint if item_hint in item_ids else "")
            if key in questions:
                stats["같은 기획 질문 제거"] += 1
                continue
            questions.add(key)
        # 0.3.7: 기대 결과가 오류 처리가 아니면 '오류' 가 아니라 '정상'
        if test_type == "오류" and not ERROR_WORDS.search(d.expected):
            test_type = "정상"
            stats["오류 -> 정상 유형 정정"] += 1

        perspective = normalize_perspective(d.perspective)
        if not perspective:
            perspective = guess_perspective(f"{d.title} {d.spec_question} {d.expected}", test_type)
            stats["검증 관점 없음 → 추정"] += 1
        item_id = d.checklist_item_id.strip()
        if item_id not in item_ids:
            item_id = item_ids[0] if len(item_ids) == 1 else _guess_item(d, items)
            stats["항목 연결 실패" if not item_id else "항목 자동 연결"] += 1
        out.append(TestCase(
            id=d.id, requirement_id=requirement_id, title=d.title, precondition=d.precondition, steps=d.steps,
            input=_input_or_none(d.input), expected=d.expected, note="",
            checklist_item_id=item_id, test_type=test_type, perspective=perspective,
            spec_question=d.spec_question.strip() if test_type == "기획확인" else "",
            review_memo="", verdict="",
        ))
    # 0.3.11: 서버 오류·권한 같은 화면 공통 질문은 기획서 확인 필요 사항(원문 잘림·오기·기준값 없음)에 대한 답이 아니고,
    # 화면 단위로 합쳐지면 사라질 수 있다 (11/17 LOGIN-003-2, NOTICE-002-D). 그 밖의 기획확인이 있어야 처리된 것으로 본다.
    if spec_review.strip() and not any(t.test_type == "기획확인" and t.perspective not in SCREEN_LEVEL_PERSPECTIVES for t in out):
        first = items[0].id if items else ""
        out.append(TestCase(
            id=f"{requirement_id}-기획확인", requirement_id=requirement_id,
            title="기획서 확인 필요 — 기준 확정 요청", precondition="-", steps="-", input="없음",
            expected=SPEC_REVIEW_EXPECTED, note="",
            checklist_item_id=first, test_type="기획확인", perspective=_own_perspective(spec_review),
            spec_question=f"{spec_review.strip().rstrip('.')}. 이 부분의 정확한 기준(동작)은 무엇입니까?",
            review_memo="", verdict="",
        ))
        stats["기획확인 자동 추가"] += 1
    return attach_verdicts(_cap(out, stats, len(items)), verifications, stats), stats




def screen_key(requirement_id: str, screen: str = "") -> str:
    """같은 화면으로 묶는 열쇠. 요구사항의 screen 값이 있으면 그 화면(팝업은 부모 화면: '공지사항 수정 > 삭제 확인 팝업' -> '공지사항 수정'),
    없으면 ID 앞 두 마디 (NOTICE-002-3-1 -> NOTICE-002)."""
    return (screen or "").split(">")[0].strip() or "-".join(requirement_id.split("-")[:2])


def merge_screen_questions(tests: list[TestCase], screen_of: dict[str, str] | None = None) -> tuple[list[TestCase], int]:
    """프로젝트 전체에서: 같은 화면·같은 검증 관점(SCREEN_LEVEL_PERSPECTIVES)의 기획확인 질문은 첫 번째 하나만 남긴다.
    남긴 질문에 어느 요구사항들의 공통 질문인지 적는다. 그 체크리스트 항목의 유일한 테스트인 질문은 지우지 않는다."""
    screen_of = screen_of or {}
    coverage = Counter(t.checklist_item_id for t in tests if t.checklist_item_id)
    first: dict[tuple[str, str], TestCase] = {}
    merged: dict[tuple[str, str], list[str]] = {}
    keep: list[TestCase] = []
    removed = 0
    for t in tests:
        if t.test_type == "기획확인" and t.perspective in SCREEN_LEVEL_PERSPECTIVES:
            key = (screen_key(t.requirement_id, screen_of.get(t.requirement_id, "")), t.perspective)
            if key in first and (not t.checklist_item_id or coverage[t.checklist_item_id] > 1):
                if t.checklist_item_id:
                    coverage[t.checklist_item_id] -= 1
                if t.requirement_id not in merged[key]:
                    merged[key].append(t.requirement_id)
                removed += 1
                continue
            if key not in first:
                first[key], merged[key] = t, [t.requirement_id]
        keep.append(t)
    for key, t in first.items():
        others = [r for r in merged[key] if r != t.requirement_id]
        if others:
            t.spec_question = f"{t.spec_question} (화면 공통 질문 — 같은 화면 요구사항: {', '.join(others)})"
    # 지운 자리 번호를 요구사항 안에서 다시 매긴다
    counter: Counter = Counter()
    for t in keep:
        counter[t.requirement_id] += 1
        prefix = t.id.rsplit("-", 1)[0] if "-" in t.id else t.id
        t.id = f"{prefix}-{counter[t.requirement_id]}"
    return keep, removed


def quality_report(result: dict) -> dict:
    """result.json(dict) 의 테스트 품질 지표. 0.3.5 결과(유형·항목 연결 없음)에도 동작한다."""
    tcs = result.get("test_cases", [])
    checklist = result.get("checklist", [])
    ver = {v["checklist_item_id"]: v for v in result.get("verifications", [])}
    item_status: dict[str, list[str]] = {}
    for c in checklist:
        item_status.setdefault(c["requirement_id"], []).append(ver.get(c["id"], {}).get("status", ""))
    spec_review = {s["requirement_id"] for s in result.get("requirement_statuses", []) if s.get("spec_review")}

    by_req: dict[str, list[dict]] = {}
    for t in tcs:
        by_req.setdefault(t["requirement_id"], []).append(t)

    dup = 0
    for ts in by_req.values():
        c = Counter((_norm(t["input"]), _norm(t["expected"])) for t in ts)
        dup += sum(n - 1 for n in c.values() if n > 1)
    same_input = 0
    for ts in by_req.values():
        c = Counter(_norm(t["input"]) for t in ts if _norm(t["input"]) not in ("", "없음", "(빈 값)", "-"))
        same_input += sum(n - 1 for n in c.values() if n > 1)

    # 판정과 모순: 테스트가 가리키는 항목(없으면 요구사항 전체)이 '구현' 인데 비고가 문제를 적음
    contradiction = 0
    for t in tcs:
        if not (t.get("note") or "").strip() or t.get("test_type") == "기획확인":
            continue
        if t.get("checklist_item_id"):
            ok = ver.get(t["checklist_item_id"], {}).get("status") == "구현"
        else:
            sts = item_status.get(t["requirement_id"], [])
            ok = bool(sts) and all(s == "구현" for s in sts)
        contradiction += ok

    has_types = any(t.get("test_type") for t in tcs)
    covered = {t.get("checklist_item_id") for t in tcs if t.get("checklist_item_id")}
    report = {
        "테스트 수": len(tcs),
        "요구사항당 평균": round(len(tcs) / max(len(by_req), 1), 1),
        "중복(같은 입력+기대)": dup,
        "같은 입력 반복": same_input,
        "모호한 기대 결과": sum(1 for t in tcs if VAGUE.search(t["expected"])),
        "설명형 입력값": sum(1 for t in tcs if PLACEHOLDER.search(t["input"])),
        "연도 고정 날짜": sum(1 for t in tcs if FIXED_YEAR.search(t["input"])),
        "판정과 모순된 비고": contradiction,
        "검토 메모(판정 재검토 후보)": sum(1 for t in tcs if (t.get("review_memo") or "").strip()),
        "기획확인 필요 요구사항": len(spec_review),
        "그중 기획확인 테스트 있음": sum(1 for r in spec_review if any(t.get("test_type") == "기획확인" for t in by_req.get(r, []))),
    }
    diffs = [t for t in tcs if t.get("basis") == BASIS_DIFF]
    if diffs:   # 0.3.14 2층
        diff_items = {c["id"] for c in checklist if ver.get(c["id"], {}).get("status") in DIFF_VERDICTS}
        report["판정 차이 테스트"] = len(diffs)
        report["그중 차이 항목 커버"] = f"{len({t.get('checklist_item_id') for t in diffs} & diff_items)}/{len(diff_items)}"
    if has_types:
        types = Counter(t.get("test_type") or "(없음)" for t in tcs)
        report["유형 분포"] = dict(types)
        report["오류 유형인데 기대가 정상 동작"] = sum(
            1 for t in tcs if t.get("test_type") == "오류" and not ERROR_WORDS.search(t["expected"]))
        report["기획확인인데 질문 없음"] = sum(1 for t in tcs if t.get("test_type") == "기획확인" and not t.get("spec_question"))
        report["체크리스트 항목 커버"] = f"{len(covered & set(ver))}/{len(checklist)}"
    if any(t.get("perspective") for t in tcs):
        persp = Counter(t.get("perspective") or "(없음)" for t in tcs)
        report["검증 관점 분포"] = {p: persp[p] for p in (*PERSPECTIVES, "(없음)") if persp[p]}
        # 요구사항 글로 보아 검토할 오류·제한 상황인데 그 관점의 테스트(기획확인 질문 포함)가 하나도 없는 것
        from specpilot.testgen.generator import requirement_text, situations_in_text  # 순환 import 피하려고 여기서
        reqs = result.get("requirements", [])
        if reqs:
            have = {(t["requirement_id"], t.get("perspective")) for t in tcs}
            screen_of = {r["id"]: r.get("screen", "") for r in reqs}
            # 화면 공통 질문은 같은 화면의 모든 요구사항을 덮는다 (0.3.10 합치기)
            screen_asked = {(screen_key(t["requirement_id"], screen_of.get(t["requirement_id"], "")), t.get("perspective"))
                            for t in tcs if t.get("test_type") == "기획확인"}
            gaps = Counter()
            for r in reqs:
                sk = screen_key(r["id"], r.get("screen", ""))
                for name in situations_in_text(requirement_text(r)):
                    if (r["id"], name) not in have and (sk, name) not in screen_asked:
                        gaps[name] += 1
            report["검토 권장 상황 중 테스트 없음(요구사항 수)"] = dict(gaps.most_common())
    else:
        report["오류 케이스 표시 불일치(제목에 '오류', 기대는 정상)"] = sum(
            1 for t in tcs if "오류" in t["title"] and not ERROR_WORDS.search(t["expected"]))
    return report
