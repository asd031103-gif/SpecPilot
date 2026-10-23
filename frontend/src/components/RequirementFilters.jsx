import { useRef, useState } from "react";
import { Check, ChevronDown, Search } from "lucide-react";
import { GROUP_OPTIONS, TYPE_LABEL, countBy } from "../hooks/useRequirementFilters";

function Chip({ active, onClick, label, count, dot }) {
  return (
    <button
      onClick={onClick}
      className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium ring-1 ring-inset transition-all duration-200 ${
        active
          ? "bg-slate-900 text-white ring-slate-900"
          : "bg-white text-slate-600 ring-slate-200 hover:ring-slate-300"
      }`}
    >
      {dot && <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />}
      {label}
      <span className={active ? "text-white/60" : "text-slate-400"}>{count}</span>
    </button>
  );
}

// 브라우저 기본 <select> 대신 쓰는 드롭다운. 프로젝트 목록의 정렬 메뉴와 같은 모양이다.
function Dropdown({ value, options, onChange }) {
  const [open, setOpen] = useState(false);
  const current = options.find((o) => o.value === value) ?? options[0];

  return (
    <div className="relative">
      <button
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-600 transition-colors hover:border-slate-300 hover:bg-slate-50 sm:w-auto"
      >
        <span className="whitespace-nowrap">{current.label}</span>
        <ChevronDown
          className={`h-3.5 w-3.5 text-slate-400 transition-transform duration-300 ${open ? "rotate-180" : ""}`}
        />
      </button>

      {open && (
        <>
          <button
            aria-hidden="true"
            tabIndex={-1}
            onClick={() => setOpen(false)}
            className="fixed inset-0 z-10 cursor-default"
          />
          <div className="absolute right-0 z-20 mt-2 w-44 origin-top-right animate-modal-in overflow-hidden rounded-xl bg-white p-1 shadow-xl shadow-slate-900/10 ring-1 ring-slate-900/5">
            {options.map((opt) => (
              <button
                key={opt.value}
                onClick={() => {
                  onChange(opt.value);
                  setOpen(false);
                }}
                className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-sm transition-colors ${
                  opt.value === value
                    ? "bg-blue-50 font-medium text-blue-700"
                    : "text-slate-600 hover:bg-slate-50"
                }`}
              >
                <span>
                  {opt.label}
                  {opt.count !== undefined && (
                    <span className="ml-1.5 text-xs text-slate-400">{opt.count}</span>
                  )}
                </span>
                {opt.value === value && <Check className="h-3.5 w-3.5" />}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

export function RequirementFilterBar({ filters }) {
  // 입력창에는 치는 그대로 보여 주고, 검색에는 한글 조합이 끝난 글자만 넘긴다 ("빔" 같은 중간 글자 제외)
  const [text, setText] = useState(filters.query);
  const composing = useRef(false);
  const { view } = filters;
  const statuses = Object.keys(filters.statusCounts).sort((a, b) => view.rank(a) - view.rank(b));
  const types = Object.keys(filters.typeCounts).filter((t) => TYPE_LABEL[t]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <Chip
          active={filters.status === "all"}
          onClick={() => filters.setStatus("all")}
          label="전체"
          count={filters.total}
        />
        {statuses.map((s) => (
          <Chip
            key={s}
            active={filters.status === s}
            onClick={() => filters.setStatus(filters.status === s ? "all" : s)}
            label={s}
            count={filters.statusCounts[s]}
            dot={view.dot(s)}
          />
        ))}
      </div>

      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              if (!composing.current) filters.setQuery(e.target.value);
            }}
            onCompositionStart={() => {
              composing.current = true;
            }}
            onCompositionEnd={(e) => {
              composing.current = false;
              filters.setQuery(e.currentTarget.value);
            }}
            placeholder="ID, 기능 이름, 원문으로 검색"
            className="w-full rounded-xl border border-slate-200 bg-white py-2 pl-10 pr-3 text-sm outline-none transition-all duration-200 hover:border-slate-300 focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10"
          />
        </div>

        <Dropdown
          value={filters.type}
          onChange={filters.setType}
          options={[
            { value: "all", label: "모든 유형", count: filters.total },
            ...types.map((t) => ({ value: t, label: TYPE_LABEL[t], count: filters.typeCounts[t] })),
          ]}
        />

        <div className="flex rounded-xl bg-slate-100 p-1">
          {GROUP_OPTIONS.map((opt) => (
            <button
              key={opt.key}
              onClick={() => filters.setGroupBy(opt.key)}
              className={`flex-1 whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-medium transition-all duration-200 ${
                filters.groupBy === opt.key
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-500 hover:text-slate-700"
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* 줄이 생겼다 없어지며 아래 목록이 튀지 않도록 자리는 항상 잡아 둔다 */}
      <p className={`h-4 text-xs text-slate-400 ${filters.shown === filters.total ? "invisible" : ""}`}>
        전체 {filters.total}개 중 <span className="font-semibold text-slate-600">{filters.shown}개</span> 표시
      </p>
    </div>
  );
}

function StatusMiniBar({ items, view }) {
  const counts = countBy(items, view.statusOf);
  const statuses = Object.keys(counts).sort((a, b) => view.rank(a) - view.rank(b));
  return (
    <span className="ml-auto flex h-1.5 w-20 shrink-0 overflow-hidden rounded-full bg-slate-100 sm:w-28">
      {statuses.map((s) => (
        <span
          key={s}
          title={`${s} ${counts[s]}개`}
          className={view.dot(s)}
          style={{ width: `${(counts[s] / items.length) * 100}%` }}
        />
      ))}
    </span>
  );
}

// 묶음마다 접고 펼 수 있는 목록. renderItem 은 <li key=...> 를 돌려준다.
export function GroupedRequirementList({ filters, renderItem, listClassName = "space-y-2" }) {
  const { groups, view } = filters;
  const [collapsed, setCollapsed] = useState({});

  if (groups.every((g) => g.items.length === 0)) {
    return (
      <div className="flex min-h-64 items-center justify-center text-sm text-slate-400">
        조건에 맞는 요구사항이 없어요.
      </div>
    );
  }

  return (
    <div className="min-h-64 space-y-3">
      {groups.map((group) => {
        if (!group.label) {
          return (
            <ul key={group.key} className={listClassName}>
              {group.items.map(renderItem)}
            </ul>
          );
        }
        const open = !collapsed[group.key];
        return (
          <section key={group.key} className="rounded-xl ring-1 ring-slate-100">
            <button
              onClick={() => setCollapsed((prev) => ({ ...prev, [group.key]: open }))}
              className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left transition-colors hover:bg-slate-50"
            >
              <ChevronDown
                className={`h-4 w-4 shrink-0 text-slate-400 transition-transform duration-200 ${
                  open ? "" : "-rotate-90"
                }`}
              />
              <span className="truncate text-sm font-semibold text-slate-800">{group.label}</span>
              <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-500">
                {group.items.length}
              </span>
              <StatusMiniBar items={group.items} view={view} />
            </button>
            {open && (
              <ul className={`animate-fade-in px-3 pb-3 ${listClassName}`}>
                {group.items.map(renderItem)}
              </ul>
            )}
          </section>
        );
      })}
    </div>
  );
}
