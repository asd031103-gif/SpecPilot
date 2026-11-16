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
- `"batch": true` 면 **반값 분석**: 모든 LLM 호출을 모아 Message Batches API 로 보낸다 (비용 절반).
  단계마다 배치가 차례로 돈다 (추출 → 체크리스트 → 화면 고르기 → 컴포넌트 고르기 → 판정 → 테스트, 하나에 보통 수 분~1시간).
  실행 중 `progress.batch = { round, waiting, stages, since, reused }`, `progress.run = { stages, batch }`.
  서버가 다시 켜지면 돌던 분석은 `error` 가 되고 `progress.interrupted = true`. 같은 요청으로 다시 실행하면
  이미 보낸 배치(`llm_batches` 표)의 결과를 받아 쓰고 새로 보내지 않는다 (`reused`, 비용 기록도 다시 하지 않음).
- 응답 `202 { "id": 1, "status": "running", "stages": [...], "batch": false }`. 이미 실행 중이면 `409`.

### `GET /projects/{id}/estimates` — 실행 버튼마다 예상 비용

```json
{ "requirements": 1.08, "verify": 4.64, "tests": 1.83, "all": 7.56, "rejudge": 0.036 }
```
정가(USD). 반값 분석은 대략 절반. 호출 1번 평균(이 프로젝트, 없으면 모든 프로젝트) x 요구사항 수로 어림하고, 어림할 수 없으면 `null`.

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

`stale`(위 예시에는 생략): 다시 판정 필요 목록. 형식은 아래 `CodeChanges.stale` 과 같다. 코드 버전이 없어도 기획서 수정본으로 생긴다.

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

## 코드 버전 · 고른 요구사항만 다시 판정 · AI 수정 코드 추천 (코드 수정 탭)

처음 올린 코드가 v1 이다. 코드를 다시 올리거나 코드 수정 탭에서 저장하면 둘 다 새 버전이 생기고,
코드는 `data/projects/<id>/versions/v<n>/` 에 통째로 남는다. 서버 경로(`code_path`)로 만든 프로젝트는 코드를 바꿀 수 없다 (400).
분석이 실행 중이면 409.

버전 응답 (`CodeChanges`) — 직전 버전과 비교한 결과. LLM 을 부르지 않는다.

```json
{ "version": 2, "source": "editor", "created_at": "2026-11-15T05:31:00+00:00",
  "files": [ { "file": "src/.../MemberService.java", "status": "modified", "added": 1, "removed": 1 } ],
  "affected": [ { "id": "REQ-001", "rejudged": false } ],
  "unchanged_count": 12,
  "new_code": ["src/.../MemberService.java"],
  "stale": [ { "id": "REQ-001", "reason": "changed", "versions": [2], "files": ["src/.../MemberService.java"],
               "spec_versions": [], "previous_status": "" },
             { "id": "REQ-007", "reason": "new_code", "versions": [2], "files": ["src/.../MemberService.java"],
               "spec_versions": [], "previous_status": "" } ],
  "estimate": { "seconds": 8.1, "cost_usd": 0.036 } }
```

- `status`: `modified` | `added` | `deleted`
- `affected`: 바뀐 파일을 판정 때 LLM 에 보여줬거나(`shown_code`) 근거로 쓴 요구사항. 새로 생긴 파일은 아직 아무 요구사항도 본 적이 없어 여기에 잡히지 않는다.
- `rejudged`: 이 버전에서 다시 판정했는지. `unchanged_count`: 나머지 요구사항 수 (이전 판정을 그대로 쓴다)
- `stale`: **아직 다시 판정하지 않은 요구사항 전체.** 최신 버전만이 아니라 버전이 여러 번 바뀌어도 쌓이고,
  그 요구사항을 다시 판정하면(또는 분석에서 판정 단계를 다시 돌리면) 빠진다. `changed` 를 먼저 준다.
  - `reason: changed` — 판정에 쓴 파일이 바뀜 (꼭 다시 판정)
  - `reason: new_code` — 미구현 후보인데 새 파일·함수가 생김 (판정 때 그 코드를 못 봤으니 다시 볼 만함. 안내용)
  - `reason: spec` — 기획서 수정본에서 새로 생기거나 내용이 바뀐 요구사항 (맨 앞에 준다). `spec_versions`: 기획서 버전,
    `previous_status`: 기획서가 바뀌기 전 판정 (판정 전후 비교용, 판정한 적 없으면 `""`). `versions`·`files` 는 코드 쪽 표시만 센다
