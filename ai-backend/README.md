# SpecPilot Backend

기획서와 소스코드를 받아 "기획대로 구현됐는지" 를 LLM 으로 판정하고, 근거 코드 위치와 테스트 케이스까지 만들어 주는 서버.

```
기획서 ──▶ [1 extract] 요구사항 ──▶ [2 checklist] 확인 항목 ──▶ [3 verify] 판정+근거 ──▶ [4 tests] 테스트 케이스
코드   ──▶ 코드 지도(라우트→화면→컴포넌트→의존) ──▶ 화면·컴포넌트 고르기 ──▶ 맥락 확장 ─┘   └──▶ DB ──▶ API ──▶ 화면 / 엑셀
```

## 1. 설치 (Windows 기준, 5분)

```powershell
cd ai-backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env        # 열어서 ANTHROPIC_API_KEY 를 넣는다
```

DB 는 **PostgreSQL 의 `specpilot_ai`** 를 쓴다 (Java 백엔드와 같은 서버, 같은 계정). 처음 한 번 `createdb -U postgres specpilot_ai` 로 만들고,
비밀번호가 `postgres` 가 아니면 `.env` 에 `DB_PASSWORD=...` 를 넣는다. 테이블과 새로 생긴 열은 서버가 뜰 때 자동으로 만든다.
예전 SQLite(`specpilot.db`) 데이터는 `python scripts/migrate_sqlite_to_postgres.py` 로 한 번 옮긴다.

API 는 Java 백엔드가 발급한 로그인 토큰을 `GET /api/auth/validate` 로 확인하고, 프로젝트를 로그인한 사용자별로 나눈다 (`specpilot/api/auth.py`).

API 키 없이도 테스트는 돌아간다 (LLM 을 가짜로 바꿔서 실행). 파이프라인 테스트는 실제 ThinkTree 데이터를 쓰므로
아래 세 가지를 먼저 넣는다 (git 에 없음). 없으면 그 테스트들은 무엇이 없는지 알려 주고 건너뛴다.

- `data/thinktree/projects/specpilot` (Spring 코드), `data/thinktree/projects/specpilot-react` (React 코드)
- `output/result.json` (기획서 ver0.2 에서 뽑은 요구사항·체크리스트)

```powershell
pytest -q                     # 전부 passed (skipped 가 있으면 위 데이터를 넣는다)
```

## 2. 실행

### 1단계만 (기획서 → 요구사항·체크리스트 JSON, 코드 없이)

```powershell
python scripts/run_pipeline.py --stage1 --spec data/thinktree/spec_v0_2.pptx     # output/requirements.json, checklist.json
python scripts/run_pipeline.py --stage1 --spec data/thinktree/spec_v0_2.pptx --batch   # 같은 요청을 Batch API 로 (비용 절반, 몇 분~최대 24시간)
python scripts/eval_stage1.py --result output/result.json        # 1단계 정답(sample/thinktree/ground_truth_stage1.json)과 비교. LLM 호출 없음
```
서버에서는 `POST /analyze/requirements` 에 기획서 파일만 올리면 같은 결과를 받는다.


### 터미널에서 파이프라인만 (프롬프트 다듬을 때)

```powershell
python scripts/run_pipeline.py                         # ThinkTree 기획서(pptx) + Spring 코드, 4단계 전부
python scripts/run_pipeline.py --stages verify,tests   # output/result.json 의 앞 단계 결과를 재사용 (돈·시간 절약)
python scripts/run_pipeline.py --spec 기획서.xlsx --code C:\repo --scope src/main/java/com/x/member
python scripts/run_pipeline.py --stages verify --load output/run1 --out output/exp1   # 같은 입력으로 판정 실험
python scripts/score_run.py output/exp1/result.json      # 판정 정확도 + 근거 파일 적중률 (LLM 없음)
```

결과는 `output/result.json` 에 저장되고, `--truth` 정답 파일(기본 `sample/thinktree/ground_truth_spring.json`)과 비교한 정확도가 같이 찍힌다.
요구사항마다 고른 화면·컴포넌트와 이유는 `code_selection`, 실제로 보여준 코드는 `shown_code` 에 있다.

코드 선택만 따로 평가 (LLM 호출 없음):

```powershell
python scripts/eval_codemap.py                                  # 정답 코드 위치 라벨 대비 상한
python scripts/eval_codemap.py --result output/result.json      # 실제 판정 결과에서 LLM 이 고른 코드의 품질
```

### API 서버 (화면 연결)

```powershell
uvicorn specpilot.api.main:app --reload     # http://localhost:8000/docs 에서 바로 눌러볼 수 있다
```

엔드포인트 명세는 `docs/api.md`. 화면(React)과 Java 로그인 서버와 함께 띄우는 방법은 저장소 루트 `README.md`.

## 3. 폴더와 담당

| 폴더 | 하는 일 | 담당 | //역할은 임의 설정 무시하기
|---|---|---|
| `specpilot/schemas.py` | 4개 공통 데이터 형식. **여기만 진환이 수정** | 진환 |
| `specpilot/llm/` | `call_llm()` 하나로 모든 LLM 호출. 모델 라우팅은 `config.py` | 진환 |
| `specpilot/documents/` | PDF/Word/Excel → 텍스트 | A |
| `specpilot/requirements/` | 1단계 추출, 2단계 체크리스트 | A |
| `specpilot/testgen/` | 4단계 테스트 생성 | A |
| `specpilot/code/` | 코드 읽기, 코드 조각 형식, 줄번호 붙이기 | 진환 |
| `specpilot/codemap/` | 코드 지도(tree-sitter 로 React·Spring 파싱), 요약, 화면·컴포넌트 선택, 맥락 확장 | 진환 |
| `specpilot/verification/` | 3단계 판정, 근거 검증, 요구사항 집계 | 진환 |
| `specpilot/pipeline/` | 4단계를 순서대로 실행, JSON 저장/복원 | B |
| `specpilot/db/` | 테이블, 저장/조회 | B |
| `specpilot/api/` | FastAPI 엔드포인트 | B |
| `specpilot/export/` | 엑셀 내보내기 | B |
| `prompts/*.md` | 단계별 지시문. 코드 수정 없이 여기만 고쳐서 실험 | A (3단계는 진환) |
| `sample/thinktree/` | ThinkTree 판정 정답, 정답 코드 위치 라벨 | 전원 |
| `tests/` | 가짜 LLM 으로 도는 테스트. `pytest -q` | 전원 |

