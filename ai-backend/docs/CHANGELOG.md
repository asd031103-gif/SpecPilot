# 변경 기록

## 2026-11-16 — 기획서 수정본: 바뀐 슬라이드만 다시 추출 (API·DB, 화면은 다음 단계)

- 팀원(김승철) 커밋 `incremental_extraction` 의 변경 감지(`documents/document_diff.py`)·부분 추출(`requirements/incremental_extractor.py`)을 가져왔다.
  바뀐 단위들을 동시에 추출하도록 바꿨다 (반값이면 한 배치로 모인다). 테스트는 pytest 로 돌게 고치고 수정본 pptx 는 테스트 안에서 만든다.
- `pipeline/spec_update.py`: 미리보기(AI 없음)와 적용. 그대로인 요구사항과 다시 추출했지만 내용이 같은 요구사항은 체크리스트·판정·테스트를 그대로 쓰고,
  새로 생기거나 바뀐 요구사항은 체크리스트만 새로 만들어 다시 판정 필요(reason `spec`, 바뀌기 전 판정 포함)로 표시한다. 판정은 사용자가 누른다.
- DB `spec_versions`, API `POST /spec` · `GET/DELETE /spec/pending` · `POST /spec/apply` · `GET /spec/versions` (docs/api.md).
  `/requirements` 응답에 `stale`(다시 판정 필요) 추가.
- 실제 ThinkTree 요구사항 113개로 확인 (AI 호출 없이): 슬라이드 1개 수정 + 1개 추가 → 추출 2개 슬라이드, 108개 그대로.

## 2026-11-16 — 체크리스트를 AI 대신 프로그램으로 (팀 결정)

- **체크리스트 단계가 AI 호출 없이 돈다** (`requirements/rule_checklist.py`, 기본 `SPECPILOT_CHECKLIST_MODE=rule`).
  추출이 이미 나눠 둔 칸을 옮긴다: 동작+결과 → API 1개, 업무 규칙마다 LOGIC 1개, 예외마다 ERROR 1개.
  겹치는 항목은 지우고(ERROR > LOGIC > API 순으로 남김), 원문에만 있는 화면 문구는 채운다. keywords 는 빈 배열 (코드 고르기에 안 쓰임).
- 근거 (같은 Claude 요구사항 113개, 체크리스트만 바꿈): 판정 정답지 19개 Sonnet 18/19 → 프로그램 19/19, 추출 값 정답지 51/51 둘 다.
  체크리스트 비용 약 $0.90 → 0원. 항목 212 → 229개라 판정 비용은 조금 오른다 (19개 기준 $0.70 → $0.87).
- 예상 비용(`/estimates`)의 요구사항 분석 = 추출만. 반값 분석의 배치는 단계 하나가 줄어 5번.
- 예전 방식: `SPECPILOT_CHECKLIST_MODE=ai` (`requirements/checklist.py`, `prompts/make_checklist.md` 그대로 둠).
- 실험 코드(`experiments/qwen_extract/`, Qwen 추출·체크리스트 비교)는 지웠다. 필요한 로직은 이 모듈로 옮겼고 실험 때와 같은 결과인지 테스트로 확인한다 (`tests/test_rule_checklist.py`).

## 0.3.5 (2026-10-14) — 기획서 확인 필요 표시

- **추출 단계의 `NEEDS_REVIEW` 를 판정 결과에 함께 싣는다** (`aggregate.spec_review_reason`, `RequirementStatus.spec_review`).
  기획서 오기 의심·문장 잘림·수치 누락처럼 기획서 쪽 문제를 판정과 따로 알린다. **판정(status)·정답률은 바꾸지 않는다.**
  판정 요청(프롬프트)도 그대로라 LLM 호출·비용 변화 없음.
- 보고서: 요구사항 줄 아래 `기획서 확인 필요: <이유>`, 끝에 모아 보기. 엑셀 '구현 현황' 시트에 '기획서 확인 필요' 열.
- 기준선 113개 중 6개: 오기 의심 3 (LOGIN-003-2, LOGIN-004-3, NOTICE-005-B — 모두 블라인드), 원문 잘림 1 (NOTICE-002-D, pptx 원본부터 '확' 에서 끊김),
  수치·형식 없음 2 (LOGIN-001-3-2, MYPAGE-001-5). 진환 19개에는 없음. 기존 결과(`exp_blind20_r2`, `exp_jh19_r2`)에 다시 돌리지 않고 붙여 확인: 18/20·19/19 그대로.
- 다음 단계(미적용): 이 이유를 판정 요청에 넣어 고쳐 읽은 판정을 함께 내기. 판정이 흔들릴 수 있어 진환 19개 회귀 확인 필요.

## 0.3.4 (2026-10-12) — 기획서 화면 이름(screen)을 추출·판정에, 팝업 경로 규칙

- **기획서 화면 이름 표** (`verification/spec_screens.py`, `sample/thinktree/screen_map.json` — D 의 수작업 표와 같은 것).
  `SPECPILOT_SCREEN_MAP` 을 주면 화면 고르기·판정 요청에 `spec_screen` 으로 넣는다 (기본 꺼짐).
  표를 행마다 요구사항으로 나누면 "이 버튼은 삭제 팝업 안에 있다" 같은 화면 정보가 행에서 떨어지기 때문 (NOTICE-005-B).
  화면 이름만으로는 부족했다 (D 는 이미 넘기는데 3회 오답, 코드맵 2문항 실험 `exp_screenmap2` 도 오답: "팝업은 이 항목 범위가 아니다").
- **팝업 경로 규칙** (`verify.md` 4 단계, `select_screens.md`): 항목의 버튼·동작이 팝업 안에 있으면 팝업 경로도 항목의 일부,
  팝업 없이 다른 경로에서 바로 실행되면 부분구현. 팝업이면 띄우는 화면도 고른다.
  화면 이름과 함께: NOTICE-005-B 정답(2회), 팝업 관련 블라인드 6문항 6/6 (`exp_popup6`, $0.33). 블라인드를 본 뒤 만든 규칙이라 회귀 결과.
- **추출 때 screen 필드를 남긴다** (`schemas.Requirement.screen`, `RequirementDraft.screen`, `extract_requirements.md`, `normalizer`).
  슬라이드·페이지 제목, 화면 이름, 그림 글자를 보고 속한 화면을 적고, 팝업이면 "띄우는 화면 > 팝업 이름". 추가 호출 없음.
  판정·화면 고르기는 `screen` 필드가 있으면 그것을, 없으면 화면 이름 표를 쓴다. 예전 결과(`output/result.json`)는 screen 이 빈 값으로 읽혀 지금과 똑같이 동작.
