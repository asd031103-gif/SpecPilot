import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  LayoutGrid,
  FileText,
  Code2,
  CheckCircle2,
  ClipboardList,
  Settings,
  Trash2,
  PanelLeftClose,
  PanelLeftOpen,
  FileCode2,
  ChevronDown,
  Loader2,
  Save,
  AlertTriangle,
  Download,
  ListChecks,
  Activity,
  Coins,
  Play,
  ArrowRight,
  Check,
  Copy,
  X,
} from "lucide-react";
import Header from "../components/Header";
import PageHero from "../components/PageHero";
import { Button, Card, StatCard, StatusBadge, ResultTone } from "../components/ui";
import ProjectDashboard from "../components/ProjectDashboard";
import RequirementMasterDetail from "../components/RequirementMasterDetail";
import CodeMapView from "../components/CodeMapView";
import CodeReview from "../components/code-review/CodeReview";
import { batchStatusText } from "../utils/halfPrice";
import RunChoice from "../components/RunChoice";
import { SpecStaleBanner, SpecUpdatePanel } from "../components/SpecUpdate";
import { SPEC_CHANGE_LABEL, specChangeOf, useSpecVersions } from "../hooks/useSpecVersions";
import CodeSelection, { AreaTag } from "../components/CodeSelection";
import VerdictHelp from "../components/VerdictLegend";
import { VERDICT_TODO } from "../data/verdictGuide";
import { FilterChip, SearchInput } from "../components/RequirementFilters";
import {
  EXTRACTION_VIEW,
  NEEDS_REVIEW,
  TYPE_LABEL,
  VERIFICATION_VIEW,
  countBy,
  isNeedsReview,
  useRequirementFilters,
} from "../hooks/useRequirementFilters";
import {
  PROJECT_STATUS_LABEL,
  PROJECT_STATUS_TONE,
  VERIFICATION_STATUS_TONE,
  SIDE_NAV,
  NAV_GROUP_LABEL,
} from "../data/mockData";
import { updateProject, deleteProject, getEvidence, downloadTestSpec, getEstimates, verifyMany, verifyManyHalfPrice, applySpecVersion } from "../api/analysis";
import { useAnalysisProject } from "../hooks/useAnalysisProject";
import { specScreenOf, verdictReasonText } from "../utils/requirementArea";

const ICONS = {
  LayoutGrid,
  FileText,
  Code2,
  CheckCircle2,
  FileCode2,
  ClipboardList,
  Settings,
};

// 서버(api/main.py NOT_VERIFIED)가 판정을 안 돌린 요구사항에 붙이는 상태
const NOT_VERIFIED = "미판정";
const NO_REQUIREMENTS = [];   // 아직 요구사항이 없을 때 코드 수정에 넘기는 빈 목록 (매번 새 배열이면 다시 계산한다)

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

