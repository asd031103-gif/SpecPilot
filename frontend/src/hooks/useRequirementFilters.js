import { useEffect, useMemo, useState } from "react";
import { VERIFICATION_STATUS_TONE } from "../data/mockData";

// Python schemas.RequirementType
export const TYPE_LABEL = {
  functional: "기능",
  ui: "화면",
  business_rule: "업무규칙",
  exception: "예외",
  non_functional: "비기능",
};

const TONE_DOT = {
  done: "bg-emerald-500",
  partial: "bg-amber-400",
  missing: "bg-rose-500",
  idle: "bg-slate-300",
};

const rankIn = (order) => (status) => {
  const index = order.indexOf(status);
  return index === -1 ? order.length : index;
};

const GROUP_SOURCE = { key: "source", label: "출처별" };
const GROUP_TYPE = { key: "type", label: "유형별" };
const GROUP_SCREEN = { key: "screen", label: "화면별" };
const GROUP_NONE = { key: "none", label: "묶지 않기" };

// 판정 때 AI가 고른 화면 (RunResult.code_selection). 첫 화면이 가장 관련 높은 화면이다.
const NO_SCREEN = "(화면 못 찾음)";
const NOT_SELECTED = "판정 전";
function screenOf(r) {
  const selection = r.code_selection;
  if (!selection) return NOT_SELECTED;
  const [main] = selection.screens;
  if (!main) return NO_SCREEN;
  return main.routes[0] ? `${main.routes[0]} · ${main.name}` : main.name;
}

// 목록을 어떤 "상태" 로 거르고 정렬할지. 탭마다 보는 관점이 다르다.
// - 검증 결과: 코드와 비교한 판정. 문제가 큰 판정부터 위로
export const VERIFICATION_VIEW = {
  groupOptions: [GROUP_SOURCE, GROUP_SCREEN, GROUP_TYPE, GROUP_NONE],
  statusOf: (r) => r.status,
  rank: rankIn(["불일치", "미구현 후보", "부분구현", "확인필요", "구현", "미판정"]),
  dot: (status) => TONE_DOT[VERIFICATION_STATUS_TONE[status]] ?? TONE_DOT.idle,
};

// - 요구사항 분석: 추출 단계에서 원문만으로 확정할 수 없다고 표시한 것(uncertainty)을 위로
export const NEEDS_REVIEW = "검토 필요";
export const isNeedsReview = (r) => r.uncertainty?.status === "NEEDS_REVIEW";
export const EXTRACTION_VIEW = {
  groupOptions: [GROUP_SOURCE, GROUP_TYPE, GROUP_NONE],
  statusOf: (r) => (isNeedsReview(r) ? NEEDS_REVIEW : "확정"),
  rank: rankIn([NEEDS_REVIEW, "확정"]),
  dot: (status) => (status === NEEDS_REVIEW ? TONE_DOT.partial : TONE_DOT.done),
};


// "slide 3" 이 "slide 14" 보다 앞에 오도록 숫자를 숫자로 비교
const collator = new Intl.Collator("ko", { numeric: true });

export function countBy(items, keyOf) {
  const counts = {};
  for (const item of items) {
    const key = keyOf(item);
    counts[key] = (counts[key] ?? 0) + 1;
  }
  return counts;
}

const SEARCH_DELAY_MS = 250;

export function useRequirementFilters(requirements, view = VERIFICATION_VIEW) {
  const [status, setStatus] = useState("all");
  const [type, setType] = useState("all");
  const [groupBy, setGroupBy] = useState("source");
  const [query, setQuery] = useState("");
  // 타자를 칠 때마다 목록이 바뀌지 않도록, 입력이 잠깐 멈췄을 때만 검색에 반영한다
  const [appliedQuery, setAppliedQuery] = useState("");
  useEffect(() => {
    const id = setTimeout(() => setAppliedQuery(query), SEARCH_DELAY_MS);
    return () => clearTimeout(id);
  }, [query]);

  const statusCounts = useMemo(() => countBy(requirements, view.statusOf), [requirements, view]);
  const typeCounts = useMemo(
    () => countBy(requirements, (r) => r.requirement_type),
    [requirements]
  );

  const groups = useMemo(() => {
    const q = appliedQuery.trim().toLowerCase();
    const filtered = requirements
      .filter((r) => status === "all" || view.statusOf(r) === status)
      .filter((r) => type === "all" || r.requirement_type === type)
      .filter(
        (r) =>
          !q ||
          [r.id, r.feature, r.original_text, r.translated_text].some((text) =>
            text?.toLowerCase().includes(q)
          )
      )
      .sort(
        (a, b) =>
          view.rank(view.statusOf(a)) - view.rank(view.statusOf(b)) || collator.compare(a.id, b.id)
      );

    if (groupBy === "none") return [{ key: "all", label: null, items: filtered }];

    const keyOf = {
      source: (r) => r.source_location || "위치 미상",
      type: (r) => TYPE_LABEL[r.requirement_type] ?? "기타",
      screen: screenOf,
    }[groupBy];
    const byKey = new Map();
    for (const r of filtered) {
      const key = keyOf(r);
      if (!byKey.has(key)) byKey.set(key, []);
      byKey.get(key).push(r);
    }
    const pinned = { [NO_SCREEN]: -1, [NOT_SELECTED]: 1 };
    return [...byKey.entries()]
      .sort(([a], [b]) => (pinned[a] ?? 0) - (pinned[b] ?? 0) || collator.compare(a, b))
      .map(([key, items]) => ({ key, label: key, items }));
  }, [requirements, view, status, type, groupBy, appliedQuery]);

  return {
    view,
    total: requirements.length,
    shown: groups.reduce((sum, g) => sum + g.items.length, 0),
    status,
    setStatus,
    type,
    setType,
    groupBy,
    setGroupBy,
    query,
    setQuery,
    statusCounts,
    typeCounts,
    groups,
  };
}
