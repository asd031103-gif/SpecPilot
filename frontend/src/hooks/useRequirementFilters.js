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

// 문제가 큰 판정부터 위로
const STATUS_ORDER = ["불일치", "미구현 후보", "부분구현", "확인필요", "구현", "미판정"];
export const statusRank = (status) => {
  const index = STATUS_ORDER.indexOf(status);
  return index === -1 ? STATUS_ORDER.length : index;
};

const TONE_DOT = {
  done: "bg-emerald-500",
  partial: "bg-amber-400",
  missing: "bg-rose-500",
  idle: "bg-slate-300",
};
export const statusDot = (status) => TONE_DOT[VERIFICATION_STATUS_TONE[status]] ?? TONE_DOT.idle;

export const GROUP_OPTIONS = [
  { key: "source", label: "출처별" },
  { key: "type", label: "유형별" },
  { key: "none", label: "묶지 않기" },
];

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

export function useRequirementFilters(requirements) {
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

  const statusCounts = useMemo(() => countBy(requirements, (r) => r.status), [requirements]);
  const typeCounts = useMemo(
    () => countBy(requirements, (r) => r.requirement_type),
    [requirements]
  );

  const groups = useMemo(() => {
    const q = appliedQuery.trim().toLowerCase();
    const filtered = requirements
      .filter((r) => status === "all" || r.status === status)
      .filter((r) => type === "all" || r.requirement_type === type)
      .filter(
        (r) =>
          !q ||
          [r.id, r.feature, r.original_text, r.translated_text].some((text) =>
            text?.toLowerCase().includes(q)
          )
      )
      .sort((a, b) => statusRank(a.status) - statusRank(b.status) || collator.compare(a.id, b.id));

    if (groupBy === "none") return [{ key: "all", label: null, items: filtered }];

    const keyOf =
      groupBy === "source"
        ? (r) => r.source_location || "위치 미상"
        : (r) => TYPE_LABEL[r.requirement_type] ?? "기타";
    const byKey = new Map();
    for (const r of filtered) {
      const key = keyOf(r);
      if (!byKey.has(key)) byKey.set(key, []);
      byKey.get(key).push(r);
    }
    return [...byKey.entries()]
      .sort(([a], [b]) => collator.compare(a, b))
      .map(([key, items]) => ({ key, label: key, items }));
  }, [requirements, status, type, groupBy, appliedQuery]);

  return {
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