## 4. 꼭 알아야 할 것

- **LLM 호출은 `specpilot.llm.client.call_llm()` 만 쓴다.** 직접 `anthropic` 을 import 하지 않는다. 모델을 바꾸거나 캐시를 켜는 일은 그 한 곳에서 끝난다.
- **모델별 설정은 `config.py` 의 `STAGE_CONFIG`.** 단계마다 모델·max_tokens·thinking 을 정한다. "체크리스트만 싼 모델로" 는 이 표 한 줄이다.
- **Sonnet 5 는 `temperature` 를 받지 않는다** (보내면 400). 일관성은 구조화 출력 + 프롬프트 지시로 잡는다.
- **판정 단계는 요구사항 하나의 항목들을 LLM 한 번에 묶어 판정한다** (`VERIFY_BATCH_SIZE`, 기본 8개씩). 코드 블록을 항목마다 다시 보내지 않아 토큰·시간이 줄어든다. 항목이 많아 여러 번 나뉘면 코드 블록은 캐시된다(입력 단가 10%).
- **판정에 보여줄 코드는 계층형 코드 지도로 고른다** (`specpilot/codemap`, 키워드 검색은 0.3.0 에서 삭제).
  1. 코드를 tree-sitter 로 읽어 라우트 → 화면 → 컴포넌트 → 의존(API·서비스·레포지토리) 트리를 만든다. React(react-router·Next.js)와 Spring MVC + Thymeleaf 만 지원.
  2. 화면에 속한 컴포넌트를 저렴한 모델(`CHEAP_MODEL`, 기본 Haiku)로 요약한다. 파일 해시가 같으면 `output/codemap/` 저장본의 요약을 재사용한다.
  3. 요구사항마다 저렴한 모델이 화면 → 컴포넌트를 고르고(이유와 함께 `code_selection` 에 저장), 고른 컴포넌트 원문 + 의존 코드를 `CONTEXT_DEP_DEPTH`(기본 2) 단계까지 붙인다.
  4. 판정은 상위 모델(`DEFAULT_MODEL`)이 한다. 화면을 하나도 못 고르면 판정 LLM 을 부르지 않고 `확인필요`.
- **LLM 근거는 항상 검증된다.** 보여주지 않은 줄을 인용하면 버리고 판정을 `확인필요` 로 낮춘다 (`verification/grounding.py`).
- **같은 요청이면 LLM 을 다시 부르지 않는다** (추출·체크리스트·코드 요약·화면/컴포넌트 선택). 응답을 `data/llm_cache/` 에 저장해 두고 재사용한다 (`llm/result_cache.py`). 프롬프트 파일이나 입력이 한 글자라도 바뀌면 새로 부른다. 새로 뽑고 싶으면 `SPECPILOT_RESULT_CACHE=0` 이나 폴더 삭제. 판정 단계는 흔들림 실험 때문에 재사용하지 않는다.
- **1단계 system 프롬프트는 프롬프트 캐시에 올린다** (`StageConfig.cache_system`). 체크리스트처럼 같은 지시문으로 수십 번 부를 때 두 번째부터 지시문 입력 단가가 10%. 병렬 실행은 첫 호출 하나를 먼저 끝내고 나머지를 보낸다 (동시에 출발하면 서로의 캐시를 못 읽음).
- 결과 JSON 의 `usage` 에 단계별(`by_stage`)·요구사항별(`by_requirement`) 비용이 있다 (`reused` = 재사용으로 건너뛴 호출, `cache_read_tokens` = 프롬프트 캐시로 싸게 읽은 토큰). 한 바퀴 돌릴 때마다 확인하는 습관을 들일 것.

## 5. 기업 샘플로 실험하기 (코드 분석만)

넣을 파일(`.env`, 기준선 `output/result.json`, `data/thinktree/projects/`)과 전체 순서는 **`sample/thinktree/README.md`** 에 있다. 핵심 두 줄:

```powershell
python scripts/run_pipeline.py --stages verify --load output --out output/exp_이름 --only LOGIN-002-C,NOTICE-002-7   # 판정 (유료)
python scripts/score_run.py output/exp_이름/result.json                                                              # 채점 (무료)
```
체크리스트를 다시 만들면 기준선·정답지와 어긋나므로 실험할 때는 `--stages verify` 만 쓴다.

## 6. 다음 할 일

1. 정답 코드 위치 라벨(`sample/thinktree/code_labels_*.json`)을 사람이 확인한다 (지금은 Claude 초안).
2. 실제 판정을 돌린 뒤 `eval_codemap.py --result` 로 LLM 화면 선택이 상한(oracle) 대비 얼마나 놓치는지 본다.
3. 화면이 많은 프로젝트에서는 화면 후보 좁히기를 임베딩 유사도로 바꾼다 (`codemap.navigator.ScreenSelector` 자리).
4. `미구현 후보`/`확인필요` 만 에이전트 방식으로 재검증한다 (도구: 라우트 목록·컴포넌트 트리·원문 읽기·의존 조회, 호출 횟수·토큰 상한 필수).
