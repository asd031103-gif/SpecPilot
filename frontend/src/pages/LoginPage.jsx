import { useState } from "react";
import { useNavigate } from "react-router-dom";

import FormField from "../components/FormField";
import AuthShell from "../components/AuthShell";
import { Button } from "../components/ui";
import { login } from "../api/auth";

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
    <AuthShell
      eyebrow="WELCOME BACK"
      headline={"Good to see\nyou again"}
      description="기획서와 코드 사이의 간극, 다시 확인할 시간이에요."
    >
      <div className="mb-8">
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          다시 오신 것을 환영해요
        </h1>

        <p className="mt-2 text-sm text-slate-500">
          SpecPilot 계정으로 로그인하세요
        </p>
      </div>

      <form
        onSubmit={handleSubmit}
        className="space-y-5"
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
          <p className="animate-fade-in rounded-xl bg-rose-50 px-3.5 py-2.5 text-sm text-rose-600">
            {error}
          </p>
        )}

        <div className="flex justify-end">
          <button
            type="button"
            className="text-xs text-slate-400 transition-colors hover:text-slate-600"
          >
            비밀번호를 잊으셨나요?
          </button>
        </div>

        <Button type="submit" size="lg" disabled={submitting} className="w-full">
          {submitting ? "로그인 중..." : "로그인"}
        </Button>
      </form>

      <p className="mt-8 text-center text-sm text-slate-500">
        아직 계정이 없으신가요?{" "}

        <button
          onClick={() => navigate("/signup")}
          className="font-semibold text-blue-600 transition-colors hover:text-blue-500"
        >
          회원가입
        </button>
      </p>
    </AuthShell>
  );
}

export default LoginPage;