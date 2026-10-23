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

export function runProject(id, stages = ALL_STAGES) {
  return request(`/projects/${id}/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ stages }),
  });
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