- **`scripts/make_screen_map.py`**: screen 필드가 있는 추출 결과로 화면 이름 표를 만들고(화면 코드마다 가장 많은 값), 손으로 만든 표와 비교.
  새 추출로 만든 표를 예전 기준선에 `SPECPILOT_SCREEN_MAP` 으로 끼워 정답지 그대로 검증할 수 있다.

## 0.3.3 (2026-10-11) — 블라인드 세트 측정, 공통 레이아웃·CSS 를 판정 코드에

- **블라인드 정답지** `sample/thinktree/ground_truth_spring_blind.json` (20개, 10/11 동결, 유빈·상훈 라벨 합의, 19개 세트와 ID 안 겹침).
  `verify.md` 1회 (`output/exp_blind20`): **14/20**, $0.81, 근거 파일 적중 44/68. 틀린 6개 중 4개는 판정 앞 단계 문제였다:
  공통 헤더 조각의 로그아웃을 화면 고르기가 못 찾음(NOTICE-001-A, 화면 0개), 토글 방향이 CSS 에만 있음(NOTICE-002-5·004-4),
  다음 단계 화면 코드로 판정(LOGIN-003-2). 나머지는 판정 규칙(기준 7 없음 NOTICE-005-B, "모두 만족" 해석 LOGIN-004-3).
- **`verify.md` 4단계에 정답지 판정 기준 7 추가**: 요구된 결과 동작이 기획서와 다른 화면·경로로 일어나면(확인 팝업 없이 바로 실행 등) 부분구현.
  팝업·버튼 자체를 묻는 항목은 2단계(미구현 후보).
- **CSS 를 판정 코드에 넣음** (`codemap/styles.py` 신규, `config.CODE_EXTENSIONS` 에 `.css`·`.scss`). CSS 파일은 규칙(선택자 { ... }) 하나를
  노드 하나(kind=style)로 만들고, 화면 쪽 노드(템플릿·조각·React 컴포넌트·정적 JS)는 쓰는 클래스를 `classes` 에 기록한다.
  판정 때 고른 노드의 클래스가 선택자에 있는 규칙만, 적은 화면에서 쓰는 클래스부터 `SPECPILOT_STYLE_TOKEN_CAP`(기본 1500, 0 이면 끔) 안에서 붙인다.
  공지 등록 화면에 `.switch-ui::after`(체크 안 함 = 오른쪽) 규칙이 들어온다. 화면당 약 +1,150토큰 (Spring 공지 등록 4,265 → 5,441, React 로그인 2,322 → 3,475).
  Spring·React 모두 동작 (React 는 `className`, 템플릿 리터럴, `classList.add` 도 읽음).
- **공통 레이아웃 조각을 화면 고르기에 보여줌** (`navigator.shared_areas`, `select_screens.md`). 화면 2개 이상에 들어가는 조각·컴포넌트·가드를
  화면 목록 아래 "공통 영역" 으로 요약과 함께 나열한다. 화면 요약은 그 화면만의 내용을 쓰느라 헤더의 로그아웃 버튼을 빼먹어
  로그아웃 요구사항에 고를 화면이 없었다. 화면 목록 텍스트는 요구사항마다 같으므로 캐시는 그대로 탄다.
- **조각 안의 폼을 조각 노드에도 잇는다** (`spring_indexer`). 공통 헤더의 `POST /logout` 폼이 조각 파일 전체(화면이 아님)에만 붙어 있어
  헤더 조각을 골라도 로그아웃 처리(Security 설정)가 따라오지 않았다. 권한 규칙 연결도 조각에 같이 적용.
- **verify.md 시각 배치 규칙 분리** (상훈·유빈 의견 반영): 단순 위치·정렬·색상·크기는 CSS 가 보여도 제외, 기획서가 위치로 상태 의미를 정의하면
  CSS 상태 선택자로 판정, 확인 안 되면 관례로 채우지 않고 확인필요. 3 단계에 "실행 경로만 다른 것은 4 단계" 예외 명시, 4 단계 경로 문장은 유빈 최소안.
  39개 1회 (`exp_*_v033r`, 코드 선택은 직전 실행 캐시 그대로 → 판정 규칙만 바뀐 비교): 블라인드 16/20(토글 2개 구현 → 확인필요, 확신 오답 4 → 2),
  기존 19개 17 → 18/19. 토글이 불일치까지 못 간 이유는 CSS 상한 안에서 체크 상태 규칙만 들어가고 기본 상태 규칙(`left: 22px`)이 빠져서였다.
- **CSS 는 상태 규칙 묶음만** (`styles.pick_style_nodes`): 꾸미는 대상 클래스(선택자 마지막 클래스)로 묶어 기본 상태와 상태별 규칙을 함께 넣거나 함께 빼고,
  상태 선택자(`:checked`, `:disabled`, `.active`, `[aria-…]` 등)가 있는 묶음만 넣는다. 꾸밈 규칙은 판정 제외라 보여줄 이유가 없다.
  공지 등록·수정 토글 요구사항 판정 코드 9,900 → 9,071토큰, 토글 기본·체크 규칙이 짝으로 들어감 (LLM 없이 확인).
- 코드 지도 저장 파일이 바뀐다 (스타일 노드·classes). 요약은 파일 해시가 같으면 그대로 재사용하므로 추가 비용 없음.

## 0.3.2 (2026-10-08) — 진환 정답지·기준선 적용, 생성자 연결 버그 수정

- **진환 확정 정답지** `sample/thinktree/ground_truth_spring.json` (v1, 9/29 동결, 19개, 판정 기준 6개, 라벨 원칙) 로 교체.
  이전 제안본(`_v1_proposed`)과 117개용 사본(`_v1_117`) 삭제.
- **`output/result.json` 을 진환 기준선(요구사항 113개·체크리스트 212개)으로 교체.** 정답지 키가 이 파일의 ID 를 따른다.
  예전 117개 추출 결과는 삭제. `code_labels_*.json`, `ground_truth_react.json` 는 아직 옛 117개 ID 기준 (`output/exp_codemap17*`, `output/exp_jh19_verify2` 실험 결과는 이후 삭제).
