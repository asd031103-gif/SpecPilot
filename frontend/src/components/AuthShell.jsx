import { useNavigate } from "react-router-dom";
import GridBackdrop from "./Backdrop";
import { Logo } from "./Header";

// 로그인·회원가입 공통 레이아웃: 왼쪽은 어두운 브랜드 패널, 오른쪽은 폼
export default function AuthShell({ eyebrow, headline, description, children }) {
  const navigate = useNavigate();

  return (
    <div className="flex min-h-screen bg-white">
      <aside className="relative hidden w-[46%] overflow-hidden bg-[#060a18] text-white lg:flex lg:flex-col lg:justify-between lg:p-12">
        <GridBackdrop />

        <button onClick={() => navigate("/")} className="relative self-start">
          <Logo light />
        </button>

        <div className="relative animate-rise">
          <p className="font-display text-xs font-medium tracking-[0.4em] text-blue-300/80">
            {eyebrow}
          </p>
          <h2 className="mt-5 whitespace-pre-line font-display text-5xl font-semibold leading-[1.05] tracking-tight xl:text-6xl">
            {headline}
            <span className="text-blue-500">.</span>
          </h2>
          <p className="mt-6 max-w-sm leading-relaxed text-white/55">{description}</p>
        </div>

        <p className="relative font-display text-xs tracking-[0.3em] text-white/30">
          SPEC · CODE · VERIFY
        </p>
      </aside>

      <main className="flex flex-1 items-center justify-center px-6 py-16">
        <div className="w-full max-w-sm animate-rise [animation-delay:120ms]">
          <button onClick={() => navigate("/")} className="mb-10 lg:hidden">
            <Logo />
          </button>
          {children}
        </div>
      </main>
    </div>
  );
}
