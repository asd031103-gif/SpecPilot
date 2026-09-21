"""코드를 함수/클래스 단위 조각(CodeChunk)으로 자른다.

왜 자르나: 코드 전체를 LLM 에 넣을 수 없으므로, 요구사항과 관련된 조각만 골라 넣기 위해서다.

방식: 언어별 정규식으로 "함수/클래스/매퍼 statement 가 시작되는 줄"을 찾고, 다음 시작 줄 직전까지를 한 조각으로 본다.
파일 앞부분(import, 상수)은 별도의 header 조각으로 남긴다. 상수(예: MAX_LOGIN_FAILURES = 10)가 거기 있기 때문이다.
선언 바로 위의 애노테이션/데코레이터(@GetMapping, @Valid, @app.route ...)는 그 선언의 조각에 포함시킨다.
정규식이 없는 언어는 고정 크기 창(window)으로 자른다.

나중에 정확도를 높이려면 이 파일의 _boundaries() 를 tree-sitter 기반으로 바꾸면 된다. 인터페이스는 그대로다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from specpilot.code.loader import CodeFile

MAX_CHUNK_LINES = 80
WINDOW_LINES = 60

_KEYWORDS = r"(?:if|else|for|while|switch|catch|return|new|throw|do|try|synchronized)"

_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "python": [
        re.compile(r"^\s*(?:async\s+)?def\s+(\w+)"),
        re.compile(r"^\s*class\s+(\w+)"),
    ],
    "java": [
        re.compile(
            r"^\s*(?:(?:public|private|protected|abstract|static|final|strictfp)\s+)*(?:class|interface|enum|record)\s+(\w+)"
        ),
        # 메서드: [수식어] [제네릭] 반환형 이름( ... ) [throws ...] {
        re.compile(
            r"^\s*(?!" + _KEYWORDS + r"\b)"
            r"(?:(?:public|private|protected|static|final|abstract|synchronized|native|default)\s+)*"
            r"(?:<[^>]+>\s+)?[\w\[\]<>,.?]+(?:\s*<[^>]*>)?\s+(\w+)\s*\([^;{}]*\)"
            r"\s*(?:throws\s+[\w.,\s]+)?\s*\{?\s*$"
        ),
        # 생성자: public Foo(...) {
        re.compile(r"^\s*(?:(?:public|private|protected)\s+)?([A-Z]\w*)\s*\([^;{}]*\)\s*(?:throws\s+[\w.,\s]+)?\s*\{\s*$"),
    ],
    "javascript": [
        re.compile(r"^\s*(?:export\s+)?(?:default\s+)?class\s+(\w+)"),
        re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(\w+)"),
        re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+(\w+)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>"),
        re.compile(
            r"^\s*(?!" + _KEYWORDS + r"\b)(?:(?:public|private|protected|static|async|readonly)\s+)*"
            r"(\w+)\s*\([^)]*\)\s*(?::\s*[\w<>\[\]|,.\s]+)?\s*\{\s*$"
        ),
    ],
    "xml": [
        # MyBatis 매퍼: <select id="findById" ...>
        re.compile(r"^\s*<(?:select|insert|update|delete|sql|resultMap)\b[^>]*\bid=\"([^\"]+)\""),
    ],
}
_PATTERNS["kotlin"] = _PATTERNS["java"] + [re.compile(r"^\s*(?:(?:public|private|protected|internal|open|override|suspend)\s+)*fun\s+(\w+)")]
_PATTERNS["csharp"] = _PATTERNS["java"]
_PATTERNS["typescript"] = _PATTERNS["javascript"]
_PATTERNS["go"] = [re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?(\w+)"), re.compile(r"^\s*type\s+(\w+)\s+(?:struct|interface)")]


@dataclass
class CodeChunk:
    file: str
    start_line: int   # 1-based, inclusive
    end_line: int     # inclusive
    symbol: str       # 함수/클래스 이름. header 조각은 "(header)"
    text: str

    @property
    def line_count(self) -> int:
        return self.end_line - self.start_line + 1

    @property
    def key(self) -> str:
        return f"{self.file}:{self.start_line}-{self.end_line}"


_ANNOTATION_LANGS = {"java", "kotlin", "csharp", "python", "typescript", "javascript"}


def _annotation_start(lines: list[str], decl_index: int, floor: int) -> int:
    """선언 줄(decl_index, 0-based) 바로 위에 붙은 애노테이션/데코레이터 줄들의 시작 인덱스를 돌려준다.

    Java 의 @GetMapping("/login"), @Transactional, Python 의 @app.route(...) 는 선언 바로 위에 있고
    규칙(경로, 권한, 검증)이 거기 들어 있으므로 반드시 같은 조각에 있어야 한다.
    여러 줄짜리 애노테이션( @RequestMapping(\n value = "/x",\n method = ...) ) 도 따라 올라간다.
    """
    start = decl_index
    j = decl_index - 1
    while j >= floor:
        stripped = lines[j].strip()
        if stripped.startswith("@"):
            start = j
            j -= 1
            continue
        # 애노테이션 인자가 여러 줄에 걸친 경우: 문장/블록 끝이 아니고, 위쪽 가까이에 '@' 줄이 있을 때만
        looks_like_arg = bool(stripped) and not stripped.endswith(("{", "}", ";")) and (
            stripped.endswith(",") or stripped.endswith(")") or "=" in stripped
        )
        if looks_like_arg and any(lines[k].strip().startswith("@") for k in range(max(floor, j - 6), j)):
            start = j
            j -= 1
            continue
        break
    return start


def _boundaries(code: CodeFile) -> list[tuple[int, str]]:
    """(시작 줄번호, 심볼 이름) 목록. 언어에 정규식이 없으면 빈 목록.

    선언 위에 붙은 애노테이션/데코레이터 줄은 그 선언의 시작으로 끌어올린다.
    """
    patterns = _PATTERNS.get(code.language)
    if not patterns:
        return []
    found: list[tuple[int, str]] = []
    for lineno, line in enumerate(code.lines, start=1):
        for pat in patterns:
            m = pat.match(line)
            if m:
                start = lineno
                if code.language in _ANNOTATION_LANGS:
                    floor = found[-1][0] if found else 0          # 이전 경계를 넘어가지 않는다
                    start = _annotation_start(code.lines, lineno - 1, floor) + 1
                found.append((start, m.group(1)))
                break
    return found


def _make_chunk(code: CodeFile, start: int, end: int, symbol: str) -> CodeChunk:
    return CodeChunk(file=code.path, start_line=start, end_line=end, symbol=symbol,
                     text="\n".join(code.lines[start - 1:end]))


def _split_large(code: CodeFile, start: int, end: int, symbol: str) -> list[CodeChunk]:
    if end - start + 1 <= MAX_CHUNK_LINES:
        return [_make_chunk(code, start, end, symbol)]
    chunks = []
    part = 1
    cur = start
    while cur <= end:
        stop = min(cur + MAX_CHUNK_LINES - 1, end)
        chunks.append(_make_chunk(code, cur, stop, f"{symbol} (part {part})"))
        cur = stop + 1
        part += 1
    return chunks


def chunk_file(code: CodeFile) -> list[CodeChunk]:
    n = code.line_count
    if n == 0:
        return []
    bounds = _boundaries(code)
    if not bounds:
        return _split_windows(code)

    chunks: list[CodeChunk] = []
    first_start = bounds[0][0]
    if first_start > 1:
        header_end = first_start - 1
        if any(code.lines[i].strip() for i in range(header_end)):
            chunks.extend(_split_large(code, 1, header_end, "(header)"))
    for i, (start, symbol) in enumerate(bounds):
        end = bounds[i + 1][0] - 1 if i + 1 < len(bounds) else n
        chunks.extend(_split_large(code, start, end, symbol))
    return chunks


def _split_windows(code: CodeFile) -> list[CodeChunk]:
    chunks = []
    cur = 1
    part = 1
    while cur <= code.line_count:
        stop = min(cur + WINDOW_LINES - 1, code.line_count)
        chunks.append(_make_chunk(code, cur, stop, f"(window {part})"))
        cur = stop + 1
        part += 1
    return chunks


def chunk_repo(files: list[CodeFile]) -> list[CodeChunk]:
    chunks: list[CodeChunk] = []
    for f in files:
        chunks.extend(chunk_file(f))
    return chunks
