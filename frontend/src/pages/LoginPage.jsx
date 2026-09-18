import { useState } from "react";
import { useNavigate } from "react-router-dom";

import FormField from "../components/FormField";
import { login } from "../api/auth";

function AuthShell({ children }) {
  return (
    <div
      className="min-h-[calc(100vh-73px)] flex items-center justify-center px-4 py-16"
      style={{
        background:
          "linear-gradient(135deg, #f7f8fd 0%, #eef1fc 60%, #e4e9fb 100%)",
      }}
    >
      <div className="w-full max-w-sm bg-white rounded-2xl border border-gray-100 shadow-sm p-8">
        {children}
      </div>
    </div>
  );
}

function LoginPage() {
  const navigate = useNavigate();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();

    if (!email || !password) {
      setError("이메일과 비밀번호를 모두 입력하세요");
      return;
    }

    setError("");
    setSubmitting(true);

    try {
      await login({ email, password });
      navigate("/mypage");
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell>
      <div className="flex flex-col items-center mb-6">
        <div className="w-9 h-9 rounded-lg bg-gray-900 text-white font-semibold flex items-center justify-center mb-3">
          S
        </div>

        <h1 className="text-lg font-semibold text-gray-900">
          다시 오신 것을 환영해요
        </h1>

        <p className="text-sm text-gray-500 mt-1">
          SpecPilot 계정으로 로그인하세요
        </p>
      </div>

      <form
        onSubmit={handleSubmit}
        className="space-y-4"
      >
        <FormField
          label="이메일"
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="you@company.com"
        />

        <FormField
          label="비밀번호"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="비밀번호 입력"
          showToggle
          visible={showPw}
          onToggle={() => setShowPw(!showPw)}
        />

        {error && (
          <p className="text-sm text-red-500">
            {error}
          </p>
        )}

        <div className="flex justify-end">
          <button
            type="button"
            className="text-xs text-gray-400 hover:text-gray-600"
          >
            비밀번호를 잊으셨나요?
          </button>
        </div>

        <button
          type="submit"
          disabled={submitting}
          className="w-full bg-gray-900 text-white rounded-lg py-2.5 text-sm font-medium hover:bg-gray-800 transition-colors disabled:opacity-60"
        >
          {submitting ? "로그인 중..." : "로그인"}
        </button>
      </form>

      <p className="text-center text-sm text-gray-500 mt-6">
        아직 계정이 없으신가요?{" "}

        <button
          onClick={() => navigate("/signup")}
          className="text-indigo-600 font-medium hover:text-indigo-700"
        >
          회원가입
        </button>
      </p>
    </AuthShell>
  );
}

export default LoginPage;