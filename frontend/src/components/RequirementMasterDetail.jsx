import { useRef, useState } from "react";
import { CompactFilterBar, GroupedRequirementList } from "./RequirementFilters";

// 요구사항 분석 · 검증 결과 탭이 함께 쓰는 "왼쪽 짧은 목록 + 오른쪽 상세" 틀.
// filters: useRequirementFilters 결과. 목록 점 색은 filters.view 로 정한다.
// renderDetail(req): 고른 요구사항의 상세. rowBadge(req): 줄 끝에 붙일 작은 표시 (없으면 생략).
export default function RequirementMasterDetail({ filters, renderDetail, rowBadge, footer, initialId = null }) {
  const { view } = filters;
  const flat = filters.groups.flatMap((g) => g.items);
  const [selectedId, setSelectedId] = useState(initialId);
  const current = flat.find((r) => r.id === selectedId) ?? flat[0] ?? null;

  const listRef = useRef(null);
  const select = (id) => {
    setSelectedId(id);
    listRef.current?.querySelector(`[data-req-id="${CSS.escape(id)}"]`)?.scrollIntoView({ block: "nearest" });
  };
  const onKeyDown = (e) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const index = flat.findIndex((r) => r.id === current?.id);
    const next = flat[index + (e.key === "ArrowDown" ? 1 : -1)];
    if (next) select(next.id);
  };

  return (
    <div className="flex flex-col overflow-hidden rounded-2xl bg-white shadow-sm shadow-slate-900/[0.03] ring-1 ring-slate-900/[0.06] lg:flex-row">
      <div className="flex shrink-0 flex-col border-b border-slate-100 lg:w-80 lg:border-b-0 lg:border-r">
        <div className="border-b border-slate-100 p-4">
          <CompactFilterBar filters={filters} />
        </div>
        <div
          ref={listRef}
          tabIndex={0}
          onKeyDown={onKeyDown}
          className="max-h-[28rem] overflow-y-auto p-2 outline-none lg:max-h-[calc(100vh-14rem)]"
        >
          <GroupedRequirementList
            filters={filters}
            compact
            listClassName="space-y-0.5"
            renderItem={(req) => {
              const active = req.id === current?.id;
              const badge = rowBadge?.(req);
              return (
                <li key={req.id}>
                  <button
                    data-req-id={req.id}
                    onClick={() => select(req.id)}
                    className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm transition-colors ${
                      active ? "bg-blue-50 text-blue-900" : "text-slate-700 hover:bg-slate-50"
                    }`}
                  >
                    <span className={`h-2 w-2 shrink-0 rounded-full ${view.dot(view.statusOf(req))}`} />
                    <span
                      className={`w-24 shrink-0 truncate font-mono text-[11px] ${active ? "text-blue-500" : "text-slate-400"}`}
                    >
                      {req.id}
                    </span>
                    <span className={`min-w-0 flex-1 truncate ${active ? "font-semibold" : ""}`}>{req.feature}</span>
                    {badge && (
                      <span className="shrink-0 rounded px-1.5 text-[10px] text-slate-400 ring-1 ring-slate-200">
                        {badge}
                      </span>
                    )}
                  </button>
                </li>
              );
            }}
          />
        </div>
        <div className="flex items-center justify-between gap-2 border-t border-slate-100 px-4 py-2.5 text-[11px] text-slate-400">
          <span>↑↓ 키로 이동</span>
          {footer}
        </div>
      </div>

      <div className="min-w-0 flex-1 p-6 lg:max-h-[calc(100vh-6rem)] lg:overflow-y-auto">
        {current ? (
          <div key={current.id} className="animate-fade-in">
            {renderDetail(current)}
          </div>
        ) : (
          <div className="flex min-h-64 items-center justify-center text-sm text-slate-400">
            조건에 맞는 요구사항이 없어요.
          </div>
        )}
      </div>
    </div>
  );
}