- `new_code`: 이 버전에서 새로 생긴 파일, 또는 함수·클래스가 새로 생긴 파일
- `estimate`: 판정 호출 1번의 평균 시간·비용 (요구사항 1개 다시 판정 ≈ 1번). 기록이 없으면 `null`, 시간을 잰 기록이 없으면 `seconds` 만 `null`

### `POST /projects/{id}/code` — 코드 다시 올리기 (multipart `code_zip`) → `CodeChanges`

달라진 코드 파일이 없으면 400.

### `PUT /projects/{id}/code/files` — 고친 파일 저장 → `CodeChanges`

```json
{ "files": [ { "file": "src/.../MemberService.java", "content": "파일 전체 내용" } ] }
```

이미 있는 코드 파일만 고칠 수 있다. 바뀐 내용이 없으면 400.

### `GET /projects/{id}/code/download?changed_only=false` — 지금 코드 zip 내려받기

저장은 서버의 코드만 바꾸고 내 PC 파일은 그대로라, 고친 코드를 가져갈 때 쓴다.
`changed_only=true` 면 마지막으로 올린 코드(다시 올린 적이 없으면 v1) 이후 바뀌었거나 새로 생긴 파일만 넣고,
지워진 파일은 `SPECPILOT_변경_안내.txt` 에 적는다. 바뀐 게 없으면 400.

### `GET /projects/{id}/code/changes` — 최신 버전의 `CodeChanges` (코드를 한 번만 올렸으면 `null`)

### `POST /projects/{id}/requirements/{req_id}/verify` — 요구사항 하나만 다시 판정 (동기, 보통 수십 초)

그 요구사항만 판정한다. 다른 요구사항·테스트 케이스는 그대로. 빠르게 하려고 보통 판정 LLM 1번만 부른다:

- 요약: 바뀐 코드의 요약은 저장·다시 올리기 직후 백그라운드로 만든다. 다시 판정은 기다리지 않고 예전 요약을 쓴다.
- 화면·컴포넌트: 지난번에 고른 것을 다시 쓰고, 그 코드는 지금 파일에서 새로 읽는다.
  노드(파일·클래스·함수)가 생기거나 없어졌거나, 지난 판정이 미구현 후보면 다시 고른다 (저렴한 모델 2번).

```json
{ "requirement": { "...": "/requirements 의 한 줄과 같은 모양" },
  "previous_status": "불일치",
  "usage": { "model": "claude-sonnet-5", "calls": 3, "seconds": 21.4, "cost_usd": 0.0123 } }
```

### `POST /projects/{id}/requirements/verify-many` — 고른 요구사항들을 반값으로 다시 판정 (백그라운드)

`{ "ids": ["REQ-001", "REQ-004"], "batch": true }` → `202 { "id", "status": "running", "ids": [...] }`.
진행은 `GET /projects/{id}` 의 `progress` (stage `rejudge`). 끝난 요구사항부터 저장하고, 다시 판정 필요 표시를 지운다.

### `POST /projects/{id}/requirements/{req_id}/suggest-fix` — AI 수정 코드 추천 (LLM 1번)

불일치·부분구현·미구현 후보인 항목이 있는 요구사항만 (없으면 400). 판정에 쓴 코드 범위 안에서만 바꾸는 수정안을 돌려주고,
코드는 바꾸지 않는다. 범위를 벗어나거나 서로 겹친 수정안은 버리고 그 수를 `dropped` 로 알린다.
끼워 넣기는 `end_line = start_line - 1` (start_line 줄 앞에 들어간다). 호출 기록은 사용량의 `fix` 단계로 잡힌다.

```json
{ "summary": "중복 이메일 메시지를 기획서 문구로 바꿔요.",
  "hunks": [ { "file": "src/.../MemberService.java", "start_line": 55, "end_line": 55,
               "old_text": "    throw new IllegalStateException(\"이미 등록된 이메일입니다.\");",
               "new_text": "    throw new IllegalStateException(\"이미 가입된 이메일입니다.\");" } ],
  "dropped": 0,
  "usage": { "model": "claude-sonnet-5", "calls": 1, "seconds": 9.4, "cost_usd": 0.021 } }
```

---

## 기획서 수정본 · 바뀐 부분만 다시 추출

처음 올린 기획서가 v1 이다. 수정본을 올리면 **먼저 AI 없이 비교만** 하고(미리보기), 사용자가 [추출]을 누르면
바뀐 슬라이드(pptx)·페이지(pdf)만 다시 추출해 이전 결과와 합친다. 파일은 `data/projects/<id>/spec_versions/v<n>.<확장자>`.
분석이 실행 중이면 409.

