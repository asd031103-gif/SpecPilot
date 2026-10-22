"""전역 설정.

- API 키, DB 경로 같은 비밀/환경 값은 .env 에서 읽는다 (.env.example 참고).
- 단계별로 어떤 모델을 어떤 설정으로 쓸지는 STAGE_CONFIG 표 하나로 정한다.
  나중에 "체크리스트 단계만 싼 모델로" 같은 라우팅은 이 표만 고치면 된다.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND_DIR / ".env")

PROMPT_DIR = BACKEND_DIR / "prompts"
DATA_DIR = Path(os.getenv("SPECPILOT_DATA_DIR", str(BACKEND_DIR / "data")))
# Java 백엔드와 같은 PostgreSQL 서버의 specpilot_ai DB 를 쓴다.
# 계정은 Java 와 같은 DB_USERNAME / DB_PASSWORD 를 읽고, 통째로 바꾸려면 DATABASE_URL 을 준다.
DATABASE_URL = os.getenv("DATABASE_URL") or (
    "postgresql+psycopg://"
    f"{quote_plus(os.getenv('DB_USERNAME', 'postgres'))}:{quote_plus(os.getenv('DB_PASSWORD', 'postgres'))}"
    f"@{os.getenv('DB_HOST', 'localhost')}:{os.getenv('DB_PORT', '5432')}/{os.getenv('AI_DB_NAME', 'specpilot_ai')}"
)
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

DEFAULT_MODEL = os.getenv("SPECPILOT_MODEL", "claude-sonnet-5")

# Java 백엔드(로그인/회원가입) 주소. 여기 /api/auth/validate 로 토큰을 검증한다.
JAVA_AUTH_URL = os.getenv("JAVA_AUTH_URL", "http://localhost:8080")

# 브라우저에서 직접 호출을 허용할 화면 주소 (쉼표로 구분). 도커/배포처럼 nginx 뒤에서 같은 도메인으로 부르면 필요 없다.
CORS_ORIGINS = os.getenv(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"
).split(",")


@dataclass(frozen=True)
class StageConfig:
    """LLM 호출 단계 하나의 설정."""

    model: str
    max_tokens: int          # thinking 이 켜져 있으면 thinking + 답변 합산 상한
    thinking: str = "adaptive"   # "adaptive"(모델이 필요한 만큼 생각) | "disabled"
    effort: str = "low"          # adaptive 일 때만 의미 있음: low | medium | high


# 단계 이름은 prompts/<이름>.md 파일명과 같다.
STAGE_CONFIG: dict[str, StageConfig] = {
    "extract_requirements": StageConfig(DEFAULT_MODEL, max_tokens=32768, thinking="adaptive", effort="low"),
    "make_checklist":       StageConfig(DEFAULT_MODEL, max_tokens=4096, thinking="disabled"),
    "verify":               StageConfig(DEFAULT_MODEL, max_tokens=4096, thinking="adaptive", effort="medium"),
    "gen_tests":            StageConfig(DEFAULT_MODEL, max_tokens=4096, thinking="disabled"),
}

# 100만 토큰당 USD. 비용 추정용이며 실제 청구는 제공사 콘솔이 기준이다.
PRICES: dict[str, dict[str, float]] = {
    "claude-sonnet-5":  {"input": 2.0, "output": 10.0, "cache_read": 0.20, "cache_write": 2.50},
    "claude-opus-5":    {"input": 5.0, "output": 25.0, "cache_read": 0.50, "cache_write": 6.25},
    "claude-haiku-4-5": {"input": 1.0, "output": 5.0, "cache_read": 0.10, "cache_write": 1.25},
}

# 검증 한 번에 LLM 에 보여줄 코드 분량 상한 (토큰 추정치)
VERIFY_CODE_TOKEN_BUDGET = int(os.getenv("SPECPILOT_CODE_TOKEN_BUDGET", "6000"))

# 요구사항 몇 개를 동시에 처리할지 (LLM 호출 병렬 수). 1 이면 순서대로. 429 가 자주 뜨면 낮춘다.
DEFAULT_PARALLEL = int(os.getenv("SPECPILOT_PARALLEL", "4"))

# 코드 저장소에서 읽을 파일 확장자
CODE_EXTENSIONS = {
    ".java", ".kt", ".py", ".js", ".jsx", ".ts", ".tsx", ".xml", ".sql", ".go", ".cs", ".jsp", ".html", ".vue",
    # 설정 파일. 업로드 용량 제한, 세션 시간 같은 값이 코드가 아니라 여기 있는 경우가 많다.
    ".properties", ".yml", ".yaml", ".json",
}
IGNORE_DIRS = {
    ".git", ".svn", "node_modules", "target", "build", "dist", "out", "bin", ".gradle", ".mvn",
    ".venv", "venv", "__pycache__", ".idea", ".vscode", "coverage", ".next",
}
