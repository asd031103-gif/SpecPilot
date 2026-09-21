import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  Folder,
  LayoutGrid,
  FileText,
  Code2,
  CheckCircle2,
  ClipboardList,
  Settings,
  Trash2,
  ChevronDown,
  Loader2,
  ChevronRight,
  RotateCcw,
  Save,
  AlertTriangle,
} from "lucide-react";
import Header from "../components/Header";
import { StatCard, ResultTone } from "../components/ui";
import UploadDropzone from "../components/UploadDropzone";
import PipelineStepper from "../components/PipelineStepper";
import { SIDE_NAV, STACKS } from "../data/mockData";
import { getProject, updateProject, deleteProject } from "../api/projects";
import { useProjectPipeline } from "../hooks/useProjectPipeline";

const ICONS = {
  LayoutGrid,
  FileText,
  Code2,
  CheckCircle2,
  ClipboardList,
};

function EmptyState({ icon: Icon, title, description, actionLabel, onAction }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-slate-200 bg-white py-16 text-center">
      <span className="flex h-10 w-10 items-center justify-center rounded-full bg-slate-100">
        <Icon className="h-5 w-5 text-slate-400" />
      </span>
      <p className="text-sm font-medium text-slate-600">{title}</p>
      <p className="max-w-xs text-xs text-slate-400">{description}</p>
      {actionLabel && (
        <button
          onClick={onAction}
          disabled={!onAction}
          title={onAction ? undefined : "준비 중인 기능입니다"}
          className={`mt-1 flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-medium ${
            onAction
              ? "border border-blue-200 bg-blue-50 text-blue-600 hover:bg-blue-100"
              : "border border-slate-200 bg-slate-50 text-slate-400 cursor-not-allowed"
          }`}
        >
          {actionLabel}
        </button>
      )}
    </div>
  );
}

function LoadingPanel({ text }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-xl border border-slate-200 bg-white py-16 text-center">
      <Loader2 className="h-6 w-6 animate-spin text-blue-500" />
      <p className="text-sm text-slate-500">{text}</p>
    </div>
  );
}

function UploadStep({ pipeline }) {
  const [specFile, setSpecFile] = useState(null);
  const [codeFile, setCodeFile] = useState(null);
  const canStart = specFile && codeFile;

  const handleStart = async () => {
    pipeline.uploadFiles({
      specFileName: specFile.name,
      codeFileName: codeFile.name,
    });
    await pipeline.runSpecAnalysis();
  };

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-6">
      <h2 className="text-base font-semibold text-slate-900">
        기획서와 코드를 업로드하세요
      </h2>
      <p className="mt-1 text-sm text-slate-500">
        업로드가 끝나면 AI가 기획서를 분석해서 구현 요구사항을 추출해요.
      </p>

      <div className="mt-5 space-y-4">
        <UploadDropzone
          label="요구사항 문서"
          required
          fileName={specFile?.name}
          placeholder="기획서 · 요구사항 문서를 업로드하세요"
          hint="최대 50MB · PDF, Word, 텍스트, 마크다운"
          accept=".pdf,.doc,.docx,.txt,.md"
          onFileSelected={setSpecFile}
        />
        <UploadDropzone
          label="코드 파일"
          required
          fileName={codeFile?.name}
          placeholder="ZIP 파일을 업로드하세요"
          hint="최대 50MB · 소스 코드 디렉토리가 포함된 아카이브"
          accept=".zip"
          onFileSelected={setCodeFile}
        />
      </div>

      <button
        onClick={handleStart}
        disabled={!canStart}
        className="mt-5 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-40"
      >
        업로드하고 요구사항 분석 시작
      </button>
    </div>
  );
}