- 바뀌지 않은 슬라이드의 요구사항: 체크리스트·판정·테스트 그대로 (슬라이드 번호가 밀렸으면 출처 번호만 고침)
- 다시 추출했는데 내용이 같은 요구사항(`kept`): 그대로
- 새로 생기거나 내용이 바뀐 요구사항(`added`, `changed`): 체크리스트를 새로 만들고 판정·테스트는 비운다. **다시 판정 필요(`stale`, reason `spec`) 표시만** 하고 판정은 하지 않는다
- 없어진 요구사항(`removed`): 결과와 함께 지운다
- 슬라이드·페이지 구분이 없는 문서(md·txt·xlsx·docx)나 이전 요구사항의 위치를 슬라이드 하나로 정할 수 없으면 `mode: "full"` — 전체를 다시 추출한다 (내용이 같은 요구사항의 판정은 그대로)
- 텍스트만 비교하므로 그림·도형만 바뀐 슬라이드는 바뀐 것으로 잡지 못한다

버전 응답 (`SpecVersion`)

```json
{ "version": 2, "filename": "spec_v2.pptx", "status": "pending", "mode": "incremental", "mode_reason": "",
  "counts": { "unchanged": 14, "modified": 1, "added": 1, "deleted": 0 },
  "units": [ { "status": "modified", "old": { "kind": "slide", "number": 5 }, "new": { "kind": "slide", "number": 5 },
               "title": "통합 로그인 · 비밀번호 찾기 · LOGIN-003", "requirements": ["LOGIN-003-1", "..."] },
             { "status": "added", "old": null, "new": { "kind": "slide", "number": 16 }, "title": "...", "requirements": [] } ],
  "affected": ["LOGIN-003-1", "..."], "unchanged_count": 108, "extract_units": 2, "estimate_usd": 0.06,
  "added": [], "changed": [], "kept": [], "removed": [],
  "created_at": "2026-11-16T14:00:00+00:00", "applied_at": null }
```

- `status`: `pending`(미리보기, 아직 추출 안 함) | `applied`(추출 끝)
- `units`: 바뀐 슬라이드/페이지만 (`modified` | `added` | `deleted`). `requirements`: 그 슬라이드에 있던 요구사항 (다시 추출되거나 없어질 수 있음)
- `affected`: 영향받는 기존 요구사항 전체, `unchanged_count`: 그대로 쓰는 요구사항 수, `extract_units`: AI 로 추출할 슬라이드 수
- `estimate_usd`: 추출 예상 비용 (정가, 반값이면 절반쯤). 기록이 없으면 `null`
- `added` · `changed` · `kept` · `removed`: 추출이 끝난 뒤(`applied`) 채워진다

### `POST /projects/{id}/spec` — 수정본 올리기 (multipart `spec`) → `SpecVersion` (pending)
AI 를 부르지 않는다. 이전 기획서와 달라진 내용이 없으면 400 (먼저 올려 둔 수정본은 그대로 남는다). 먼저 올려 둔 수정본이 있으면 새 것으로 바꾼다.

### `GET /projects/{id}/spec/pending` — 올려 두고 아직 추출하지 않은 수정본 → `SpecVersion` | `null`
### `DELETE /projects/{id}/spec/pending` — 올려 둔 수정본 버리기 (팝업의 [취소]) → 204
### `POST /projects/{id}/spec/apply` — 바뀐 부분만 추출 (백그라운드) → 202
body: `{ "batch": false }` (`true` 면 반값). 진행은 `GET /projects/{id}` 의 `progress` (`stage: "spec"`). 실패하면 수정본은 pending 으로 남는다. 올려 둔 수정본이 없으면 400.

### `GET /projects/{id}/spec/versions` — 기획서 버전 기록
`{ "current": 2, "versions": [SpecVersion(applied), ...최신부터], "pending": SpecVersion | null }`. 처음 올린 v1 은 목록에 없다.

## 화면 제안 (기업 자료 기준)

1. 프로젝트 목록 + 새 프로젝트(파일 업로드) + 실행 버튼 + 진행률 바
2. 구현 현황 대시보드: `summary` 숫자 카드 + 요구사항 표 (ID / 기능 / 판정 색 배지 / 항목 수)
3. 요구사항 상세: 체크리스트 항목별 판정·이유 + 근거 코드 뷰어 (`/evidence`)
4. 테스트 사양서 표 + 엑셀 다운로드
