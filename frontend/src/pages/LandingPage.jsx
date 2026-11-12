import { useEffect, useState } from "react";
import {
  ArrowRight,
  FileText,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { useNavigate } from "react-router-dom";

import Header from "../components/Header";
import Footer from "../components/Footer";
import Reveal from "../components/Reveal";
import GridBackdrop from "../components/Backdrop";
import { isLoggedIn } from "../api/session";

const SLIDE_INTERVAL = 6000;

const SLIDES = [
  {
    title: "FROM SPEC TO CODE",
    description:
      "기획서를 개발 가능한 요구사항으로 구조화하고,\n실제 코드와 하나씩 대조합니다.",
  },
  {
    title: "PROVE IT'S BUILT",
    description: "기획대로 만들어졌는지,\n감이 아니라 코드로 증명하세요.",
  },
  {
    title: "VERIFY, THEN SHIP",
    description: "검증 리포트와 테스트 사양서까지.\n출시 전 마지막 확인을 자동으로.",
  },
];

const KEYWORDS = [
  "Requirements",
  "Traceability",
  "Code Verification",
  "Test Specification",
  "Gap Analysis",
  "Release Confidence",
];

function PrimaryButton({ onClick, children }) {
  return (
    <button
      onClick={onClick}
      className="group relative flex items-center gap-2 overflow-hidden rounded-full bg-white px-7 py-3.5 text-sm font-semibold text-slate-900 shadow-lg shadow-blue-500/20 transition-transform duration-300 hover:scale-[1.03]"
    >
      <span className="pointer-events-none absolute inset-y-0 -left-1/2 w-1/3 -skew-x-12 bg-linear-to-r from-transparent via-blue-200/70 to-transparent animate-shine" />
      <span className="relative">{children}</span>
      <ArrowRight
        size={16}
        className="relative transition-transform duration-300 group-hover:translate-x-1"
      />
    </button>
  );
}

function Hero({ onStart, onSignup, loggedIn }) {
  const [active, setActive] = useState(0);

  // active가 바뀔 때마다 타이머를 다시 걸어서, 직접 넘겨도 진행 바와 박자가 맞아요.
  useEffect(() => {
    const id = setTimeout(
      () => setActive((i) => (i + 1) % SLIDES.length),
      SLIDE_INTERVAL
    );
    return () => clearTimeout(id);
  }, [active]);

  const go = (step) =>
    setActive((i) => (i + step + SLIDES.length) % SLIDES.length);

  return (
    <section className="relative flex h-svh min-h-[640px] items-center justify-center overflow-hidden bg-[#060a18] text-white">
      <GridBackdrop />

      <div className="relative w-full max-w-6xl px-6 text-center">
        <p className="mb-8 font-display text-xs font-medium tracking-[0.4em] text-blue-300/80">
          SPEC · CODE · VERIFY
        </p>

        <div className="grid">
          {SLIDES.map((slide, i) => (
            <div
              key={slide.title}
              aria-hidden={i !== active}
              className={`[grid-area:1/1] transition-all duration-1000 ease-expo ${
                i === active
                  ? "translate-y-0 opacity-100 blur-none"
                  : "pointer-events-none translate-y-6 opacity-0 blur-sm"
              }`}
            >
              <h1 className="font-display text-5xl font-semibold leading-[1.05] tracking-tight sm:text-7xl lg:text-8xl">
                {slide.title}
                <span className="text-blue-500">.</span>
              </h1>
              <p className="mx-auto mt-8 max-w-xl whitespace-pre-line text-base leading-relaxed text-white/60 sm:text-lg">
                {slide.description}
              </p>
            </div>
          ))}
        </div>

        <div className="mt-12 flex flex-col items-center justify-center gap-3 sm:flex-row">
          <PrimaryButton onClick={onStart}>코드 검사 시작하기</PrimaryButton>
          {!loggedIn && (
            <button
              onClick={onSignup}
              className="rounded-full border border-white/20 px-7 py-3.5 text-sm font-medium text-white/80 backdrop-blur transition-colors hover:border-white/50 hover:text-white"
            >
              무료로 계정 만들기
            </button>
          )}
        </div>
      </div>

      <div className="absolute bottom-8 left-6 flex items-center gap-3 sm:left-10">
        <button
          aria-label="이전 문구"
          onClick={() => go(-1)}
          className="text-white/50 transition-colors hover:text-white"
        >
          <ChevronLeft size={18} />
        </button>
        <div className="flex gap-2">
          {SLIDES.map((slide, i) => (
            <button
              key={slide.title}
              aria-label={`${i + 1}번째 문구`}
              onClick={() => setActive(i)}
              className="py-3"
            >
              <span className="relative block h-0.5 w-10 overflow-hidden rounded-full bg-white/20">
                {i === active && (
                  <span
                    key={active}
                    className="absolute inset-y-0 left-0 bg-white animate-fill"
                  />
                )}
              </span>
            </button>
          ))}
        </div>
        <button
          aria-label="다음 문구"
          onClick={() => go(1)}
          className="text-white/50 transition-colors hover:text-white"
        >
          <ChevronRight size={18} />
        </button>
        <span className="ml-1 font-display text-xs tracking-widest text-white/40">
          0{active + 1} / 0{SLIDES.length}
        </span>
      </div>

      <button
        onClick={() =>
          document.getElementById("how")?.scrollIntoView({ behavior: "smooth" })
        }
        className="absolute bottom-8 left-1/2 hidden -translate-x-1/2 flex-col items-center gap-3 text-white/40 transition-colors hover:text-white sm:flex"
      >
        <span className="font-display text-[10px] tracking-[0.35em]">SCROLL</span>
        <span className="relative h-12 w-px overflow-hidden bg-white/15">
          <span className="absolute inset-x-0 top-0 h-1/2 bg-white animate-scroll-cue" />
        </span>
      </button>
    </section>
  );
}

function VisualFrame({ children }) {
  return (
    <div className="relative rounded-3xl bg-linear-to-br from-slate-50 to-blue-50/70 p-6 ring-1 ring-slate-200/70 sm:p-10">
      {children}
    </div>
  );
}

const REQUIREMENTS = [
  ["REQ-001", "회원가입 시 이메일 인증"],
  ["REQ-002", "비밀번호 5회 오류 시 계정 잠금"],
  ["REQ-003", "프로젝트별 멤버 권한 관리"],
  ["REQ-004", "분석 결과 PDF 내보내기"],
];

function RequirementsVisual() {
  return (
    <VisualFrame>
      <div className="rounded-2xl bg-white p-5 shadow-xl shadow-slate-900/5 ring-1 ring-slate-900/5">
        <div className="flex items-center gap-3 border-b border-slate-100 pb-4">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-50 text-blue-600">
            <FileText size={16} />
          </div>
          <div>
            <p className="text-sm font-semibold text-slate-900">서비스_기획서_v3.pdf</p>
            <p className="text-xs text-slate-400">요구사항 24개 추출됨</p>
          </div>
        </div>
        <ul className="mt-4 space-y-2">
          {REQUIREMENTS.map(([id, text], i) => (
            <li
              key={id}
              style={{ transitionDelay: `${400 + i * 120}ms` }}
              className="flex translate-x-4 items-center gap-3 rounded-lg bg-slate-50 px-3 py-2.5 opacity-0 transition-all duration-700 ease-expo group-[.is-shown]:translate-x-0 group-[.is-shown]:opacity-100"
            >
              <span className="font-mono text-[11px] font-semibold text-blue-600">{id}</span>
              <span className="text-sm text-slate-700">{text}</span>
            </li>
          ))}
        </ul>
      </div>
    </VisualFrame>
  );
}

const CODE_LINES = [
  { n: 40, code: "export async function login(req) {" },
  { n: 41, code: "  const user = await findUser(req.email);" },
  { n: 42, code: "  if (user.failCount >= 5) {", hit: true },
  { n: 43, code: "    throw new AccountLockedError();", hit: true },
  { n: 44, code: "  }" },
  { n: 45, code: "  return issueToken(user);" },
  { n: 46, code: "}" },
];

function CodeVisual() {
  return (
    <VisualFrame>
      <div className="relative">
        <div className="overflow-hidden rounded-2xl bg-[#0b1020] shadow-2xl shadow-slate-900/20">
          <div className="flex items-center gap-2 border-b border-white/5 px-4 py-3">
            <span className="h-2.5 w-2.5 rounded-full bg-white/15" />
            <span className="h-2.5 w-2.5 rounded-full bg-white/15" />
            <span className="h-2.5 w-2.5 rounded-full bg-white/15" />
            <span className="ml-3 font-mono text-xs text-white/40">auth/login.ts</span>
          </div>
          <pre className="overflow-x-auto py-4 font-mono text-[12px] leading-6 sm:text-[13px]">
            {CODE_LINES.map((line) => (
              <div
                key={line.n}
                className={`flex border-l-2 pr-4 transition-colors delay-700 duration-700 ${
                  line.hit
                    ? "border-transparent group-[.is-shown]:border-blue-400 group-[.is-shown]:bg-blue-500/10"
                    : "border-transparent"
                }`}
              >
                <span className="w-12 shrink-0 select-none pr-4 text-right text-white/20">{line.n}</span>
                <span className={line.hit ? "text-blue-200" : "text-white/60"}>{line.code}</span>
              </div>
            ))}
          </pre>
        </div>
        <div className="absolute -bottom-5 right-4 flex scale-90 items-center gap-2 rounded-full bg-white px-4 py-2 text-xs font-semibold text-slate-800 opacity-0 shadow-xl ring-1 ring-slate-900/5 transition-all delay-1000 duration-700 ease-expo group-[.is-shown]:scale-100 group-[.is-shown]:opacity-100 sm:right-6">
          <CheckCircle2 size={14} className="text-emerald-500" />
          REQ-002 구현 확인
        </div>
      </div>
    </VisualFrame>
  );
}

const RESULTS = [
  { label: "구현 완료", value: 72, color: "bg-emerald-500" },
  { label: "부분 구현", value: 18, color: "bg-amber-400" },
  { label: "미구현", value: 10, color: "bg-rose-500" },
];

function ReportVisual() {
  return (
    <VisualFrame>
      <div className="rounded-2xl bg-white p-6 shadow-xl shadow-slate-900/5 ring-1 ring-slate-900/5">
        <p className="text-sm font-semibold text-slate-900">검증 리포트</p>
        <div className="mt-6 flex items-center gap-8">
          <div className="relative shrink-0">
            <svg viewBox="0 0 100 100" className="h-28 w-28 -rotate-90">
              <circle cx="50" cy="50" r="42" fill="none" strokeWidth="8" className="stroke-slate-100" />
              <circle
                cx="50"
                cy="50"
                r="42"
                fill="none"
                strokeWidth="8"
                strokeLinecap="round"
                strokeDasharray="264"
                className="stroke-blue-600 transition-[stroke-dashoffset] delay-300 duration-[1600ms] ease-expo [stroke-dashoffset:264] group-[.is-shown]:[stroke-dashoffset:74]"
              />
            </svg>
            <div className="absolute inset-0 flex flex-col items-center justify-center">
              <span className="font-display text-2xl font-semibold text-slate-900">72%</span>
              <span className="text-[10px] text-slate-400">구현률</span>
            </div>
          </div>
          <ul className="flex-1 space-y-3">
            {RESULTS.map((r, i) => (
              <li key={r.label}>
                <div className="mb-1.5 flex justify-between text-xs">
                  <span className="text-slate-500">{r.label}</span>
                  <span className="font-semibold text-slate-700">{r.value}%</span>
                </div>
                <div className="h-1.5 overflow-hidden rounded-full bg-slate-100">
                  <div
                    style={{ "--w": `${r.value}%`, transitionDelay: `${500 + i * 150}ms` }}
                    className={`h-full w-0 rounded-full ${r.color} transition-[width] duration-1000 ease-expo group-[.is-shown]:w-(--w)`}
                  />
                </div>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </VisualFrame>
  );
}

const STEPS = [
  {
    no: "01",
    en: "STRUCTURE",
    title: "요구사항 구조화",
    description:
      "기획서를 업로드하면 개발 가능한 단위의 요구사항 목록으로 구조화해요. 흩어진 문장이 추적 가능한 ID를 가진 요구사항이 됩니다.",
    Visual: RequirementsVisual,
  },
  {
    no: "02",
    en: "MATCH",
    title: "코드 대조",
    description:
      "코드를 파일·모듈 단위로 나누고, 구조화된 요구사항과 하나씩 대조해요. 어떤 요구사항이 어느 줄에서 구현됐는지 바로 보입니다.",
    Visual: CodeVisual,
  },
  {
    no: "03",
    en: "REPORT",
    title: "검증 리포트",
    description:
      "구현 여부를 한눈에 확인하고, 결과를 바탕으로 테스트 사양서까지 자동 생성해요. 출시 전에 빠진 것을 먼저 찾아냅니다.",
    Visual: ReportVisual,
  },
];

function HowItWorks() {
  return (
    <section id="how" className="bg-white py-28 sm:py-40">
      <div className="mx-auto max-w-[1320px] px-6">
        <Reveal className="max-w-2xl">
          <p className="font-display text-xs font-semibold tracking-[0.3em] text-blue-600">
            HOW IT WORKS
          </p>
          <h2 className="mt-5 font-display text-4xl font-semibold leading-[1.1] tracking-tight text-slate-900 sm:text-6xl">
            Three steps.
            <br />
            Zero guesswork.
          </h2>
          <p className="mt-6 leading-relaxed text-slate-500">
            기획서를 올리는 순간부터 검증 리포트가 나오기까지, 세 단계로 끝납니다.
          </p>
        </Reveal>

        <div className="mt-24 space-y-32 sm:mt-32 sm:space-y-44">
          {STEPS.map((step, i) => {
            const flipped = i % 2 === 1;
            return (
              <div key={step.no} className="grid items-center gap-12 lg:grid-cols-2 lg:gap-20">
                <Reveal from={flipped ? "right" : "left"} className={flipped ? "lg:order-2" : ""}>
                  <span className="block font-display text-8xl font-semibold leading-none text-transparent [-webkit-text-stroke:1.5px_#cbd5e1] sm:text-9xl">
                    {step.no}
                  </span>
                  <p className="mt-6 font-display text-sm font-semibold tracking-[0.3em] text-blue-600">
                    {step.en}
                  </p>
                  <h3 className="mt-3 text-2xl font-bold text-slate-900 sm:text-3xl">{step.title}</h3>
                  <p className="mt-4 max-w-md leading-relaxed text-slate-500">{step.description}</p>
                </Reveal>
                <Reveal delay={150} className={flipped ? "lg:order-1" : ""}>
                  <step.Visual />
                </Reveal>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}

function KeywordMarquee() {
  return (
    <section aria-hidden className="overflow-hidden border-y border-slate-100 bg-white py-10">
      <div className="flex w-max animate-marquee">
        {[...KEYWORDS, ...KEYWORDS].map((word, i) => (
          <span
            key={i}
            className="flex items-center gap-10 pr-10 font-display text-3xl font-medium text-slate-300 sm:text-5xl"
          >
            {word}
            <span className="h-2 w-2 rounded-full bg-blue-600" />
          </span>
        ))}
      </div>
    </section>
  );
}

function ClosingCta({ onStart }) {
  return (
    <section className="relative overflow-hidden bg-[#060a18] py-32 text-white sm:py-44">
      <GridBackdrop />
      <Reveal className="relative mx-auto flex max-w-4xl flex-col items-center px-6 text-center">
        <p className="font-display text-xs font-medium tracking-[0.4em] text-blue-300/80">
          GET STARTED
        </p>
        <h2 className="mt-6 font-display text-4xl font-semibold leading-[1.1] tracking-tight sm:text-6xl">
          Ship what you
          <br />
          actually planned<span className="text-blue-500">.</span>
        </h2>
        <p className="mt-6 text-white/60">기획과 코드 사이의 간극, 지금 확인해 보세요.</p>
        <div className="mt-10">
          <PrimaryButton onClick={onStart}>무료로 검증 시작하기</PrimaryButton>
        </div>
      </Reveal>
    </section>
  );
}

function LandingPage() {
  const navigate = useNavigate();
  const loggedIn = isLoggedIn();
  const start = () => navigate(loggedIn ? "/project" : "/login");

  return (
    <div className="min-h-screen bg-white">
      <Header overlay wide />

      <main>
        <Hero onStart={start} onSignup={() => navigate("/signup")} loggedIn={loggedIn} />
        <HowItWorks />
        <KeywordMarquee />
        <ClosingCta onStart={start} />
      </main>

      <Footer />
    </div>
  );
}

export default LandingPage;
