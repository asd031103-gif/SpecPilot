import { useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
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
  ListChecks,
  Activity,
  Coins,
  Play,
} from "lucide-react";
import Header from "../components/Header";
import PageHero from "../components/PageHero";
import { Button, Card, StatCard, StatusBadge, ResultTone } from "../components/ui";
import PipelineStepper from "../components/PipelineStepper";
import CodeMapView from "../components/CodeMapView";
import CodeSelection from "../components/CodeSelection";
import { GroupedRequirementList, RequirementFilterBar } from "../components/RequirementFilters";
import {
  EXTRACTION_VIEW,
  NEEDS_REVIEW,
  TYPE_LABEL,
  isNeedsReview,
  useRequirementFilters,
} from "../hooks/useRequirementFilters";
import {
  PROJECT_STATUS_LABEL,
  PROJECT_STATUS_TONE,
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
  Settings,
};

const TONE_BAR = {
  done: "bg-emerald-500",
  partial: "bg-amber-400",
  missing: "bg-rose-500",
  idle: "bg-slate-300",
};

function EmptyState({ icon: Icon, title, description, actionLabel, onAction }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-slate-300 bg-white/60 py-16 text-center">
      <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-100">
        <Icon className="h-6 w-6 text-slate-400" />
      </span>
      <p className="mt-1 text-sm font-semibold text-slate-700">{title}</p>
      <p className="max-w-xs text-xs text-slate-400">{description}</p>
      {actionLabel && (
        <Button variant="secondary" onClick={onAction} className="mt-2">
          {actionLabel}
        </Button>
      )}
    </div>
  );
}

function LoadingPanel({ text }) {
  return (
    <Card className="flex flex-col items-center justify-center gap-4 py-16 text-center">
      <span className="relative flex h-14 w-14 items-center justify-center">
        <span className="absolute inset-0 animate-ping rounded-full bg-blue-400/20" />
        <span className="relative flex h-14 w-14 items-center justify-center rounded-full bg-blue-50">
          <Loader2 className="h-6 w-6 animate-spin text-blue-600" />
        </span>
      </span>
      <p className="text-sm text-slate-500">{text}</p>
    </Card>
  );
}

function DetailBlock({ label, items, text }) {
  const list = items?.filter(Boolean) ?? [];
  if (!list.length && !text) return null;
  return (
    <div>
      <p className="font-semibold text-slate-500">{label}</p>
      {list.length > 0 ? (
        <ul className="mt-1 list-disc space-y-0.5 pl-4 text-slate-600">
          {list.map((item, i) => (
            <li key={i}>{item}</li>
          ))}
        </ul>
      ) : (
        <p className="mt-1 whitespace-pre-line text-slate-600">{text}</p>
      )}
    </div>
  );
}

