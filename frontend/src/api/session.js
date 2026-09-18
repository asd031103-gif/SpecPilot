const TOKEN_KEY = "specpilot_token";
const USER_KEY = "specpilot_user";

export function saveSession({ token, user }) {
  if (!token || !user) {
    clearSession();
    return;
  }
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

export function getToken() {
  const token = localStorage.getItem(TOKEN_KEY);
  return token && token !== "undefined" ? token : null;
}

export function getUser() {
  const raw = localStorage.getItem(USER_KEY);
  if (!raw || raw === "undefined") return null;

  try {
    return JSON.parse(raw);
  } catch {
    clearSession();
    return null;
  }
}

export function updateUser(partial) {
  const merged = { ...getUser(), ...partial };
  localStorage.setItem(USER_KEY, JSON.stringify(merged));
  return merged;
}

export function isLoggedIn() {
  return Boolean(getToken());
}