function RequirementsChecklist({ pipeline }) {
  const confirmedCount = pipeline.requirements.filter((r) => r.confirmed).length;

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-base font-semibold text-slate-900">
            추출된 요구사항
          </h2>
          <p className="mt-1 text-sm text-slate-500">
            항목을 확인하고, 필요하면 내용을 직접 수정하세요.
          </p>
        </div>
        <span className="text-sm text-slate-400">
          {confirmedCount}/{pipeline.requirements.length} 확인됨
        </span>
      </div>

      <ul className="mt-4 space-y-2">
        {pipeline.requirements.map((req) => (
          <li
            key={req.id}
            className="flex items-start gap-3 rounded-lg border border-slate-100 bg-slate-50/60 px-3 py-2.5"
          >
            <input
              type="checkbox"
              checked={req.confirmed}
              onChange={() => pipeline.toggleRequirementConfirmed(req.id)}
              className="mt-1.5 h-4 w-4 shrink-0 accent-blue-600"
            />
            <input
              value={req.text}
              onChange={(e) => pipeline.editRequirementText(req.id, e.target.value)}
              className={`w-full bg-transparent text-sm outline-none ${
                req.confirmed ? "text-slate-400 line-through" : "text-slate-700"
              }`}
            />
          </li>
        ))}
      </ul>
    </div>
  );
}

function ComparisonResults({ pipeline, onGoToNav }) {
  const [expandedId, setExpandedId] = useState(null);

  const rows = pipeline.requirements.map((req) => ({
    requirement: req,
    result: pipeline.comparisonResults.find((r) => r.requirementId === req.id),
  }));

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-6">
      <h2 className="text-base font-semibold text-slate-900">
        요구사항별 구현 상태
      </h2>
      <p className="mt-1 text-sm text-slate-500">
        문제가 있는 항목을 클릭하면 근거가 되는 코드를 볼 수 있어요.
      </p>

      <ul className="mt-4 divide-y divide-slate-100">
        {rows.map(({ requirement, result }) => {
          const expanded = expandedId === requirement.id;
          return (
            <li key={requirement.id} className="py-3">
              <button
                onClick={() => setExpandedId(expanded ? null : requirement.id)}
                className="flex w-full items-center justify-between gap-3 text-left"
              >
                <span className="text-sm text-slate-700">{requirement.text}</span>
                <span className="flex shrink-0 items-center gap-2">
                  {result && <ResultTone tone={result.status}>
                    {{ done: "구현됨", partial: "부분구현", missing: "미구현" }[result.status]}
                  </ResultTone>}
                  <ChevronDown
                    className={`h-4 w-4 text-slate-400 transition-transform ${
                      expanded ? "rotate-180" : ""
                    }`}
                  />
                </span>
              </button>

              {expanded && result && (
                <div className="mt-3 rounded-lg bg-slate-50 p-4">
                  <p className="text-xs text-slate-500">{result.explanation}</p>
                  <p className="mt-2 text-xs font-medium text-slate-400">
                    {result.file}
                  </p>
                  <pre className="mt-1 overflow-x-auto rounded-md bg-slate-900 p-3 text-xs text-slate-100">
                    <code>{result.snippet}</code>
                  </pre>
                </div>
              )}
            </li>
          );
        })}
      </ul>

      <button
        onClick={() => onGoToNav("tests")}
        className="mt-5 flex items-center gap-1 text-sm font-medium text-blue-600 hover:text-blue-700"
      >
        테스트 사양서 생성하러 가기
        <ChevronRight className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}

