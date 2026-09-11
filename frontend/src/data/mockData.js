export const PROJECTS = [
  {
    id: "board",
    name: "게시판 서비스",
    stack: "Spring Boot · Java",
    lastAnalysis: "2026-09-08",
    requirements: 22,
    files: 184,
    rate: 68,
    status: "진행 중",
    statusTone: "progress",
  },
  {
    id: "frontend",
    name: "SpecPilot 프론트엔드",
    stack: "React · TypeScript",
    lastAnalysis: "2026-09-05",
    requirements: 14,
    files: 96,
    rate: 100,
    status: "완료",
    statusTone: "done",
  },
  {
    id: "payment",
    name: "결제 API",
    stack: "FastAPI · Python",
    lastAnalysis: "2026-08-29",
    requirements: 10,
    files: 52,
    rate: 20,
    status: "분석 필요",
    statusTone: "todo",
  },
];

export const STACKS = [
  "Spring Boot",
  "React",
  "FastAPI",
  "Django",
  "Express",
  "Next.js",
];

export const RECENT_RESULTS = [
  { name: "회원 로그인", status: "구현됨", tone: "done" },
  { name: "회원가입 및 이메일 인증", status: "구현됨", tone: "done" },
  { name: "게시글 작성 및 첨부파일", status: "부분 구현", tone: "partial" },
  { name: "게시글 삭제 권한 확인", status: "미구현", tone: "missing" },
];

export const SIDE_NAV = [
  { key: "dashboard", label: "대시보드", icon: "LayoutGrid" },
  { key: "requirements", label: "요구사항 분석", icon: "FileText" },
  { key: "code", label: "코드 분석", icon: "Code2" },
  { key: "pilot", label: "AI Pilot", icon: "Sparkles" },
  { key: "results", label: "검증 결과", icon: "CheckCircle2" },
  { key: "tests", label: "테스트 케이스", icon: "ClipboardList" },
];
