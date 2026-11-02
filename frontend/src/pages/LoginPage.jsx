import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { CheckCircle2 } from "lucide-react";

import FormField from "../components/FormField";
import AuthShell from "../components/AuthShell";
import { Button } from "../components/ui";
import { login } from "../api/auth";
import { emailError, passwordError } from "../utils/authValidation";

function LoginPage() {
  const navigate = useNavigate();
  // 회원가입 직후면 { email, signedUp: true } 가 넘어온다
  const { state } = useLocation();
  const signedUp = Boolean(state?.signedUp);

  const [email, setEmail] = useState(state?.email ?? "");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [touched, setTouched] = useState({});
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // 로그인은 길이를 따지지 않는다 (예전에 만든 계정도 들어올 수 있게)
  const errors = {
    email: emailError(email),
    password: passwordError(password, { checkLength: false }),
  };
  const touch = (field) => setTouched((t) => ({ ...t, [field]: true }));

  const handleSubmit = async (e) => {
    e.preventDefault();
    setTouched({ email: true, password: true });
    if (errors.email || errors.password) return;

    setError("");
    setSubmitting(true);

    try {
      await login({ email: email.trim(), password });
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
      headline={"기획과 코드,\n다시 맞춰 볼 시간"}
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

      {signedUp && (
        <p className="mb-6 flex animate-fade-in items-start gap-2 rounded-xl bg-emerald-50 px-3.5 py-2.5 text-sm text-emerald-700 ring-1 ring-inset ring-emerald-600/15">
          <CheckCircle2 size={16} className="mt-0.5 shrink-0" />
          가입이 완료됐어요. 비밀번호를 입력해 로그인하세요.
        </p>
      )}

      <form onSubmit={handleSubmit} noValidate className="space-y-5">
        <FormField
          label="이메일"
          type="email"
          name="email"
          autoComplete="email"
          autoFocus={!signedUp}
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          onBlur={() => touch("email")}
          error={touched.email && errors.email}
          placeholder="you@company.com"
        />

        <FormField
          label="비밀번호"
          name="password"
          autoComplete="current-password"
          autoFocus={signedUp}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          onBlur={() => touch("password")}
          error={touched.password && errors.password}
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

        <Button type="submit" size="lg" loading={submitting} className="w-full">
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
