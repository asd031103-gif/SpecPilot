# SpecPilot Backend

기획서와 소스코드를 받아 "기획대로 구현됐는지" 를 LLM 으로 판정하고, 근거 코드 위치와 테스트 케이스까지 만들어 주는 서버.

```
기획서 ──▶ [1 extract] 요구사항 ──▶ [2 checklist] 확인 항목 ──▶ [3 verify] 판정+근거 ──▶ [4 tests] 테스트 케이스
코드   ──▶ 함수 단위로 자르기 ──▶ 관련 조각 검색 ──────────────────┘                └──▶ DB ──▶ API ──▶ 화면 / 엑셀
```

## 1. 설치 (Windows 기준, 5분)

```powershell
cd ai-backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env        # 열어서 ANTHROPIC_API_KEY 를 넣는다
```

API 키 없이도 테스트는 돌아간다 (LLM 을 가짜로 바꿔서 실행):

```powershell
pytest -q                     # 12 passed 가 나오면 환경 세팅 끝
```

## 2. 실행

### 1단계만 (기획서 → 요구사항·체크리스트 JSON, 코드 없이)

```powershell
python scripts/run_pipeline.py --stage1 --spec data/thinktree/spec_v0_2.pptx     # output/requirements.json, checklist.json
```
서버에서는 `POST /analyze/requirements` 에 기획서 파일만 올리면 같은 결과를 받는다.


### 터미널에서 파이프라인만 (프롬프트 다듬을 때)

```powershell
python scripts/run_pipeline.py                         # 샘플 기획서 + 샘플 코드, 4단계 전부 (약 30회 호출)
python scripts/run_pipeline.py --stages verify,tests   # output/result.json 의 앞 단계 결과를 재사용 (돈·시간 절약)
python scripts/run_pipeline.py --spec 기획서.xlsx --code C:\repo --scope src/main/java/com/x/member
```

결과는 `output/result.json` 에 저장되고, `sample/ground_truth.json` 이 있으면 정확도가 같이 찍힌다.

### API 서버 (화면 연결)

```powershell
uvicorn specpilot.api.main:app --reload     # http://localhost:8000/docs 에서 바로 눌러볼 수 있다
```

엔드포인트 명세는 `../docs/api.md`.

## 3. 폴더와 담당

| 폴더 | 하는 일 | 담당 |
|---|---|---|
| `specpilot/schemas.py` | 4개 공통 데이터 형식. **여기만 진환이 수정** | 진환 |
| `specpilot/llm/` | `call_llm()` 하나로 모든 LLM 호출. 모델 라우팅은 `config.py` | 진환 |
| `specpilot/documents/` | PDF/Word/Excel → 텍스트 | A |
| `specpilot/requirements/` | 1단계 추출, 2단계 체크리스트 | A |
| `specpilot/testgen/` | 4단계 테스트 생성 | A |
| `specpilot/code/` | 코드 읽기, 함수 단위 자르기, 관련 조각 검색, 줄번호 붙이기 | 진환 |
| `specpilot/verification/` | 3단계 판정, 근거 검증, 요구사항 집계 | 진환 |
| `specpilot/pipeline/` | 4단계를 순서대로 실행, JSON 저장/복원 | B |
| `specpilot/db/` | 테이블, 저장/조회 | B |
| `specpilot/api/` | FastAPI 엔드포인트 | B |
| `specpilot/export/` | 엑셀 내보내기 | B |
| `prompts/*.md` | 단계별 지시문. 코드 수정 없이 여기만 고쳐서 실험 | A (3단계는 진환) |
| `sample/` | 샘플 기획서·코드·정답 | 전원 |
| `tests/` | 가짜 LLM 으로 도는 테스트. `pytest -q` | 전원 |

## 4. 꼭 알아야 할 것

- **LLM 호출은 `specpilot.llm.client.call_llm()` 만 쓴다.** 직접 `anthropic` 을 import 하지 않는다. 모델을 바꾸거나 캐시를 켜는 일은 그 한 곳에서 끝난다.
- **모델별 설정은 `config.py` 의 `STAGE_CONFIG`.** 단계마다 모델·max_tokens·thinking 을 정한다. "체크리스트만 싼 모델로" 는 이 표 한 줄이다.
- **Sonnet 5 는 `temperature` 를 받지 않는다** (보내면 400). 일관성은 구조화 출력 + 프롬프트 지시로 잡는다.
- **판정 단계는 요구사항 하나의 코드 블록을 항목들에 그대로 재사용한다.** 그래서 프롬프트 캐시가 먹고(입력 단가 10%), 결과에 `cache_read_tokens` 가 찍힌다.
- **LLM 근거는 항상 검증된다.** 보여주지 않은 줄을 인용하면 버리고 판정을 `확인필요` 로 낮춘다 (`verification/grounding.py`).
- 결과 JSON 의 `usage` 에 단계별 비용이 있다. 한 바퀴 돌릴 때마다 확인하는 습관을 들일 것.

## 5. 다음 할 일

1. 기업 코드로 `sample/` 을 갈아끼우고 `ground_truth.json` 을 손으로 만든다 (요구사항 5~10개부터).
2. `run_pipeline.py --truth` 로 정확도를 찍고, 틀린 항목을 보며 `prompts/verify.md` 와 `code/retriever.py` 를 고친다.
3. 코드가 커지면 `retriever.py` 에 호출 관계 확장(Controller→Service→Mapper) 을 넣는다.
4. 정확도가 안정되면 `STAGE_CONFIG` 에서 가벼운 단계부터 싼 모델로 내려 본다.