function TestCasesList({ pipeline }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-6">
      <h2 className="text-base font-semibold text-slate-900">
        생성된 테스트 사양
      </h2>
      <p className="mt-1 text-sm text-slate-500">
        검증 결과를 바탕으로 자동 생성된 테스트 케이스예요.
      </p>

      <ul className="mt-4 space-y-3">
        {pipeline.testCases.map((test) => {
          const requirement = pipeline.requirements.find(
            (r) => r.id === test.requirementId
          );
          return (
            <li
              key={test.id}
              className="rounded-lg border border-slate-100 bg-slate-50/60 p-4"
            >
              <p className="text-sm font-medium text-slate-800">{test.title}</p>
              <p className="mt-1 text-sm text-slate-500">{test.description}</p>
              {requirement && (
                <p className="mt-2 text-xs text-slate-400">
                  관련 요구사항: {requirement.text}
                </p>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export default function ProjectDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const pipeline = useProjectPipeline(id);
  const [activeNav, setActiveNav] = useState(() =>
    pipeline.stage === "idle" ? "requirements" : "dashboard"
  );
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

  const requirementsReady = [
    "requirements_ready",
    "comparing",
    "compared",
    "generating_tests",
    "tests_ready",
  ].includes(pipeline.stage);
  const compared = ["compared", "generating_tests", "tests_ready"].includes(
    pipeline.stage
  );
  const testsReady = pipeline.stage === "tests_ready";

  const doneCount = pipeline.comparisonResults.filter((r) => r.status === "done").length;
  const partialCount = pipeline.comparisonResults.filter((r) => r.status === "partial").length;
  const missingCount = pipeline.comparisonResults.filter((r) => r.status === "missing").length;
  const rate = compared
    ? Math.round((doneCount / pipeline.comparisonResults.length) * 100)
    : project.rate;
  const requirementsCount = pipeline.requirements.length || project.requirements;
  const filesCount = pipeline.codeFileName ? 1 : project.files;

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
          <p className="mt-1 text-sm text-slate-500">
            프로젝트의 요구사항과 코드를 분석하고 AI를 통해 구현 상태를
            검증하세요.
          </p>

          <div className="mt-6 grid grid-cols-3 gap-4">
            <StatCard
              label="분석된 요구사항"
              value={`${requirementsCount}개`}
              sub={requirementsReady ? "최근 분석 기준" : "분석 전"}
            />
            <StatCard
              label="업로드된 코드"
              value={filesCount ? "업로드됨" : "없음"}
              sub={pipeline.codeFileName ?? "코드 파일 미업로드"}
            />
            <StatCard
              label="전체 구현 검증률"
              value={`${rate}%`}
              sub={compared ? "최근 분석 기준" : "분석 전"}
              valueClass="text-blue-600"
            />
          </div>

          {activeNav === "dashboard" && (
            <div className="mt-6 rounded-xl border border-slate-200 bg-white p-6">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-slate-900">
                  진행 단계
                </h2>
                {pipeline.stage !== "idle" && (
                  <button
                    onClick={() => {
                      if (
                        window.confirm(
                          "진행 상태를 초기화하고 처음부터 다시 시작할까요?"
                        )
                      ) {
                        pipeline.resetPipeline();
                        setActiveNav("requirements");
                      }
                    }}
                    className="flex items-center gap-1 text-xs text-slate-400 hover:text-slate-600"
                  >
                    <RotateCcw className="h-3 w-3" />
                    처음부터 다시
                  </button>
                )}
              </div>
              <div className="mt-4">
                <PipelineStepper stage={pipeline.stage} />
              </div>
            </div>
          )}

          {activeNav === "dashboard" && (
            <div className="mt-6 rounded-xl border border-slate-200 bg-white p-6">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-slate-900">
                  검증 진행률
                </h2>
                <span className="text-2xl font-semibold text-blue-600">
                  {rate}%
                </span>
              </div>
              {compared ? (
                <>
                  <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-slate-100">
                    <div
                      className="h-full rounded-full bg-blue-600"
                      style={{ width: `${rate}%` }}
                    />
                  </div>
                  <div className="mt-4 flex gap-4 text-sm">
                    <span className="text-emerald-600">구현됨 {doneCount}</span>
                    <span className="text-amber-600">부분구현 {partialCount}</span>
                    <span className="text-rose-600">미구현 {missingCount}</span>
                  </div>
                </>
              ) : (
                <p className="mt-2 text-sm text-slate-400">
                  아직 분석이 실행되지 않았어요. 요구사항 분석과 코드 비교
                  검증을 먼저 실행해 주세요.
                </p>
              )}
            </div>
          )}

          {activeNav === "requirements" && (
            <div className="mt-6">
              {pipeline.stage === "idle" && <UploadStep pipeline={pipeline} />}
              {pipeline.stage === "analyzing" && (
                <LoadingPanel text="기획서를 분석하고 요구사항을 추출하는 중이에요..." />
              )}
              {requirementsReady && <RequirementsChecklist pipeline={pipeline} />}
            </div>
          )}

          {activeNav === "code" && (
            <div className="mt-6">
              {pipeline.codeFileName ? (
                <div className="rounded-xl border border-slate-200 bg-white p-6">
                  <h2 className="text-base font-semibold text-slate-900">
                    업로드된 코드
                  </h2>
                  <p className="mt-2 text-sm text-slate-500">
                    {pipeline.codeFileName}
                  </p>
                  <p className="mt-4 text-xs text-slate-400">
                    코드와 요구사항의 대조 결과는 '검증 결과' 메뉴에서 확인할 수 있어요.
                  </p>
                </div>
              ) : (
                <EmptyState
                  icon={Code2}
                  title="아직 업로드된 코드가 없어요"
                  description="요구사항 분석 메뉴에서 기획서와 함께 코드를 업로드하세요."
                  actionLabel="요구사항 분석으로 이동"
                  onAction={() => setActiveNav("requirements")}
                />
              )}
            </div>
          )}

          {activeNav === "results" && (
            <div className="mt-6">
              {!requirementsReady && (
                <EmptyState
                  icon={CheckCircle2}
                  title="먼저 요구사항 분석을 완료하세요"
                  description="코드 비교 검증은 요구사항 체크리스트가 준비된 다음에 실행할 수 있어요."
                  actionLabel="요구사항 분석으로 이동"
                  onAction={() => setActiveNav("requirements")}
                />
              )}

              {requirementsReady && pipeline.stage === "requirements_ready" && (
                <div className="rounded-xl border border-slate-200 bg-white p-6 text-center">
                  <CheckCircle2 className="mx-auto h-8 w-8 text-blue-400" />
                  <h2 className="mt-3 text-base font-semibold text-slate-900">
                    요구사항과 코드를 비교할 준비가 됐어요
                  </h2>
                  <p className="mt-1 text-sm text-slate-500">
                    업로드한 코드를 기준으로 각 요구사항의 구현 상태를 판정합니다.
                  </p>
                  <button
                    onClick={() => pipeline.runCodeComparison()}
                    className="mt-4 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-blue-700"
                  >
                    코드 비교 검증 시작
                  </button>
                </div>
              )}

              {pipeline.stage === "comparing" && (
                <LoadingPanel text="요구사항과 코드를 비교해서 구현 상태를 판정하는 중이에요..." />
              )}

              {compared && (
                <ComparisonResults pipeline={pipeline} onGoToNav={setActiveNav} />
              )}
            </div>
          )}

          {activeNav === "tests" && (
            <div className="mt-6">
              {!compared && (
                <EmptyState
                  icon={ClipboardList}
                  title="먼저 코드 비교 검증을 완료하세요"
                  description="검증 결과가 나온 다음에 테스트 사양서를 생성할 수 있어요."
                  actionLabel="검증 결과로 이동"
                  onAction={() => setActiveNav("results")}
                />
              )}

              {pipeline.stage === "compared" && (
                <div className="rounded-xl border border-slate-200 bg-white p-6 text-center">
                  <ClipboardList className="mx-auto h-8 w-8 text-blue-400" />
                  <h2 className="mt-3 text-base font-semibold text-slate-900">
                    테스트 사양서를 생성할 수 있어요
                  </h2>
                  <p className="mt-1 text-sm text-slate-500">
                    검증 결과를 바탕으로 테스트 케이스를 자동 생성합니다.
                  </p>
                  <button
                    onClick={() => pipeline.runTestGeneration()}
                    className="mt-4 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-blue-700"
                  >
                    테스트 사양 생성
                  </button>
                </div>
              )}

              {pipeline.stage === "generating_tests" && (
                <LoadingPanel text="검증 결과를 바탕으로 테스트 사양서를 생성하는 중이에요..." />
              )}

              {testsReady && <TestCasesList pipeline={pipeline} />}
            </div>
          )}

          {activeNav === "settings" && (
            <div className="mt-6 space-y-6">
              <form
                onSubmit={handleSaveSettings}
                className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm"
              >
                <div className="flex items-center gap-2.5">
                  <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-50">
                    <Settings className="h-4 w-4 text-blue-600" />
                  </span>
                  <div>
                    <h2 className="text-base font-semibold text-slate-900">
                      프로젝트 정보
                    </h2>
                    <p className="text-xs text-slate-400">
                      이름, 설명, 기술 스택을 수정할 수 있어요.
                    </p>
                  </div>
                </div>

                <div className="mt-6 space-y-5">
                  <div>
                    <label className="mb-1.5 block text-sm font-medium text-slate-700">
                      프로젝트 이름
                    </label>
                    <input
                      value={settingsName}
                      onChange={(e) => setSettingsName(e.target.value)}
                      className="w-full rounded-lg border border-slate-200 px-3.5 py-2.5 text-sm text-slate-900 outline-none transition-colors focus:border-blue-400 focus:ring-4 focus:ring-blue-50"
                    />
                  </div>

                  <div>
                    <div className="mb-1.5 flex items-center justify-between">
                      <label className="text-sm font-medium text-slate-700">
                        설명
                      </label>
                      <span className="text-xs text-slate-300">
                        {settingsDesc.length}/300
                      </span>
                    </div>
                    <textarea
                      value={settingsDesc}
                      onChange={(e) => setSettingsDesc(e.target.value.slice(0, 300))}
                      rows={3}
                      className="w-full resize-none rounded-lg border border-slate-200 px-3.5 py-2.5 text-sm text-slate-900 outline-none transition-colors focus:border-blue-400 focus:ring-4 focus:ring-blue-50"
                    />
                  </div>

                  <div>
                    <label className="mb-2 block text-sm font-medium text-slate-700">
                      기술 스택
                    </label>
                    <div className="flex flex-wrap gap-2">
                      {STACKS.map((s) => (
                        <button
                          type="button"
                          key={s}
                          onClick={() => setSettingsStack(s)}
                          className={`rounded-full border px-3.5 py-1.5 text-sm transition-colors ${
                            settingsStack === s
                              ? "border-blue-600 bg-blue-600 text-white"
                              : "border-slate-200 bg-white text-slate-600 hover:border-blue-200 hover:bg-blue-50"
                          }`}
                        >
                          {s}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>

                {settingsError && (
                  <p className="mt-4 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-600">
                    {settingsError}
                  </p>
                )}

                <div className="mt-6 flex items-center gap-3 border-t border-slate-100 pt-5">
                  <button
                    type="submit"
                    disabled={savingSettings}
                    className="flex items-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    <Save className="h-4 w-4" />
                    {savingSettings ? "저장 중..." : "변경사항 저장"}
                  </button>
                  {savedJustNow && (
                    <span className="flex items-center gap-1 text-sm font-medium text-emerald-600">
                      <CheckCircle2 className="h-4 w-4" />
                      저장됐어요
                    </span>
                  )}
                </div>
              </form>

              <div className="rounded-2xl border border-rose-200 bg-rose-50/60 p-6">
                <div className="flex items-center gap-2.5">
                  <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-rose-100">
                    <AlertTriangle className="h-4 w-4 text-rose-600" />
                  </span>
                  <div>
                    <h2 className="text-base font-semibold text-rose-700">
                      위험 구역
                    </h2>
                    <p className="text-xs text-rose-600/70">
                      프로젝트를 삭제하면 모든 데이터가 사라지고 되돌릴 수 없어요.
                    </p>
                  </div>
                </div>
                <button
                  onClick={handleDeleteProject}
                  disabled={deleting}
                  className="mt-4 flex items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-4 py-2.5 text-sm font-medium text-rose-600 transition-colors hover:bg-rose-600 hover:text-white disabled:cursor-not-allowed disabled:opacity-60"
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
