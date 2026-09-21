# SpecPilot API 명세 (프론트엔드용)

기본 주소: `http://localhost:8000` (서버 실행: `ai-backend/` 에서 `uvicorn specpilot.api.main:app --reload`)
서버가 켜져 있으면 `http://localhost:8000/docs` 에서 모든 엔드포인트를 직접 눌러볼 수 있다.

화면 개발 초반에는 아래 응답 예시를 그대로 목(mock) 데이터로 쓰면 서버 없이 진행할 수 있다.

---

## 프로젝트

### `POST /projects` — 프로젝트 만들기 (파일 업로드)

`multipart/form-data`

| 필드 | 타입 | 설명 |
|---|---|---|
| name | text | 프로젝트 이름 |
| spec | file | 기획서 (md / txt / pdf / docx / xlsx) |
| code_zip | file | 소스코드 zip (또는 아래 code_path) |
| code_path | text | 서버에 이미 있는 코드 폴더 경로 |
| scope_paths | text | 쉼표로 구분한 코드 범위. 예 `src/main/java/com/x/member` (선택) |

응답 `201`
```json
{ "id": 1, "name": "샘플", "status": "created", "progress": {}, "error": "",
  "scope_paths": [], "created_at": "2026-09-08T09:00:00",
  "usage": { "calls": 0, "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "total_cost_usd": 0.0 } }
```

### `GET /projects` — 목록 · `GET /projects/{id}` — 상태 조회

`status` 는 `created | running | done | error`. 실행 중엔 `progress` 를 1~2초마다 폴링해서 진행률을 보여준다.

```json
{ "id": 1, "status": "running",
  "progress": { "stage": "verify", "done": 9, "total": 35, "message": "REQ-002-C3 구현" },
  "error": "", "usage": { "calls": 17, "total_cost_usd": 0.083 } }
```

`stage` 는 `extract → checklist → verify → tests → done` 순서.

### `POST /projects/{id}/run` — 분석 실행 (백그라운드)

```json
{ "stages": ["extract", "checklist", "verify", "tests"], "scope_paths": null }
```
- `stages` 일부만 보내면 그 단계만 다시 돈다 (앞 단계 결과는 DB 에서 재사용). 예: 판정만 다시 → `["verify", "tests"]`
- 응답 `202 { "id": 1, "status": "running", "stages": [...] }`. 이미 실행 중이면 `409`.

---

## 결과

### `GET /projects/{id}/requirements` — 요구사항 단위 구현 현황 (대시보드 메인)

```json
{
  "summary": { "total": 7, "구현": 4, "불일치": 1, "미구현 후보": 1, "부분구현": 1 },
  "requirements": [
    {
      "id": "REQ-004", "feature": "5회 실패 시 잠금",
      "condition": "비밀번호를 5회 연속 잘못 입력", "action": "계정을 잠금 상태로 변경", "expected_result": "잠금",
      "original_text": "비밀번호를 5회 연속 잘못 입력하면 계정을 잠금 상태로 변경한다.",
      "status": "불일치",
      "counts": { "불일치": 1, "구현": 1 },
      "checklist": [
        {
          "id": "REQ-004-C1", "requirement_id": "REQ-004", "category": "LOGIC",
          "description": "연속 실패 횟수가 5 이상이면 계정을 잠근다",
          "keywords": ["fail_count", "MAX_LOGIN_FAILURES", "locked"],
          "verification": {
            "checklist_item_id": "REQ-004-C1", "status": "불일치", "confidence": "high",
            "reason": "MAX_LOGIN_FAILURES = 10 으로 정의되어 기획서의 5회와 다름",
            "evidence": [
              { "file": "app/auth_service.py", "start_line": 9, "end_line": 9, "note": "상수 정의" },
              { "file": "app/auth_service.py", "start_line": 61, "end_line": 62, "note": "잠금 조건" }
            ]
          }
        }
      ]
    }
  ]
}
```

판정 값(status)은 5가지: `구현` `부분구현` `불일치` `미구현 후보` `확인필요`.
색 제안: 구현=초록, 부분구현=주황, 불일치=빨강, 미구현 후보=빨강(연함), 확인필요=노랑 (기업 자료의 색과 동일).
category 는 `API | LOGIC | DATA | ERROR`.

### `GET /projects/{id}/requirements/{req_id}/evidence?context=3` — 근거 코드 조각

근거 위치의 실제 코드를 앞뒤 `context` 줄과 함께 준다. 상세 화면에서 코드 뷰어에 쓴다.

```json
[
  { "checklist_item_id": "REQ-004-C1", "file": "app/auth_service.py", "start_line": 9, "end_line": 9, "note": "상수 정의",
    "snippet_start": 6,
    "snippet": [
      { "line": 8, "text": "", "highlight": false },
      { "line": 9, "text": "MAX_LOGIN_FAILURES = 10", "highlight": true },
      { "line": 10, "text": "", "highlight": false }
    ] }
]
```

### `GET /projects/{id}/test-cases` — 테스트 케이스 목록

```json
[ { "id": "TC-004-1", "requirement_id": "REQ-004", "title": "5회 연속 실패 시 잠금",
    "precondition": "실패 횟수 4회인 계정", "steps": "잘못된 비밀번호로 로그인 1회",
    "input": "잘못된 PW", "expected": "계정 잠금", "note": "현재 코드는 10회에서 잠금" } ]
```

### `GET /projects/{id}/export/test-spec.xlsx` — 엑셀 다운로드

시트 3개: 테스트 사양서 / 구현 현황 / 구현 체크리스트. `<a href>` 로 바로 다운로드하면 된다.

---

## 화면 제안 (기업 자료 기준)

1. 프로젝트 목록 + 새 프로젝트(파일 업로드) + 실행 버튼 + 진행률 바
2. 구현 현황 대시보드: `summary` 숫자 카드 + 요구사항 표 (ID / 기능 / 판정 색 배지 / 항목 수)
3. 요구사항 상세: 체크리스트 항목별 판정·이유 + 근거 코드 뷰어 (`/evidence`)
4. 테스트 사양서 표 + 엑셀 다운로드
