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

export const SIDE_NAV = [
  { key: "dashboard", label: "대시보드", icon: "LayoutGrid" },
  { key: "requirements", label: "요구사항 분석", icon: "FileText" },
  { key: "code", label: "코드 분석", icon: "Code2" },
  { key: "results", label: "검증 결과", icon: "CheckCircle2" },
  { key: "review", label: "코드 검토", icon: "FileCode2" },
  { key: "tests", label: "테스트 케이스", icon: "ClipboardList" },
];
