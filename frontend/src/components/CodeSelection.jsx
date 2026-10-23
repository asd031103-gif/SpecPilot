import { useState } from "react";
import { AlertTriangle, ArrowRight, ChevronDown, Search } from "lucide-react";
import SourceView from "./SourceView";
import { SERVER_ROLES, roleLabel } from "../data/codemap";

// 함께 본 코드를 한 줄 요약용 묶음으로 센다
function contextCounts(context) {
  const counts = { 서버: 0, 설정: 0, CSS: 0, 의존: 0 };
  for (const c of context) {
    if (c.role === "style" || c.reason === "style") counts.CSS += 1;
    else if (c.role === "config") counts.설정 += 1;
    else if (SERVER_ROLES.has(c.role)) counts.서버 += 1;
    else counts.의존 += 1;
  }
  return Object.entries(counts).filter(([, n]) => n > 0);
}

function Reason({ text }) {
  if (!text) return null;
  return <p className="mt-0.5 line-clamp-2 pl-3 text-xs text-slate-500">└ {text}</p>;
}

function ChosenCode({ projectId, item }) {
  const [open, setOpen] = useState(false);
  const canOpen = item.start_line != null;
  return (
    <li>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <span className="text-sm font-medium text-slate-700">{item.name}</span>
          <span className="ml-2 font-mono text-[11px] text-slate-400">
            {item.file}
            {canOpen && `:${item.start_line}-${item.end_line}`}
          </span>
        </div>
        {canOpen && (
          <button
            onClick={() => setOpen((v) => !v)}
            className="shrink-0 rounded-md px-2 py-0.5 text-xs font-medium text-blue-600 transition-colors hover:bg-blue-50"
          >
            {open ? "코드 닫기" : "코드"}
          </button>
        )}
      </div>
      <Reason text={item.reason} />
      {open && (
        <div className="-mx-3 mt-2">
          <SourceView projectId={projectId} node={item} />
        </div>
      )}
    </li>
  );
}

// 검증 결과 탭: 판정할 때 AI가 고른 화면·코드와 그 이유 (RunResult.code_selection)
export default function CodeSelection({ projectId, selection, onOpenScreen }) {
  const [expanded, setExpanded] = useState(false);
  if (!selection) return null;   // 예전 방식으로 분석했거나 아직 판정하지 않은 요구사항

  if (!selection.found_screen) {
    return (
      <p className="flex items-start gap-2 rounded-xl bg-amber-50 px-3 py-2.5 text-xs text-amber-800 ring-1 ring-inset ring-amber-600/15">
        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
        이 요구사항에 맞는 화면을 찾지 못해 판정하지 않았어요. 그래서 '확인필요'로 남았어요.
      </p>
    );
  }

  const [main] = selection.screens;
  const counts = contextCounts(selection.context);

  return (
    <div className="rounded-xl bg-slate-50 ring-1 ring-inset ring-slate-100">
      <button
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center gap-2 px-3 py-2.5 text-left text-xs text-slate-600"
      >
        <Search className="h-3.5 w-3.5 shrink-0 text-blue-600" />
        <span className="min-w-0 flex-1 truncate">
          <span className="font-semibold text-slate-800">
            {main.routes[0] ? `${main.routes[0]} · ` : ""}
            {main.name}
          </span>
          {selection.screens.length > 1 && <span className="text-slate-400"> 외 {selection.screens.length - 1}</span>}
          {selection.components.length > 0 && (
            <>
              <span className="mx-1.5 text-slate-300">›</span>
              {selection.components.map((c) => c.name).join(", ")}
            </>
          )}
          {counts.length > 0 && (
            <>
              <span className="mx-1.5 text-slate-300">›</span>
              <span className="text-slate-400">{counts.map(([k, n]) => `${k} ${n}`).join(" · ")}</span>
            </>
          )}
        </span>
        <span className="flex shrink-0 items-center gap-0.5 font-medium text-slate-500">
          {expanded ? "접기" : "자세히"}
          <ChevronDown className={`h-3.5 w-3.5 transition-transform duration-200 ${expanded ? "rotate-180" : ""}`} />
        </span>
      </button>

      {expanded && (
        <div className="animate-fade-in space-y-4 border-t border-slate-100 px-3 pb-3 pt-3">
          <section>
            <h5 className="mb-1.5 text-xs font-semibold text-slate-500">AI가 고른 화면</h5>
            <ul className="space-y-2">
              {selection.screens.map((s) => (
                <li key={s.id}>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {s.routes.map((r) => (
                      <span key={r} className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] text-white">
                        {r}
                      </span>
                    ))}
                    <span className="text-sm font-medium text-slate-700">{s.name}</span>
                    <span className="font-mono text-[11px] text-slate-400">{s.file}</span>
                  </div>
                  <Reason text={s.reason} />
                </li>
              ))}
            </ul>
          </section>

          {selection.components.length > 0 && (
            <section>
              <h5 className="mb-1.5 text-xs font-semibold text-slate-500">AI가 고른 코드</h5>
              <ul className="space-y-2">
                {selection.components.map((c) => (
                  <ChosenCode key={c.id} projectId={projectId} item={c} />
                ))}
              </ul>
            </section>
          )}

          {selection.context.length > 0 && (
            <section>
              <h5 className="mb-1.5 text-xs font-semibold text-slate-500">
                함께 본 코드 {selection.context.length}개
                {selection.context_tokens > 0 && (
                  <span className="font-normal text-slate-400"> · 판정에 보낸 코드 약 {selection.context_tokens.toLocaleString()}토큰</span>
                )}
              </h5>
              <div className="flex flex-wrap gap-1.5">
                {selection.context.map((c) => (
                  <span
                    key={c.id}
                    title={c.file}
                    className="rounded-md bg-white px-2 py-0.5 text-[11px] text-slate-600 ring-1 ring-inset ring-slate-200"
                  >
                    <span className="text-slate-400">{roleLabel(c.role) || "코드"}</span> {c.name}
                  </span>
                ))}
              </div>
            </section>
          )}

          {onOpenScreen && (
            <button
              onClick={() => onOpenScreen(main.id)}
              className="flex items-center gap-1 text-xs font-semibold text-blue-600 transition-colors hover:text-blue-500"
            >
              코드 분석 탭에서 이 화면 보기 <ArrowRight className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      )}
    </div>
  );
}
