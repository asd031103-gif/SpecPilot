# 팀 규칙

## 언어와 도구
- Python 3.12 (백엔드·LLM), JavaScript + React (화면). 다른 버전 섞지 않기.
- LLM: Claude Sonnet 5 (`claude-sonnet-5`) 로 시작. 단계별로 모델을 바꾸는 건 정확도 수치가 나온 뒤 `config.py` 의 `STAGE_CONFIG` 에서.
- 편집기: VS Code + Python 확장. 포매터 ruff (`pip install ruff`, 저장 시 자동 정렬).

## 코드 규칙 다섯 개
1. 모듈끼리는 JSON 으로만 주고받고, 형식은 `schemas.py` 가 정한다. 바꾸려면 진환에게 말하고 전체 공지.
2. LLM 호출은 `specpilot.llm.client.call_llm()` 하나만 쓴다. 다른 곳에서 `anthropic` 을 import 하지 않는다.
3. 프롬프트는 `prompts/*.md` 파일. 코드 안에 문자열로 박지 않는다.
4. 자기 모듈에는 `tests/` 에 가짜 LLM 으로 도는 테스트를 하나 이상 둔다 (`pytest -q` 가 항상 통과해야 한다).
5. 패키지를 추가하면 `requirements.txt` 에 적고 같은 PR 에 포함한다.

## Git
- `main` 에 직접 push 금지. `feature/<이름>-<내용>` 브랜치에서 작업 후 PR → 한 명 이상 확인 → merge.
- 커밋 메시지: `[모듈] 무엇을 했나`. 예) `[verification] 근거 줄 범위 검증 추가`
- 절대 올리면 안 되는 것: `.env`, `*.db`, `output/`, `data/`, 기업 코드·문서. `.gitignore` 에 있지만 `git status` 로 한 번 더 본다.
- API 키가 GitHub 에 올라가면 몇 분 안에 남이 써서 예산이 사라진다. 실수로 올렸으면 즉시 키를 폐기하고 새로 발급.

## 비용
- 제공사 콘솔에서 월 한도(40만 원)를 걸어 둔다.
- 프롬프트 실험은 `run_pipeline.py --stages verify` 처럼 필요한 단계만 돌린다. 결과 JSON 의 `usage` 를 확인한다.
- 개발 중엔 요구사항 5~10개 샘플로만 돌린다. 전체 실행은 주 1~2회.

## 회의
- 주 2회 15분. 각자 "지난번 한 것 / 막힌 것 / 다음 할 것".
- 결정 사항은 `docs/decisions.md` 에 한 줄씩 남긴다 (날짜, 무엇을, 왜).
