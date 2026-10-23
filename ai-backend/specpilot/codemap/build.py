"""프로젝트 종류를 보고 맞는 인덱서로 CodeMap 을 만들고, 코드 폴더별로 저장·재사용한다.

지원: React (react-router / Next.js / pages 폴더) 와 Spring MVC + 서버 렌더링 템플릿(Thymeleaf).
그 밖의 프로젝트는 UnsupportedProjectError.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from specpilot.codemap.indexer import CodeMap, build_codemap
from specpilot.codemap.spring_indexer import build_spring_codemap, is_spring_project
from specpilot.codemap.styles import add_style_nodes
from specpilot.config import CODEMAP_DIR, STAGE_CONFIG
from specpilot.llm.prompts import load_prompt


class UnsupportedProjectError(ValueError):
    pass


def build_any(root: str | Path, previous: CodeMap | None = None, scope_paths: list[str] | None = None) -> CodeMap:
    root = Path(root)
    if is_spring_project(root):
        cm = build_spring_codemap(root, previous, scope_paths)
    else:
        cm = build_codemap(root, previous, scope_paths)
    if not cm.screens:
        raise UnsupportedProjectError(
            f"코드에서 화면을 찾지 못했습니다 (라우팅: {cm.router}). 지원하는 프로젝트는 React(react-router·Next.js) 와 "
            f"Spring MVC + Thymeleaf 입니다. 코드 범위(scope)가 화면 코드를 포함하는지도 확인하세요: {root}"
        )
    add_style_nodes(cm, root, scope_paths)
    return cm


def codemap_path(root: str | Path, scope_paths: list[str] | None = None) -> Path:
    """코드 폴더(+범위)마다 저장 파일 하나."""
    key = str(Path(root).resolve()) + "|" + ",".join(sorted(scope_paths or []))
    return CODEMAP_DIR / f"{Path(root).name}-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:8]}.json"


def summary_key() -> str:
    """요약 지시문(prompts/summarize_*.md)과 요약 모델의 지문. 이게 바뀌면 예전 요약은 다시 만든다."""
    parts = []
    for stage in ("summarize_components", "summarize_screens"):
        parts += [load_prompt(stage), STAGE_CONFIG[stage].model]
    return hashlib.sha1("\n".join(parts).encode("utf-8")).hexdigest()[:12]


def load_or_build(root: str | Path, scope_paths: list[str] | None = None) -> CodeMap:
    """저장된 코드 지도가 있으면 요약을 이어받아 다시 만든다.

    파일 내용이 바뀐 노드의 요약은 비워지고, 요약 지시문·모델이 바뀌면 요약을 전부 다시 만든다.
    """
    path = codemap_path(root, scope_paths)
    key = summary_key()
    previous = None
    if path.exists():
        try:
            previous = CodeMap.load(path)
        except (OSError, ValueError, TypeError, KeyError):
            previous = None   # 형식이 바뀐 옛 파일은 무시하고 새로 만든다
        if previous is not None and previous.summary_key != key:
            previous = None   # 요약 지시문·모델이 바뀌었다
    cm = build_any(root, previous, scope_paths)
    cm.summary_key = key
    return cm
