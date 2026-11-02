// 로그인·회원가입 입력 검사. 서버(Spring @Email, @Size(min = 8))와 같은 기준을 화면에서 먼저 알려 준다.
const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export const MIN_PASSWORD_LENGTH = 8;

export function emailError(email) {
  if (!email.trim()) return "이메일을 입력하세요";
  if (!EMAIL_PATTERN.test(email.trim())) return "이메일 형식이 올바르지 않아요 (예: you@company.com)";
  return "";
}

export function passwordError(password, { checkLength = true } = {}) {
  if (!password) return "비밀번호를 입력하세요";
  if (checkLength && password.length < MIN_PASSWORD_LENGTH) {
    return `비밀번호는 ${MIN_PASSWORD_LENGTH}자 이상이어야 해요 (지금 ${password.length}자)`;
  }
  return "";
}
