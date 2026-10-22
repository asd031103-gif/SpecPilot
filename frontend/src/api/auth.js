import { getToken, saveSession, clearSession } from "./session";

// 도커/배포에서는 VITE_API_URL="" 로 빌드해 같은 도메인의 /api 를 부른다 (nginx 가 Spring 으로 넘김)
const API_BASE_URL = `${import.meta.env.VITE_API_URL ?? "http://localhost:8080"}/api/auth`;

async function parseErrorMessage(response) {
  const raw = await response.text();

  try {
    const json = JSON.parse(raw);

    if (Array.isArray(json.errors) && json.errors.length > 0) {
      return json.errors
        .map((err) => err.defaultMessage)
        .filter(Boolean)
        .join(" ");
    }

    if (json.message) {
      return json.message;
    }
  } catch {
    // raw body was plain text, not JSON
  }

  return raw || "요청 처리 중 오류가 발생했습니다.";
}

async function postJson(path, body, { auth = false } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (auth) {
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers,
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }

  if (response.status === 204) return null;
  return response.json().catch(() => null);
}

export function signup({ name, email, password }) {
  return postJson("/signup", { name, email, password });
}

export async function login({ email, password }) {
  const auth = await postJson("/login", { email, password });
  saveSession(auth);
  return auth.user;
}

export async function logout() {
  try {
    await postJson("/logout", {}, { auth: true });
  } catch {
    // best-effort server-side revoke; clearing the local session below is what matters
  } finally {
    clearSession();
  }
}