// 탭마다 그 탭을 채우는 단계만 돌리는 버튼. 다른 단계가 도는 동안에는 진행 상황을 보여 주고 막아 둔다.
// onRunHalf: 반값 분석으로 실행 (비용 절반, 단계마다 보통 수 분~1시간). fullCost: 정가 예상 비용 (모르면 null)
function StageAction({ title, description, actionLabel, onRun, onRunHalf, fullCost, running: busy, progress, blockedReason, warning, extra }) {
  const batchLine = busy ? batchStatusText(progress) : null;
  const start = (half) => {
    if (warning && !window.confirm(warning)) return;
    half ? onRunHalf() : onRun();
  };
  return (
    <Card className="mt-6 flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <h2 className="text-sm font-bold text-slate-900">{title}</h2>
        <p className="mt-1 text-xs text-slate-500">
          {busy
            ? `${progress?.message ?? "분석 중이에요..."} (${progress?.done ?? 0}/${progress?.total ?? 0})`
            : blockedReason || description}
        </p>
        {batchLine && <p className="mt-1 text-xs font-medium text-amber-600">⏳ {batchLine}</p>}
        {!busy && extra}
      </div>
      <div className="shrink-0">
        <RunChoice label={actionLabel} fullCost={fullCost} onRun={() => start(false)}
          onRunHalf={onRunHalf ? () => start(true) : undefined}
          running={busy} disabled={Boolean(blockedReason)} />
      </div>
    </Card>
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

function DetailList({ label, items }) {
  const list = items?.filter(Boolean) ?? [];
  if (!list.length) return null;
  return (
    <div className="rounded-xl p-3 ring-1 ring-slate-200">
      <p className="text-[11px] font-semibold text-slate-400">{label}</p>
      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-sm text-slate-700">
        {list.map((item, i) => (
          <li key={i}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

// screen: 기획서 화면 이름. 조건이 '항상'이어도 어느 화면 얘기인지 보이게 붙인다 (조건에 이미 들어 있으면 생략)
function FlowCard({ label, text, screen }) {
  const showScreen = screen && !(text ?? "").includes(screen);
  return (
    <div className="rounded-xl bg-slate-50 p-3 ring-1 ring-slate-200">
      <p className="text-[11px] font-semibold text-slate-400">{label}</p>
      {showScreen && (
        <span className="mt-1.5 inline-block rounded-md bg-white px-1.5 py-0.5 text-[11px] font-medium text-slate-500 ring-1 ring-inset ring-slate-200">
          {screen} 화면
        </span>
      )}
      <p className="mt-1 text-sm text-slate-700">{text || "-"}</p>
    </div>
  );
}

// 요구사항 분석 탭의 상세: 판정이 아니라 "기획서에서 무엇을 뽑았고, 판정 때 무엇을 확인할지" 를 보여 준다
// specChange: 마지막 기획서 수정본에서 { kind: "added" | "changed", version, previous } (없으면 null)
function ExtractedDetail({ req, specChange, onOpenResults, onOpenJudge }) {
  const needsReview = isNeedsReview(req);
  const questions = req.uncertainty?.clarification_questions ?? [];
  const translated = req.translated_text && req.translated_text !== req.original_text;
  const judged = req.status && req.status !== NOT_VERIFIED;

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="font-mono text-xs text-slate-400">
            {req.id}
            {req.source_location && ` · ${req.source_location}`}
          </p>
          <h3 className="mt-1 text-xl font-bold text-slate-900">{req.feature}</h3>
        </div>
        <span className="flex shrink-0 items-center gap-1.5">
          {specChange && (
            <span className="rounded-md bg-amber-50 px-2 py-1 text-xs font-medium text-amber-700 ring-1 ring-inset ring-amber-600/20"
              title={`기획서 v${specChange.version}에서 ${SPEC_CHANGE_LABEL[specChange.kind]}`}>
              v{specChange.version} {SPEC_CHANGE_LABEL[specChange.kind]}
            </span>
          )}
          {needsReview && (
            <span className="rounded-md bg-amber-50 px-2 py-1 text-xs font-medium text-amber-700 ring-1 ring-inset ring-amber-600/15">
              {NEEDS_REVIEW}
            </span>
          )}
          <span className="rounded-md bg-white px-2 py-1 text-xs font-medium text-slate-500 ring-1 ring-inset ring-slate-200">
            {TYPE_LABEL[req.requirement_type] ?? "기타"}
          </span>
        </span>
      </div>

      {needsReview && (
        <div className="rounded-xl bg-amber-50 p-4 text-sm text-amber-900 ring-1 ring-inset ring-amber-600/15">
          <p className="font-semibold">원문만으로 확정할 수 없어요</p>
          {req.uncertainty?.reason && <p className="mt-1 text-amber-800">{req.uncertainty.reason}</p>}
          {questions.map((q, i) => (
            <p key={i} className="mt-1 text-amber-800">
              Q. {q}
            </p>
          ))}
        </div>
      )}

      <div className="grid items-stretch gap-2 sm:grid-cols-[1fr_auto_1fr_auto_1fr]">
        <FlowCard label="언제" text={req.condition} screen={req.screen} />
        <ArrowRight className="hidden h-4 w-4 self-center text-slate-300 sm:block" />
        <FlowCard label="무엇을" text={req.action} />
        <ArrowRight className="hidden h-4 w-4 self-center text-slate-300 sm:block" />
        <FlowCard label="기대 결과" text={req.expected_result} />
      </div>

      {(req.business_rules?.length > 0 || req.exception_cases?.length > 0) && (
        <div className="grid gap-3 sm:grid-cols-2">
          <DetailList label="업무규칙" items={req.business_rules} />
          <DetailList label="예외" items={req.exception_cases} />
        </div>
      )}

      {req.checklist.length > 0 && (
        <div className="rounded-xl bg-blue-50/50 p-4 ring-1 ring-blue-100">
          <p className="text-[11px] font-semibold text-blue-600">
            체크리스트 {req.checklist.length}개 · 판정 때 이 항목을 하나씩 코드에서 확인해요
          </p>
          <ol className="mt-2 space-y-1.5 text-sm text-slate-700">
            {req.checklist.map((item) => (
              <li key={item.id} className="flex gap-2">
                <span className="w-8 shrink-0 font-mono text-[11px] leading-5 text-slate-400">
                  {item.id.startsWith(`${req.id}-`) ? item.id.slice(req.id.length + 1) : item.id}
                </span>
                <span>{item.description}</span>
              </li>
            ))}
          </ol>
        </div>
      )}

      <details open className="rounded-xl p-3 text-sm ring-1 ring-slate-200">
        <summary className="cursor-pointer text-[11px] font-semibold text-slate-400">
          기획서 원문{req.source_location && ` · ${req.source_location}`}
        </summary>
        <p className="mt-1 whitespace-pre-line text-slate-600">{req.original_text}</p>
        {translated && <p className="mt-2 whitespace-pre-line text-slate-500">번역: {req.translated_text}</p>}
      </details>

      {specChange?.stale && (
        <p className="rounded-xl bg-amber-50 px-4 py-2.5 text-xs text-amber-800 ring-1 ring-inset ring-amber-600/15">
          기획서 v{specChange.version}에서 {specChange.kind === "added" ? "새로 생긴" : "내용이 바뀐"} 요구사항이라 다시 판정이 필요해요.
          {specChange.previous && <> 바뀌기 전 판정: <b>{specChange.previous}</b></>}
        </p>
      )}

      <div className="text-right text-xs">
        {judged ? (
          <button onClick={() => onOpenResults({ reqId: req.id })} className="font-medium text-blue-600 hover:underline">
            판정 결과 보기 ({req.status}) →
          </button>
        ) : (
          <button onClick={onOpenJudge} className="text-slate-400 hover:text-blue-600">
            아직 판정 전 · 검증 결과 탭에서 판정하기 →
          </button>
        )}
      </div>
    </div>
  );
}

// 추출 AI가 원문만으로 확정할 수 없다고 표시한 요구사항과, 기획자에게 물어볼 질문.
// 대개 몇 개뿐이라 한 줄로만 알리고, 질문은 펼쳐서 본다. 목록에서는 이미 맨 위에 모여 있다.
function ReviewPanel({ requirements, filters }) {
  const items = requirements.filter(isNeedsReview);
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  if (items.length === 0) return null;

  const questionsOf = (r) =>
    r.uncertainty?.clarification_questions?.length ? r.uncertainty.clarification_questions : [r.uncertainty?.reason ?? ""];
  const copy = async () => {
    const text = items
      .map((r) => [`[${r.id}] ${r.feature}`, ...questionsOf(r).map((q) => `Q. ${q}`)].join("\n"))
      .join("\n\n");
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      window.alert("복사하지 못했어요. 브라우저의 클립보드 권한을 확인해 주세요.");
    }
  };
  const onlyReview = filters.status === NEEDS_REVIEW;

  return (
    <div className="rounded-2xl bg-amber-50/70 ring-1 ring-amber-200/80">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
        <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
        <p className="min-w-0 flex-1 text-sm text-amber-900">
          <span className="font-semibold">검토 필요 {items.length}개</span>
          <span className="text-amber-800/80"> · 원문만으로 확정할 수 없어 기획자에게 물어볼 질문이 있어요</span>
        </p>
        <div className="flex shrink-0 items-center gap-1">
          <button
            onClick={() => filters.setStatus(onlyReview ? "all" : NEEDS_REVIEW)}
            className="rounded-lg px-2.5 py-1.5 text-xs font-medium text-amber-900 transition-colors hover:bg-amber-100"
          >
            {onlyReview ? "전체 보기" : "목록에서 보기"}
          </button>
          <button
            onClick={() => setOpen((v) => !v)}
            className="flex items-center gap-0.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-amber-900 transition-colors hover:bg-amber-100"
          >
            질문 {open ? "접기" : "보기"}
            <ChevronDown className={`h-3.5 w-3.5 transition-transform duration-200 ${open ? "rotate-180" : ""}`} />
          </button>
          <button
            onClick={copy}
            className="flex items-center gap-1 rounded-lg bg-white px-2.5 py-1.5 text-xs font-medium text-amber-900 ring-1 ring-amber-300 transition-colors hover:bg-amber-100"
          >
            {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
            {copied ? "복사됐어요" : "질문 복사"}
          </button>
        </div>
      </div>
      {open && (
        <ul className="animate-fade-in divide-y divide-amber-200/70 border-t border-amber-200/70 px-4">
          {items.map((r) => (
            <li key={r.id} className="py-2.5">
              <p className="text-sm text-amber-950">
                <span className="mr-1.5 font-mono text-[11px] text-amber-700/70">{r.id}</span>
                <span className="font-semibold">{r.feature}</span>
              </p>
              {questionsOf(r).map((q, i) => (
                <p key={i} className="mt-0.5 text-xs text-amber-900/80">
                  Q. {q}
                </p>
              ))}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function RequirementsOverview({ requirementsData, specLatest, focusReqId, onOpenResults, onOpenJudge }) {
  const filters = useRequirementFilters(requirementsData.requirements, EXTRACTION_VIEW);
  const changeKind = specChangeOf(specLatest);
  const staleById = Object.fromEntries((requirementsData.stale ?? []).filter((x) => x.reason === "spec").map((x) => [x.id, x]));
  const specChangeFor = (req) => changeKind[req.id] && {
    kind: changeKind[req.id], version: specLatest.version,
    stale: Boolean(staleById[req.id]), previous: staleById[req.id]?.previous_status ?? "",
  };
  return (
    <div className="space-y-4">
      <ReviewPanel requirements={requirementsData.requirements} filters={filters} />
      <RequirementMasterDetail
        filters={filters}
        initialId={focusReqId}
        rowBadge={(req) => changeKind[req.id]
          ? <b className="font-semibold text-amber-600">{SPEC_CHANGE_LABEL[changeKind[req.id]]}</b>
          : TYPE_LABEL[req.requirement_type]}
        renderDetail={(req) => <ExtractedDetail req={req} specChange={specChangeFor(req)} onOpenResults={onOpenResults} onOpenJudge={onOpenJudge} />}
      />
    </div>
  );
}

function EvidenceSnippet({ evidence }) {
  return (
    <div className="mt-2">
      <p className="text-xs font-medium text-slate-400">{evidence.file}</p>
      <div className="mt-1 overflow-x-auto rounded-xl bg-[#0b1020] p-3 ring-1 ring-white/5 font-mono text-xs text-slate-100">
        <div className="w-max min-w-full">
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
    </div>
  );
}

const ITEM_TONE = {
  done: "bg-emerald-50/40 ring-emerald-600/10",
  partial: "bg-amber-50/50 ring-amber-600/15",
  missing: "bg-rose-50/40 ring-rose-600/10",
  idle: "bg-slate-50 ring-slate-200",
};

// 근거 코드는 고른 요구사항만 불러오고, 한 번 불러온 것은 cache 에 둬서 다시 고를 때 바로 보여 준다
function useEvidence(projectId, reqId, cache) {
  const [evidence, setEvidence] = useState(() => cache.current[reqId] ?? null);
  useEffect(() => {
    if (cache.current[reqId]) return;
    let cancelled = false;
    getEvidence(projectId, reqId)
      .catch(() => [])
      .then((ev) => {
        cache.current[reqId] = ev;
        if (!cancelled) setEvidence(ev);
      });
    return () => {
      cancelled = true;
    };
  }, [projectId, reqId, cache]);
  return evidence;
}

function RequirementDetail({ req, area, projectId, evidenceCache, onOpenScreen, testCount, onOpenTests }) {
  const evidence = useEvidence(projectId, req.id, evidenceCache);
  const evidenceByItem = {};
  for (const e of evidence ?? []) {
    (evidenceByItem[e.checklist_item_id] ??= []).push(e);
  }
  const screen = specScreenOf(req);

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          {/* 어느 쪽 요구사항인지: 영역(로그인·공지사항 …) › 기획서 화면 이름. 코드 주소는 아래 "자세히" 에서 */}
          <p className="flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
            {area && <AreaTag>{area}</AreaTag>}
            {screen && <span className="font-medium text-slate-600">{screen}</span>}
            <span className="font-mono text-slate-400">{req.id}</span>
          </p>
          <h3 className="mt-1 text-xl font-bold text-slate-900">{req.feature}</h3>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          <ResultTone tone={VERIFICATION_STATUS_TONE[req.status] ?? "idle"}>{req.status}</ResultTone>
          <VerdictHelp />
        </div>
      </div>

      {VERDICT_TODO[req.status] && (
        <p className="rounded-xl bg-blue-50 px-4 py-3 text-sm leading-relaxed text-slate-700 ring-1 ring-inset ring-blue-100">
          <span className="mr-1.5 font-semibold text-blue-700">할 일</span>
          {VERDICT_TODO[req.status]}
        </p>
      )}

      <blockquote className="rounded-xl border-l-4 border-slate-300 bg-slate-50 px-4 py-3 text-sm leading-relaxed text-slate-600">
        <span className="mr-2 text-xs font-semibold text-slate-400">기획서</span>
        {req.original_text}
      </blockquote>

      {req.checklist.map((item) => {
        const tone = VERIFICATION_STATUS_TONE[item.verification?.status] ?? "idle";
        return (
          <div key={item.id} className={`rounded-xl p-4 ring-1 ring-inset ${ITEM_TONE[tone]}`}>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="font-mono text-[11px] text-slate-400">판정 이유 · {item.id}</p>
                <p className="mt-0.5 text-sm font-medium text-slate-800">{item.description}</p>
              </div>
              {item.verification && <ResultTone tone={tone}>{item.verification.status}</ResultTone>}
            </div>
            {item.verification ? (
              <p className="mt-2 text-sm leading-relaxed text-slate-600">{verdictReasonText(item.verification.reason)}</p>
            ) : (
              <p className="mt-2 text-xs text-slate-400">아직 판정하지 않았어요.</p>
            )}
            {(evidenceByItem[item.id] ?? []).map((e, i) => (
              <EvidenceSnippet key={i} evidence={e} />
            ))}
          </div>
        );
      })}
      {!evidence && <p className="text-xs text-slate-400">근거 코드를 불러오는 중...</p>}

      <div className="flex flex-col gap-3">
        <div className="min-w-0">
          <CodeSelection
            projectId={projectId}
            selection={req.code_selection}
            onOpenScreen={onOpenScreen}
            area={area}
            specScreen={screen}
          />
        </div>
        {testCount > 0 && (
          <button
            onClick={() => onOpenTests(req.id)}
            className="flex shrink-0 items-center justify-between gap-3 self-start rounded-xl bg-blue-600 px-4 py-3 text-left text-white shadow-sm shadow-blue-600/25 transition-colors hover:bg-blue-500 sm:w-56"
          >
            <span>
              <span className="block text-xs text-blue-100">연결된 테스트 케이스</span>
              <span className="block text-sm font-bold">{testCount}개 보기</span>
            </span>
            <ArrowRight className="h-4 w-4" />
          </button>
        )}
      </div>
    </div>
  );
}

// 검증 결과 탭. focus: 대시보드 등에서 넘어올 때 { status } 로 거르거나 { reqId } 를 고른 채로 연다.
function ComparisonResults({ requirementsData, projectId, onOpenScreen, testCounts, onOpenTests, focus }) {
  const all = requirementsData.requirements;
  const unjudgedCount = all.filter((r) => r.status === NOT_VERIFIED).length;
  // 일부만 판정한 프로젝트에서 미판정이 목록을 덮지 않도록 기본은 숨긴다
  const [showUnjudged, setShowUnjudged] = useState(
    unjudgedCount === all.length || all.find((r) => r.id === focus?.reqId)?.status === NOT_VERIFIED
  );
  const visible = useMemo(
    () => (showUnjudged ? all : all.filter((r) => r.status !== NOT_VERIFIED)),
    [all, showUnjudged]
  );
  const filters = useRequirementFilters(visible, VERIFICATION_VIEW, { groupBy: "screen", status: focus?.status, withAreas: true });
  const evidenceCache = useRef({});

  return (
    <RequirementMasterDetail
      filters={filters}
      initialId={focus?.reqId}
      footer={
        unjudgedCount > 0 &&
        unjudgedCount < all.length && (
          <button onClick={() => setShowUnjudged((v) => !v)} className="font-medium text-blue-600 hover:underline">
            {showUnjudged ? "미판정 숨기기" : `미판정 ${unjudgedCount}개 보기`}
          </button>
        )
      }
      renderDetail={(req) => (
        <RequirementDetail
          req={req}
          area={filters.areaOf(req)}
          projectId={projectId}
          evidenceCache={evidenceCache}
          onOpenScreen={onOpenScreen}
          testCount={testCounts[req.id] ?? 0}
          onOpenTests={onOpenTests}
        />
      )}
    />
  );
}

const testCollator = new Intl.Collator("ko", { numeric: true });

function TestCaseDetail({ tc }) {
  return (
    <div className="grid gap-4 rounded-xl bg-white p-4 text-xs ring-1 ring-blue-100 sm:grid-cols-3">
      <div>
        <p className="font-semibold text-slate-400">사전조건</p>
        <p className="mt-1 text-slate-700">{tc.precondition || "-"}</p>
      </div>
      <div>
        <p className="font-semibold text-slate-400">절차</p>
        <p className="mt-1 whitespace-pre-line text-slate-700">{tc.steps || "-"}</p>
      </div>
      <div>
        <p className="font-semibold text-slate-400">기대 결과</p>
        <p className="mt-1 text-slate-700">{tc.expected || "-"}</p>
      </div>
      {(tc.test_type || tc.perspective || tc.checklist_item_id || tc.verdict) && (
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-slate-500 sm:col-span-3">
          {tc.test_type && <span>유형 · <b className="text-slate-700">{tc.test_type}</b></span>}
          {tc.basis && <span>작성 근거 · <b className="text-rose-600">{tc.basis}</b></span>}
          {tc.perspective &&<span>검증 관점 · <b className="text-slate-700">{tc.perspective}</b></span>}
          {tc.checklist_item_id && <span>확인 항목 · <span className="font-mono text-slate-700">{tc.checklist_item_id}</span></span>}
          {tc.verdict && <span>현재 판정 · <b className="text-slate-700">{tc.verdict}</b></span>}
        </div>
      )}
      {tc.note && (
        <div className="sm:col-span-3">
          <p className="font-semibold text-amber-600">비고</p>
          <p className="mt-1 text-amber-700">{tc.note}</p>
        </div>
      )}
      {tc.spec_question && (
        <div className="sm:col-span-3">
          <p className="font-semibold text-violet-600">기획 확인 질문</p>
          <p className="mt-1 text-violet-700">{tc.spec_question}</p>
        </div>
      )}
      {tc.review_memo && (
        <div className="sm:col-span-3">
          <p className="font-semibold text-slate-500">검토 메모 (판정과 별개, 판정 재검토 후보)</p>
          <p className="mt-1 text-slate-600">{tc.review_memo}</p>
        </div>
      )}
    </div>
  );
}

// 테스트 케이스 탭: 요구사항별로 묶은 표. 요구사항의 판정 상태를 붙여 문제 있는 요구사항의 테스트부터 본다.
function TestCaseTable({ testCases, requirementsData, onExport, focusReqId, onClearFocus }) {
  const reqById = useMemo(
    () => Object.fromEntries((requirementsData?.requirements ?? []).map((r) => [r.id, r])),
    [requirementsData]
  );
  const [status, setStatus] = useState("all");
  const [query, setQuery] = useState("");
  const [collapsed, setCollapsed] = useState({});
  const [expandedTc, setExpandedTc] = useState(null);

  const allGroups = useMemo(() => {
    const byReq = new Map();
    for (const tc of testCases) {
      if (!byReq.has(tc.requirement_id)) byReq.set(tc.requirement_id, []);
      byReq.get(tc.requirement_id).push(tc);
    }
    return [...byReq.entries()]
      .map(([reqId, items]) => ({ reqId, req: reqById[reqId], status: reqById[reqId]?.status ?? NOT_VERIFIED, items }))
      .sort(
        (a, b) =>
          VERIFICATION_VIEW.rank(a.status) - VERIFICATION_VIEW.rank(b.status) || testCollator.compare(a.reqId, b.reqId)
      );
  }, [testCases, reqById]);

  const statusCounts = countBy(allGroups, (g) => g.status);
  const statuses = Object.keys(statusCounts).sort((a, b) => VERIFICATION_VIEW.rank(a) - VERIFICATION_VIEW.rank(b));
  const q = query.trim().toLowerCase();
  const groups = allGroups
    .filter((g) => (focusReqId ? g.reqId === focusReqId : status === "all" || g.status === status))
    .map((g) => ({
      ...g,
      items: q
        ? g.items.filter((tc) =>
            [tc.id, tc.title, tc.input, tc.expected].some((text) => text?.toLowerCase().includes(q))
          )
        : g.items,
    }))
    .filter((g) => g.items.length > 0);
  const shownCount = groups.reduce((sum, g) => sum + g.items.length, 0);
  // 처음엔 요구사항 줄만 보이게 접어 두고 눌러서 펼친다. 요구사항 하나만 보러 왔거나 검색 중이면 바로 펼친다
  const defaultOpen = Boolean(focusReqId) || Boolean(q);
  const isOpen = (reqId) => collapsed[reqId] === undefined ? defaultOpen : !collapsed[reqId];
  const allOpen = groups.every((g) => isOpen(g.reqId));
  const setAll = (open) => setCollapsed(Object.fromEntries(groups.map((g) => [g.reqId, !open])));

  return (
    <div className="rounded-2xl bg-white p-6 shadow-sm shadow-slate-900/[0.03] ring-1 ring-slate-900/[0.06]">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-slate-900">생성된 테스트 사양</h2>
          <p className="mt-1 text-sm text-slate-500">
            요구사항 {allGroups.length}개 · 테스트 {testCases.length}개. 요구사항을 누르면 테스트가 펼쳐지고, 테스트를 누르면 사전조건과 절차를 볼 수 있어요.
          </p>
        </div>
        <Button variant="secondary" onClick={onExport} className="shrink-0">
          <Download className="h-4 w-4" />
          엑셀로 내보내기
        </Button>
      </div>

      <div className="mt-4 flex flex-col gap-3 lg:flex-row lg:items-center">
        <SearchInput value={query} onSearch={setQuery} placeholder="테스트 ID, 제목, 입력값, 기대 결과 검색" className="flex-1" />
        <button
          onClick={() => setAll(!allOpen)}
          className="shrink-0 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-600 transition-colors hover:border-slate-300 hover:bg-slate-50"
        >
          {allOpen ? "모두 접기" : "모두 펼치기"}
        </button>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-1.5">
        {focusReqId ? (
          <button
            onClick={onClearFocus}
            className="inline-flex items-center gap-1.5 rounded-full bg-blue-600 px-3 py-1.5 text-xs font-medium text-white"
          >
            {focusReqId} 의 테스트만 보는 중
            <X className="h-3.5 w-3.5" />
          </button>
        ) : (
          <>
            <FilterChip active={status === "all"} onClick={() => setStatus("all")} label="전체" count={allGroups.length} />
            {statuses.map((s) => (
              <FilterChip
                key={s}
                active={status === s}
                onClick={() => setStatus(status === s ? "all" : s)}
                label={s}
                count={statusCounts[s]}
                dot={VERIFICATION_VIEW.dot(s)}
              />
            ))}
            <span className="ml-1 text-xs text-slate-400">요구사항의 판정 상태로 거르기</span>
          </>
        )}
      </div>

      <div className="mt-4 overflow-x-auto rounded-xl ring-1 ring-slate-100">
        <table className="w-full min-w-[860px] table-fixed text-sm">
          <colgroup>
            <col className="w-44" />
            <col className="w-[30%]" />
            <col className="w-[20%]" />
            <col />
            <col className="w-16" />
          </colgroup>
          <thead className="bg-slate-50 text-left text-xs text-slate-500">
            <tr>
              <th className="px-4 py-2.5 font-medium">ID</th>
              <th className="px-4 py-2.5 font-medium">테스트</th>
              <th className="px-4 py-2.5 font-medium">입력</th>
              <th className="px-4 py-2.5 font-medium">기대 결과</th>
              <th className="w-16 px-4 py-2.5 font-medium">비고</th>
            </tr>
          </thead>
          {groups.map((g) => {
            const open = isOpen(g.reqId);
            return (
              <tbody key={g.reqId} className="border-t border-slate-200">
                <tr
                  onClick={() => setCollapsed((prev) => ({ ...prev, [g.reqId]: open }))}
                  className={`cursor-pointer ${GROUP_ROW[VERIFICATION_STATUS_TONE[g.status] ?? "idle"]}`}
                >
                  <td colSpan={5} className="px-4 py-2.5">
                    <span className="flex items-center gap-2">
                      <ChevronDown className={`h-4 w-4 shrink-0 text-slate-400 transition-transform ${open ? "" : "-rotate-90"}`} />
                      <span className="font-mono text-xs text-slate-500">{g.reqId}</span>
                      <span className="truncate font-semibold text-slate-800">{g.req?.feature}</span>
                      <ResultTone tone={VERIFICATION_STATUS_TONE[g.status] ?? "idle"}>{g.status}</ResultTone>
                      <span className="text-xs text-slate-400">테스트 {g.items.length}개</span>
                    </span>
                  </td>
                </tr>
                {open &&
                  g.items.map((tc) => {
                    const expanded = expandedTc === tc.id;
                    return (
                      <Fragment key={tc.id}>
                        <tr
                          onClick={() => setExpandedTc(expanded ? null : tc.id)}
                          className={`cursor-pointer border-t border-slate-100 align-top transition-colors ${
                            expanded ? "bg-blue-50/50" : "hover:bg-slate-50"
                          }`}
                        >
                          <td className={`break-all px-4 py-2.5 font-mono text-[11px] ${expanded ? "text-blue-500" : "text-slate-400"}`}>
                            {tc.id}
                          </td>
                          <td className={`px-4 py-2.5 text-slate-800 ${expanded ? "font-semibold" : ""}`}>{tc.title}</td>
                          <td className="px-4 py-2.5 text-xs text-slate-600">{tc.input || "-"}</td>
                          <td className="px-4 py-2.5 text-slate-600">{tc.expected}</td>
                          <td className="px-4 py-2.5">
                            {tc.basis && (
                              <span className="mr-1 rounded-md bg-rose-100 px-1.5 py-0.5 text-[11px] font-semibold text-rose-800">차이</span>
                            )}
                            {tc.test_type === "기획확인" ? (
                              <span className="rounded-md bg-violet-100 px-1.5 py-0.5 text-[11px] font-semibold text-violet-800">기획</span>
                            ) : (
                              tc.note && (
                                <span className="rounded-md bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold text-amber-800">비고</span>
                              )
                            )}
                          </td>
                        </tr>
                        {expanded && (
                          <tr className="bg-blue-50/50">
                            <td />
                            <td colSpan={4} className="px-4 pb-4">
                              <TestCaseDetail tc={tc} />
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
              </tbody>
            );
          })}
        </table>
        {groups.length === 0 && (
          <div className="flex min-h-40 items-center justify-center text-sm text-slate-400">조건에 맞는 테스트가 없어요.</div>
        )}
      </div>
      {shownCount !== testCases.length && (
        <p className="mt-3 text-xs text-slate-400">
          전체 {testCases.length}개 중 <span className="font-semibold text-slate-600">{shownCount}개</span> 표시
        </p>
      )}
    </div>
  );
}

const GROUP_ROW = {
  done: "bg-emerald-50/50 hover:bg-emerald-50",
  partial: "bg-amber-50/60 hover:bg-amber-50",
  missing: "bg-rose-50/50 hover:bg-rose-50",
  idle: "bg-slate-50 hover:bg-slate-100",
};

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
  const { project, requirements, testCases, loading, error, runStages, runPipeline, reloadResults, setProject } =
    useAnalysisProject(id);
  const [activeNav, setActiveNav] = useState("dashboard");
  // 실행 버튼마다 예상 비용 (정가). 분석이 끝날 때마다 새로 읽는다
  const [estimates, setEstimates] = useState(null);
  const projectStatus = project?.status;
  const specVersions = useSpecVersions(id, projectStatus);
  useEffect(() => {
    if (!id || projectStatus === "running") return;
    let off = false;
    getEstimates(id).then((e) => !off && setEstimates(e)).catch(() => {});
    return () => { off = true; };
  }, [id, projectStatus]);
  // 왼쪽 메뉴 접기 (아이콘만). 이 브라우저에 기억해 다음에 열어도 그대로
  const [menuMin, setMenuMin] = useState(() => {
    try { return localStorage.getItem("sp-menu-min") === "1"; } catch { return false; }
  });
  // 코드 수정 탭은 편집기 폭이 필요해서 들어갈 때마다 메뉴를 접은 채로 시작한다 (기억한 설정과 별개)
  const [reviewMenuMin, setReviewMenuMin] = useState(true);
  const [reviewFull, setReviewFull] = useState(false); // 코드 수정 전체 화면이면 고정 헤더 위로 올린다
  const mini = activeNav === "review" ? reviewMenuMin : menuMin;
  const toggleMenu = () => {
    if (activeNav === "review") return setReviewMenuMin((v) => !v);
    setMenuMin((v) => {
      try { localStorage.setItem("sp-menu-min", v ? "0" : "1"); } catch { /* 기억 못 해도 동작은 같다 */ }
      return !v;
    });
  };
  const contentRef = useRef(null);
  const [focusScreenId, setFocusScreenId] = useState(null);
  const [focusTestReqId, setFocusTestReqId] = useState(null);
  // 다른 탭(대시보드 등)에서 넘어올 때 고르거나 거를 것. 왼쪽 메뉴로 직접 옮기면 지운다.
  const [resultsFocus, setResultsFocus] = useState(null);
  const [requirementFocus, setRequirementFocus] = useState(null);

  // 아래로 스크롤한 상태에서 탭을 바꾸면 새 탭의 맨 위부터 보이게 한다
  const selectNav = (key) => {
    setActiveNav(key);
    if (key === "review") setReviewMenuMin(true);
    const el = contentRef.current;
    if (!el) return;
    const top = el.getBoundingClientRect().top + window.scrollY - 96; // 고정 헤더 높이만큼 여유
    // 코드 수정는 편집기가 화면을 꽉 채우도록 항상 맞춰 내린다
    if (key === "review" || window.scrollY > top) window.scrollTo({ top, behavior: key === "review" ? "smooth" : "auto" });
  };

  // 검증 결과 → 코드 지도 탭: 판정에 쓴 화면을 고른 채로 연다
  const openScreen = (screenId) => {
    setFocusScreenId(screenId);
    selectNav("code");
  };

  const openResults = (focus) => {
    setResultsFocus(focus);
    selectNav("results");
  };
  const openRequirement = (reqId) => {
    setRequirementFocus(reqId);
    selectNav("requirements");
  };

  // 검증 결과 → 테스트 케이스 탭: 그 요구사항의 테스트만 걸러서 연다
  const openTests = (reqId) => {
    setFocusTestReqId(reqId);
    selectNav("tests");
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

  // 단계별 결과가 있는지는 서버가 알려 주는 개수로 판단한다 (단계를 탭마다 따로 돌리므로 status 만으로는 모른다)
  const counts = proj.counts ?? {};
  const running = proj.status === "running";
  const runInfo = proj.progress?.run;
  const runningStage = running ? proj.progress?.stage : null;
  const hasRequirements = counts.requirements > 0;
  const hasVerifications = counts.verifications > 0;
  const hasTests = counts.test_cases > 0;
  const needChecklist = counts.checklist > 0 ? "" : "요구사항 분석을 먼저 실행해 주세요.";
  const judgedCount = (requirements?.requirements ?? []).filter((r) => r.status && r.status !== NOT_VERIFIED).length;
  const unjudgedCount = (requirements?.requirements?.length ?? 0) - judgedCount;
  const unjudgedIds = (requirements?.requirements ?? []).filter((r) => !r.status || r.status === NOT_VERIFIED).map((r) => r.id);
  // 판정을 한 적이 있고 아직 안 한 요구사항이 남았으면 [남은 N개 판정]이 기본 버튼이다
  const judgeRemaining = hasVerifications && unjudgedIds.length > 0;
  const remainingCost = estimates?.verify != null && requirements?.requirements?.length
    ? (estimates.verify * unjudgedIds.length) / requirements.requirements.length : null;
  const judgeMany = async (batch) => {
    try { await verifyMany(proj.id, unjudgedIds, { batch }); await reloadResults(); }
    catch (e) { window.alert(e.message); }
  };
  // 메뉴의 분석 순서: 끝난 단계는 ✓
  const stepDone = {
    requirements: counts.checklist > 0,
    results: judgedCount > 0 && unjudgedCount === 0,
    tests: (testCases?.length ?? 0) > 0,
  };
  // 요구사항 분석 줄에 "화면 68 · 예외 23 …" 처럼 유형별 개수를 붙인다
  const typeCounts = countBy(requirements?.requirements ?? [], (r) => r.requirement_type);
  const typeSummary = Object.entries(typeCounts)
    .filter(([t]) => TYPE_LABEL[t])
    .sort(([, a], [, b]) => b - a)
    .map(([t, n]) => `${TYPE_LABEL[t]} ${n}`)
    .join(" · ");
  const navItems = [...SIDE_NAV, { key: "settings", label: "설정", icon: "Settings" }];

  return (
    <div className="min-h-screen bg-slate-50">
      <Header showBack onBack={goBack} overlay wide />

      <PageHero
        wide
        eyebrow="PROJECT"
        title={proj.name}
        description="프로젝트의 요구사항과 코드를 분석하고 AI를 통해 구현 상태를 검증하세요."
        actions={
          <StatusBadge tone={PROJECT_STATUS_TONE[proj.status] ?? "todo"}>
            {PROJECT_STATUS_LABEL[proj.status] ?? proj.status}
          </StatusBadge>
        }
      />

      <div className="relative mx-auto -mt-16 flex max-w-[1320px] flex-col gap-6 px-6 pb-20 lg:flex-row lg:items-start">
        <aside className={`shrink-0 animate-rise transition-[width] duration-200 lg:sticky lg:top-24 ${mini ? "lg:w-14" : "lg:w-56"}`}>
          <Card className="p-2">
            <button
              onClick={toggleMenu}
              title={mini ? "메뉴 펼치기" : "메뉴 접기"}
              className={`mb-1 hidden w-full items-center gap-2 rounded-xl py-2 text-xs text-slate-400 transition-colors hover:bg-slate-50 hover:text-slate-700 lg:flex ${mini ? "justify-center" : "px-3"}`}
            >
              {mini ? <PanelLeftOpen className="h-4 w-4" /> : <><PanelLeftClose className="h-4 w-4" />메뉴 접기</>}
            </button>
            <nav className="flex gap-1 overflow-x-auto lg:flex-col">
              {navItems.map((item, i) => {
                const Icon = ICONS[item.icon];
                const active = activeNav === item.key;
                const groupStart = item.group && navItems[i - 1]?.group !== item.group;
                return (
                  <div key={item.key} className="contents">
                    {item.key === "settings" && (
                      <span className="mx-2 my-1 hidden h-px bg-slate-100 lg:block" />
                    )}
                    {groupStart && (mini
                      ? <span className="mx-2 my-1 hidden h-px bg-slate-100 lg:block" />
                      : <p className="mt-3 hidden px-3 pb-1 text-[11px] font-semibold text-slate-400 lg:block">{NAV_GROUP_LABEL[item.group]}</p>)}
                    <button
                      title={item.label}
                      onClick={() => {
                        setResultsFocus(null);
                        setRequirementFocus(null);
                        selectNav(item.key);
                      }}
                      className={`flex shrink-0 items-center gap-2.5 rounded-xl px-3 py-2.5 text-sm transition-all duration-200 lg:w-full ${mini ? "lg:justify-center lg:px-0" : ""} ${
                        active
                          ? "bg-blue-50 font-semibold text-blue-700"
                          : "text-slate-500 hover:bg-slate-50 hover:text-slate-900"
                      }`}
                    >
                      {item.step ? (
                        <span className={`flex h-[18px] w-[18px] shrink-0 items-center justify-center rounded-full text-[10px] font-bold ${
                          stepDone[item.key] ? "bg-emerald-500 text-white" : active ? "bg-blue-600 text-white" : "bg-slate-200 text-slate-500"}`}>
                          {stepDone[item.key] ? <Check className="h-3 w-3" strokeWidth={3} /> : item.step}
                        </span>
                      ) : (
                        <Icon className="h-4 w-4 shrink-0" />
                      )}
                      <span className={`min-w-0 text-left ${mini ? "lg:hidden" : ""}`}>
                        <span className="block whitespace-nowrap">{item.label}</span>
                        {item.desc && <span className="hidden whitespace-nowrap text-[11px] font-normal text-slate-400 lg:block">{item.desc}</span>}
                      </span>
                    </button>
                  </div>
                );
              })}
            </nav>
          </Card>
        </aside>

        <main ref={contentRef} className="min-w-0 flex-1">
          {/* 코드 수정 탭에서는 숫자 카드를 숨겨 편집기 높이를 확보한다 */}
          {activeNav !== "review" && (
          <div className="grid gap-4 sm:grid-cols-3">
            <StatCard
              label="요구사항 수"
              value={requirements ? `${requirements.summary.total}개` : "-"}
              sub={hasRequirements ? "추출 완료" : "분석 전"}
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
          )}

          <div key={activeNav} className={`min-h-[60vh] animate-fade-in ${reviewFull && activeNav === "review" ? "relative z-[60]" : ""}`}>
            {activeNav === "dashboard" && (
              <ProjectDashboard
                project={proj}
                requirements={requirements}
                running={running}
                onRunAll={() => {
                  if (hasRequirements && !window.confirm("처음부터 전체를 다시 분석해요. 기존 결과는 모두 바뀌어요. 계속할까요?")) return;
                  runPipeline();
                }}
                onRunAllHalf={() => {
                  if (hasRequirements && !window.confirm("처음부터 전체를 다시 분석해요. 기존 결과는 모두 바뀌어요. 계속할까요?")) return;
                  runPipeline({ batch: true });
                }}
                fullCost={estimates?.all ?? null}
                onOpenTab={selectNav}
                onOpenResults={openResults}
                onOpenRequirement={openRequirement}
              />
            )}

            {activeNav !== "settings" && proj.status === "error" && (
              <div className="mt-6 flex items-start gap-3 rounded-2xl border border-rose-200 bg-rose-50/60 p-5">
                <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-500" />
                <div className="min-w-0">
                  <p className="text-sm text-rose-600">
                    {proj.error || "분석 중 오류가 발생했어요."} 끝난 단계의 결과는 남아 있으니, 실패한 단계의 버튼을 다시 눌러 주세요.
                  </p>
                  {runInfo?.batch && proj.progress?.interrupted && (
                    <Button
                      size="sm"
                      className="mt-3"
                      onClick={async () => {
                        try {
                          if (runInfo.stages?.[0] === "rejudge") {
                            await verifyManyHalfPrice(proj.id, runInfo.ids ?? []);
                            await reloadResults();
                          } else if (runInfo.stages?.[0] === "spec") {
                            await applySpecVersion(proj.id, { batch: true });   // 실패한 수정본은 그대로 남아 있다
                            await reloadResults();
                          } else {
                            await runStages(runInfo.stages, { batch: true });
                          }
                        } catch (e) { window.alert(e.message); }
                      }}
                    >
                      <Play className="h-4 w-4" />이어서 실행 (반값)
                    </Button>
                  )}
                </div>
              </div>
            )}

            {activeNav === "requirements" && (
              <div>
                <StageAction
                  title="요구사항 분석"
                  description={
                    hasRequirements
                      ? `요구사항 ${counts.requirements}개 · 체크리스트 ${counts.checklist}개${typeSummary ? ` · ${typeSummary}` : ""}`
                      : "기획서에서 요구사항을 뽑고, 요구사항마다 확인할 체크리스트를 만들어요. 끝나면 아래에 바로 채워져요."
                  }
                  actionLabel={hasRequirements ? "다시 분석" : "요구사항 분석"}
                  onRun={() => runStages(["extract", "checklist"])}
                  onRunHalf={() => runStages(["extract", "checklist"], { batch: true })}
                  fullCost={estimates?.requirements ?? null}
                  running={running}
                  progress={proj.progress}
                  warning={
                    hasVerifications || hasTests
                      ? "요구사항을 다시 뽑으면 기존 판정과 테스트 케이스가 지워져요. 계속할까요?"
                      : ""
                  }
                />
                <SpecUpdatePanel projectId={proj.id} specVersions={specVersions} running={running} onStarted={reloadResults} />
                {hasVerifications && (
                  <SpecStaleBanner
                    stale={(requirements?.stale ?? []).filter((x) => x.reason === "spec")}
                    latest={specVersions.latest}
                    running={running}
                    rejudgeCost={estimates?.rejudge ?? null}
                    onOpenReview={() => selectNav("review")}
                    onJudgeHalf={async (ids) => {
                      try { await verifyManyHalfPrice(proj.id, ids); await reloadResults(); }
                      catch (e) { window.alert(e.message); }
                    }}
                  />
                )}
                {!hasRequirements && ["extract", "checklist"].includes(runningStage) && (
                  <div className="mt-6">
                    <LoadingPanel text="기획서에서 요구사항을 뽑고 있어요" />
                  </div>
                )}
                {hasRequirements && requirements && (
                  <div className="mt-6">
                    <RequirementsOverview
                      key={requirementFocus ?? ""}
                      requirementsData={requirements}
                      specLatest={specVersions.latest}
                      focusReqId={requirementFocus}
                      onOpenResults={openResults}
                      onOpenJudge={() => selectNav("results")}
                    />
                  </div>
                )}
              </div>
            )}

            {activeNav === "code" && (
              <div>
                {/* 판정은 결과가 나오는 검증 결과 탭에서 한다. 여기는 AI 없이 보는 코드 구조 */}
                <p className="mt-6 flex flex-wrap items-center gap-x-2 gap-y-1 rounded-2xl bg-white px-5 py-3.5 text-sm text-slate-500 ring-1 ring-slate-200">
                  AI 없이 코드 구조를 보여 줘요. 판정할 때 AI가 이 지도에서 요구사항에 맞는 화면을 골라요.
                  <button onClick={() => selectNav("results")} className="font-medium text-blue-600 hover:underline">
                    판정은 검증 결과 탭에서 해요 →
                  </button>
                </p>
                <CodeMapView projectId={proj.id} initialScreenId={focusScreenId} />
              </div>
            )}

            {activeNav === "results" && (
              <div>
                <StageAction
                  title="구현 여부 판정"
                  description={
                    hasVerifications
                      ? `요구사항 ${judgedCount + unjudgedCount}개 중 ${judgedCount}개 판정함 · 요구사항마다 관련 화면과 코드를 골라 판정해요.`
                      : "요구사항마다 관련 화면과 코드를 골라 구현 여부를 판정해요. 결과는 바로 아래에 채워져요."
                  }
                  actionLabel={judgeRemaining ? `남은 ${unjudgedIds.length}개 판정` : hasVerifications ? "다시 판정" : "판정 시작"}
                  onRun={() => (judgeRemaining ? judgeMany(false) : runStages(["verify"]))}
                  onRunHalf={() => (judgeRemaining ? judgeMany(true) : runStages(["verify"], { batch: true }))}
                  fullCost={judgeRemaining ? remainingCost : estimates?.verify ?? null}
                  extra={judgeRemaining && (
                    <button
                      onClick={() => {
                        if (window.confirm("판정한 것까지 모두 처음부터 다시 판정해요. 계속할까요?")) runStages(["verify"]);
                      }}
                      className="mt-1.5 text-xs font-medium text-slate-500 underline-offset-2 hover:text-blue-600 hover:underline"
                    >
                      모두 처음부터 다시 판정
                    </button>
                  )}
                  running={running}
                  progress={proj.progress}
                  blockedReason={needChecklist}
                />
                <div className="mt-6">
                {hasVerifications && requirements ? (
                  <ComparisonResults
                    key={JSON.stringify(resultsFocus)}
                    focus={resultsFocus}
                    requirementsData={requirements}
                    projectId={proj.id}
                    onOpenScreen={openScreen}
                    testCounts={countBy(testCases ?? [], (tc) => tc.requirement_id)}
                    onOpenTests={openTests}
                  />
                ) : runningStage === "verify" ? (
                  <LoadingPanel
                    text={`${proj.progress?.message ?? "판정 중이에요..."} (${proj.progress?.done ?? 0}/${proj.progress?.total ?? 0})`}
                  />
                ) : (
                  <EmptyState
                    icon={CheckCircle2}
                    title="아직 검증 결과가 없어요"
                    description={needChecklist
                      ? "요구사항 분석을 먼저 실행해야 판정할 수 있어요."
                      : "위의 [판정 시작]을 누르면 결과가 여기에 채워져요."}
                    actionLabel={needChecklist ? "요구사항 분석 탭으로 이동" : undefined}
                    onAction={() => selectNav("requirements")}
                  />
                )}
                </div>
              </div>
            )}

            {activeNav === "review" && (
              // 요구사항·판정 전에도 올린 코드는 볼 수 있다 (판정이 없으면 코드만 보인다)
              !hasRequirements || requirements ? (
                <CodeReview
                  projectId={proj.id}
                  projectName={proj.name}
                  requirements={requirements?.requirements ?? NO_REQUIREMENTS}
                  stale={requirements?.stale ?? NO_REQUIREMENTS}
                  onNeedVerify={() => selectNav("results")}
                  onFullChange={setReviewFull}
                  onReload={reloadResults}
                  running={running}
                  progress={proj.progress}
                  rejudgeCost={estimates?.rejudge ?? null}
                  onJudgeHalf={async (ids) => {
                    try { await verifyManyHalfPrice(proj.id, ids); await reloadResults(); return true; }
                    catch (e) { window.alert(e.message); return false; }
                  }}
                />
              ) : (
                <div className="mt-6"><LoadingPanel text="요구사항을 불러오는 중이에요" /></div>
              )
            )}

            {activeNav === "tests" && (
              <div>
                <StageAction
                  title="테스트 케이스 생성"
                  description="요구사항과 체크리스트로 테스트 사양서를 만들어요. 판정을 먼저 하면 판정 결과가 비고에 함께 적혀요."
                  actionLabel={hasTests ? "다시 생성" : "테스트 케이스 생성"}
                  onRun={() => runStages(["tests"])}
                  onRunHalf={() => runStages(["tests"], { batch: true })}
                  fullCost={estimates?.tests ?? null}
                  running={running}
                  progress={proj.progress}
                  blockedReason={needChecklist}
                />
                {hasTests && testCases && (
                  <div className="mt-6">
                    <TestCaseTable
                      testCases={testCases}
                      requirementsData={requirements}
                      onExport={() => downloadTestSpec(proj.id)}
                      focusReqId={focusTestReqId}
                      onClearFocus={() => setFocusTestReqId(null)}
                    />
                  </div>
                )}
                {!hasTests && runningStage === "tests" && (
                  <div className="mt-6">
                    <LoadingPanel text="테스트 케이스를 만들고 있어요" />
                  </div>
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
