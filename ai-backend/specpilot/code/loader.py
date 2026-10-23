"""소스코드 저장소 읽기.

폴더를 재귀적으로 훑어 코드 파일만 CodeFile 로 만든다. 경로는 저장소 루트 기준 상대 경로(posix)이며,
이 경로 문자열이 그대로 LLM 에 보여지고 근거(Evidence.file)로 돌아온다.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from specpilot.config import CODE_EXTENSIONS, IGNORE_DIRS, IGNORE_FILES, IGNORE_SUFFIXES

LANGUAGE_BY_SUFFIX = {
    ".java": "java", ".kt": "kotlin", ".cs": "csharp", ".go": "go",
    ".py": "python",
    ".js": "javascript", ".jsx": "javascript", ".ts": "typescript", ".tsx": "typescript", ".vue": "javascript",
    ".xml": "xml", ".sql": "sql", ".jsp": "jsp", ".html": "html", ".css": "css", ".scss": "css",
    ".properties": "config", ".yml": "config", ".yaml": "config", ".json": "config",
}


@dataclass
class CodeFile:
    path: str            # 저장소 루트 기준 상대 경로. 예: src/main/java/.../MemberService.java
    lines: list[str]     # 줄 목록 (줄번호는 1부터)
    language: str

    @property
    def line_count(self) -> int:
        return len(self.lines)


def load_repo(root: str | Path, scope_paths: list[str] | None = None) -> list[CodeFile]:
    """저장소를 읽는다. scope_paths 를 주면 그 경로(접두사)로 시작하는 파일만 읽는다.

    scope_paths 는 기업 자료의 "코드 범위 지정" 에 해당한다. 예: ["src/main/java/com/x/member"]
    """
    root = Path(root)
    if not root.exists():
        raise FileNotFoundError(f"코드 폴더가 없습니다: {root}")
    scope = [s.strip("/").replace("\\", "/") for s in (scope_paths or []) if s.strip()]

    files: list[CodeFile] = []
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in CODE_EXTENSIONS:
            continue
        if path.name in IGNORE_FILES or path.name.lower().endswith(IGNORE_SUFFIXES):
            continue
        rel_parts = path.relative_to(root).parts
        if any(part in IGNORE_DIRS for part in rel_parts[:-1]):
            continue
        rel = "/".join(rel_parts)
        if scope and not any(rel == s or rel.startswith(s + "/") for s in scope):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = path.read_text(encoding="cp949", errors="replace")  # 국내 레거시 프로젝트 대비
        files.append(CodeFile(path=rel, lines=text.splitlines(), language=LANGUAGE_BY_SUFFIX.get(path.suffix.lower(), "text")))
    # OS 마다 파일 순서가 달라지지 않도록 경로 문자열로 정렬 (Windows 는 대소문자 무시, Linux 는 구분)
    files.sort(key=lambda f: f.path)
    return files
