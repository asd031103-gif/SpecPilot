# SpecPilot 1단계 공용 코드 호환 반영 파일

이 ZIP은 팀원 기본 코드의 1~4단계 기능을 유지한 상태에서, 유빈 담당 **1단계 요구사항 분석 기능**을 추가·보완한 14개 파일 묶음이다.

```text
유빈 1단계
문서 입력 → 요구사항 추출 → 정규화 → 체크리스트 → JSON 저장

전체 팀 파이프라인(기존 유지)
요구사항 추출 → 체크리스트 → 코드 분석·비교 → 테스트 생성
```

## 중요한 변경 원칙

- 기존 `POST /projects`, 코드 ZIP 업로드, DB 저장·조회, 코드 검증, 테스트 생성 API는 유지한다.
- 기존 전체 파이프라인 `extract → checklist → verify → tests`도 유지한다.
- 유빈 1단계는 기존 기능을 대체하지 않고, 별도 실행 선택지로 추가한다.

## 1단계 실행 방법

### API

`POST /analyze/requirements`에 기획서·요구사항서 파일만 업로드한다.

```text
문서 파일 → 요구사항·체크리스트 생성 → data/output/requirements.json
                                      → data/output/checklist.json
```

기존 전체 프로젝트 API는 계속 `POST /projects` 생성 후 `POST /projects/{project_id}/run`을 사용한다.

### 터미널

```powershell
python scripts/run_pipeline.py --stage1 --spec "기획서.pdf"
```

`--stage1` 없이 실행하면 기존처럼 전체 단계 실행 옵션을 유지한다.

## 포함 파일

### 팀원 원본 수정 10개

- `backend/prompts/extract_requirements.md`
- `backend/prompts/make_checklist.md`
- `backend/specpilot/schemas.py`
- `backend/specpilot/api/main.py`
- `backend/specpilot/documents/parsers.py`
- `backend/specpilot/requirements/extractor.py`
- `backend/specpilot/requirements/checklist.py`
- `backend/specpilot/pipeline/runner.py`
- `backend/scripts/run_pipeline.py`
- `backend/tests/conftest.py`

### 유빈 신규 추가 4개

- `backend/specpilot/requirements/normalizer.py`
- `backend/specpilot/export/json_exporter.py`
- `backend/tests/test_requirements_inputs.py`
- `backend/tests/test_checklist_quality.py`

## 검증 결과

```text
python -m pytest -q
36 passed, 1 warning
```

- 기존 팀원 기본 코드 테스트와 유빈 1단계 테스트가 함께 통과했다.
- 경고 1건은 Starlette의 향후 변경 예정 안내이며 기능 실패가 아니다.
- `.env`, API 키, `.venv`, DB 파일은 포함하지 않았다.
