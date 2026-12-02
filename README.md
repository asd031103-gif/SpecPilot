# SpecPilot

기획서와 소스코드를 받아 **기획대로 구현됐는지 LLM으로 검증**하고, 근거 코드와 테스트 사양서까지 만들어 주는 서비스.

> 팀 프로젝트 (2026.09 ~ 2026.11, 4명) · 원본 저장소 비공개
> 팀 저장소에서는 대부분 팀장이 통합해서 커밋했습니다.

## 내 역할 (조유빈)

요구사항 추출 담당, 판정 정확도 분석 참여 · Python, FastAPI, Claude API

- 판정 정확도 75%의 원인 분석 → 검색 결함 3건 수정, 근거 코드 검색 재현율 80% → 100% (이후 tree-sitter Code Map 방식으로 전환되며 대체)
- 판정용 화면 매핑과 정확도·근거 적중률 자동 채점 도구 개발, 최종 파이프라인에 적용
- 블라인드 정답지 20문항 2인 독립 라벨링·합의, 최종 파이프라인 검증 세트로 사용
- 검색·화면 정보·판정 규칙의 효과를 나눠 재는 단계별 비교 실험 설계 (이후 tree-sitter Code Map 방식으로 전환되며 대체)
- 기존 요구사항 추출 파이프라인에 정규화·JSON 내보내기·단독 실행 API 추가 (`requirements-updates` 브랜치)

---

| 구성 | 폴더 | 포트 | 역할 | DB |
|---|---|---|---|---|
| 프론트엔드 (React + Vite) | `frontend/` | 5173 | 화면 | - |
| 백엔드 (Spring Boot) | `backend/` | 8080 | 회원가입, 로그인, 내 정보 | PostgreSQL `specpilot` |
| AI 백엔드 (FastAPI) | `ai-backend/` | 8000 | 프로젝트, 분석 파이프라인 | PostgreSQL `specpilot_ai` |

Mac과 Windows 모두 됩니다. 실행 방법은 두 가지입니다.

- **A. Docker로 한 번에 실행 (추천)**: 준비물이 Docker 하나뿐입니다.
- **B. 직접 실행**: 코드를 고치면서 개발할 때 씁니다. 저장하면 화면과 서버에 바로 반영됩니다.

