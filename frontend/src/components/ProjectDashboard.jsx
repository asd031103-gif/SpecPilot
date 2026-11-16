import { useState } from "react";
import { ArrowRight, Check, Loader2, Play, X } from "lucide-react";
import { batchStatusText } from "../utils/halfPrice";
import RunChoice, { HalfPriceDialog } from "./RunChoice";
import { Button, Card, ResultTone } from "./ui";
import VerdictHelp from "./VerdictLegend";
import { VERIFICATION_STATUS_TONE } from "../data/mockData";
import { NEEDS_REVIEW, VERIFICATION_VIEW, countBy, isNeedsReview } from "../hooks/useRequirementFilters";
import { verdictReasonText } from "../utils/requirementArea";

const NOT_VERIFIED = "미판정";
// 코드 쪽 문제로 먼저 볼 상태 (VERIFICATION_VIEW.rank 순서와 같다)
const PROBLEM_STATUSES = ["불일치", "미구현 후보", "부분구현", "확인필요"];

const BAR_COLOR = {
  done: "bg-emerald-500",
  partial: "bg-amber-400",
  missing: "bg-rose-500",
  idle: "bg-slate-300",
};
const ITEM_BG = {
  done: "bg-emerald-50",
  partial: "bg-amber-50",
  missing: "bg-rose-50",
  idle: "bg-slate-50",
};

const money = (usd) => (usd ? `$${usd < 0.01 ? usd.toFixed(4) : usd.toFixed(2)}` : "—");
const byRank = (a, b) => VERIFICATION_VIEW.rank(a) - VERIFICATION_VIEW.rank(b);

function shortReason(req) {
  const item =
    req.checklist.find((it) => it.verification?.status === req.status) ??
    req.checklist.find((it) => it.verification && it.verification.status !== "구현");
  return verdictReasonText(item?.verification?.reason);
}

function mainScreen(req) {
  const s = req.code_selection?.screens?.[0];
  return s ? { key: `${s.name}|${s.routes?.[0] ?? ""}`, name: s.name, route: s.routes?.[0] ?? "" } : null;
}

function StatusBar({ counts, onSelect, height = "h-3", labels = false }) {
  const statuses = Object.keys(counts).sort(byRank).reverse(); // 구현부터 왼쪽에
  const total = statuses.reduce((sum, s) => sum + counts[s], 0);
  return (
    <div className={`flex ${height} gap-0.5 overflow-hidden rounded-full`}>
      {statuses.map((s) => {
        const color = BAR_COLOR[VERIFICATION_STATUS_TONE[s]] ?? BAR_COLOR.idle;
        const Tag = onSelect ? "button" : "span";
        return (
          <Tag
            key={s}
            title={`${s} ${counts[s]}개`}
            onClick={onSelect ? () => onSelect(s) : undefined}
            style={{ width: `${(counts[s] / total) * 100}%` }}
            className={`${color} flex min-w-0 items-center justify-center truncate text-xs font-semibold text-white ${
              onSelect ? "transition-opacity hover:opacity-80" : ""
            }`}
          >
            {labels && `${s} ${counts[s]}`}
          </Tag>
        );
      })}
    </div>
  );
}

