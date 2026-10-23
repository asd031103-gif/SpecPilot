// codemap 노드 role (specpilot/codemap/indexer.py · spring_indexer.py)
export const ROLE_LABEL = {
  page: "화면",
  component: "컴포넌트",
  guard: "가드",
  layout: "레이아웃",
  hook: "훅",
  api: "API 호출",
  store: "상태",
  util: "유틸",
  server_route: "서버 라우트",
  server_logic: "서버 로직",
  controller: "컨트롤러",
  service: "서비스",
  repository: "레포지토리",
  dto: "DTO",
  domain: "도메인",
  config: "설정",
  style: "CSS",
  header: "파일 상단",
};
const ROLE_ORDER = Object.keys(ROLE_LABEL);
export const roleLabel = (role) => ROLE_LABEL[role] ?? role;
export const roleRank = (role) => (ROLE_ORDER.includes(role) ? ROLE_ORDER.indexOf(role) : ROLE_ORDER.length);

// 의존 코드가 붙은 이유 (codemap/context.py 의 ContextItem.reason)
export const REASON_LABEL = {
  dep: "의존",
  same_file: "같은 파일",
  provider: "Provider",
  server: "서버 연결",
  style: "CSS",
};
export const SERVER_ROLES = new Set(["server_route", "server_logic", "controller", "service", "repository", "dto", "domain", "config"]);
