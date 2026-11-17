import { getToken } from "./session";

// 도커/배포에서는 VITE_AI_API_URL="/ai" 로 빌드한다 (nginx 가 FastAPI 로 넘김)
const API_BASE_URL = import.meta.env.VITE_AI_API_URL ?? "http://localhost:8000";

export const ALL_STAGES = ["extract", "checklist", "verify", "tests"];

async function parseErrorMessage(response) {
  const raw = await response.text();

  try {
    const json = JSON.parse(raw);
    if (json.detail) return json.detail;
    if (json.message) return json.message;
  } catch {
    // raw body was plain text, not JSON
  }

  return raw || "요청 처리 중 오류가 발생했습니다.";
}

function authHeaders() {
  const token = getToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      ...authHeaders(),
      ...options.headers,
    },
  });

  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }

  if (response.status === 204) return null;
  return response.json();
}

export function listProjects() {
  return request("/projects");
}

export function getProject(id) {
  return request(`/projects/${id}`);
}

export function createProject({ name, specFile, codeZipFile }) {
  const form = new FormData();
  form.append("name", name);
  form.append("spec", specFile);
  form.append("code_zip", codeZipFile);
  return request("/projects", { method: "POST", body: form });
}

export function updateProject(id, name) {
  const form = new FormData();
  form.append("name", name);
  return request(`/projects/${id}`, { method: "PATCH", body: form });
}

export function deleteProject(id) {
  return request(`/projects/${id}`, { method: "DELETE" });
}

// batch: 반값 분석 (LLM 호출을 Message Batches API 로 모아 보낸다. 비용 절반, 단계마다 보통 수 분~1시간)
export function runProject(id, stages = ALL_STAGES, { batch = false } = {}) {
  return request(`/projects/${id}/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ stages, batch }),
  });
}

// 실행 버튼마다 예상 비용 (정가 USD). { requirements, verify, tests, all, rejudge } — 어림할 수 없으면 null
export function getEstimates(id) {
  return request(`/projects/${id}/estimates`);
}

// 고른 요구사항들을 판정 (백그라운드, batch 면 반값). 진행은 getProject 의 progress 로 본다
export function verifyMany(id, ids, { batch = false } = {}) {
  return request(`/projects/${id}/requirements/verify-many`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ids, batch }),
  });
}

export function verifyManyHalfPrice(id, ids) {
  return verifyMany(id, ids, { batch: true });
}

export function getRequirements(id) {
  return request(`/projects/${id}/requirements`);
}

export function getEvidence(id, reqId) {
  return request(`/projects/${id}/requirements/${reqId}/evidence`);
}

export function getTestCases(id) {
  return request(`/projects/${id}/test-cases`);
}

export function getCodemap(id) {
  return request(`/projects/${id}/codemap`);
}

export function getSource(id, { file, start, end }) {
  const params = new URLSearchParams({ file, start: String(start), end: String(end) });
  return request(`/projects/${id}/source?${params}`);
}

/* ---------- 코드 버전 · 고른 요구사항만 다시 판정 · AI 수정 코드 추천 ----------
 * 코드를 다시 올리거나 코드 수정 탭에서 저장하면 둘 다 "새 코드 버전"이 생긴다 (이전 버전은 기록으로 남는다).
 * 버전 응답(CodeChanges): 직전 버전과 비교한 결과
 *   { version: 2, source: "upload" | "editor", created_at: ISO,
 *     files: [{ file, status: "modified" | "added" | "deleted", added, removed }],
 *     affected: [{ id, rejudged }],     // 바뀐 파일을 근거로 쓴 요구사항. rejudged = 이 버전에서 다시 판정함
 *     unchanged_count }                 // 나머지 요구사항 수 (이전 판정을 그대로 쓴다)
 */
export function uploadCodeVersion(id, codeZipFile) {
  const form = new FormData();
  form.append("code_zip", codeZipFile);
  return request(`/projects/${id}/code`, { method: "POST", body: form });
}

// files: [{ file, content }] — 코드 수정 탭에서 고친 파일 전체 내용
export function saveCodeFiles(id, files) {
  return request(`/projects/${id}/code/files`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ files }),
  });
}

// 최신 코드 버전의 CodeChanges. 버전이 하나뿐이면 null
export function getCodeChanges(id) {
  return request(`/projects/${id}/code/changes`);
}

// 요구사항 하나만 지금 코드로 다시 판정한다.
// 응답: { requirement: (/requirements 의 한 줄과 같은 모양), previous_status, usage: { model, seconds, cost_usd } }
export function verifyRequirement(id, reqId) {
  return request(`/projects/${id}/requirements/${encodeURIComponent(reqId)}/verify`, { method: "POST" });
}

// 틀린 요구사항을 고치는 코드를 받는다. 코드는 바꾸지 않는다 (적용은 화면에서).
// 응답: { summary, hunks: [{ file, start_line, end_line, old_text, new_text }], usage: { model, seconds, cost_usd } }
export function suggestFix(id, reqId) {
  return request(`/projects/${id}/requirements/${encodeURIComponent(reqId)}/suggest-fix`, { method: "POST" });
}

export async function downloadTestSpec(id) {
  const response = await fetch(`${API_BASE_URL}/projects/${id}/export/test-spec.xlsx`, {
    headers: authHeaders(),
  });

  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }

  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `specpilot_project_${id}.xlsx`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// 서버에 있는 지금 코드를 zip 으로 받는다. changedOnly: 마지막으로 올린 코드 이후 바뀐 파일만 (편집기에서 고친 것)
export async function downloadCode(id, { changedOnly = false } = {}) {
  const response = await fetch(`${API_BASE_URL}/projects/${id}/code/download?changed_only=${changedOnly}`, {
    headers: authHeaders(),
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  const name = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") ?? "")?.[1] ?? `specpilot_${id}_code.zip`;
  const url = URL.createObjectURL(await response.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/* ---------- 기획서 수정본 · 바뀐 부분만 다시 추출 ----------
 * 버전 응답(SpecVersion):
 *   { version, filename, status: "pending" | "applied", mode: "incremental" | "full", mode_reason,
 *     counts: { unchanged, modified, added, deleted },
 *     units: [{ status: "modified" | "added" | "deleted", old: {kind, number} | null, new: {kind, number} | null, title, requirements: [id] }],
 *     affected: [id], unchanged_count, extract_units, estimate_usd,     // 미리보기
 *     added, changed, kept, removed: [id],                              // 추출이 끝난 뒤
 *     created_at, applied_at }
 */
// 수정본을 올린다. AI 없이 비교만 해서 미리보기(pending)를 돌려준다. 달라진 게 없으면 에러
export function uploadSpecVersion(id, specFile) {
  const form = new FormData();
  form.append("spec", specFile);
  return request(`/projects/${id}/spec`, { method: "POST", body: form });
}

// 올려 두고 아직 추출하지 않은 수정본 (없으면 null)
export function getPendingSpec(id) {
  return request(`/projects/${id}/spec/pending`);
}

export function discardPendingSpec(id) {
  return request(`/projects/${id}/spec/pending`, { method: "DELETE" });
}

// 바뀐 부분만 추출 (백그라운드). 진행은 getProject 의 progress (stage: "spec")
export function applySpecVersion(id, { batch = false } = {}) {
  return request(`/projects/${id}/spec/apply`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ batch }),
  });
}

// { current, versions: [SpecVersion(applied), ...최신부터], pending }
export function getSpecVersions(id) {
  return request(`/projects/${id}/spec/versions`);
}
