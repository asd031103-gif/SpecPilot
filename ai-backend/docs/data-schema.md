# 공통 데이터 형식

파이프라인을 관통하는 4개 단위. 코드로는 `backend/specpilot/schemas.py` 하나가 정의하고, 모듈끼리는 이 형식의 JSON 으로만 주고받는다.
바꾸고 싶으면 진환에게 말하고 팀 전체에 공지한다.

```
Requirement ──(1:N)──▶ ChecklistItem ──(1:1)──▶ Verification
     └──────(1:N)──▶ TestCase
```

## 1. Requirement — 기획서에서 뽑은 요구사항

| 필드 | 뜻 | 예 |
|---|---|---|
| id | 요구사항 ID | `REQ-004` |
| feature | 기능 이름 | `5회 실패 시 잠금` |
| condition | 언제 | `비밀번호를 5회 연속 잘못 입력하면` |
| action | 시스템이 하는 일 | `계정을 잠금 상태로 변경` |
| expected_result | 기대 결과 | `이후 로그인 차단` |
| original_text | 기획서 원문 그대로 | `비밀번호를 5회 연속 잘못 입력하면 계정을 잠금 상태로 변경한다.` |

## 2. ChecklistItem — 요구사항을 개발자가 확인할 항목으로 쪼갠 것

| 필드 | 뜻 | 예 |
|---|---|---|
| id | 항목 ID (요구사항 ID + -C번호) | `REQ-004-C1` |
| requirement_id | 상위 요구사항 | `REQ-004` |
| category | 관점: `API` `LOGIC` `DATA` `ERROR` | `LOGIC` |
| description | 코드에서 확인할 내용 | `연속 실패 횟수가 5 이상이면 잠금 상태로 바꾼다` |
| keywords | 코드 검색용 영문 식별자 후보 | `["fail_count", "lock", "MAX_LOGIN_FAILURES"]` |

## 3. Verification — 항목 하나에 대한 판정과 근거

| 필드 | 뜻 | 예 |
|---|---|---|
| checklist_item_id | 어느 항목의 판정인지 | `REQ-004-C1` |
| status | `구현` `부분구현` `불일치` `미구현 후보` `확인필요` | `불일치` |
| evidence[] | 근거 위치들. `file`, `start_line`, `end_line`, `note` | `app/auth_service.py : 9-9` |
| reason | 판정 이유. 확인한 값을 인용 | `MAX_LOGIN_FAILURES = 10 으로 기획서의 5회와 다름` |
| confidence | `high` `medium` `low` | `high` |

판정 다섯 가지의 뜻:
- 구현: 조건·처리·값이 모두 있고 값도 일치
- 부분구현: 일부만 구현 (예: 검증 규칙 둘 중 하나만)
- 불일치: 코드는 있는데 조건이나 값이 다름 (5회 vs 10회)
- 미구현 후보: 보여준 코드에 해당 내용이 없음 (다른 곳에 있을 수 있어서 "후보")
- 확인필요: 판단하기 어렵거나, LLM 근거가 검증에 실패한 경우

요구사항 하나의 판정은 그 항목들의 판정을 엄한 쪽으로 합쳐서 정한다 (`verification/aggregate.py`).

## 4. TestCase — 요구사항 + 판정 결과로 만든 테스트

| 필드 | 뜻 | 예 |
|---|---|---|
| id | 테스트 ID (TC-요구사항번호-순번) | `TC-004-1` |
| requirement_id | 대상 요구사항 | `REQ-004` |
| title | 테스트 내용 | `5회 연속 실패 시 잠금` |
| precondition | 시작 상태 | `실패 횟수 4회인 계정` |
| steps | 절차 | `잘못된 비밀번호로 로그인 1회` |
| input | 입력 | `잘못된 PW` |
| expected | 기대 결과 (기획서 기준) | `계정 잠금` |
| note | 비고 (현재 구현과 다른 점 등) | `현재 코드는 10회에서 잠금` |

## 전체 결과 JSON (`output/result.json`)

```json
{
  "requirements": [...], "checklist": [...], "verifications": [...], "test_cases": [...],
  "shown_code": { "REQ-004": [ { "file": "app/auth_service.py", "start_line": 1, "end_line": 12, "symbol": "(header)" } ] },
  "grounding_problems": { "REQ-007-C1": ["보여주지 않은 줄 인용: app/auth_service.py:900-910"] },
  "requirement_statuses": [ { "requirement_id": "REQ-004", "status": "불일치", "item_count": 3, "counts": { "불일치": 1, "구현": 2 } } ],
  "usage": { "calls": 29, "total_cost_usd": 0.148, "by_stage": { "verify": { "calls": 14, "cost_usd": 0.09 } } }
}
```
