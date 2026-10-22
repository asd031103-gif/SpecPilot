import { useState } from "react";
import { useNavigate } from "react-router-dom";

import FormField from "../components/FormField";
import AuthShell from "../components/AuthShell";
import { Button } from "../components/ui";
import { signup } from "../api/auth";

function SignupPage() {
  const navigate = useNavigate();

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();

    if (!name || !email || !password) {
      setError("모든 항목을 입력하세요");
      return;
    }

    if (password.length < 8) {
      setError("비밀번호는 8자 이상이어야 합니다");
      return;
    }

    setError("");
    setSubmitting(true);

    try {
      await signup({ name, email, password });
      navigate("/login");
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell
      eyebrow="GET STARTED"
      headline={"Start\nverifying"}
      description="기획대로 만들어졌는지, 이제 감이 아니라 코드로 증명하세요."
    >
      <div className="mb-8">
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          SpecPilot 시작하기
        </h1>

        <p className="mt-2 text-sm text-slate-500">
          기획서와 코드를 바로 대조해보세요
        </p>
      </div>

      <form
        onSubmit={handleSubmit}
        className="space-y-5"
      >
        <FormField
          label="이름"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="홍길동"
        />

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
          placeholder="8자 이상 입력"
          showToggle
          visible={showPw}
          onToggle={() => setShowPw(!showPw)}
        />

        {error && (
          <p className="animate-fade-in rounded-xl bg-rose-50 px-3.5 py-2.5 text-sm text-rose-600">
            {error}
          </p>
        )}

        <Button type="submit" size="lg" disabled={submitting} className="w-full">
          {submitting ? "가입 중..." : "계정 만들기"}
        </Button>
      </form>

      <p className="mt-8 text-center text-sm text-slate-500">
        이미 계정이 있으신가요?{" "}

        <button
          onClick={() => navigate("/login")}
          className="font-semibold text-blue-600 transition-colors hover:text-blue-500"
        >
          로그인
        </button>
      </p>
    </AuthShell>
  );
}

export default SignupPage;