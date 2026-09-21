"""프롬프트 파일 로더.

프롬프트는 코드가 아니라 prompts/<단계>.md 파일에 둔다.
파일 내용은 그 단계의 system prompt(지시문)이고, 데이터(기획서, 코드)는 코드에서 user 메시지로 붙인다.
"""
from __future__ import annotations

from specpilot.config import PROMPT_DIR


def load_prompt(stage: str) -> str:
    path = PROMPT_DIR / f"{stage}.md"
    if not path.exists():
        raise FileNotFoundError(f"프롬프트 파일이 없습니다: {path}")
    return path.read_text(encoding="utf-8")


def render(template: str, **variables: object) -> str:
    """{{name}} 자리를 값으로 바꾼다. (str.format 은 JSON 중괄호와 충돌해서 쓰지 않는다)"""
    for key, value in variables.items():
        template = template.replace("{{" + key + "}}", str(value))
    return template
