// "어느 쪽 요구사항인지" (로그인, 공지사항 …) 를 붙인다. 기획서마다 ID 규칙이 달라도 설정 없이 동작하게:
//  - 화면 ID 가 있는 기획서 (LOGIN-001-2, NOTICE-002 …): ID 앞부분으로 묶고, 이름은 그 요구사항들의 화면 이름에서 뽑는다
//  - 화면 ID 가 없는 기획서 (REQ-001, REQ-002 … 앞부분이 하나뿐): 기획서 화면 이름의 첫 단어로 묶는다
//  - 화면 이름도 없거나 너무 잘게 나뉘면 영역을 붙이지 않는다
const collator = new Intl.Collator("ko", { numeric: true });
const MAX_AREAS = 12;

// LOGIN-001-2 → LOGIN
const idPrefix = (req) => req.id.split("-")[0];

// 기획서에서 뽑은 화면 이름. "공지사항 수정 > 삭제 팝업" 처럼 팝업이 붙어 있으면 그대로 둔다
export const specScreenOf = (req) => (req.screen ?? "").trim();

// "로그인(이메일)" → "로그인", "공지사항 수정 > 삭제 팝업" → "공지사항 수정"
const baseScreen = (req) => specScreenOf(req).split(">")[0].replace(/\(.*?\)/g, "").trim();
const firstWord = (text) => text.split(/\s+/)[0] ?? "";

const NO_AREAS = { keyOf: () => "", labels: {} };

// { keyOf(req) → 영역 키 ("" 이면 영역 없음), labels: { 키: 보여 줄 이름 } }
export function buildAreas(requirements) {
  const prefixes = new Set(requirements.map(idPrefix));

  let areas;
  if (prefixes.size >= 2) {
    // 화면 이름들이 같은 첫 단어로 시작하면 그 단어(공지사항 목록·수정·상세 → 공지사항),
    // 아니면 가장 앞 번호 요구사항의 화면 이름(로그인(이메일)·회원가입·비밀번호 찾기 → 로그인)
    const labels = {};
    for (const key of prefixes) {
      const screens = requirements
        .filter((r) => idPrefix(r) === key)
        .sort((a, b) => collator.compare(a.id, b.id))
        .map(baseScreen)
        .filter(Boolean);
      const words = new Set(screens.map(firstWord));
      labels[key] = words.size === 1 ? [...words][0] : screens[0] || key;
    }
    areas = { keyOf: idPrefix, labels };
  } else {
    const keyOf = (req) => firstWord(baseScreen(req));
    const keys = new Set(requirements.map(keyOf).filter(Boolean));
    areas = { keyOf, labels: Object.fromEntries([...keys].map((k) => [k, k])) };
  }

  const count = Object.keys(areas.labels).length;
  return count >= 2 && count <= MAX_AREAS ? areas : NO_AREAS;
}

// 판정 이유 앞의 "[판정 대상 화면: notice/detail (/notices/{id})]" 는 영역·화면 이름이 따로 보이므로 화면에서는 떼고 보여 준다
// (저장된 판정·엑셀에는 그대로 남는다)
export const verdictReasonText = (reason) => (reason ?? "").replace(/^\[[^\]]*\]\s*/, "");
