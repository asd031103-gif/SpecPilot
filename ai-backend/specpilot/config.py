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
# 코드 요약·화면/컴포넌트 선택처럼 양이 많고 단순한 일에 쓰는 저렴한 모델
CHEAP_MODEL = os.getenv("SPECPILOT_CHEAP_MODEL", "claude-haiku-5-5")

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
    # system 프롬프트(+출력 스키마)를 프롬프트 캐시에 올린다. 같은 단계를 여러 번 부를 때 두 번째부터 입력 단가의 10%.
    # 1,024 토큰(Sonnet 5 기준) 미만이면 API 가 조용히 캐시하지 않는다 -> usage 의 cache_read_tokens 로 확인.
    cache_system: bool = False
    # 같은 입력(프롬프트·모델·설정·데이터)이면 LLM 을 다시 부르지 않고 저장된 응답을 쓴다 (llm/result_cache.py).
    # 판정(verify)은 같은 입력으로 여러 번 돌려 흔들림을 재는 실험이 있어 끈다.
    reuse_results: bool = False


# 단계 이름은 prompts/<이름>.md 파일명과 같다.
STAGE_CONFIG: dict[str, StageConfig] = {
    "extract_requirements": StageConfig(DEFAULT_MODEL, max_tokens=32768, thinking="adaptive", effort="low",
                                        cache_system=True, reuse_results=True),
    "make_checklist":       StageConfig(DEFAULT_MODEL, max_tokens=4096, thinking="disabled",
                                        cache_system=True, reuse_results=True),
    # 코드 선택: 요약(1단계) → 화면·컴포넌트 고르기(2단계). 저렴한 모델, thinking 끔.
    # 같은 코드·요구사항이면 같은 답을 재사용한다. 지시문이 짧아(Haiku 캐시 최소 길이 미만) system 캐시는 켜지 않는다.
    "summarize_components": StageConfig(CHEAP_MODEL, max_tokens=8192, thinking="disabled", reuse_results=True),
    "summarize_screens":    StageConfig(CHEAP_MODEL, max_tokens=4096, thinking="disabled", reuse_results=True),
    "select_screens":       StageConfig(CHEAP_MODEL, max_tokens=1024, thinking="disabled", reuse_results=True),
    "select_components":    StageConfig(CHEAP_MODEL, max_tokens=1024, thinking="disabled", reuse_results=True),
    # 항목 여러 개를 한 번에 판정하므로 thinking + 항목 수만큼의 답변이 들어갈 여유를 둔다.
    # 판정 지시문은 모든 호출에 같으므로 system 캐시를 켠다 (두 번째 호출부터 지시문 입력 단가 10%). 판정 결과는 바뀌지 않는다.
    # 응답 재사용(reuse_results)은 흔들림 측정 실험 때문에 끈 채로 둔다.
    "verify":               StageConfig(DEFAULT_MODEL, max_tokens=16384, thinking="adaptive", effort="medium", cache_system=True),
    # 테스트 지시문도 모든 호출에 같으므로 system 캐시를 켠다 (두 번째 호출부터 지시문 입력 단가 10%). 결과는 바뀌지 않는다.
    "gen_tests":            StageConfig(DEFAULT_MODEL, max_tokens=4096, thinking="disabled", cache_system=True),
    # 2층: 불일치·부분구현 항목에 판정 차이를 겨냥한 테스트 (그런 항목이 있는 요구사항만 부른다)
    "gen_diff_tests":       StageConfig(DEFAULT_MODEL, max_tokens=4096, thinking="disabled", cache_system=True),
    # 코드 검토 탭의 AI 수정 코드 추천. 사용자가 누른 요구사항 하나만 부른다. 코드를 바꾸는 일이라 판정과 같은 모델·생각 수준.
    "suggest_fix":          StageConfig(DEFAULT_MODEL, max_tokens=12000, thinking="adaptive", effort="medium"),
}

# 100만 토큰당 USD. 비용 추정용이며 실제 청구는 제공사 콘솔이 기준이다.
PRICES: dict[str, dict[str, float]] = {
    "claude-sonnet-5":  {"input": 2.0, "output": 10.0, "cache_read": 0.20, "cache_write": 2.50},
    "claude-opus-5":    {"input": 5.0, "output": 25.0, "cache_read": 0.50, "cache_write": 6.25},
    "claude-haiku-4-5": {"input": 1.0, "output": 5.0, "cache_read": 0.10, "cache_write": 1.25},
    # 프롬프트 10만 토큰 이하 단가. 넘으면 5배($0.50/$2.50)지만 요약·고르기 호출은 몇천 토큰이라 해당하지 않는다.
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.125},
}

# 체크리스트 만드는 방법. rule(기본): 추출된 칸(동작·업무 규칙·예외)을 프로그램이 항목으로 옮긴다 (AI 호출 없음, 0원,
# requirements/rule_checklist.py). ai: 예전처럼 요구사항마다 Sonnet 을 부른다 (prompts/make_checklist.md).
CHECKLIST_MODE = os.getenv("SPECPILOT_CHECKLIST_MODE", "rule")
if CHECKLIST_MODE not in ("rule", "ai"):
    raise ValueError(f"SPECPILOT_CHECKLIST_MODE={CHECKLIST_MODE!r}: rule 또는 ai 만 됩니다")

# 판정 호출 한 번에 묶을 체크리스트 항목 수. 항목이 이보다 많으면 여러 번에 나눠 부른다.
# 너무 크게 잡으면 항목 하나하나를 덜 꼼꼼히 볼 수 있으므로 정확도를 보며 조정한다.
VERIFY_BATCH_SIZE = int(os.getenv("SPECPILOT_VERIFY_BATCH_SIZE", "8"))