- 측정 (진환 정답지 19개, `verify2` 예시 뺀 버전, `output/exp_jh19_verify2`): **14/19**, $0.81.
  틀린 5개: 진환 기준 중 verify2 에 없는 것 3개(금지 동작은 검사 코드가 없어도 불일치, 권한 가드 예외, 메시지 표시 경로),
  기준 우선순위 애매 1개(LOGIN-001-A), 코드 지도 버그 1개(NOTICE-001-1-4, 아래).
- **코드 지도: 객체 생성이 생성자까지 잇도록 수정** (`spring_indexer`, `java_parser`). `new X(...)` 가 X 의 필드(클래스 머리)만 잇고
  생성자는 잇지 않아, 생성자 안의 날짜 포맷(`yyyy.MM.dd`)을 판정자가 못 봤다. `X::new`, `X::from` 같은 메서드 참조도 이제 따라간다.
- **코드 지도: 권한 규칙 연결** (`spring_indexer._security_rules`). 화면 주소·폼 제출·JS 요청 주소가 Security 설정의 권한 제한 규칙
  (`requestMatchers(...)` + `hasRole`/`hasAnyRole`/`hasAuthority`/`access`/`denyAll`)의 경로 패턴(`*`, `**`, `{id}`)과 맞으면
  핸들러가 있어도 그 설정 메서드를 함께 잇는다. `HttpMethod.POST` 처럼 방식이 적힌 규칙은 그 방식만. `permitAll`·`authenticated` 는 잇지 않는다.
  NOTICE-001-1-3(삭제 제한) 판정 때 `/notices/*/delete` 관리자 규칙을 못 보던 문제 (진환 분석과 같은 원인).

- **코드 지도: 메서드 안의 변수로 부르는 코드도 따라감** (`java_parser._collect_locals`, `spring_indexer`). `Notice notice = ...; notice.increaseViewCount()` 처럼
  필드가 아닌 지역 변수·파라미터·for 변수의 타입을 기록해 그 클래스 메서드까지 잇는다 (`var x = new Foo()` 포함, 지역 변수가 필드보다 우선).
  NOTICE-001-1-5(조회수) 판정 때 `Notice.increaseViewCount` 를 못 보던 문제. 무료 재계산: Haiku 선택 기준 정답 근거 파일 포함 97% → 100%.
- **React: 화면의 가드와 라우터를 항상 판정 코드에 포함** (`navigator.screen_roots`). `<ProtectedRoute adminOnly>` 같은 가드 컴포넌트와
  그 화면의 `<Route>` 를 정의한 라우터(AppRouter). 권한 처리는 가드 안에, 어느 화면이 관리자 전용인지는 라우터 줄에 있다.
  가드·라우터는 그 파일만 넣고 더 따라가지 않는다 (`context.py`, role=guard). 따라가면 useAuth → AuthProvider → 로그인 API 처럼
  관계없는 코드가 붙었다 (회원가입 화면 +1,400토큰). React 화면 평균 판정 코드 3,417 → 3,895토큰.
- **Spring: 전역 예외 처리 연결** (`java_parser` 의 `@ExceptionHandler` 예외 타입, `spring_indexer`). `@ControllerAdvice` 의 처리 메서드를
  그 예외를 `throw new` 하는 메서드에 잇는다 (`Exception`·`RuntimeException` 처리기는 모든 예외에). 프레임워크가 던지는 예외
  (`MaxUploadSizeExceededException` 등)는 코드에 throw 가 없어 아직 못 잇는다. Spring 19개 평균 판정 코드 5,252 → 5,306토큰.
- **요약·화면 고르기 지시문의 샘플 예시를 일반 예시로 교체** (`summarize_components.md`, `summarize_screens.md`, `select_screens.md`).
  `validateSignup`, "공지사항 목록 조회", "목록에서는 삭제할 수 없다"(정답지 요구사항과 거의 같은 문장), "로그인 실패·중복 가입·파일 크기 제한" 처럼
  ThinkTree 에서 따온 예시가 이 샘플의 화면 고르기를 유리하게 만들 수 있어서.
- **요약 지시문·모델이 바뀌면 저장된 요약을 다시 만든다** (`build.summary_key`, `CodeMap.summary_key`). 예전에는 파일 해시만 보고 재사용해서
  지시문을 고쳐도 옛 요약이 쓰였다. 이번 교체로 다음 실행 때 요약을 한 번 새로 만든다 (Spring 샘플 약 $0.05).
- **요약을 바뀐 지시문으로 다시 만듦** (Spring 샘플, Haiku 3회 $0.052, 44초). 이때 Haiku 가 화면 요약 키를 `S1` 이 아니라 `[S1]` 로 돌려줘서
  화면 요약 11개가 전부 버려졌다 → **LLM 이 돌려준 키의 대괄호·공백·마침표를 지우고 맞춘다** (`navigator.clean_key`, 요약·화면/컴포넌트 고르기 모두).
- **판정 지시문을 이름으로 고르기** (`config.VERIFY_STAGE`): `prompts/verify*.md` 아무거나 `SPECPILOT_VERIFY_PROMPT=verify2` 처럼. 모델·설정은 verify 와 같다.
  진환 지시문 `verify_v2jh.md`, `verify_v3jh.md` 추가(원본 그대로). 이후 원본과 `verify_v3jh_gen` 은 삭제, `verify_v3jh_gen2` 는 `verify2.md` 로 이름 바꿈.
- **`prompts/verify_v3jh_gen.md` (신규)**: 진환 v3jh 의 규칙·우선순위는 그대로, ThinkTree 사례 예시만 일반 표현으로 바꾸고 코드 지도에 맞춰 보탬
  (권한 설정·예외 처리도 화면 흐름의 근거, 라이브러리 옵션은 값이 같을 때 구현, 기능이 없으면 있어야 할 자리를 근거로, 판정 대상 화면 파일에서 근거 고르기).
- **판정 요청에 `source_location`(기획서 위치)과 `candidate_screens`(코드를 가져온 화면 후보)를 넣음** (`verifier.verify_items(screens=)`, `runner`).
  진환 지시문은 `screen`(판정 대상 화면)을 전제로 하지만, 우리 화면은 Haiku 가 고른 것이라 못박지 않는다: 지난 실행에서 LOGIN-002-1(회원가입)의
  첫 번째 후보가 로그인 화면이었다(원문의 "로그인하기 위한 아이디"). 판정자가 후보 중에서 고르게 한다 (`verify_v3jh_gen` 이 그렇게 지시).
  다음 개선 후보: 기획서 화면 ID(요구사항 ID 앞부분)별로 묶어 코드 화면을 한 번만 고르기 — 그렇게 고른 화면은 못박아도 안전.
