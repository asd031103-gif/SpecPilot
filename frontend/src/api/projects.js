import { getToken } from "./session";

const API_BASE_URL = "http://localhost:8080/api/projects";

async function parseErrorMessage(response) {
  const raw = await response.text();

  try {
    const json = JSON.parse(raw);
    if (json.message) return json.message;
  } catch {
    // raw body was plain text, not JSON
  }

  return raw || "요청 처리 중 오류가 발생했습니다.";
}

async function request(path, options = {}) {
  const token = getToken();

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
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
  return request("");
}

export function getProject(id) {
  return request(`/${id}`);
}

export function createProject({ name, description, stack }) {
  return request("", {
    method: "POST",
    body: JSON.stringify({ name, description, stack }),
  });
}

export function updateProject(id, { name, description, stack }) {
  return request(`/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ name, description, stack }),
  });
}

export function deleteProject(id) {
  return request(`/${id}`, { method: "DELETE" });
}
