# [실험] 요구사항 추출·체크리스트를 Qwen(오픈 모델)으로

Claude Sonnet 5 대신 **Qwen3.8 27B**(OpenRouter API)로 요구사항 추출과 체크리스트를 만들어 비교하는 실험입니다.
SpecPilot 기존 코드는 고치지 않았습니다. 문서 읽기, 조각 나누기, 지시문, 출력 형식, 후처리는 기존 코드를 그대로 불러 쓰고 **모델 호출만 바꿨습니다.**

결과 요약 (기획서 `spec_v0_2.pptx` 1개, 정답 51개 기준)

| | Claude Sonnet 5 | Qwen3.8 27B |
|---|---|---|
| 요구사항 추출 | 51/51, 113개, 약 $0.72 | 51/51 (3회 모두), 102~109개, 약 $0.07 |
| 체크리스트 | 51/51, 약 $1.36 | 46/51, 102개 중 8개 실패 (반복·지어냄) |

결론: **추출은 Qwen, 체크리스트는 Claude 유지**를 권장합니다. 자세한 내용은 팀에 공유한 PDF 보고서를 보세요.

---

## 1. 내 PC에 같은 환경 만들기

### 1-1. SpecPilot AI 백엔드 설치 (처음 한 번)

저장소 루트 `README.md`의 "4. AI 백엔드" 순서와 같습니다. Python 3.12에서 확인했습니다.

```bash
# Mac
cd ai-backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

```powershell
# Windows (PowerShell)
cd ai-backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

실험 스크립트는 `requirements.txt`에 이미 있는 패키지(httpx, pydantic, python-dotenv)만 씁니다. 따로 설치할 것은 없습니다.

### 1-2. API 키 넣기 (`ai-backend/.env`)

`.env`를 **편집기로 열어서** 아래 줄을 추가합니다. 키는 채팅, 메신저, git에 올리지 마세요.

```
OPENROUTER_API_KEY=sk-or-...      # Qwen 실험용. 각자 발급
ANTHROPIC_API_KEY=sk-ant-...      # Claude 단계(체크리스트·판정)를 돌릴 때만 필요
```

OpenRouter 키 발급:
1. https://openrouter.ai 가입
2. Settings → Credits에서 크레딧 충전 ($5면 이 실험을 수십 번 돌릴 수 있습니다)
3. Settings → Keys → Create Key → 위 `.env`에 붙여 넣기

### 1-3. git에 없는 파일 받기 (팀 내부에서 직접 전달)

기업이 준 자료와 기준선 결과는 git에 올리지 않습니다. 팀원에게 따로 받아서 아래 위치에 두세요.

```
ai-backend/
├── data/thinktree/spec_v0_2.pptx     # 화면 기획서 (실험 입력)
└── output/result.json                # Claude 기준선 결과 (비교 대상, 요구사항 113개·체크리스트 212개)
```

정답 파일(`sample/thinktree/ground_truth_stage1.json`)은 git에 있습니다.

---

## 2. 실행 (모든 명령은 `ai-backend` 폴더에서)

Windows는 `.venv/bin/python`을 `.venv\Scripts\python`으로 바꿔 쓰세요.

### 2-1. 요구사항 추출 (약 1분, 약 $0.07)

```bash
.venv/bin/python experiments/qwen_extract/run_qwen_extract.py \
    --provider openrouter --model qwen/qwen3.8-27b \
    --prompt experiments/qwen_extract/prompts/extract_requirements.md \
    --out experiments/qwen_extract/output/my_run
```

- `--prompt`: 실험용 지시문 사본을 씁니다 (원본 + 번호 규칙 + 일반적인 나누는 기준). 빼면 기존 원본 지시문을 씁니다.
- 기획서 조각 5개를 동시에 보냅니다. 조각별 결과는 `parts/`에 저장되어, 끊겨도 다시 실행하면 이어서 합니다.
- 번호 검증·보정(`id_fix.py`)이 자동으로 적용됩니다. 끄려면 `--no-fix-ids`를 붙이세요.
- 결과: `output/my_run/result.json` (시간, 토큰, 실제 청구액은 `_experiment`에 들어 있습니다)

### 2-2. 채점·비교 (LLM 호출 없음, 0원)

```bash
.venv/bin/python experiments/qwen_extract/compare.py \
    claude=output/result.json \
    qwen=experiments/qwen_extract/output/my_run/result.json
```

정답 통과 수, 원문 근거 비율, 나눈 항목 수, 시간, 비용을 표로 보여 줍니다.

### 2-3. 항목별 나란히 보기 (HTML, 0원)

```bash
.venv/bin/python experiments/qwen_extract/make_report.py \
    --b "Qwen=experiments/qwen_extract/output/my_run/result.json" \
    --out experiments/qwen_extract/output/my_report.html
# PDF로 뽑을 때(A4 가로, 원문 펼침): --print 추가
```

### 2-4. (선택) 체크리스트도 Qwen으로 (약 1.5분, 약 $0.13)

```bash
.venv/bin/python experiments/qwen_extract/run_qwen_checklist.py \
    --result experiments/qwen_extract/output/my_run/result.json
.venv/bin/python scripts/eval_stage1.py --result experiments/qwen_extract/output/my_run/result_checklist.json
```

`--compare output/result.json`을 붙이면 Claude 기준선과 나란히 비교합니다.

---

## 3. 파일

| 파일 | 내용 |
|---|---|
| `run_qwen_extract.py` | 추출 실험. OpenAI 호환 API(OpenRouter, Hugging Face) 호출 |
| `run_qwen_checklist.py` | 체크리스트 실험. 기존 체크리스트 지시문·스키마·정리 규칙 그대로 사용 |
| `id_fix.py` | 번호 검증·보정. 원문 표의 첫 칸과 요구사항 ID를 비교 (LLM 없음) |
| `compare.py` | 채점·비교표 |
| `make_report.py` | 기획서 항목별로 두 결과를 나란히 보여 주는 HTML |
| `prompts/extract_requirements.md` | 실험용 지시문 사본 |
| `output/` | 실행 결과 (**git 제외**, 기획서 원문이 들어 있음) |

## 4. 주의

- `output/` 안의 결과와 보고서에는 **기업 기획서 원문**이 들어 있습니다. 팀 내부에서만 공유하세요 (`.gitignore`로 제외되어 있습니다).
- 지시문에는 **이 기획서에만 맞춘 규칙을 넣지 않습니다.** 정답 51개에 맞춰 고치면 점수가 의미 없어집니다. 일반적인 기준과, 이 기획서와 상관없는 예시만 씁니다.
- OpenRouter 응답 속도는 시간대에 따라 달라서 같은 실행도 1~2분 차이가 날 수 있습니다.
- Hugging Face(`--provider hf`, `HF_TOKEN`)도 지원하지만, 크레딧이 없으면 402 오류가 납니다.