- 측정 (진환 정답지 19개, `verify_v3jh_gen`, `output/exp_jh19_v3jh_gen`): **17/19**, $0.99, 123초. verify2 대비 +3
  (LOGIN-001-A·NOTICE-001-1-2·004-7 판정 규칙, NOTICE-001-1-4 생성자 연결). 틀린 2개: NOTICE-001-1-3(정답이 기업 테스트 사양서에 기대는 애매한 항목,
  권한 설정은 보였음), NOTICE-001-1-5(기능 요구와 금지가 한 문장에 섞인 항목을 미구현 후보로 판정, 지난 실행에선 맞음).
- `verify_v3jh_gen.md` 에 규칙 2-1 추가: 항목 한 문장에 기능 요구와 금지·제한(~하지 않는다, 최대 ~까지만 등)이 함께 있으면 금지·제한부터 판단.
- **판정에도 지시문 프롬프트 캐시** (`STAGE_CONFIG["verify"].cache_system=True`, 판정 단계 `warm_first`). 지시문이 `verify.md` 의 2.5배(약 2,670토큰)로
  길어져서. 두 번째 판정 호출부터 지시문 부분이 입력 단가 10%. 결과는 그대로, 첫 판정 하나를 먼저 끝내므로 시간은 그만큼 늘어남.
- 무료 실험: 화면 고르기만 키워드(TF-IDF)로 바꾸면 정답 근거 파일 포함 1위 57~72%, 상위 3개 86~91%(코드 약 7,500토큰) vs Haiku 100%(약 5,300토큰).
  비슷한 화면(로그인/회원가입/비밀번호 찾기, 목록/상세/수정)을 구분 못 함 → 화면 고르기는 Haiku 유지, 키워드는 큰 프로젝트의 후보 줄이기 용도로만.
- **판정 지시문 기본값을 `verify`(prompts/verify.md, 팀 공용)로 되돌림.** `verify2` 는 `SPECPILOT_VERIFY_PROMPT=verify2` 로 고르는 실험용으로 남김.
- **`verify_v3jh_gen2` 를 `verify2.md` 로 이름 바꿈 (예전 `verify2.md` 는 삭제).** 진환 v3jh 기준을 0~5 판정 순서로 정리한 버전:
  금지·제한(~경우에만·~만 포함) 우선, 막는 코드가 없어 금지된 동작이 실제로 일어나면 불일치(기능 코드 자체가 없으면 미구현 후보),
  금지가 지켜져도 항목의 나머지 요구(메시지 표시 등)까지 확인. 측정 (19개, `output/exp_jh19_v3jh_gen2_order`·`_fix`): 둘 다 **17/19**, 약 $0.69,
  틀리는 항목은 실행마다 바뀜 (NOTICE-001-1-3 은 항상 오답). 마지막 문장(나머지 요구 확인)은 아직 실행 전. 기본값은 여전히 `verify`.
- **이 `verify2.md` 를 `verify.md` 로 바꿈 (팀 공용 기본 지시문 교체, 이전 `verify.md` 는 삭제 — git 에 커밋된 버전은 `git show HEAD:backend/prompts/verify.md`).** 이제 `prompts/` 의 판정 지시문은 `verify.md` 하나.
- 측정 (19개, 이 `verify.md`, `output/exp_jh19_verify_final`): **18/19**, $0.70, 103초. 틀린 것은 NOTICE-001-1-3 하나(원문 해석).
- **판정에 같은 기획서의 관련 요구사항을 참고로 넣음** (`verification/related.py`, `verify_items(related=)`, 요청의 `related_requirements`).
  원문에 "~할 수 없다 / ~될 수 없다 / ~불가" 금지문이 있으면, 같은 묶음(ID 첫 부분)에서 기능 이름에 그 동작이 들어간 요구사항을 최대 5개 붙인다.
  금지의 대상·화면을 해석하는 용도 (NOTICE-001-1-3 "프론트 화면에서 삭제할 수 없다" ↔ NOTICE-004-E 수정 화면 삭제 버튼, NOTICE-005 삭제 팝업·처리).
  `--only` 로 줄여도 기획서 전체에서 찾는다. 113개 중 3개에만 붙음(NOTICE-001-1-3, MYPAGE-001-3·4). `verify.md` 에 쓰는 법 두 줄 추가.
- 측정 (19개, 관련 요구사항 포함, `output/exp_jh19_verify_related`): **18/19**, $0.71. NOTICE-001-1-3 처음으로 정답(관련 요구사항을 근거로 "금지 대상은 일반 사용자").
  대신 LOGIN-001-A 오답(링크에 target=_blank 없음 → 불일치. OAuth 설정이 없어 진입점만 있는 경우인데 '새창' 세부를 비교함, 6회 중 2회).
- `verify.md` 2단계에 진입점/기능 경계 문장 추가: 항목이 표시 방식·세부만 다뤄도 링크·버튼이 가는 처리나 화면의 코드가 없으면 미구현 후보,
  있으면 3단계에서 세부 비교. 실행 전 (진환 verify.md 와 합친 뒤 2~3회 측정 예정).

## 0.3.1 (2026-10-06) — 판정 기준 verify2, 화면 기본 코드 보장, 117개 ID 정답지

- **첫 실측 (0.3.0, Spring 17개, `output/exp_codemap17`)**: $0.69, 110초. LLM 이 고른 코드의 정답 코드 recall 93% (상한 99%).
  판정 정확도 10/17 (아래 정답지 기준). 틀린 7개 중 6개는 코드는 다 보여줬는데 판정 기준이 다른 것
  (미구현 후보↔부분구현↔불일치, 메시지 화면 표시 경로, 원문에 없는 체크리스트 항목), 1개(NOTICE-001-1-2)는 코드 선택 실수.
- **`prompts/verify2.md` (신규, 기본)**: `verify.md` 에 정답지 `_판정_기준`(팀 판정 기준 5개)을 그대로 넣은 판정 지시문.
  불일치 우선, 금지 동작은 불일치, 일부만 구현이면 부분구현, 화면 요소만 있고 기능·설정이 없으면 미구현 후보, 시각 배치 제외.
  처음 버전에는 0.3.0 오답 사례(Google 로그인, 버튼 활성화 조건, 메시지 화면 출력, 표시건수 등)를 예시로 넣었으나,
  정답지에 맞춰 점수를 올리는 것이 되어 2026-10-07 에 뺐다. 그 버전으로 잰 15/17 은 같은 문제로 규칙을 만들고 채점한 것이라 부풀려졌을 수 있다.
  `config.VERIFY_STAGE` (`SPECPILOT_VERIFY_PROMPT=verify` 로 이전 지시문). 사용량 단계 이름도 `verify2`.