어느 방법이든 **Anthropic API 키**는 각자 [console.anthropic.com](https://console.anthropic.com)에서 발급받아 `ai-backend/.env`에 넣습니다. 키는 절대 공유하거나 git에 올리지 마세요.

```bash
# Mac
cp ai-backend/.env.example ai-backend/.env
```

```powershell
# Windows (PowerShell)
copy ai-backend\.env.example ai-backend\.env
```

복사한 다음 `.env`를 열어 `ANTHROPIC_API_KEY`를 채우면 됩니다.

---

## A. Docker로 한 번에 실행

[Docker Desktop](https://www.docker.com/products/docker-desktop/)을 설치하고 실행한 뒤, 저장소 루트에서 아래 명령을 실행합니다.

```bash
docker compose up --build
```

브라우저에서 **http://localhost:3000** 을 열면 됩니다. DB, 백엔드 2개, 프론트엔드가 모두 컨테이너로 뜹니다.

- 끄기: `Ctrl+C` 또는 `docker compose down`
- DB와 업로드 파일은 Docker 볼륨에 남습니다. 완전히 지우려면 `docker compose down -v`를 실행합니다.
- 3000 포트가 이미 쓰이고 있다면 다른 포트로 띄웁니다.
  - Mac: `WEB_PORT=8081 docker compose up --build`
  - Windows: `$env:WEB_PORT=8081; docker compose up --build`

구조는 이렇습니다. 브라우저는 nginx(프론트엔드 컨테이너) 하나만 봅니다. nginx가 `/api/*` 요청은 Spring으로, `/ai/*` 요청은 FastAPI로 넘깁니다. AWS 배포 때도 같은 구조를 씁니다.

---

## B. 직접 실행

### 0. 준비물

- **Java 21**
- **Node.js 20 이상**
- **Python 3.12**
- **PostgreSQL 16 이상**

### 1. DB 만들기 (처음 한 번)

PostgreSQL에 DB 두 개를 만듭니다. 테이블은 서버가 처음 뜰 때 자동으로 만들어집니다.

```bash
createdb -U postgres specpilot
createdb -U postgres specpilot_ai
```

Windows에서는 pgAdmin으로 만들어도 됩니다. 또는 `C:\Program Files\PostgreSQL\<버전>\bin\createdb.exe`로 위와 같은 명령을 실행해도 됩니다.

### 2. DB 비밀번호 설정

postgres 계정 비밀번호가 `postgres`가 아니라면 두 서버에 알려 줘야 합니다. 비밀번호를 설정 파일에 적어 git에 올리지 마세요.

- **AI 백엔드**: `ai-backend/.env`에 `DB_PASSWORD=내비밀번호` 한 줄을 추가합니다. `.env`는 git에 올라가지 않습니다.
- **Spring 백엔드**: 실행할 때 환경변수로 넘깁니다. 3단계에 명령이 있습니다.

### 3. 백엔드 (Spring) — 터미널 1

```bash
# Mac
cd backend
DB_PASSWORD=내비밀번호 ./gradlew bootRun
```

```powershell
# Windows (PowerShell)
cd backend
$env:DB_PASSWORD="내비밀번호"; .\gradlew.bat bootRun
```

비밀번호가 `postgres`이면 `DB_PASSWORD` 부분은 빼도 됩니다. `Started BackendApplication`이 보이면 성공입니다.

### 4. AI 백엔드 (FastAPI) — 터미널 2

```bash
# Mac
cd ai-backend
python3 -m venv .venv                 # 처음 한 번
source .venv/bin/activate
pip install -r requirements.txt       # 처음 한 번 (requirements 가 바뀌면 다시)
uvicorn specpilot.api.main:app --reload
```

```powershell
# Windows (PowerShell)
cd ai-backend
python -m venv .venv                  # 처음 한 번
.venv\Scripts\activate
pip install -r requirements.txt       # 처음 한 번 (requirements 가 바뀌면 다시)
uvicorn specpilot.api.main:app --reload
```

예전에 SQLite(`ai-backend/specpilot.db`)로 쓰던 데이터가 있다면, PostgreSQL로 한 번 옮길 수 있습니다.

```bash
python scripts/migrate_sqlite_to_postgres.py
```

파이프라인 단독 실행과 테스트 방법은 [`ai-backend/README.md`](ai-backend/README.md)에 있습니다.

### 5. 프론트엔드 — 터미널 3

```bash
cd frontend
npm install        # 처음 한 번
npm run dev
```

브라우저에서 **http://localhost:5173** 을 열면 됩니다.

---

## 환경변수 정리

| 변수 | 사용처 | 기본값 | 설명 |
|---|---|---|---|
| `DB_PASSWORD` | Spring, FastAPI | `postgres` | PostgreSQL 비밀번호 |
| `DB_USERNAME` | Spring, FastAPI | `postgres` | PostgreSQL 계정 |
| `DB_URL` | Spring | `jdbc:postgresql://localhost:5432/specpilot` | DB 주소를 통째로 바꿀 때 |
| `DATABASE_URL` | FastAPI | `postgresql+psycopg://…@localhost:5432/specpilot_ai` | DB 주소를 통째로 바꿀 때 |
| `ANTHROPIC_API_KEY` | FastAPI | (없음) | 분석에 필수 |
| `JAVA_AUTH_URL` | FastAPI | `http://localhost:8080` | 토큰 검증용 Spring 주소 |
| `CORS_ORIGINS` | FastAPI | `http://localhost:5173,…` | 브라우저 직접 호출 허용 주소 |
| `VITE_API_URL` | 프론트엔드 빌드 | `http://localhost:8080` | Spring 주소. Docker에서는 빈 값(같은 도메인) |
| `VITE_AI_API_URL` | 프론트엔드 빌드 | `http://localhost:8000` | FastAPI 주소. Docker에서는 `/ai` |

## 자주 막히는 곳

| 증상 | 원인과 해결 |
|---|---|
| 화면에 `Failed to fetch` | 백엔드가 꺼져 있습니다. 로그인 쪽은 8080, 프로젝트 쪽은 8000을 확인하세요. |
| `password authentication failed for user "postgres"` | DB 비밀번호가 다릅니다. B-2를 참고하세요. |
| `database "specpilot_ai" does not exist` | B-1의 `createdb`를 실행하지 않았습니다. |
| `Port 5173 is already in use` | 다른 Vite 프로젝트가 켜져 있습니다. 그 프로젝트를 끄세요. 백엔드 CORS가 5173만 허용하므로 포트는 바꾸지 않는 편이 좋습니다. |
| 분석이 바로 실패함 | `ai-backend/.env`에 `ANTHROPIC_API_KEY`가 비어 있는지 확인하세요. |
| Mac에서 `./gradlew: Permission denied` | `chmod +x gradlew`를 실행하세요. |
