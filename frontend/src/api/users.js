import { getToken } from "./session";

const API_BASE_URL = `${import.meta.env.VITE_API_URL ?? "http://localhost:8080"}/api/users`;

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

    if (json.message) return json.message;
  } catch {
    // raw body was plain text, not JSON
  }

  return raw || "요청 처리 중 오류가 발생했습니다.";
}

async function patchJson(path, body) {
  const token = getToken();

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }

  if (response.status === 204) return null;
  return response.json().catch(() => null);
}

export function updateProfile({ name }) {
  return patchJson("/me", { name });
}

export function changePassword({ currentPassword, newPassword }) {
  return patchJson("/me/password", { currentPassword, newPassword });
}