function StepCard({ index, label, value, cost, done, active, failed, progress, onClick }) {
  return (
    <button
      onClick={onClick}
      className={`flex-1 rounded-xl p-4 text-left ring-1 transition-colors ${
        failed
          ? "bg-rose-50 ring-rose-200"
          : active
          ? "bg-white ring-2 ring-blue-500"
          : done
          ? "bg-blue-50/70 ring-blue-100 hover:bg-blue-50"
          : "bg-slate-50 ring-slate-200 hover:bg-slate-100"
      }`}
    >
      <span className="flex items-center gap-2">
        <span
          className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
            failed
              ? "bg-rose-500 text-white"
              : active
              ? "bg-blue-50 text-blue-600 ring-1 ring-blue-300"
              : done
              ? "bg-linear-to-br from-blue-500 to-indigo-600 text-white"
              : "bg-white text-slate-400 ring-1 ring-slate-300"
          }`}
        >
          {failed ? (
            <X className="h-3.5 w-3.5" />
          ) : active ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : done ? (
            <Check className="h-3.5 w-3.5" />
          ) : (
            index + 1
          )}
        </span>
        <span className="text-sm font-semibold text-slate-800">{label}</span>
      </span>
      <span className={`mt-2 block text-xl font-bold ${done || active ? "text-slate-900" : "text-slate-400"}`}>
        {active ? `${progress?.done ?? 0} / ${progress?.total ?? 0}` : value}
      </span>
      <span className="mt-0.5 block text-xs text-slate-400">{active ? "실행 중" : `비용 ${cost}`}</span>
    </button>
  );
}

// 대시보드: 단계별 진행·비용, 구현 상태, 화면별 현황, 먼저 확인할 항목.
// onOpenTab(key): 탭 이동. onOpenResults({ status } | { reqId }): 검증 결과를 걸러서 연다. onOpenRequirement(reqId).
// 새 프로젝트(요구사항을 아직 안 뽑음)에서 진행 단계 위에 띄우는 안내. 분석을 한 번 시작하면 사라진다.
const START_STEPS = [
  { title: "요구사항 뽑기", text: "기획서를 읽고 확인할 요구사항을 하나씩 정리해요.", tag: "AI 사용" },
  { title: "체크리스트 만들기", text: "요구사항마다 코드에서 확인할 항목을 만들어요.", tag: "자동 · 무료", free: true },
  { title: "구현 여부 판정", text: "관련 화면과 코드를 찾아 항목마다 판정해요.", tag: "AI 사용 · 가장 오래 걸려요" },
  { title: "테스트 케이스", text: "요구사항별 테스트 사양서를 만들어요. 엑셀로 받을 수 있어요.", tag: "AI 사용" },
];

function StartCard({ onRun, onRunHalf }) {
  const [askHalf, setAskHalf] = useState(false);
  return (
    <Card className="p-6 ring-1 ring-blue-200 sm:p-8">
      <p className="text-xs font-bold text-blue-600">시작하기</p>
      <h2 className="mt-1 text-xl font-bold text-slate-900">기획서와 코드를 대조해 볼게요</h2>
      <p className="mt-1.5 text-sm leading-relaxed text-slate-600">
        버튼 하나로 아래 네 단계를 차례로 진행해요. 끝나면 요구사항마다 구현됐는지, 어디가 기획서와 다른지 볼 수 있어요.
      </p>
      <ol className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {START_STEPS.map((s, i) => (
          <li key={s.title} className="flex flex-col gap-1.5 rounded-xl p-4 ring-1 ring-slate-200">
            <span className="flex h-7 w-7 items-center justify-center rounded-full bg-blue-600 text-xs font-bold text-white">{i + 1}</span>
            <strong className="mt-1 text-sm text-slate-900">{s.title}</strong>
            <span className="text-xs leading-relaxed text-slate-500">{s.text}</span>
            <span className={`text-xs font-medium ${s.free ? "text-emerald-700" : "text-blue-600"}`}>{s.tag}</span>
          </li>
        ))}
      </ol>
      <div className="mt-5 flex flex-col gap-4 rounded-xl bg-slate-50 p-4 sm:flex-row sm:items-center sm:justify-between">
        <p className="max-w-xl text-sm leading-relaxed text-slate-600">
          기획서 분량에 따라 수십 분 걸릴 수 있어요. 1단계가 끝나면 남은 단계의 예상 비용이 각 버튼에 표시돼요.
        </p>
        <div className="flex shrink-0 flex-col items-stretch gap-1.5 sm:items-end">
          <Button size="lg" onClick={onRun}><Play className="h-4 w-4" />전체 한 번에 분석</Button>
          <button onClick={() => setAskHalf(true)} className="text-xs font-medium text-emerald-700 hover:underline">
            급하지 않으면 반값으로 (더 오래 걸려요)
          </button>
        </div>
      </div>
      <p className="mt-4 text-xs text-slate-500">
        단계를 하나씩 직접 돌리고 싶으면 왼쪽 메뉴의 각 탭에서 실행할 수 있어요. 창을 닫아도 서버에서 계속 진행돼요.
      </p>
      {askHalf && <HalfPriceDialog fullCost={null} time="단계마다 보통 수 분~1시간, 전체를 돌리면 길면 몇 시간"
        onConfirm={onRunHalf} onClose={() => setAskHalf(false)} />}
    </Card>
  );
}

export default function ProjectDashboard({ project, requirements, running, onRunAll, onRunAllHalf, fullCost, onOpenTab, onOpenResults, onOpenRequirement }) {
  const counts = project.counts ?? {};
  const byStep = project.usage?.by_step ?? {};
  const reqs = requirements?.requirements ?? [];
  const judged = reqs.filter((r) => r.status && r.status !== NOT_VERIFIED);
  const unjudged = reqs.length - judged.length;
  const activeStage = running ? project.progress?.stage : null;
  const failedStage = project.status === "error" ? project.progress?.stage : null;

  const steps = [
    { key: "extract", tab: "requirements", label: "요구사항 추출", done: counts.requirements > 0, value: counts.requirements ? `${counts.requirements}개` : "아직 안 함" },
    { key: "checklist", tab: "requirements", label: "체크리스트", done: counts.checklist > 0, value: counts.checklist ? `${counts.checklist}개` : "아직 안 함" },
    { key: "verify", tab: "results", label: "구현 여부 판정", done: counts.verifications > 0, value: counts.verifications ? `${judged.length} / ${reqs.length}개` : "아직 안 함" },
    { key: "tests", tab: "tests", label: "테스트 생성", done: counts.test_cases > 0, value: counts.test_cases ? `${counts.test_cases}개` : "아직 안 함" },
  ];

  const statusCounts = countBy(judged, (r) => r.status);

  // 화면별: 판정한 요구사항을 AI가 판정에 쓴 첫 화면으로 묶고, 문제가 많은 화면부터
  const screens = new Map();
  for (const r of judged) {
    const s = mainScreen(r) ?? { key: "(none)", name: "(화면 못 찾음)", route: "" };
    if (!screens.has(s.key)) screens.set(s.key, { ...s, items: [] });
    screens.get(s.key).items.push(r);
  }
  const problemsIn = (items) => items.filter((r) => PROBLEM_STATUSES.includes(r.status)).length;
  const screenRows = [...screens.values()]
    .map((s) => ({ ...s, counts: countBy(s.items, (r) => r.status), problems: problemsIn(s.items) }))
    .sort((a, b) => b.problems - a.problems || b.items.length - a.items.length)
    .slice(0, 8);

  const codeProblems = judged
    .filter((r) => r.status === "불일치" || r.status === "미구현 후보")
    .sort((a, b) => byRank(a.status, b.status) || a.id.localeCompare(b.id, "ko", { numeric: true }));
  const reviews = reqs.filter(isNeedsReview);
  const firstItems = [
    ...codeProblems.slice(0, 3).map((r) => ({ req: r, label: r.status, tone: VERIFICATION_STATUS_TONE[r.status], text: shortReason(r), onClick: () => onOpenResults({ reqId: r.id }) })),
    ...reviews.slice(0, 2).map((r) => ({ req: r, label: NEEDS_REVIEW, tone: "partial", text: r.uncertainty?.reason ?? "", onClick: () => onOpenRequirement(r.id) })),
  ];

  // 아직 아무것도 안 돌린 새 프로젝트: 시작하기 안내를 먼저 보여 주고, 진행 단계는 흐리게 둔다
  const showStart = !running && !counts.requirements && !counts.checklist && !counts.verifications && !counts.test_cases;

  return (
    <div className="mt-6 space-y-6">
      {showStart && <StartCard onRun={onRunAll} onRunHalf={onRunAllHalf} />}
      <Card className={`p-6 ${showStart ? "opacity-60" : ""}`}>
        <div className="flex items-center justify-between gap-4">
          <h2 className="text-base font-bold text-slate-900">진행 단계</h2>
          {!showStart && (
            <RunChoice label="전체 한 번에 분석" variant="secondary" size="sm" fullCost={fullCost} onRun={onRunAll}
              onRunHalf={onRunAllHalf} running={running} halfTime="단계마다 보통 수 분~1시간, 전체를 돌리면 길면 몇 시간" />
          )}
        </div>
        {running && batchStatusText(project?.progress) && (
          <p className="mt-3 rounded-xl bg-amber-50 px-4 py-2.5 text-sm text-amber-700 ring-1 ring-amber-200">⏳ {batchStatusText(project.progress)}</p>
        )}
        <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {steps.map((step, i) => (
            <StepCard
              key={step.key}
              index={i}
              label={step.label}
              value={step.value}
              cost={money(byStep[step.key]?.cost_usd)}
              done={step.done}
              active={activeStage === step.key}
              failed={failedStage === step.key}
              progress={project.progress}
              onClick={() => onOpenTab(step.tab)}
            />
          ))}
        </div>
        <p className="mt-3 text-xs text-slate-400">
          {showStart
            ? "분석을 시작하면 위 안내는 사라지고 여기에 단계별 진행이 보여요."
            : "단계를 누르면 그 탭으로 이동해요 · 비용은 그 단계에서 실제로 쓴 금액 (코드 요약·화면 고르기는 판정에 포함)"}
        </p>
      </Card>

      {!showStart && <Card className="p-6">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="flex items-center gap-1.5 text-base font-bold text-slate-900">
            구현 상태
            <VerdictHelp align="left" />
            {judged.length > 0 && <span className="ml-2 text-sm font-normal text-slate-400">판정한 {judged.length}개 기준</span>}
          </h2>
          {judged.length > 0 && <span className="text-xs text-slate-400">구간을 누르면 검증 결과가 그 상태로 걸러져 열려요</span>}
        </div>
        {judged.length > 0 ? (
          <>
            <div className="mt-4">
              <StatusBar counts={statusCounts} height="h-9" labels onSelect={(status) => onOpenResults({ status })} />
            </div>
            {unjudged > 0 && (
              <p className="mt-3 text-xs text-slate-400">
                아직 판정하지 않은 요구사항 {unjudged}개 ·{" "}
                <button onClick={() => onOpenTab("results")} className="font-medium text-blue-600 hover:underline">
                  검증 결과 탭에서 판정하기 →
                </button>
              </p>
            )}
          </>
        ) : (
          <p className="mt-2 text-sm text-slate-400">
            구현 여부 판정이 끝나면 구현 상태가 여기에 표시돼요.{" "}
            {counts.checklist > 0 && (
              <button onClick={() => onOpenTab("results")} className="font-medium text-blue-600 hover:underline">
                검증 결과 탭에서 판정하기 →
              </button>
            )}
          </p>
        )}
      </Card>}

      {(screenRows.length > 0 || firstItems.length > 0) && (
        <div className="grid gap-6 lg:grid-cols-5">
          {screenRows.length > 0 && (
            <Card className="p-6 lg:col-span-3">
              <h2 className="text-base font-bold text-slate-900">화면별 구현 현황</h2>
              <p className="mt-1 text-xs text-slate-400">문제가 많은 화면부터 · 행을 누르면 그 화면의 검증 결과로</p>
              <ul className="mt-3 divide-y divide-slate-100">
                {screenRows.map((s) => {
                  const first = [...s.items].sort((a, b) => byRank(a.status, b.status))[0];
                  return (
                    <li key={s.key}>
                      <button
                        onClick={() => onOpenResults({ reqId: first.id })}
                        className="grid w-full grid-cols-[minmax(0,2fr)_auto_minmax(0,3fr)] items-center gap-4 rounded-lg px-2 py-2.5 text-left transition-colors hover:bg-slate-50"
                      >
                        <span className="min-w-0">
                          <span className="block truncate text-sm font-semibold text-slate-800">{s.name}</span>
                          <span className="block truncate font-mono text-[11px] text-slate-400">{s.route || "(주소 없음)"}</span>
                        </span>
                        <span className="text-sm text-slate-600">{s.items.length}개</span>
                        <span className="min-w-0">
                          <StatusBar counts={s.counts} />
                          <span className="mt-1 block truncate text-[11px] text-slate-500">
                            {Object.keys(s.counts)
                              .sort(byRank)
                              .map((st) => `${st} ${s.counts[st]}`)
                              .join(" · ")}
                          </span>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </Card>
          )}

          {firstItems.length > 0 && (
            <Card className={`p-6 ${screenRows.length > 0 ? "lg:col-span-2" : "lg:col-span-5"}`}>
              <h2 className="text-base font-bold text-slate-900">먼저 확인할 항목</h2>
              <p className="mt-1 text-xs text-slate-400">코드 쪽 문제(불일치 · 미구현)와 기획서 쪽 문제(검토 필요)</p>
              <ul className="mt-4 space-y-2">
                {firstItems.map(({ req, label, tone, text, onClick }) => (
                  <li key={`${label}-${req.id}`}>
                    <button
                      onClick={onClick}
                      className={`flex w-full items-start gap-3 rounded-xl p-3 text-left transition-opacity hover:opacity-80 ${ITEM_BG[tone] ?? ITEM_BG.idle}`}
                    >
                      <span className="shrink-0">
                        <ResultTone tone={tone}>{label}</ResultTone>
                      </span>
                      <span className="min-w-0">
                        <span className="block text-sm font-semibold text-slate-800">
                          {req.feature}
                          <span className="ml-1.5 font-mono text-[11px] font-normal text-slate-400">{req.id}</span>
                        </span>
                        <span className="mt-0.5 line-clamp-2 text-xs text-slate-500">{text}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              <div className="mt-3 flex gap-4 text-xs">
                {codeProblems.length > 0 && (
                  <button onClick={() => onOpenResults({ status: codeProblems[0].status })} className="font-medium text-blue-600 hover:underline">
                    {codeProblems[0].status} {statusCounts[codeProblems[0].status]}개 모두 보기 <ArrowRight className="inline h-3 w-3" />
                  </button>
                )}
                {reviews.length > 0 && (
                  <button onClick={() => onOpenTab("requirements")} className="font-medium text-amber-700 hover:underline">
                    검토 필요 {reviews.length}개 모두 보기 <ArrowRight className="inline h-3 w-3" />
                  </button>
                )}
              </div>
            </Card>
          )}
        </div>
      )}
    </div>
  );
}