- **화면 기본 코드 보장** (`navigator.screen_roots`): 고른 화면의 템플릿·페이지와 (Spring) 그 화면을 여는 GET 핸들러는 컴포넌트 선택에서 빠져도 넣는다.
  0.3.0 실측에서 상세 화면을 골랐는데 컴포넌트 단계가 상세 화면 코드를 하나도 안 골라 조회수 +1 코드를 못 봤다.
  지난 실행의 선택에 적용해 보면 (LLM 없음) recall 93% → 99%, 보여주는 코드 평균 3,700 → 5,400 토큰 (17개 기준 약 +$0.06).
- **`sample/thinktree/ground_truth_spring_v1_117.json` (신규)**: VER05 제안본 라벨을 로컬 117개 추출 ID 로 옮김 (17개 모두 채점 가능).
  NOTICE-001-1-1 만 로컬 원문 범위가 달라 불일치로 조정(사람 확인 필요). `run_pipeline.py`·`score_run.py` 기본 정답.
  옛 `ground_truth_spring.json` 삭제 (제안본으로 대체).
- `eval_codemap.py --result` 의 토큰 계산 버그 수정 (빈 줄로 세던 것을 실제 코드로).

## 0.3.0 (2026-10-06) — 코드 선택을 키워드 검색에서 계층형 코드 지도로 교체

- **MVP_VER05(0.2.6~0.2.8) 위에 올림.** VER05 의 1단계 비용 절감(지시문 캐시·응답 재사용·`--batch`), `--only` 정확 일치, 판정 실패 격리, `--load`, `eval_stage1.py`·`score_run.py` 는 그대로 가져왔다. 0.2.7~0.2.8 의 키워드 검색 개선과 `eval_retrieval.py` 는 아래 교체로 대체되어 버렸다. 응답 재사용은 새 단계(코드 요약·화면/컴포넌트 선택)에도 켰다.
- **키워드 검색 삭제**: `code/retriever.py`·`code/chunker.py`·`code/synonyms.py`, `verifier.select_code_for_requirement`,
  config 의 `VERIFY_CODE_TOKEN_BUDGET`·`AUTO_SCREEN_SCOPE`·`SCREEN_PATH_KEYWORDS`·`SHARED_PATH_PARTS`·`USE_SYNONYMS`.
  `CodeChunk`·`estimate_tokens` 는 `code/chunk.py` 로 옮김.
- **`specpilot/codemap/` (신규)**
  - 1단계 인덱싱: tree-sitter 로 React(`js_parser`, react-router·Next.js·pages 폴더 감지)와 Spring MVC(`java_parser`·`template_parser`)를 읽어
    라우트 → 화면 → 컴포넌트 → 의존(API·서버 라우트·서비스·레포지토리·DTO·설정) 트리를 만든다 (`indexer`·`spring_indexer`·`build`).
    청킹은 줄 수가 아니라 컴포넌트·함수·템플릿 경계. 그 밖의 프로젝트는 `UnsupportedProjectError`.
  - 요약(`summarizer`): 화면에 속한 컴포넌트만 저렴한 모델로 한국어 요약 + 화면 요약. 파일 해시가 같으면 `output/codemap/` 저장본의 요약 재사용.
  - 2단계 선택(`navigator`): 요구사항마다 화면 → 컴포넌트를 저렴한 모델이 고른다. 화면 목록은 캐시. 고른 것과 이유는 `code_selection` 에 저장.
    화면 선택은 `ScreenSelector` 로 바꿔 끼울 수 있다 (나중에 임베딩).
  - 3단계 맥락 확장(`context`): 고른 컴포넌트 원문 + 의존 `CONTEXT_DEP_DEPTH`(기본 2) 단계. 같은 파일·훅→Provider·화면→서버 핸들러는 깊이를 세지 않음.
    `CONTEXT_TOKEN_CAP` 을 넘으면 깊은 의존부터 시그니처·요약으로 줄인다. Spring 설정 파일(application.yml)은 항상 함께.
- 모델 분리: `CHEAP_MODEL`(기본 claude-haiku-4-5) = 요약·선택, `DEFAULT_MODEL` = 판정.
- 사용량: `UsageRecord.requirement_id`, `usage.summary()["by_requirement"]` (요구사항별·단계별 토큰). DB `llm_calls.requirement_id`, `requirements.code_selection` 컬럼 추가.
- `scripts/eval_codemap.py` (신규, LLM 호출 없음): 정답 코드 위치 라벨 대비 recall. `--result` 로 실제 판정의 선택 품질.
  `sample/thinktree/code_labels_react.json`·`code_labels_spring.json` (신규, Claude 초안, 사람 확인 전).
- 측정 (LLM 호출 없이 코드 선택만, 정답 화면을 골랐다고 가정한 상한, 요구사항 17개씩):

  | 대상 | 방식 | 정답 코드 recall | 놓친 정답 구간 | 요구사항당 코드 토큰 |
  |---|---|---|---|---|
  | React | 키워드 (0.2.5) | 83% | 4 | 5,790 |
  | React | 코드 지도, 의존 2단계 | 97% | 1 | 약 4,000 |
  | Spring | 키워드 (0.2.5) | 80% | 6 | 5,882 |
  | Spring | 코드 지도 | 99% | 0 | 약 3,900 |

  실제 LLM 화면 선택을 넣은 판정 정확도는 아직 측정 전 (비용 발생).
- 샘플·테스트: Python 샘플(`sample/app`, `sample/spec.md`, `sample/ground_truth.json`) 삭제. 실행 기본값과 파이프라인 테스트는
  ThinkTree 데이터(`data/thinktree/projects/*`, `output/result.json`)를 쓴다. 없으면 테스트는 건너뛴다.
- 정리: `output/` 의 키워드 방식 실험 결과(react_before·after·scope·scope_syn·v024·subset, *.log)와 중복 JSON 삭제.

## 0.2.8 (2026-10-06) — 코드 검색 확장 (mvp_ver04_chunk_exp 일부 병합)

