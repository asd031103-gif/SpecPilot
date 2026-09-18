import { useEffect, useState } from "react";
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
  Trash2,
  ChevronDown,
} from "lucide-react";
import Header from "../components/Header";
import { StatCard } from "../components/ui";
import { SIDE_NAV, STACKS } from "../data/mockData";
import { getProject, updateProject, deleteProject } from "../api/projects";

const ICONS = {
  LayoutGrid,
  FileText,
  Code2,
  Sparkles,
  CheckCircle2,
  ClipboardList,
};

function EmptyState({ icon: Icon, title, description, actionLabel }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-slate-200 bg-white py-16 text-center">
      <span className="flex h-10 w-10 items-center justify-center rounded-full bg-slate-100">
        <Icon className="h-5 w-5 text-slate-400" />
      </span>
      <p className="text-sm font-medium text-slate-600">{title}</p>
      <p className="max-w-xs text-xs text-slate-400">{description}</p>
      {actionLabel && (
        <button
          disabled
          title="준비 중인 기능입니다"
          className="mt-1 flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-4 py-2 text-sm font-medium text-slate-400 cursor-not-allowed"
        >
          {actionLabel}
        </button>
      )}
    </div>
  );
}

export default function ProjectDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [activeNav, setActiveNav] = useState("dashboard");
  const [question, setQuestion] = useState("");
  const [project, setProject] = useState(null);
  const [loading, setLoading] = useState(true);

  const [settingsName, setSettingsName] = useState("");
  const [settingsDesc, setSettingsDesc] = useState("");
  const [settingsStack, setSettingsStack] = useState(STACKS[0]);
  const [settingsError, setSettingsError] = useState("");
  const [savingSettings, setSavingSettings] = useState(false);
  const [savedJustNow, setSavedJustNow] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const goBack = () => navigate("/project");

  useEffect(() => {
    let ignore = false;

    getProject(id)
      .then((data) => {
        if (ignore) return;
        setProject(data);
        setSettingsName(data.name);
        setSettingsDesc(data.description ?? "");
        setSettingsStack(data.stack);
      })
      .catch(() => !ignore && setProject(null))
      .finally(() => !ignore && setLoading(false));

    return () => {
      ignore = true;
    };
  }, [id]);

  const handleSaveSettings = async (e) => {
    e.preventDefault();

    if (!settingsName.trim()) {
      setSettingsError("프로젝트 이름을 입력하세요");
      return;
    }

    setSettingsError("");
    setSavingSettings(true);

    try {
      const updated = await updateProject(id, {
        name: settingsName.trim(),
        description: settingsDesc,
        stack: settingsStack,
      });
      setProject(updated);
      setSavedJustNow(true);
      setTimeout(() => setSavedJustNow(false), 2000);
    } catch (err) {
      setSettingsError(err.message);
    } finally {
      setSavingSettings(false);
    }
  };

  const handleDeleteProject = async () => {
    if (!window.confirm(`"${project.name}" 프로젝트를 삭제할까요? 되돌릴 수 없어요.`)) {
      return;
    }

    setDeleting(true);

    try {
      await deleteProject(id);
      navigate("/project");
    } catch (err) {
      setSettingsError(err.message);
      setDeleting(false);
    }
  };

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-400">
        불러오는 중...
      </div>
    );
  }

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

  const analyzed = project.rate > 0;
  const hasRequirementsResult = project.requirements > 0;
  const hasCodeResult = project.files > 0;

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
            <button
              onClick={() => setActiveNav("settings")}
              className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm ${
                activeNav === "settings"
                  ? "bg-blue-50 font-medium text-blue-600"
                  : "text-slate-600 hover:bg-slate-50"
              }`}
            >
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
              <button
                disabled
                title="준비 중인 기능입니다"
                className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-300 cursor-not-allowed"
              >
                코드 분석
              </button>
              <button
                disabled
                title="준비 중인 기능입니다"
                className="rounded-lg bg-blue-200 px-4 py-2 text-sm font-medium text-white cursor-not-allowed"
              >
                요구사항 분석
              </button>
            </div>
          </div>

          <div className="mt-6 grid grid-cols-3 gap-4">
            <StatCard
              label="분석된 요구사항"
              value={`${project.requirements}개`}
              sub={analyzed ? "최근 분석 기준" : "분석 전"}
            />
            <StatCard
              label="전체 코드 파일"
              value={`${project.files}개`}
              sub={analyzed ? "최근 분석 기준" : "분석 전"}
            />
            <StatCard
              label="전체 구현 검증률"
              value={`${project.rate}%`}
              sub={analyzed ? "최근 분석 기준" : "분석 전"}
              valueClass="text-blue-600"
            />
          </div>

          {activeNav === "dashboard" && (
            <div className="mt-6 rounded-xl border border-slate-200 bg-white p-6">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-slate-900">
                  검증 진행률
                </h2>
                <span className="text-2xl font-semibold text-blue-600">
                  {project.rate}%
                </span>
              </div>
              {analyzed ? (
                <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-slate-100">
                  <div
                    className="h-full rounded-full bg-blue-600"
                    style={{ width: `${project.rate}%` }}
                  />
                </div>
              ) : (
                <p className="mt-2 text-sm text-slate-400">
                  아직 분석이 실행되지 않았어요. 요구사항 분석과 코드 분석을
                  먼저 실행해 주세요.
                </p>
              )}
            </div>
          )}

          {activeNav === "dashboard" && (
            <div className="mt-6">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-slate-900">
                  최근 검증 결과
                </h2>
                <button
                  disabled
                  title="준비 중인 기능입니다"
                  className="text-sm text-slate-300 cursor-not-allowed"
                >
                  전체 보기
                </button>
              </div>
              <div className="mt-3">
                <EmptyState
                  icon={CheckCircle2}
                  title="아직 검증 결과가 없어요"
                  description="요구사항 분석과 코드 분석을 실행하면 검증 결과가 여기에 표시돼요."
                />
              </div>
            </div>
          )}

          {activeNav === "requirements" && (
            <div className="mt-6">
              <EmptyState
                icon={FileText}
                title={
                  hasRequirementsResult
                    ? "최근 분석된 요구사항이에요"
                    : "아직 분석된 요구사항이 없어요"
                }
                description={
                  hasRequirementsResult
                    ? "업로드한 요구사항 문서에서 구조화한 요구사항 목록이 여기에 표시돼요. 문서가 바뀌었다면 다시 분석을 요청하세요."
                    : "업로드한 요구사항 문서를 분석하면 구조화된 요구사항 목록이 여기에 표시돼요. 이후 언제든 다시 분석을 요청할 수 있어요."
                }
                actionLabel={
                  hasRequirementsResult ? "요구사항 다시 분석 요청" : "요구사항 분석 실행"
                }
              />
            </div>
          )}

          {activeNav === "code" && (
            <div className="mt-6">
              <EmptyState
                icon={Code2}
                title={
                  hasCodeResult
                    ? "최근 분석된 코드 구조예요"
                    : "아직 분석된 코드가 없어요"
                }
                description={
                  hasCodeResult
                    ? "업로드한 코드를 파일·모듈 단위로 나눈 구조가 여기에 표시돼요. 요구사항과 대조하기 전에 먼저 구조를 확인하세요. 코드가 바뀌었다면 다시 분석을 요청하세요."
                    : "업로드한 코드를 파일·모듈 단위로 나눠서 보여주는 화면이에요. 요구사항과 코드를 대조하기 전에 먼저 이 화면에서 코드 구조를 확인하게 돼요."
                }
                actionLabel={hasCodeResult ? "코드 다시 분석 요청" : "코드 분석 실행"}
              />
            </div>
          )}

          {activeNav === "pilot" && (
            <div className="mt-6 rounded-xl border border-slate-200 bg-blue-50/40 p-6">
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
                disabled
                placeholder="AI Pilot은 준비 중인 기능입니다"
                className="mt-4 w-full cursor-not-allowed rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5 text-sm text-slate-400 outline-none"
              />
              <button
                disabled
                title="준비 중인 기능입니다"
                className="mt-3 text-sm font-medium text-blue-300 cursor-not-allowed"
              >
                AI Pilot 열기 →
              </button>
            </div>
          )}

          {activeNav === "results" && (
            <div className="mt-6">
              <EmptyState
                icon={CheckCircle2}
                title="아직 검증 결과가 없어요"
                description="요구사항 분석과 코드 분석을 실행하면 검증 결과가 여기에 표시돼요."
              />
            </div>
          )}

          {activeNav === "tests" && (
            <div className="mt-6">
              <EmptyState
                icon={ClipboardList}
                title="아직 생성된 테스트 케이스가 없어요"
                description="검증이 완료되면 테스트 사양서가 여기에 자동 생성돼요."
              />
            </div>
          )}

          {activeNav === "settings" && (
            <div className="mt-6 space-y-6">
              <form
                onSubmit={handleSaveSettings}
                className="rounded-xl border border-slate-200 bg-white p-6"
              >
                <h2 className="text-base font-semibold text-slate-900">
                  프로젝트 정보
                </h2>

                <div className="mt-4 space-y-4">
                  <div>
                    <label className="mb-1.5 block text-sm text-slate-700">
                      프로젝트 이름
                    </label>
                    <input
                      value={settingsName}
                      onChange={(e) => setSettingsName(e.target.value)}
                      className="w-full rounded-lg border border-slate-200 px-3 py-2.5 text-sm text-slate-900 outline-none focus:border-blue-400"
                    />
                  </div>

                  <div>
                    <label className="mb-1.5 block text-sm text-slate-700">
                      설명
                    </label>
                    <textarea
                      value={settingsDesc}
                      onChange={(e) => setSettingsDesc(e.target.value)}
                      rows={3}
                      className="w-full resize-none rounded-lg border border-slate-200 px-3 py-2.5 text-sm text-slate-900 outline-none focus:border-blue-400"
                    />
                  </div>

                  <div>
                    <label className="mb-1.5 block text-sm text-slate-700">
                      기술 스택
                    </label>
                    <div className="relative">
                      <select
                        value={settingsStack}
                        onChange={(e) => setSettingsStack(e.target.value)}
                        className="w-full appearance-none rounded-lg border border-slate-200 px-3 py-2.5 text-sm text-slate-900 outline-none focus:border-blue-400"
                      >
                        {STACKS.map((s) => (
                          <option key={s} value={s}>
                            {s}
                          </option>
                        ))}
                      </select>
                      <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    </div>
                  </div>
                </div>

                {settingsError && (
                  <p className="mt-4 text-sm text-red-500">{settingsError}</p>
                )}

                <div className="mt-5 flex items-center gap-3">
                  <button
                    type="submit"
                    disabled={savingSettings}
                    className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-60"
                  >
                    {savingSettings ? "저장 중..." : "변경사항 저장"}
                  </button>
                  {savedJustNow && (
                    <span className="text-sm text-emerald-600">저장됐어요</span>
                  )}
                </div>
              </form>

              <div className="rounded-xl border border-rose-200 bg-rose-50/40 p-6">
                <h2 className="text-base font-semibold text-rose-700">
                  위험 구역
                </h2>
                <p className="mt-1 text-sm text-rose-600/80">
                  프로젝트를 삭제하면 모든 데이터가 사라지고 되돌릴 수 없어요.
                </p>
                <button
                  onClick={handleDeleteProject}
                  disabled={deleting}
                  className="mt-4 flex items-center gap-1.5 rounded-lg bg-rose-600 px-4 py-2 text-sm font-medium text-white hover:bg-rose-700 disabled:opacity-60"
                >
                  <Trash2 className="h-4 w-4" />
                  {deleting ? "삭제 중..." : "프로젝트 삭제"}
                </button>
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
