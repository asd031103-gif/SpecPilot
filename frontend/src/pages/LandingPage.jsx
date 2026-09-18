import { Search, ArrowRight, FileText, Code2, CheckCircle2 } from "lucide-react";
import { useNavigate } from "react-router-dom";

import Header from "../components/Header";
import Footer from "../components/Footer";
import { isLoggedIn } from "../api/session";

const STEPS = [
  {
    icon: FileText,
    title: "요구사항 구조화",
    description: "기획서를 업로드하면 개발 가능한 단위의 요구사항 목록으로 구조화해요.",
  },
  {
    icon: Code2,
    title: "코드 대조",
    description: "코드를 파일·모듈 단위로 나누고, 구조화된 요구사항과 하나씩 대조해요.",
  },
  {
    icon: CheckCircle2,
    title: "검증 리포트",
    description: "구현 여부를 확인하고, 결과를 바탕으로 테스트 사양서까지 자동 생성해요.",
  },
];

function LandingPage() {
  const navigate = useNavigate();
  const loggedIn = isLoggedIn();

  return (
    <div className="min-h-screen bg-white">
      <Header />

      <main>
        <section className="relative overflow-hidden">
          <div className="pointer-events-none absolute -top-24 -right-16 h-72 w-72 rounded-full bg-indigo-200/40 blur-3xl" />
          <div className="pointer-events-none absolute -bottom-24 -left-16 h-72 w-72 rounded-full bg-blue-200/30 blur-3xl" />

          <div className="relative max-w-6xl mx-auto px-4 pt-6">
            <div
              className="rounded-3xl px-8 py-24 sm:py-28 flex flex-col items-center text-center"
              style={{
                background:
                  "linear-gradient(135deg, #eef1fc 0%, #e4e9fb 45%, #dde5fa 100%)",
              }}
            >
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/70 px-3 py-1 text-xs font-medium text-indigo-600 mb-6 backdrop-blur">
                <span className="h-1.5 w-1.5 rounded-full bg-indigo-500" />
                기획서 → 요구사항 → 코드 검증
              </span>

              <h1 className="text-4xl sm:text-5xl font-bold tracking-tight text-gray-900 mb-5">
                기획대로 만들어졌는지,
                <br className="hidden sm:block" />
                <span className="text-indigo-600">코드로 증명하세요</span>
              </h1>

              <p className="text-gray-500 text-sm sm:text-base leading-relaxed max-w-xl mb-10">
                기획서를 개발 가능한 요구사항으로 구조화하고, 실제 코드 흐름에
                따라 기획대로 구현되었는지 검증한 뒤 테스트 사양서까지 자동
                생성해요.
              </p>

              <div className="flex flex-col sm:flex-row items-center gap-3">
                <button
                  onClick={() => navigate(loggedIn ? "/project" : "/login")}
                  className="flex items-center gap-2 bg-gray-900 text-white px-6 py-3 rounded-full text-sm font-medium hover:bg-gray-800 transition-colors shadow-sm shadow-gray-900/10"
                >
                  <Search size={16} />
                  코드 검사 시작하기
                  <ArrowRight size={16} />
                </button>

                {!loggedIn && (
                  <button
                    onClick={() => navigate("/signup")}
                    className="text-sm font-medium text-gray-600 hover:text-gray-900 px-6 py-3 transition-colors"
                  >
                    무료로 계정 만들기
                  </button>
                )}
              </div>
            </div>
          </div>
        </section>

        <section className="max-w-6xl mx-auto px-4 py-20">
          <div className="text-center mb-12">
            <p className="text-sm font-semibold text-indigo-600 mb-2">
              이렇게 동작해요
            </p>
            <h2 className="text-2xl sm:text-3xl font-bold text-gray-900">
              세 단계로 끝나는 검증
            </h2>
          </div>

          <div className="grid sm:grid-cols-3 gap-6">
            {STEPS.map((step, i) => (
              <div
                key={step.title}
                className="relative rounded-2xl border border-gray-100 bg-white p-6 hover:border-gray-200 hover:shadow-sm transition-all"
              >
                <span className="absolute top-6 right-6 text-xs font-medium text-gray-300">
                  0{i + 1}
                </span>
                <div className="w-10 h-10 rounded-xl bg-indigo-50 text-indigo-600 flex items-center justify-center mb-4">
                  <step.icon size={18} />
                </div>
                <h3 className="text-base font-semibold text-gray-900 mb-1.5">
                  {step.title}
                </h3>
                <p className="text-sm text-gray-500 leading-relaxed">
                  {step.description}
                </p>
              </div>
            ))}
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
}

export default LandingPage;
