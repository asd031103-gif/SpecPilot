# ThinkTree 샘플 실험 안내

기업이 준 자료(기획서·테스트 사양서·Spring/React 코드)는 git 에 올리지 않는다. 각자 아래 위치에 둔다 (`data/` 는 .gitignore).

```
backend/
├── .env                               # ANTHROPIC_API_KEY=sk-ant-...  (.env.example 복사)
├── output/
│   └── result.json                    # 기준선: 진환 PC 1단계 결과 (요구사항 113개·체크리스트 212개). 판정 실험의 입력
└── data/thinktree/
    ├── spec_v0_2.pptx                 # 화면 기획서 ver0.2 (15장)
    ├── test_spec.xlsx                 # 기업 테스트 사양서 (7주차 엑셀 양식의 기준)
    └── projects/
        ├── specpilot/                 # Spring Boot 버전 (java 21, thymeleaf, jpa, h2)
        └── specpilot-react/           # React + Express 버전
```

선택: 다른 사람의 `data/llm_cache/` 를 받아 넣으면 코드 요약·화면 고르기 응답을 재사용한다 (비용 감소, 같은 코드 선택으로 판정만 비교 가능).

이 폴더(`sample/thinktree/`)에는 우리가 만든 것만 둔다.
- `ground_truth_spring.json`: Spring 코드 판정 정답 (진환 확정 v1, 19개). 키는 기준선 `output/result.json`(113개)의 ID. `run_pipeline.py`·`score_run.py` 의 `--truth` 기본값.
- `ground_truth_spring_blind.json`: Spring 블라인드 세트 (20개, 10/11 동결, 19개 세트와 ID 안 겹침). 프롬프트를 이 결과에 맞춰 고치지 않는다.
  `--truth sample/thinktree/ground_truth_spring_blind.json` 으로 넘기고, `--only` 에는 이 파일의 ID 20개를 쓴다.
- `ground_truth_react.json`: React 코드 판정 정답 초안 (Claude 작성, 사람 확인 전). **예전 117개 추출 ID 기준이라 지금 기준선과 일부 안 맞음.**
- `ground_truth_stage1.json`: 1단계(추출·체크리스트) 정답 값 51개. `scripts/eval_stage1.py` 가 쓴다.
- `code_labels_spring.json`, `code_labels_react.json`: 요구사항별 정답 코드 위치 (판정 결과가 아니라 '봐야 할 코드'). `scripts/eval_codemap.py` 가 쓴다. **예전 117개 추출 ID 기준이라 지금 기준선과 일부 안 맞음.**

## 코드 분석(판정)만 실험하기

요구사항·체크리스트는 기준선(`output/result.json`)을 고정해서 쓰고, 판정 단계만 돌린다. 체크리스트를 다시 만들면 정답지 ID·항목과 어긋나므로 `--stages verify` 만 쓴다.

```powershell
cd backend
pip install -r requirements.txt
pytest -q                                  # 설치 확인, 비용 0 (데이터가 없으면 해당 테스트는 skipped)

# 판정: 정답지 19개, 약 $0.8, 1~2분. 결과는 --out 폴더에 따로 저장 (기준선은 안 바뀜)
python scripts/run_pipeline.py --stages verify --load output --out output/exp_이름 `
    --only LOGIN-001-2,LOGIN-001-4,LOGIN-001-A,LOGIN-001-E,LOGIN-002-1,LOGIN-002-2,LOGIN-002-C,LOGIN-003-A,NOTICE-001-1-2,NOTICE-001-1-3,NOTICE-001-1-4,NOTICE-001-1-5,NOTICE-001-1-6,NOTICE-001-2-1,NOTICE-002-1,NOTICE-002-2-2,NOTICE-002-7-2,NOTICE-004-7,MYPAGE-001-11

# 채점: 비용 0
python scripts/score_run.py output/exp_이름/result.json
```

- `--load output`: 기준선 `output/result.json` 을 읽는다. `--out`: 결과 저장 폴더. 줄바꿈은 PowerShell 은 `` ` ``, Mac·Linux 는 `\`.
- React 코드로 판정: `--code data/thinktree/projects/specpilot-react` 를 붙인다 (React 정답지는 아직 예전 ID 기준이라 채점은 일부만).
- 판정 지시문은 `prompts/verify.md` (기본). 다른 지시문 비교: 명령 앞에 `SPECPILOT_VERIFY_PROMPT=verify_new` 처럼 `prompts/` 안의 `verify*.md` 파일 이름(.md 뺀 것)을 붙인다.
- 판정이 이상하면 결과 파일의 `code_selection`(고른 화면·이유) → `shown_code`(보여준 코드) → 판정 `reason` 순서로 본다.
- 실험 설정(`.env`): `SPECPILOT_CONTEXT_DEP_DEPTH`(코드 따라가는 깊이, 기본 2), `SPECPILOT_STYLE_TOKEN_CAP`(CSS 규칙 상한, 기본 1500, 0 이면 끔), `SPECPILOT_RESULT_CACHE=0`(응답 재사용 끔), `SPECPILOT_PARALLEL`(동시 처리 수, 비용 같음).

## 기준선을 새로 만들 때 (보통은 하지 않음)

```powershell
python scripts/run_pipeline.py --stage1 --spec data/thinktree/spec_v0_2.pptx --out output/new_baseline   # 약 $0.85
```
추출은 실행마다 요구사항 개수·ID 가 달라지므로, 새 기준선을 쓰면 정답지 키도 다시 맞춰야 한다.

## 기업 테스트 사양서 양식 (7주차 엑셀 출력 시 맞출 것)

시트: 개정이력 / 00. 목차 / 01. 로그인 / 02. 회원가입 / 03. 비밀번호찾기 / 04. 공지사항 / 05. 마이페이지 / 06. 권한

| 시험번호 | 시험구분 DEPTH(1) | DEPTH(2) | No | 시험절차 | 예상결과 | 시험데이터: 계정 | 입력값 | 비고 | 확인결과 |
|---|---|---|---|---|---|---|---|---|---|
| LOGIN-001 | 인증 | 로그인 | 1 | 로그인 화면에 접속한다. | 좌측 이미지와 우측 로그인 영역이 표시된다. | - | /login | 브라우저 접속 | (빈칸) |

- 시험번호는 시나리오 단위(LOGIN-001, SIGNUP-002, NOTICE-LIST-001, AUTH-GUARD-001 ...), 한 시나리오가 No 1,2,3 여러 행.
- 우리 TestCase 필드 대응: id→시험번호, steps→시험절차, expected→예상결과, precondition→계정, input→입력값, note→비고. DEPTH(1)/(2) 는 화면 ID 로 매핑.