# 판정 지시문: prompts/<이름>.md 중 verify 로 시작하는 파일. 기본은 verify (prompts/verify.md — 팀 공용).
# 비교 실험 때 SPECPILOT_VERIFY_PROMPT=verify_new 처럼 파일 이름(.md 뺀 것)으로 고른다. 모델·설정은 verify 와 같다.
VERIFY_STAGE = os.getenv("SPECPILOT_VERIFY_PROMPT", "verify")
if not VERIFY_STAGE.startswith("verify") or not (PROMPT_DIR / f"{VERIFY_STAGE}.md").exists():
    _choices = sorted(p.stem for p in PROMPT_DIR.glob("verify*.md"))
    raise ValueError(f"SPECPILOT_VERIFY_PROMPT={VERIFY_STAGE!r} 인 판정 지시문이 없습니다. 가능: {_choices}")
STAGE_CONFIG.setdefault(VERIFY_STAGE, STAGE_CONFIG["verify"])

# ---- 코드 선택 (계층형 코드 지도, specpilot/codemap) ----
# 고른 컴포넌트에서 의존 코드를 몇 단계까지 붙일지. 같은 파일·훅→Provider·화면→서버 핸들러 연결은 깊이를 세지 않는다.
# React 샘플은 2 가 필요했다 (로그인 화면 → useAuth/AuthProvider → authApi → 서버 → authService).
CONTEXT_DEP_DEPTH = int(os.getenv("SPECPILOT_CONTEXT_DEP_DEPTH", "2"))
# 판정 한 번에 보여줄 코드 상한 (토큰 추정치). 넘으면 깊은 의존부터 시그니처·요약으로 줄인다.
CONTEXT_TOKEN_CAP = int(os.getenv("SPECPILOT_CONTEXT_TOKEN_CAP", "12000"))
# 고른 화면이 쓰는 클래스의 CSS 규칙을 따로 붙이는 상한 (토큰 추정치). 0 이면 CSS 를 붙이지 않는다.
# 화면 하나가 쓰는 클래스의 규칙 전부는 1,000~2,200 토큰 정도라, 여러 화면이 같이 쓰는 클래스부터 잘린다.
STYLE_TOKEN_CAP = int(os.getenv("SPECPILOT_STYLE_TOKEN_CAP", "1500"))
# 기획서 화면 이름 표 {화면 코드: 화면 이름} (verification/spec_screens.py). 화면 고르기·판정에 spec_screen 으로 넣는다.
# 비어 있으면 끔. 예: SPECPILOT_SCREEN_MAP=screen_map.json (내용 예: {"NOTICE-005": "공지사항 수정(삭제 팝업)"})
SCREEN_MAP_PATH = os.getenv("SPECPILOT_SCREEN_MAP", "")
# 요약 한 번에 묶어 보낼 코드 분량 (토큰 추정치)
SUMMARY_BATCH_TOKENS = int(os.getenv("SPECPILOT_SUMMARY_BATCH_TOKENS", "8000"))
# 화면 선택에서 고를 수 있는 최대 화면 수 (목록·상세처럼 한 요구사항이 여러 화면에 걸칠 수 있다)
SELECT_MAX_SCREENS = int(os.getenv("SPECPILOT_SELECT_MAX_SCREENS", "3"))
# 코드 지도(트리·요약·파일 해시) 저장 위치. 코드 폴더 경로마다 파일 하나.
CODEMAP_DIR = Path(os.getenv("SPECPILOT_CODEMAP_DIR", str(BACKEND_DIR / "output" / "codemap")))

# LLM 응답 재사용 캐시 (StageConfig.reuse_results 인 단계만). 끄기: SPECPILOT_RESULT_CACHE=0
RESULT_CACHE_ENABLED = os.getenv("SPECPILOT_RESULT_CACHE", "1") != "0"
RESULT_CACHE_DIR = Path(os.getenv("SPECPILOT_RESULT_CACHE_DIR", str(DATA_DIR / "llm_cache")))

# 요구사항 몇 개를 동시에 처리할지 (LLM 호출 병렬 수). 1 이면 순서대로. 429 가 자주 뜨면 낮춘다.
DEFAULT_PARALLEL = int(os.getenv("SPECPILOT_PARALLEL", "4"))

# 코드 저장소에서 읽을 파일 확장자
CODE_EXTENSIONS = {
    ".java", ".kt", ".py", ".js", ".jsx", ".ts", ".tsx", ".xml", ".sql", ".go", ".cs", ".jsp", ".html", ".vue",
    # 설정 파일. 업로드 용량 제한, 세션 시간 같은 값이 코드가 아니라 여기 있는 경우가 많다.
    ".properties", ".yml", ".yaml", ".json",
    # 스타일. 상태에 따른 표시(체크 시 토글 위치, 숨김)가 여기에만 있는 경우가 있다. 규칙 단위로 잘라 쓴다 (codemap/styles.py).
    ".css", ".scss",
}
# 코드가 아닌 생성 파일. 잠금 파일은 수천 줄이라 검색 인덱스를 오염시킨다.
IGNORE_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "composer.lock", "Gemfile.lock", "poetry.lock", "Cargo.lock"}
IGNORE_SUFFIXES = (".min.js", ".min.css", ".map", ".d.ts")
IGNORE_DIRS = {
    ".git", ".svn", "node_modules", "target", "build", "dist", "out", "bin", ".gradle", ".mvn",
    ".venv", "venv", "__pycache__", ".idea", ".vscode", "coverage", ".next",
}
