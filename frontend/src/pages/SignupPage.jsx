import { useState } from "react";
import { useNavigate } from "react-router-dom";

import FormField from "../components/FormField";
import AuthShell from "../components/AuthShell";
import { Button } from "../components/ui";
import { signup } from "../api/auth";
import { emailError, passwordError, MIN_PASSWORD_LENGTH } from "../utils/authValidation";

function SignupPage() {
  const navigate = useNavigate();

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [passwordConfirm, setPasswordConfirm] = useState("");
  const [showPw, setShowPw] = useState(false);
  // 칸을 한 번 벗어난 뒤부터 오류를 보여 준다 (입력 도중엔 조용히)
  const [touched, setTouched] = useState({});
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const errors = {
    name: name.trim() ? "" : "이름을 입력하세요",
    email: emailError(email),
    password: passwordError(password),
    passwordConfirm: !passwordConfirm
      ? "비밀번호를 한 번 더 입력하세요"
      : passwordConfirm !== password
        ? "비밀번호가 서로 달라요"
        : "",
  };
  const touch = (field) => setTouched((t) => ({ ...t, [field]: true }));

  const handleSubmit = async (e) => {
    e.preventDefault();
    setTouched({ name: true, email: true, password: true, passwordConfirm: true });
    if (Object.values(errors).some(Boolean)) return;

    setError("");
    setSubmitting(true);

    try {
      await signup({ name: name.trim(), email: email.trim(), password });
      navigate("/login", { state: { email: email.trim(), signedUp: true } });
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell
      eyebrow="GET STARTED"
      headline={"감이 아니라\n코드로 증명"}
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

      <form onSubmit={handleSubmit} noValidate className="space-y-5">
        <FormField
          label="이름"
          name="name"
          autoComplete="name"
          autoFocus
          value={name}
          onChange={(e) => setName(e.target.value)}
          onBlur={() => touch("name")}
          error={touched.name && errors.name}
          placeholder="홍길동"
        />

        <FormField
          label="이메일"
          type="email"
          name="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          onBlur={() => touch("email")}
          error={touched.email && errors.email}
          placeholder="you@company.com"
        />

        <FormField
          label="비밀번호"
          name="new-password"
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          onBlur={() => touch("password")}
          error={touched.password && errors.password}
          placeholder={`${MIN_PASSWORD_LENGTH}자 이상 입력`}
          showToggle
          visible={showPw}
          onToggle={() => setShowPw(!showPw)}
        />

        <FormField
          label="비밀번호 확인"
          name="new-password-confirm"
          autoComplete="new-password"
          value={passwordConfirm}
          onChange={(e) => setPasswordConfirm(e.target.value)}
          onBlur={() => touch("passwordConfirm")}
          error={touched.passwordConfirm && errors.passwordConfirm}
          placeholder="비밀번호 다시 입력"
          showToggle
          visible={showPw}
          onToggle={() => setShowPw(!showPw)}
        />

        {error && (
          <p className="animate-fade-in rounded-xl bg-rose-50 px-3.5 py-2.5 text-sm text-rose-600">
            {error}
          </p>
        )}

        <Button type="submit" size="lg" loading={submitting} className="w-full">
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