// 요구사항 분석 탭: 코드 판정이 아니라 "기획서에서 무엇을 뽑았는지" 를 보여준다
function ExtractedRequirement({ req, expanded, onToggle }) {
  const needsReview = isNeedsReview(req);
  const questions = req.uncertainty?.clarification_questions ?? [];
  const translated = req.translated_text && req.translated_text !== req.original_text;

  return (
    <li className="rounded-xl border border-slate-100 bg-slate-50/70 transition-colors hover:border-slate-200">
      <button onClick={onToggle} className="flex w-full items-start justify-between gap-3 px-3 py-2.5 text-left">
        <div className="min-w-0">
          <span className="text-sm font-medium text-slate-800">
            <span className="mr-2 font-mono text-[11px] text-slate-400">{req.id}</span>
            {req.feature}
          </span>
          <p className="mt-1 text-xs text-slate-400">
            {req.condition} → {req.action}
          </p>
        </div>
        <span className="flex shrink-0 items-center gap-1.5">
          {needsReview && (
            <span className="rounded-md bg-amber-50 px-2 py-1 text-xs font-medium text-amber-700 ring-1 ring-inset ring-amber-600/15">
              {NEEDS_REVIEW}
            </span>
          )}
          <span className="rounded-md bg-white px-2 py-1 text-xs font-medium text-slate-500 ring-1 ring-inset ring-slate-200">
            {TYPE_LABEL[req.requirement_type] ?? "기타"}
          </span>
          <ChevronDown
            className={`mt-1 h-4 w-4 text-slate-400 transition-transform duration-200 ${
              expanded ? "rotate-180" : ""
            }`}
          />
        </span>
      </button>

      {expanded && (
        <div className="animate-fade-in space-y-3 border-t border-slate-100 px-3 py-3 text-xs leading-relaxed">
          {needsReview && (
            <div className="rounded-lg bg-amber-50 p-3 text-amber-800 ring-1 ring-inset ring-amber-600/10">
              <p className="font-semibold">원문만으로 확정할 수 없어요</p>
              {req.uncertainty?.reason && <p className="mt-1">{req.uncertainty.reason}</p>}
              {questions.length > 0 && (
                <ul className="mt-2 list-disc space-y-0.5 pl-4">
                  {questions.map((q, i) => (
                    <li key={i}>{q}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
          <DetailBlock label="업무규칙" items={req.business_rules} />
          <DetailBlock label="예외 상황" items={req.exception_cases} />
          <DetailBlock label="기대 결과" text={req.expected_result} />
          <DetailBlock label={`기획서 원문 · ${req.source_location}`} text={req.original_text} />
          {translated && <DetailBlock label="번역" text={req.translated_text} />}
        </div>
      )}
    </li>
  );
}

function RequirementsOverview({ requirementsData }) {
  const filters = useRequirementFilters(requirementsData.requirements, EXTRACTION_VIEW);
  const [expandedId, setExpandedId] = useState(null);

  return (
    <div className="rounded-2xl bg-white shadow-sm shadow-slate-900/[0.03] ring-1 ring-slate-900/[0.06] p-6">
      <div className="flex items-center justify-between">
        <h2 className="text-base font-bold text-slate-900">추출된 요구사항</h2>
        <span className="text-sm text-slate-400">{requirementsData.summary.total}개</span>
      </div>
      <p className="mt-1 text-sm text-slate-500">
        기획서에서 뽑아낸 요구사항이에요. 항목을 누르면 업무규칙, 예외, 원문을 볼 수 있어요.
      </p>
      <div className="mt-4">
        <RequirementFilterBar filters={filters} />
      </div>
      <div className="mt-5">
        <GroupedRequirementList
          filters={filters}
          renderItem={(req) => (
            <ExtractedRequirement
              key={req.id}
              req={req}
              expanded={expandedId === req.id}
              onToggle={() => setExpandedId(expandedId === req.id ? null : req.id)}
            />
          )}
        />
      </div>
    </div>
  );
}

function EvidenceSnippet({ evidence }) {
  return (
    <div className="mt-2">
      <p className="text-xs font-medium text-slate-400">{evidence.file}</p>
      <div className="mt-1 overflow-x-auto rounded-xl bg-[#0b1020] p-3 ring-1 ring-white/5 font-mono text-xs text-slate-100">
        {evidence.snippet.map((line) => (
          <div
            key={line.line}
            className={`whitespace-pre px-1 ${line.highlight ? "rounded bg-blue-500/15 text-blue-100" : ""}`}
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

function ComparisonResults({ requirementsData, projectId, onOpenScreen }) {
  const [expandedReqId, setExpandedReqId] = useState(null);
  const [evidenceByReq, setEvidenceByReq] = useState({});
  const [loadingEvidenceFor, setLoadingEvidenceFor] = useState(null);
  const filters = useRequirementFilters(requirementsData.requirements);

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
    <div className="rounded-2xl bg-white shadow-sm shadow-slate-900/[0.03] ring-1 ring-slate-900/[0.06] p-6">
      <h2 className="text-base font-bold text-slate-900">요구사항별 구현 상태</h2>
      <p className="mt-1 text-sm text-slate-500">
        항목을 클릭하면 체크리스트별 판정과 근거 코드를 볼 수 있어요.
      </p>

      <div className="mt-4">
        <RequirementFilterBar filters={filters} />
      </div>

      <div className="mt-5">
        <GroupedRequirementList
          filters={filters}
          listClassName="divide-y divide-slate-100"
          renderItem={(req) => {
          const expanded = expandedReqId === req.id;
          const evidenceByItem = {};
          for (const e of evidenceByReq[req.id] ?? []) {
            (evidenceByItem[e.checklist_item_id] ??= []).push(e);
          }

          return (
            <li key={req.id} className="py-1">
              <button
                onClick={() => toggle(req.id)}
                className="-mx-3 flex w-[calc(100%+1.5rem)] items-center justify-between gap-3 rounded-xl px-3 py-3 text-left transition-colors hover:bg-slate-50"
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
                <div className="mt-2 mb-3 animate-rise space-y-3">
                  <CodeSelection
                    projectId={projectId}
                    selection={req.code_selection}
                    onOpenScreen={onOpenScreen}
                  />
                  {req.checklist.map((item) => (
                    <div key={item.id} className="rounded-xl bg-slate-50 p-4 ring-1 ring-slate-100">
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
          }}
        />
      </div>
    </div>
  );
}

function TestCasesList({ testCases, requirementsData, onExport }) {
  return (
    <div className="rounded-2xl bg-white shadow-sm shadow-slate-900/[0.03] ring-1 ring-slate-900/[0.06] p-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-base font-bold text-slate-900">생성된 테스트 사양</h2>
          <p className="mt-1 text-sm text-slate-500">
            검증 결과를 바탕으로 자동 생성된 테스트 케이스예요.
          </p>
        </div>
        <button
          onClick={onExport}
          className="flex shrink-0 items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700 transition-colors hover:border-slate-300 hover:bg-slate-50"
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
            <li key={tc.id} className="rounded-xl border border-slate-100 bg-slate-50/70 transition-colors hover:border-slate-200 p-4">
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
        className="rounded-2xl bg-white shadow-sm shadow-slate-900/[0.03] ring-1 ring-slate-900/[0.06] p-6"
      >
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-50">
            <Settings className="h-4 w-4 text-blue-600" />
          </span>
          <div>
            <h2 className="text-base font-bold text-slate-900">프로젝트 정보</h2>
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
            className="w-full rounded-xl border border-slate-200 bg-slate-50/60 px-3.5 py-3 text-sm text-slate-900 outline-none transition-all duration-200 hover:border-slate-300 focus:border-blue-500 focus:bg-white focus:ring-4 focus:ring-blue-500/10"
          />
        </div>

        {error && (
          <p className="mt-4 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-600">{error}</p>
        )}

        <div className="mt-6 flex items-center gap-3 border-t border-slate-100 pt-5">
          <button
            type="submit"
            disabled={saving}
            className="flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm shadow-blue-600/25 transition-all hover:bg-blue-500 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-60"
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
          className="mt-4 flex items-center gap-1.5 rounded-xl border border-rose-300 bg-white px-4 py-2.5 text-sm font-medium text-rose-600 transition-colors hover:bg-rose-600 hover:text-white disabled:cursor-not-allowed disabled:opacity-60"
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
  const contentRef = useRef(null);
  const [focusScreenId, setFocusScreenId] = useState(null);

  // 아래로 스크롤한 상태에서 탭을 바꾸면 새 탭의 맨 위부터 보이게 한다
  const selectNav = (key) => {
    setActiveNav(key);
    const el = contentRef.current;
    if (!el) return;
    const top = el.getBoundingClientRect().top + window.scrollY - 96; // 고정 헤더 높이만큼 여유
    if (window.scrollY > top) window.scrollTo({ top });
  };

  // 검증 결과 → 코드 분석 탭: 판정에 쓴 화면을 고른 채로 연다
  const openScreen = (screenId) => {
    setFocusScreenId(screenId);
    selectNav("code");
  };

  const goBack = () => navigate("/project");
  const proj = project;

  if (loading) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-slate-50">
        <Loader2 className="h-7 w-7 animate-spin text-blue-600" />
        <p className="text-sm text-slate-400">불러오는 중...</p>
      </div>
    );
  }

  if (error || !proj) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-slate-50 text-center">
        <p className="text-sm text-slate-500">
          {error || "프로젝트를 찾을 수 없어요. 목록에서 다시 선택해 주세요."}
        </p>
        <Button onClick={goBack}>프로젝트 목록으로 이동</Button>
      </div>
    );
  }

  const done = proj.status === "done";
  const navItems = [...SIDE_NAV, { key: "settings", label: "설정", icon: "Settings" }];

  return (
    <div className="min-h-screen bg-slate-50">
      <Header showBack onBack={goBack} overlay />

      <PageHero
        eyebrow="PROJECT"
        title={proj.name}
        description="프로젝트의 요구사항과 코드를 분석하고 AI를 통해 구현 상태를 검증하세요."
        actions={
          <StatusBadge tone={PROJECT_STATUS_TONE[proj.status] ?? "todo"}>
            {PROJECT_STATUS_LABEL[proj.status] ?? proj.status}
          </StatusBadge>
        }
      />

      <div className="relative mx-auto -mt-16 flex max-w-6xl flex-col gap-6 px-6 pb-20 lg:flex-row lg:items-start">
        <aside className="shrink-0 animate-rise lg:sticky lg:top-24 lg:w-56">
          <Card className="p-2">
            <nav className="flex gap-1 overflow-x-auto lg:flex-col">
              {navItems.map((item) => {
                const Icon = ICONS[item.icon];
                const active = activeNav === item.key;
                return (
                  <div key={item.key} className="contents">
                    {item.key === "settings" && (
                      <span className="mx-2 my-1 hidden h-px bg-slate-100 lg:block" />
                    )}
                    <button
                      onClick={() => selectNav(item.key)}
                      className={`flex shrink-0 items-center gap-2.5 rounded-xl px-3 py-2.5 text-sm transition-all duration-200 lg:w-full ${
                        active
                          ? "bg-blue-50 font-semibold text-blue-700"
                          : "text-slate-500 hover:bg-slate-50 hover:text-slate-900"
                      }`}
                    >
                      <Icon className="h-4 w-4" />
                      {item.label}
                    </button>
                  </div>
                );
              })}
            </nav>
          </Card>
        </aside>

        <main ref={contentRef} className="min-w-0 flex-1">
          <div className="grid gap-4 sm:grid-cols-3">
            <StatCard
              label="요구사항 수"
              value={requirements ? `${requirements.summary.total}개` : "-"}
              sub={done ? "분석 완료" : "분석 전"}
              icon={ListChecks}
            />
            <StatCard
              label="상태"
              value={PROJECT_STATUS_LABEL[proj.status] ?? proj.status}
              sub={`생성일 ${proj.created_at?.slice(0, 10)}`}
              icon={Activity}
              delay={80}
            />
            <StatCard
              label="LLM 호출 비용"
              value={`$${(proj.usage?.total_cost_usd ?? 0).toFixed(4)}`}
              sub={`${proj.usage?.calls ?? 0}회 호출`}
              valueClass="text-blue-600"
              icon={Coins}
              delay={160}
            />
          </div>

          <div key={activeNav} className="min-h-[60vh] animate-fade-in">
            {activeNav === "dashboard" && (
              <Card className="mt-6 p-6">
                <h2 className="text-base font-bold text-slate-900">진행 단계</h2>
                <div className="mt-6 overflow-x-auto pb-1">
                  <PipelineStepper status={proj.status} stage={proj.progress?.stage} />
                </div>
              </Card>
            )}

            {activeNav === "dashboard" && (
              <Card className="mt-6 p-6">
                <h2 className="text-base font-bold text-slate-900">구현 상태 분포</h2>
                {done && requirements ? (
                  <div className="mt-5 space-y-4">
                    {Object.entries(requirements.summary)
                      .filter(([key]) => key !== "total")
                      .map(([status, count], i) => {
                        const pct = requirements.summary.total
                          ? Math.round((count / requirements.summary.total) * 100)
                          : 0;
                        return (
                          <div key={status}>
                            <div className="mb-1.5 flex items-center justify-between text-sm">
                              <span className="text-slate-600">{status}</span>
                              <span className="font-semibold text-slate-900">
                                {count}개
                                <span className="ml-1.5 font-normal text-slate-400">{pct}%</span>
                              </span>
                            </div>
                            <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                              <div
                                style={{ width: `${pct}%`, animationDelay: `${200 + i * 100}ms` }}
                                className={`h-full origin-left animate-grow rounded-full ${
                                  TONE_BAR[VERIFICATION_STATUS_TONE[status]] ?? TONE_BAR.idle
                                }`}
                              />
                            </div>
                          </div>
                        );
                      })}
                  </div>
                ) : (
                  <p className="mt-2 text-sm text-slate-400">
                    분석이 완료되면 구현 상태 분포가 여기에 표시돼요.
                  </p>
                )}
              </Card>
            )}

            {activeNav === "requirements" && (
              <div className="mt-6">
                {proj.status === "created" && (
                  <Card className="relative overflow-hidden px-6 py-12 text-center">
                    <div className="pointer-events-none absolute -top-24 left-1/2 h-48 w-96 -translate-x-1/2 rounded-full bg-blue-400/15 blur-3xl" />
                    <span className="relative mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-linear-to-br from-blue-500 to-indigo-600 text-white shadow-lg shadow-blue-600/30">
                      <FileText className="h-6 w-6" />
                    </span>
                    <h2 className="relative mt-5 text-lg font-bold text-slate-900">
                      분석할 준비가 됐어요
                    </h2>
                    <p className="relative mt-2 text-sm text-slate-500">
                      기획서에서 요구사항을 추출하고, 코드와 비교해서 구현 상태를 판정합니다.
                    </p>
                    <Button size="lg" onClick={runPipeline} className="relative mt-6">
                      <Play className="h-4 w-4" />
                      분석 시작
                    </Button>
                  </Card>
                )}

                {proj.status === "running" && (
                  <LoadingPanel
                    text={`${proj.progress?.message ?? "분석 중이에요..."} (${
                      proj.progress?.done ?? 0
                    }/${proj.progress?.total ?? 0})`}
                  />
                )}

                {proj.status === "error" && (
                  <div className="rounded-2xl border border-rose-200 bg-rose-50/60 p-8 text-center">
                    <AlertTriangle className="mx-auto h-7 w-7 text-rose-500" />
                    <p className="mt-3 text-sm text-rose-600">
                      {proj.error || "분석 중 오류가 발생했어요."}
                    </p>
                    <Button variant="danger" onClick={runPipeline} className="mt-5">
                      다시 시도
                    </Button>
                  </div>
                )}

                {done && requirements && <RequirementsOverview requirementsData={requirements} />}
              </div>
            )}

            {activeNav === "code" && <CodeMapView projectId={proj.id} initialScreenId={focusScreenId} />}

            {activeNav === "results" && (
              <div className="mt-6">
                {!done && (
                  <EmptyState
                    icon={CheckCircle2}
                    title="아직 검증 결과가 없어요"
                    description="요구사항 분석을 먼저 완료해야 코드 비교 검증 결과를 볼 수 있어요."
                    actionLabel="요구사항 분석으로 이동"
                    onAction={() => selectNav("requirements")}
                  />
                )}
                {done && requirements && (
                  <ComparisonResults requirementsData={requirements} projectId={proj.id} onOpenScreen={openScreen} />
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
                    onAction={() => selectNav("requirements")}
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
          </div>
        </main>
      </div>
    </div>
  );
}
