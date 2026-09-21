import { useState } from "react";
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
  Save,
  AlertTriangle,
  Download,
} from "lucide-react";
import Header from "../components/Header";
import { StatCard, ResultTone } from "../components/ui";
import PipelineStepper from "../components/PipelineStepper";
import {
  PROJECT_STATUS_LABEL,
  VERIFICATION_STATUS_TONE,
  SIDE_NAV,
} from "../data/mockData";
import { updateProject, deleteProject, getEvidence, downloadTestSpec } from "../api/analysis";
import { useAnalysisProject } from "../hooks/useAnalysisProject";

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
          className="mt-1 flex items-center gap-1.5 rounded-lg border border-blue-200 bg-blue-50 px-4 py-2 text-sm font-medium text-blue-600 hover:bg-blue-100"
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

function RequirementsOverview({ requirementsData }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-6">
      <div className="flex items-center justify-between">
        <h2 className="text-base font-semibold text-slate-900">추출된 요구사항</h2>
        <span className="text-sm text-slate-400">{requirementsData.summary.total}개</span>
      </div>
      <ul className="mt-4 space-y-2">
        {requirementsData.requirements.map((req) => (
          <li
            key={req.id}
            className="rounded-lg border border-slate-100 bg-slate-50/60 px-3 py-2.5"
          >
            <div className="flex items-center justify-between gap-3">
              <span className="text-sm font-medium text-slate-800">{req.feature}</span>
              <ResultTone tone={VERIFICATION_STATUS_TONE[req.status] ?? "missing"}>
                {req.status}
              </ResultTone>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              {req.condition} → {req.action}
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}

function EvidenceSnippet({ evidence }) {
  return (
    <div className="mt-2">
      <p className="text-xs font-medium text-slate-400">{evidence.file}</p>
      <div className="mt-1 overflow-x-auto rounded-md bg-slate-900 p-3 font-mono text-xs text-slate-100">
        {evidence.snippet.map((line) => (
          <div
            key={line.line}
            className={`whitespace-pre px-1 ${line.highlight ? "bg-slate-700" : ""}`}
          >
            <span className="mr-3 inline-block w-8 text-right text-slate-500">
              {line.line}
            </span>
            {line.text}
          </div>
        ))}
      </div>
    </div>
  );
}

function ComparisonResults({ requirementsData, projectId }) {
  const [expandedReqId, setExpandedReqId] = useState(null);
  const [evidenceByReq, setEvidenceByReq] = useState({});
  const [loadingEvidenceFor, setLoadingEvidenceFor] = useState(null);

  const toggle = async (reqId) => {
    if (expandedReqId === reqId) {
      setExpandedReqId(null);
      return;
    }
    setExpandedReqId(reqId);
    if (!evidenceByReq[reqId]) {
      setLoadingEvidenceFor(reqId);
      try {
        const ev = await getEvidence(projectId, reqId);
        setEvidenceByReq((prev) => ({ ...prev, [reqId]: ev }));
      } finally {
        setLoadingEvidenceFor(null);
      }
    }
  };

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-6">
      <h2 className="text-base font-semibold text-slate-900">요구사항별 구현 상태</h2>
      <p className="mt-1 text-sm text-slate-500">
        항목을 클릭하면 체크리스트별 판정과 근거 코드를 볼 수 있어요.
      </p>

      <ul className="mt-4 divide-y divide-slate-100">
        {requirementsData.requirements.map((req) => {
          const expanded = expandedReqId === req.id;
          const evidenceByItem = {};
          for (const e of evidenceByReq[req.id] ?? []) {
            (evidenceByItem[e.checklist_item_id] ??= []).push(e);
          }

          return (
            <li key={req.id} className="py-3">
              <button
                onClick={() => toggle(req.id)}
                className="flex w-full items-center justify-between gap-3 text-left"
              >
                <div>
                  <span className="text-sm font-medium text-slate-800">{req.feature}</span>
                  <p className="mt-0.5 text-xs text-slate-400">
                    {req.id} · {req.original_text}
                  </p>
                </div>
                <span className="flex shrink-0 items-center gap-2">
                  <ResultTone tone={VERIFICATION_STATUS_TONE[req.status] ?? "missing"}>
                    {req.status}
                  </ResultTone>
                  <ChevronDown
                    className={`h-4 w-4 text-slate-400 transition-transform ${
                      expanded ? "rotate-180" : ""
                    }`}
                  />
                </span>
              </button>

              {expanded && (
                <div className="mt-3 space-y-3">
                  {req.checklist.map((item) => (
                    <div key={item.id} className="rounded-lg bg-slate-50 p-4">
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-sm text-slate-700">{item.description}</p>
                        {item.verification && (
                          <ResultTone
                            tone={VERIFICATION_STATUS_TONE[item.verification.status] ?? "missing"}
                          >
                            {item.verification.status}
                          </ResultTone>
                        )}
                      </div>
                      {item.verification && (
                        <p className="mt-2 text-xs text-slate-500">{item.verification.reason}</p>
                      )}
                      {(evidenceByItem[item.id] ?? []).map((e, i) => (
                        <EvidenceSnippet key={i} evidence={e} />
                      ))}
                    </div>
                  ))}
                  {loadingEvidenceFor === req.id && (
                    <p className="text-xs text-slate-400">근거 코드를 불러오는 중...</p>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function TestCasesList({ testCases, requirementsData, onExport }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-base font-semibold text-slate-900">생성된 테스트 사양</h2>
          <p className="mt-1 text-sm text-slate-500">
            검증 결과를 바탕으로 자동 생성된 테스트 케이스예요.
          </p>
        </div>
        <button
          onClick={onExport}
          className="flex shrink-0 items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          <Download className="h-4 w-4" />
          엑셀로 내보내기
        </button>
      </div>

      <ul className="mt-4 space-y-3">
        {testCases.map((tc) => {
          const requirement = requirementsData?.requirements.find(
            (r) => r.id === tc.requirement_id
          );
          return (
            <li key={tc.id} className="rounded-lg border border-slate-100 bg-slate-50/60 p-4">
              <div className="flex items-center justify-between">
                <p className="text-sm font-medium text-slate-800">{tc.title}</p>
                <span className="text-xs text-slate-400">{tc.id}</span>
              </div>
              {requirement && (
                <p className="mt-1 text-xs text-slate-400">관련 요구사항: {requirement.feature}</p>
              )}
              <dl className="mt-3 grid grid-cols-1 gap-2 text-xs text-slate-600 sm:grid-cols-2">
                <div>
                  <dt className="font-medium text-slate-500">사전조건</dt>
                  <dd className="mt-0.5">{tc.precondition || "-"}</dd>
                </div>
                <div>
                  <dt className="font-medium text-slate-500">입력</dt>
                  <dd className="mt-0.5">{tc.input || "-"}</dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="font-medium text-slate-500">절차</dt>
                  <dd className="mt-0.5 whitespace-pre-line">{tc.steps}</dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="font-medium text-slate-500">기대 결과</dt>
                  <dd className="mt-0.5">{tc.expected}</dd>
                </div>
                {tc.note && (
                  <div className="sm:col-span-2">
                    <dt className="font-medium text-slate-500">비고</dt>
                    <dd className="mt-0.5 text-amber-600">{tc.note}</dd>
                  </div>
                )}
              </dl>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function SettingsTab({ project, onRenamed, onDeleted }) {
  const [name, setName] = useState(project.name);
  const [saving, setSaving] = useState(false);
  const [savedJustNow, setSavedJustNow] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState("");

  const handleSave = async (e) => {
    e.preventDefault();
    if (!name.trim()) {
      setError("프로젝트 이름을 입력하세요");
      return;
    }
    setError("");
    setSaving(true);
    try {
      const updated = await updateProject(project.id, name.trim());
      onRenamed(updated);
      setSavedJustNow(true);
      setTimeout(() => setSavedJustNow(false), 2000);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!window.confirm(`"${project.name}" 프로젝트를 삭제할까요? 되돌릴 수 없어요.`)) {
      return;
    }
    setDeleting(true);
    try {
      await deleteProject(project.id);
      onDeleted();
    } catch (err) {
      setError(err.message);
      setDeleting(false);
    }
  };

  return (
    <div className="mt-6 space-y-6">
      <form
        onSubmit={handleSave}
        className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm"
      >
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-50">
            <Settings className="h-4 w-4 text-blue-600" />
          </span>
          <div>
            <h2 className="text-base font-semibold text-slate-900">프로젝트 정보</h2>
            <p className="text-xs text-slate-400">프로젝트 이름을 수정할 수 있어요.</p>
          </div>
        </div>

        <div className="mt-6">
          <label className="mb-1.5 block text-sm font-medium text-slate-700">
            프로젝트 이름
          </label>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="w-full rounded-lg border border-slate-200 px-3.5 py-2.5 text-sm text-slate-900 outline-none transition-colors focus:border-blue-400 focus:ring-4 focus:ring-blue-50"
          />
        </div>

        {error && (
          <p className="mt-4 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-600">{error}</p>
        )}

        <div className="mt-6 flex items-center gap-3 border-t border-slate-100 pt-5">
          <button
            type="submit"
            disabled={saving}
            className="flex items-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Save className="h-4 w-4" />
            {saving ? "저장 중..." : "변경사항 저장"}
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
            <h2 className="text-base font-semibold text-rose-700">위험 구역</h2>
            <p className="text-xs text-rose-600/70">
              프로젝트를 삭제하면 모든 데이터가 사라지고 되돌릴 수 없어요.
            </p>
          </div>
        </div>
        <button
          onClick={handleDelete}
          disabled={deleting}
          className="mt-4 flex items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-4 py-2.5 text-sm font-medium text-rose-600 transition-colors hover:bg-rose-600 hover:text-white disabled:cursor-not-allowed disabled:opacity-60"
        >
          <Trash2 className="h-4 w-4" />
          {deleting ? "삭제 중..." : "프로젝트 삭제"}
        </button>
      </div>
    </div>
  );
}

export default function ProjectDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { project, requirements, testCases, loading, error, runPipeline, setProject } =
    useAnalysisProject(id);
  const [activeNav, setActiveNav] = useState("dashboard");

  const goBack = () => navigate("/project");
  const proj = project;

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-400">
        불러오는 중...
      </div>
    );
  }

  if (error || !proj) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-slate-50 text-center">
        <p className="text-sm text-slate-500">
          {error || "프로젝트를 찾을 수 없어요. 목록에서 다시 선택해 주세요."}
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

  const done = proj.status === "done";

  return (
    <div className="min-h-screen bg-slate-50">
      <Header showBack onBack={goBack} />

      <div className="mx-auto flex max-w-6xl">
        <aside className="w-56 shrink-0 border-r border-slate-200 bg-white px-4 py-6">
          <div className="mb-6 flex items-center gap-2 px-1">
            <Folder className="h-4 w-4 text-blue-500" />
            <div>
              <p className="text-sm font-semibold text-slate-900">{proj.name}</p>
              <p className="text-xs text-slate-400">
                {PROJECT_STATUS_LABEL[proj.status] ?? proj.status}
              </p>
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
          <h1 className="text-2xl font-semibold text-slate-900">{proj.name}</h1>
          <p className="mt-1 text-sm text-slate-500">
            프로젝트의 요구사항과 코드를 분석하고 AI를 통해 구현 상태를 검증하세요.
          </p>

          <div className="mt-6 grid grid-cols-3 gap-4">
            <StatCard
              label="요구사항 수"
              value={requirements ? `${requirements.summary.total}개` : "-"}
              sub={done ? "분석 완료" : "분석 전"}
            />
            <StatCard
              label="상태"
              value={PROJECT_STATUS_LABEL[proj.status] ?? proj.status}
              sub={`생성일 ${proj.created_at?.slice(0, 10)}`}
            />
            <StatCard
              label="LLM 호출 비용"
              value={`$${(proj.usage?.total_cost_usd ?? 0).toFixed(4)}`}
              sub={`${proj.usage?.calls ?? 0}회 호출`}
              valueClass="text-blue-600"
            />
          </div>

          {activeNav === "dashboard" && (
            <div className="mt-6 rounded-xl border border-slate-200 bg-white p-6">
              <h2 className="text-base font-semibold text-slate-900">진행 단계</h2>
              <div className="mt-4">
                <PipelineStepper status={proj.status} stage={proj.progress?.stage} />
              </div>
            </div>
          )}

          {activeNav === "dashboard" && (
            <div className="mt-6 rounded-xl border border-slate-200 bg-white p-6">
              <h2 className="text-base font-semibold text-slate-900">구현 상태 분포</h2>
              {done && requirements ? (
                <div className="mt-4 space-y-2">
                  {Object.entries(requirements.summary)
                    .filter(([key]) => key !== "total")
                    .map(([status, count]) => (
                      <div key={status} className="flex items-center justify-between text-sm">
                        <span className="text-slate-600">{status}</span>
                        <span className="font-medium text-slate-900">{count}개</span>
                      </div>
                    ))}
                </div>
              ) : (
                <p className="mt-2 text-sm text-slate-400">
                  분석이 완료되면 구현 상태 분포가 여기에 표시돼요.
                </p>
              )}
            </div>
          )}

          {activeNav === "requirements" && (
            <div className="mt-6">
              {proj.status === "created" && (
                <div className="rounded-xl border border-slate-200 bg-white p-6 text-center">
                  <FileText className="mx-auto h-8 w-8 text-blue-400" />
                  <h2 className="mt-3 text-base font-semibold text-slate-900">
                    분석할 준비가 됐어요
                  </h2>
                  <p className="mt-1 text-sm text-slate-500">
                    기획서에서 요구사항을 추출하고, 코드와 비교해서 구현 상태를 판정합니다.
                  </p>
                  <button
                    onClick={runPipeline}
                    className="mt-4 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-blue-700"
                  >
                    분석 시작
                  </button>
                </div>
              )}

              {proj.status === "running" && (
                <LoadingPanel
                  text={`${proj.progress?.message ?? "분석 중이에요..."} (${
                    proj.progress?.done ?? 0
                  }/${proj.progress?.total ?? 0})`}
                />
              )}

              {proj.status === "error" && (
                <div className="rounded-xl border border-rose-200 bg-rose-50/40 p-6 text-center">
                  <p className="text-sm text-rose-600">
                    {proj.error || "분석 중 오류가 발생했어요."}
                  </p>
                  <button
                    onClick={runPipeline}
                    className="mt-4 rounded-lg bg-rose-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-rose-700"
                  >
                    다시 시도
                  </button>
                </div>
              )}

              {done && requirements && <RequirementsOverview requirementsData={requirements} />}
            </div>
          )}

          {activeNav === "code" && (
            <div className="mt-6 rounded-xl border border-slate-200 bg-white p-6">
              <h2 className="text-base font-semibold text-slate-900">업로드된 코드</h2>
              <p className="mt-2 text-sm text-slate-500">
                프로젝트 생성 시 업로드한 코드가 분석에 사용돼요. 코드 구조를 보여주는 화면은
                준비 중입니다.
              </p>
              <p className="mt-4 text-xs text-slate-400">
                코드와 요구사항의 대조 결과는 '검증 결과' 메뉴에서 확인할 수 있어요.
              </p>
            </div>
          )}

          {activeNav === "results" && (
            <div className="mt-6">
              {!done && (
                <EmptyState
                  icon={CheckCircle2}
                  title="아직 검증 결과가 없어요"
                  description="요구사항 분석을 먼저 완료해야 코드 비교 검증 결과를 볼 수 있어요."
                  actionLabel="요구사항 분석으로 이동"
                  onAction={() => setActiveNav("requirements")}
                />
              )}
              {done && requirements && (
                <ComparisonResults requirementsData={requirements} projectId={proj.id} />
              )}
            </div>
          )}

          {activeNav === "tests" && (
            <div className="mt-6">
              {!done && (
                <EmptyState
                  icon={ClipboardList}
                  title="아직 생성된 테스트 케이스가 없어요"
                  description="분석이 완료되면 테스트 사양서가 자동으로 생성돼요."
                  actionLabel="요구사항 분석으로 이동"
                  onAction={() => setActiveNav("requirements")}
                />
              )}
              {done && testCases && (
                <TestCasesList
                  testCases={testCases}
                  requirementsData={requirements}
                  onExport={() => downloadTestSpec(proj.id)}
                />
              )}
            </div>
          )}

          {activeNav === "settings" && (
            <SettingsTab
              project={proj}
              onRenamed={setProject}
              onDeleted={() => navigate("/project")}
            />
          )}
        </main>
      </div>
    </div>
  );
}
