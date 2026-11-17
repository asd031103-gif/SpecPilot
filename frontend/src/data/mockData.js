// 프로젝트 상태 (Python 파이프라인의 project.status)
export const PROJECT_STATUS_LABEL = {
  created: "업로드됨",
  running: "분석 중",
  done: "완료",
  error: "오류",
};

export const PROJECT_STATUS_TONE = {
  created: "todo",
  running: "progress",
  done: "done",
  error: "missing",
};

// 요구사항/체크리스트 구현 판정 (Python schemas.Status)
export const VERIFICATION_STATUS_TONE = {
  "구현": "done",
  "부분구현": "partial",
  "불일치": "missing",
  "미구현 후보": "missing",
  "확인필요": "partial",
  "미판정": "idle",
};

// group: steps = 분석 순서 (번호·✓ 로 보여 준다), more = 필요할 때 쓰는 탭 (한 줄 설명을 붙인다)
export const SIDE_NAV = [
  { key: "dashboard", label: "대시보드", icon: "LayoutGrid" },
  { key: "requirements", label: "요구사항 분석", icon: "FileText", group: "steps", step: 1 },
  { key: "results", label: "검증 결과", icon: "CheckCircle2", group: "steps", step: 2 },
  { key: "tests", label: "테스트 케이스", icon: "ClipboardList", group: "steps", step: 3 },
  { key: "code", label: "코드 지도", icon: "Code2", group: "more", desc: "AI 없이 코드 구조 보기" },
  { key: "review", label: "코드 수정", icon: "FileCode2", group: "more", desc: "코드 위에서 고치고 다시 판정" },
];
export const NAV_GROUP_LABEL = { steps: "분석 순서", more: "더 보기" };