`mvp_ver04_chunk_exp` 브랜치(retriever.py 하나, MVP_VER04 와 공통 조상 없음)에서 함수만 옮겼다.

- **is* 호출도 따라감** (`expand_by_calls`): `PasswordValidator.isValid` 같은 검증 호출의 선언 조각을 가져온다.
- **HTML -> JS** (`expand_file_references`, 신규): 고른 템플릿이 `<script src>`/`th:src` 로 불러오는 JS 조각을 추가 (최대 4개). 브랜치는 JS 파일 앞부분부터 넣었는데, **검색 점수 높은 조각부터** 넣도록 바꿨다. `src="x.js?v=2"` 처럼 쿼리가 붙으면 못 찾던 정규식도 고침. 끄기: `select_chunks(expand_file_refs=False)`.
- 옮기지 않음: 상수 정의 추가(`expand_constant_context`). 같은 파일 상수는 이미 header 조각으로 들어가 재현율 변화 0, `NAME ==` 비교문도 정의로 잡는 버그.
- 측정 (Spring, run1 체크리스트 고정, 정답 제안본 14개):

  | 실행 | 검색 재현율 (LLM 없음) | 판정 정확도 | 근거 파일 적중 | 비용 |
  |---|---|---|---|---|
  | A 옛 검색, 예산 6,000 | 27/35 | 8/14 | 47/62 | $0.47 |
  | B 새 검색, 예산 4,000 | 29/35 | 6/14 | 45/60 | $0.40 |
  | C 새 검색, 예산 6,000 | 29/35 | 8/14 | 51/67 | $0.49 |

  - 새 검색은 판정 정확도를 떨어뜨리지 않음 (A=C). **예산 4,000 은 정확도 −2 라 채택 안 함**, 비용도 −15% 에 그침 (출력·thinking 은 그대로).
  - 판정이 실행마다 흔들림: A 와 C 는 맞힌 개수는 같지만 틀린 항목이 2개씩 다르다. 14개 1회 비교로는 ±2 차이를 구분하기 어렵다.
  - 세 실행 모두 틀린 4개(LOGIN-001-2, LOGIN-001-A, NOTICE-001-1-2, NOTICE-002-7-2)는 검색이 아니라 판정 기준 문제(미구현 후보 vs 불일치, 메시지 화면 표시 경로). specpilot_v2.patch 의 verify_v2 규칙이 바로 이것을 다룬다 -> 다음 정확도 개선 후보.

## 0.2.7 (2026-10-06) — specpilot_v2.patch 일부 병합

패치(2026-09-23, 9-22 코드 기준)에서 돈이 새는 버그 수정과 측정 도구만 옮겼다. 판정 결과를 바꾸는 검색·프롬프트 변경은 정답 확인 후 별도로.

- **`--only` 접두사 정확히** (`runner.py`): `LOGIN-002-1` 이 `LOGIN-002-10` 까지 고르던 버그. 이제 같거나 뒤가 `-` 인 것만. 일치하는 게 없는 값은 경고.
- **판정 실패가 실행 전체를 취소하지 않게** (`verifier.verify_items`): 묶음 하나가 잘림·스키마 불일치·API 오류로 실패하면 그 항목들만 `확인필요`(이유 `[LLM 오류 -> 확인필요] ...`). 패치는 항목별 판정(verify_item) 기준이라 묶음 판정에 맞게 다시 짰다.
- **API 오류를 `LLMError` 로** (`client.py`), **잘린 호출의 사용량을 `LLMTruncatedError.usage` 에 실어** 비용 집계에 넣는다.
- **`run_pipeline.py --load <폴더>`**: 앞 단계 결과를 읽을 곳을 고정 (실험 입력 고정).
- **`scripts/score_run.py`** (그대로): 판정 정확도 + 근거 파일 적중률. **`scripts/eval_retrieval.py`** (수정): LLM 없이 검색 재현율. 판정과 똑같이 `select_code_for_requirement`(화면별 범위 포함)로 검색하도록 고침. `select_code_for_requirement` 에 `max_chunks` 인자 추가 (기본 12, 동작 같음).
- **`sample/thinktree/ground_truth_spring_v1_proposed.json`** (그대로): Spring 판정 정답 제안본(진환 확정 전) + 요구사항별 근거 파일. 위 두 스크립트의 기본 정답. 기존 `ground_truth_spring.json` 은 그대로 둠. run1(요구사항 113개)과 키 2개가 다름: `LOGIN-002-2`(run1 은 `-2-1~3`), `NOTICE-001-1-5`(run1 은 `-1-1~4`).
- 첫 측정 (Spring, run1 체크리스트, 비용 0): 예산 6,000 재현율 27/35 (77%), 4,000 도 27/35 이지만 빠지는 파일이 다름.
- 옮기지 않은 것과 이유: 코드 예산 20,000·조각 24 권장(판정 비용 약 3배), 토큰 계산 v2(0.2.5 에서 접두사를 줄여 불필요), verify max_tokens 8192(지금 16384), verify_v2.md·screen_map(옛 코드 형식·항목 1개용이라 그대로 쓰면 근거 인용이 틀릴 수 있음 → 규칙만 verify.md 로 옮기는 작업은 정답 확인과 함께), 검색 v2(가짜 심볼 제외·is* 호출 확장 → eval_retrieval 로 확인 후), HTML 통째 조각.

## 0.2.6 (2026-10-06) — 1단계(추출·체크리스트) 비용 줄이기

LLM 에 보내는 지시문·데이터는 그대로다. 아래 1~3은 같은 요청을 더 싸게 보내는 방법만 바꿨다.

1. **system 프롬프트 캐시** (`config.StageConfig.cache_system`, `llm/client.py`): 추출·체크리스트의 지시문+출력 스키마에 `cache_control`. 예전엔 체크리스트를 요구사항마다 부르면서 같은 지시문을 매번 정가로 보냈다. count_tokens 로 잰 고정 입력: 추출 4,481 토큰/호출, 체크리스트 2,487 토큰/호출 (Sonnet 5 캐시 최소 1,024 이상이라 캐시됨). 두 번째 호출부터 이 부분은 입력 단가의 10%.
   - 캐시는 첫 응답이 나와야 읽을 수 있어서, 병렬 실행은 **첫 호출 하나를 먼저 끝낸 뒤** 나머지를 보낸다 (`runner._map_requirements(warm_first=True)`, `extractor`). 체크리스트 단계 시간이 호출 1번만큼 늘어난다.
   - 판정·테스트 단계는 그대로 (`cache_system=False`).
