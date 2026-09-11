import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  Folder,
  LayoutGrid,
  FileText,
  Code2,
  Sparkles,
  CheckCircle2,
  ClipboardList,
  Settings,
} from "lucide-react";
import Header from "../components/Header";
import { StatCard, ResultTone } from "../components/ui";
import { RECENT_RESULTS, SIDE_NAV, PROJECTS } from "../data/mockData";

const ICONS = {
  LayoutGrid,
  FileText,
  Code2,
  Sparkles,
  CheckCircle2,
  ClipboardList,
};

export default function ProjectDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [activeNav, setActiveNav] = useState("dashboard");
  const [question, setQuestion] = useState("");

  const project = PROJECTS.find((p) => p.id === id);
  const goBack = () => navigate("/project");

  if (!project) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-slate-50 text-center">
        <p className="text-sm text-slate-500">
          프로젝트를 찾을 수 없어요. 목록에서 다시 선택해 주세요.
        </p>
        <button
          onClick={goBack}
          className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
        >
          프로젝트 목록으로 이동
        </button>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50">
      <Header showBack onBack={goBack} />

      <div className="mx-auto flex max-w-6xl">
        <aside className="w-56 shrink-0 border-r border-slate-200 bg-white px-4 py-6">
          <div className="mb-6 flex items-center gap-2 px-1">
            <Folder className="h-4 w-4 text-blue-500" />
            <div>
              <p className="text-sm font-semibold text-slate-900">
                {project.name}
              </p>
              <p className="text-xs text-slate-400">{project.stack}</p>
            </div>
          </div>
          <nav className="space-y-1">
            {SIDE_NAV.map((item) => {
              const Icon = ICONS[item.icon];
              const active = activeNav === item.key;
              return (
                <button
                  key={item.key}
                  onClick={() => setActiveNav(item.key)}
                  className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm ${
                    active
                      ? "bg-blue-50 font-medium text-blue-600"
                      : "text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  <Icon className="h-4 w-4" />
                  {item.label}
                </button>
              );
            })}
          </nav>
          <div className="mt-10 border-t border-slate-100 pt-4">
            <button className="flex items-center gap-2.5 px-3 py-2 text-sm text-slate-500 hover:text-slate-700">
              <Settings className="h-4 w-4" />
              설정
            </button>
          </div>
        </aside>

        <main className="flex-1 px-8 py-8">
          <h1 className="text-2xl font-semibold text-slate-900">
            {project.name}
          </h1>
          <div className="mt-1 flex items-center justify-between">
            <p className="text-sm text-slate-500">
              프로젝트의 요구사항과 코드를 분석하고 AI를 통해 구현 상태를
              검증하세요.
            </p>
            <div className="flex shrink-0 gap-2">
              <button className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
                코드 분석
              </button>
              <button className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700">
                요구사항 분석
              </button>
            </div>
          </div>

          <div className="mt-6 grid grid-cols-4 gap-4">
            <StatCard
              label="분석된 요구사항"
              value={`${project.requirements}개`}
              sub="+4개 추가됨"
            />
            <StatCard
              label="전체 코드 파일"
              value={`${project.files}개`}
              sub="Java, XML, SQL"
            />
            <StatCard label="검증 완료 요구사항" value="15개" sub="지난주 대비 +2" />
            <StatCard
              label="전체 구현 검증률"
              value={`${project.rate}%`}
              sub="상승 중"
              valueClass="text-blue-600"
            />
          </div>

          <div className="mt-6 rounded-xl border border-slate-200 bg-white p-6">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">
                검증 진행률
              </h2>
              <span className="text-2xl font-semibold text-blue-600">
                {project.rate}%
              </span>
            </div>
            <p className="mt-1 text-sm text-slate-500">
              15 / {project.requirements} 요구사항 구현 및 검증 완료
            </p>
            <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                className="h-full rounded-full bg-blue-600"
                style={{ width: `${project.rate}%` }}
              />
            </div>
            <div className="mt-3 flex items-center gap-5 text-xs text-slate-500">
              <span className="flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-emerald-500" />
                구현 완료 (15)
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-amber-500" />
                부분 구현 (4)
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-rose-500" />
                미구현 (3)
              </span>
            </div>
          </div>

          <div className="mt-6 grid grid-cols-[1.2fr_1fr] gap-4">
            <div className="rounded-xl border border-slate-200 bg-white p-6">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-slate-900">
                  최근 검증 결과
                </h2>
                <button className="text-sm text-blue-600 hover:underline">
                  전체 보기
                </button>
              </div>
              <div className="mt-3 divide-y divide-slate-100">
                {RECENT_RESULTS.map((r) => (
                  <div
                    key={r.name}
                    className="flex items-center justify-between py-3 text-sm"
                  >
                    <span className="text-slate-700">{r.name}</span>
                    <ResultTone tone={r.tone}>
                      {r.tone === "done" && "✓ 구현됨"}
                      {r.tone === "partial" && "⚠ 부분 구현"}
                      {r.tone === "missing" && "⊘ 미구현"}
                    </ResultTone>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-blue-50/40 p-6">
              <div className="flex items-center gap-2">
                <span className="flex h-7 w-7 items-center justify-center rounded-full bg-blue-100">
                  <Sparkles className="h-4 w-4 text-blue-600" />
                </span>
                <h2 className="text-base font-semibold text-slate-900">
                  AI Pilot
                </h2>
              </div>
              <p className="mt-2 text-sm text-slate-500">
                프로젝트 코드와 정의된 요구사항을 바탕으로 궁금한 구현 상태에
                대해 질문하세요. AI가 클래스 분석과 호출 흐름을 파악하여
                알려드립니다.
              </p>
              <input
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="로그인이 구현되어 있는지 알려줘"
                className="mt-4 w-full rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm outline-none focus:border-blue-400"
              />
              <button className="mt-3 text-sm font-medium text-blue-600 hover:underline">
                AI Pilot 열기 →
              </button>
            </div>
          </div>
        </main>
      </div>
    </div>
  );
}
