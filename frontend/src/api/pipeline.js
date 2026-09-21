// Mock AI pipeline for the requirement-extraction / code-comparison / test-generation
// steps. The backend doesn't implement these yet, so each function just waits and
// returns canned data shaped like the real response will be. When the real
// endpoints exist, swap the body of each function for a `fetch` call — keep the
// same function signature and return shape so callers don't need to change.

/**
 * @typedef {Object} Requirement
 * @property {string} id
 * @property {string} text
 * @property {boolean} confirmed
 */

/**
 * @typedef {Object} ComparisonResult
 * @property {string} requirementId
 * @property {"done"|"partial"|"missing"} status
 * @property {string} explanation
 * @property {string} file
 * @property {string} snippet
 */

/**
 * @typedef {Object} TestCase
 * @property {string} id
 * @property {string} requirementId
 * @property {string} title
 * @property {string} description
 */

const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const REQUIREMENT_TEXTS = [
  "사용자는 이메일과 비밀번호로 회원가입할 수 있어야 한다.",
  "비밀번호는 8자 이상이며 영문과 숫자를 포함해야 한다.",
  "로그인 실패가 5회 누적되면 계정을 10분간 잠가야 한다.",
  "로그인한 사용자는 자신의 프로젝트 목록을 조회할 수 있어야 한다.",
  "프로젝트에는 이름, 설명, 기술 스택 정보가 포함되어야 한다.",
  "사용자는 프로젝트를 삭제할 수 있으며 삭제 시 확인 절차를 거쳐야 한다.",
  "요구사항 문서 업로드는 PDF, Word, 텍스트, 마크다운 형식을 지원해야 한다.",
];

/**
 * Mocks: 기획서 분석 → 요구사항 추출.
 * @param {{ projectId: string, specFileName: string }} params
 * @returns {Promise<Requirement[]>}
 */
// eslint-disable-next-line no-unused-vars
export async function analyzeSpec(params) {
  await delay(1600);

  return REQUIREMENT_TEXTS.map((text, index) => ({
    id: `req-${index + 1}`,
    text,
    confirmed: false,
  }));
}

const COMPARISON_POOL = [
  {
    status: "done",
    explanation: "요청 핸들러와 검증 로직이 문서 요구사항과 일치합니다.",
    file: "src/main/java/.../AuthController.java",
    snippet:
      "if (password.length() < 8 || !password.matches(\".*[0-9].*\")) {\n    throw new InvalidPasswordException();\n}",
  },
  {
    status: "partial",
    explanation: "핵심 로직은 있지만 예외 상황(잠금 해제 시각 안내)이 누락되어 있습니다.",
    file: "src/main/java/.../LoginAttemptService.java",
    snippet:
      "if (failCount >= 5) {\n    lockAccount(userId);\n    // TODO: 잠금 해제 안내 메시지 없음\n}",
  },
  {
    status: "missing",
    explanation: "관련 코드가 어디에서도 발견되지 않았습니다.",
    file: "-",
    snippet: "// 구현된 코드를 찾을 수 없습니다.",
  },
];

/**
 * Mocks: 요구사항-코드 비교 → 구현 상태 판정.
 * @param {{ projectId: string, requirements: Requirement[], codeFileName: string }} params
 * @returns {Promise<ComparisonResult[]>}
 */
export async function compareCode({ requirements }) {
  await delay(2000);

  return requirements.map((req, index) => {
    const mock = COMPARISON_POOL[index % COMPARISON_POOL.length];
    return { requirementId: req.id, ...mock };
  });
}

/**
 * Mocks: 검증 결과 기반 테스트 사양서 생성.
 * @param {{ projectId: string, comparisonResults: ComparisonResult[] }} params
 * @returns {Promise<TestCase[]>}
 */
export async function generateTests({ comparisonResults }) {
  await delay(1500);

  return comparisonResults
    .filter((r) => r.status !== "missing")
    .map((r, index) => ({
      id: `test-${index + 1}`,
      requirementId: r.requirementId,
      title: `요구사항 검증 테스트 ${index + 1}`,
      description:
        r.status === "done"
          ? "정상 흐름에서 기대 결과가 반환되는지 확인합니다."
          : "누락된 예외 케이스가 올바르게 처리되는지 확인합니다.",
    }));
}