2. **응답 재사용** (`llm/result_cache.py`, `StageConfig.reuse_results`): 요청 전체(모델·설정·지시문·스키마·데이터)의 sha256 이 같으면 API 를 부르지 않고 `data/llm_cache/` 의 응답을 쓴다. `--stages checklist,verify` 처럼 앞 단계를 다시 돌릴 때 비용 0, 결과도 같아서 판정 실험이 체크리스트 흔들림에 영향받지 않는다. 끄기: `SPECPILOT_RESULT_CACHE=0`. 판정은 흔들림 측정 실험이 있어 재사용하지 않는다.
   - `usage.summary()` 에 `reused`(재사용 수), 단계별 `batch_calls`, `cache_write_tokens` 추가. `calls` 는 실제 API 호출 수만 센다. 재사용한 호출은 DB `llm_calls` 에 남기지 않는다.
3. **Batch API** (`client.call_llm_batch`, `run_pipeline.py --batch`): 추출·체크리스트 요청을 Message Batches API 로 한 번에 보낸다. 토큰 단가 50% (프롬프트 캐시 할인과 같이 적용). 결과가 몇 분~최대 24시간 뒤에 오므로 CLI 전용, 화면 API 는 그대로. 배치 안에서 실패·만료·스키마 불일치가 난 요청은 일반 호출로 다시 부른다.
4. **1단계 정답·측정 스크립트** (`sample/thinktree/ground_truth_stage1.json`, `scripts/eval_stage1.py`): spec_v0_2.pptx 기준 정답 항목 51개 (기준값·오류 메시지·이동 화면 ID). 요구사항 필드와 체크리스트에 그 값이 다 들어갔는지 본다. `--compare` 로 이전 실행 대비 사라진 요구사항·값도 본다. **정답은 Claude 초안, 사람 확인 전.**
   - 출력 형식·프롬프트·모델을 바꾸는 비용 절감은 이 스크립트로 전후를 비교한 뒤에만 넣는다.
- 검토 후 보류: `original_text` 를 모델이 베껴 쓰는 대신 줄 범위만 받는 안. spec_v0_2.pptx 는 표 한 행(한 줄)에 요구사항이 여러 개라(예: NOTICE-001 1행 한 줄에 10개 이상) 줄 단위 원문이 지금의 문장 단위 원문보다 부정확해지고, 체크리스트가 옆 요구사항 내용까지 가져갈 위험이 있다.
- 실제 API 로 비용·정확도는 아직 안 쟀다 (가짜 LLM 테스트 61개 통과).

## 0.2.5 (2026-09-28) — 판정 입력 토큰 줄이기

- **코드 블록 형식** (`code/formatting.py`, `prompts/verify.md`): 파일 경로는 조각 제목(`### 파일: 경로`)에 한 번만, 각 줄에는 줄번호만 (`79 | 코드`). 예전엔 줄마다 `경로:줄번호 | ` 를 붙여 절반 이상이 접두사였다. React 17개 기준 코드 블록 글자 수 597k → 296k (−50%). 보여주는 코드 조각은 0.2.4 D 실행과 동일 (검색·예산 계산은 그대로).
- **캐시는 호출이 2번 이상일 때만** (`verifier.verify_items`): 요구사항 하나의 항목이 `VERIFY_BATCH_SIZE` 이하면 호출이 1번이라 캐시 저장(1.25배)만 하고 재사용이 없었다. 이제 그 경우 캐시 표시를 하지 않는다. 판정 내용에는 영향 없음.
- 측정 (React 17개, 콜드 캐시): 정답 일치 15/17 (D 16/17), 비용 $0.57 (C 콜드 $1.05 대비 −45%, 0.2.0 A $1.24 대비 −54%), 입력 약 19.8만 토큰(C 약 34만), 68초, 근거 검증 실패 0건.
  D 와 다른 1건(NOTICE-001-2-1)은 A~E 다섯 번 실행에서 판정이 4가지로 바뀐 불안정 항목이라 형식 변경 탓으로 보지 않음. 확인필요 항목 4 → 3.

## 0.2.4 (2026-09-28) — 한국어→코드 단어 사전, React 정답·측정

- `code/synonyms.py` (신규): 기획서 단어(포커스 아웃, 문자가림, 새 창, 표시건수 ...)를 코드 단어(blur, password, window/open, pagesize ...)로 이어 주는 사전. `build_query` 가 가중치 1 로 한 번씩 더한다. 끄기: `SPECPILOT_SYNONYMS=0`.
- 임베딩은 보류: Anthropic 에 임베딩 API 가 없어 다른 제공사 키 또는 로컬 모델이 필요 (결정 기록의 '상용 API = Claude' 와 충돌).
- `sample/thinktree/ground_truth_react.json` (신규): React 코드 요구사항 17개 정답 초안 (Claude 작성, 사람 확인 전).
- 측정 (React, 요구사항 17개, `--only`):

  | 실행 | 정답 일치 | 호출 | 비용(캐시 상태) | 시간 |
  |---|---|---|---|---|
  | A 항목별 (0.2.0) | 15/17 | 44 | $1.24 (콜드) | 미측정 |
  | B +묶기 | 15/17 | 17 | $0.29 (A 의 캐시 재사용) | 미측정 |
  | C +묶기+화면범위 (사전 끔) | 13/17 | 17 | $1.05 (콜드) | 71s |
  | D +묶기+화면범위+사전 | 16/17 | 17 | $0.36 (C 의 캐시 일부 재사용) | 66s |

- **주의: B·D 비용은 직전 실행의 프롬프트 캐시를 읽어 싸게 나온 것.** 콜드 기준 묶기 효과는 A $1.24 → C $1.05 (약 −15%).
- 발견: 코드 블록의 절반 이상(예: 37k 자 중 21k 자)이 줄마다 붙는 `파일경로:줄번호 | ` 접두사. 호출 1번 입력이 예산(6,000토큰)의 약 3배. 다음 개선 후보.

## 0.2.3 (2026-09-28) — 화면별 코드 범위 자동 지정

- 판정 전 코드 검색을 **요구사항 화면(ID 앞부분: LOGIN, NOTICE, MYPAGE ...) 파일 + 공통 파일** 안에서만 한다 (`code/retriever.py` `screen_scope`). 다른 화면 전용 파일(로그인 판정 때 `MyPage.jsx` 등)이 섞여 오판하는 것을 막기 위함.
- 화면↔경로 단어 표는 `config.SCREEN_PATH_KEYWORDS`, 항상 남기는 공통 폴더는 `config.SHARED_PATH_PARTS` (middleware, contexts, config, security, common, util, guards, layout ...). 표에 없는 화면은 ID 앞부분(소문자)을 경로 단어로 쓴다.
- 범위 안에서 하나도 안 걸리면 전체에서 다시 찾는다. 호출 관계 확장은 범위와 상관없이 전체에서 찾는다.
- 끄기: 환경변수 `SPECPILOT_AUTO_SCREEN_SCOPE=0` (비교 실험용).
- React 샘플 17개 요구사항 기준(LLM 호출 없이 검색만 비교): AI 에 보여주는 코드 중 다른 화면 파일 9건 → 0건, 코드 분량은 거의 같음(78.6k → 78.2k 토큰, 빈 자리를 같은 화면 코드로 채움).
- **정확도 확인 필요**: 실제 판정으로 `--truth` 비교 전.

## 0.2.2 (2026-09-27) — 판정 호출 묶기

- **판정(verify)을 항목마다 1번 → 요구사항마다 1번으로** (`verification/verifier.py` `verify_items`). 같은 코드 블록(~6,000토큰)을 항목 수만큼 다시 보내던 것을 없앴다. 샘플 기준 전체 호출 29 → 22번.
- 한 번에 묶는 항목 수는 `config.VERIFY_BATCH_SIZE` (기본 8, 환경변수 `SPECPILOT_VERIFY_BATCH_SIZE`). 너무 많이 묶으면 항목별로 덜 꼼꼼해질 수 있어 상한을 둠. `1` 로 두면 예전과 같은 항목별 호출.
- LLM 이 빠뜨린 항목은 `확인필요` 로 채우고, 모르는 ID 는 버린다. 근거 검증(grounding)은 항목별로 그대로.
- `schemas.py`: 응답 형식 `VerificationList` 추가 (Verification 자체는 그대로).
- `verify` max_tokens 4,096 → 16,384 (여러 항목 답변 + thinking).
- `prompts/verify.md`: 항목마다 판정 하나씩, 받은 순서대로, 서로 섞지 말 것.
- **정확도 확인 필요**: 실제 API 로 `--truth` 를 돌려 이전(항목별)과 비교할 것. 떨어지면 `SPECPILOT_VERIFY_BATCH_SIZE` 를 줄이거나 1 로.

## 0.2.0 (2026-09-18) — 유빈 1단계 개선 병합

### 유빈이 추가한 것 (그대로 반영)
- `schemas.py`: Requirement 에 업무규칙(business_rules)·예외(exception_cases)·유형(requirement_type)·원문 언어/번역·출처(source_document, source_location)·불확실성(uncertainty)·관계(relations)·검증 경고 필드 추가. `AtomicRequirement` 클래스 추가.
- `requirements/normalizer.py` (신규): 공백·줄바꿈·ID 정리, 중복 ID 는 -2, -3.
- `requirements/extractor.py`: 엑셀 시트/워드 표 단위 분할, 너무 긴 슬라이드 재분할, 빈 문서·0건 추출 시 명확한 에러, 파일명(source_document) 전달.
- `requirements/checklist.py`: 체크리스트 ID 를 코드에서 결정, 품질 검사(0개·중복).
- `documents/parsers.py`: 표 행 번호를 텍스트에 남겨 출처 추적, 스캔 PDF 처럼 텍스트가 없으면 에러.
- `export/json_exporter.py` (신규): requirements.json / checklist.json 저장.
- `api/main.py`: `POST /analyze/requirements` — 코드 없이 기획서만 올려 1단계만 실행.
- `scripts/run_pipeline.py --stage1`.
- 프롬프트 두 개 보강, 테스트 16개 추가 (총 36개).

### 병합하면서 고친 것 (이유와 함께)
1. **체크리스트 품질 문제로 전체 실행이 죽지 않게** (`checklist.py`): 항목 0개면 요구사항 자체를 항목 1개로 대체, 중복은 제거하고 `validation_warnings` 에 기록. 예전 동작(예외 발생)은 `strict=True` 로 유지. 병렬 실행 중 요구사항 하나가 전체 140개 실행을 중단시키면 안 되기 때문.
2. **LLM 출력 길이 억제** (`prompts/extract_requirements.md`, `normalizer.py`, `config.py`, `extractor.py`): 필드가 늘어 출력이 2~3배 길어질 수 있어 잘림(max_tokens) 위험이 다시 생김. 원문이 한국어면 `translated_text` 는 빈 값으로 두고 서버가 채움, `atomic_requirements` 는 당분간 항상 빈 배열(세부 분해는 체크리스트 단계가 담당), 조각 크기 6,000→4,000자, 추출 max_tokens 16,384→32,768.
3. **enum 대소문자 방어** (`schemas.py`): `requirement_type`, `original_language` 는 소문자로, `uncertainty.status` 는 대문자로 자동 정규화. 구조화 출력이 enum 대소문자를 완전히 보장하지 않음.
4. **DB 에 새 필드 보존** (`db/models.py`, `db/repository.py`): `requirements.extra` JSON 컬럼에 확장 필드 저장/복원. 기존 DB 파일은 컬럼이 없어 에러가 나므로 `backend/specpilot.db` 를 지우고 다시 만들 것.
5. 이중 정규화 제거 (`runner.py`): extractor 가 이미 정규화하므로 runner 에서 한 번 더 하던 것을 제거.
6. 리포트 표: ID 열 폭 확대, 판정을 안 돌린 요구사항은 `확인필요` 대신 `-`.

### 논의 필요 (다음 회의)
- `AtomicRequirement` 와 `ChecklistItem` 이 같은 역할(요구사항 세부 분해)이라 둘 중 하나로 정리 필요. 현재는 체크리스트가 3단계 판정 단위이므로 atomic 은 비워 둠.
- 표 행 번호 접두사(`[표 행 3]`)가 LLM 입력 토큰을 늘림. 출처 추적 가치가 비용을 넘는지 기업 기획서로 측정해서 결정.
- `POST /analyze/requirements` 결과는 DB 에 저장되지 않음(파일만). 화면에서 쓰려면 프로젝트 API 와 통합 필요.

## 0.1.x (2026-09-08 ~ 09-15)
- 4단계 파이프라인, 근거 검증, DB/API/엑셀, 병렬 실행, pptx 파서, 애노테이션 청킹, 슬라이드 단위 추출.
