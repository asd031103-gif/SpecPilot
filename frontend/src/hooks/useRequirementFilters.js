import { useEffect, useMemo, useState } from "react";
import { VERIFICATION_STATUS_TONE } from "../data/mockData";
import { buildAreas, specScreenOf } from "../utils/requirementArea";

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

// "화면별" 묶음: 기획서에 적힌 화면 이름 (공지사항 목록, 로그인(이메일) …). 코드 주소는 상세의 "자세히" 에서 본다
const NO_SCREEN = "(화면 이름 없음)";
const screenOf = (r) => specScreenOf(r) || NO_SCREEN;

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

// initial: 처음 거르기·묶음 (예: 대시보드에서 "불일치" 를 눌러 들어올 때 { status: "불일치" })
//          withAreas: true 면 영역(로그인·공지사항 …) 칩으로 거를 수 있다 (검증 결과 탭)
export function useRequirementFilters(requirements, view = VERIFICATION_VIEW, initial = {}) {
  const [status, setStatus] = useState(initial.status ?? "all");
  const [area, setArea] = useState("all");
  const [type, setType] = useState("all");
  const [groupBy, setGroupBy] = useState(initial.groupBy ?? "source");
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
  const areas = useMemo(
    () => (initial.withAreas ? buildAreas(requirements) : buildAreas([])),
    [requirements, initial.withAreas]
  );
  const areaCounts = useMemo(() => {
    const counts = countBy(requirements, areas.keyOf);
    delete counts[""];
    return counts;
  }, [requirements, areas]);
  // 요구사항의 영역 이름 (없으면 "")
  const areaOf = (r) => areas.labels[areas.keyOf(r)] ?? "";

  const groups = useMemo(() => {
    const q = appliedQuery.trim().toLowerCase();
    const filtered = requirements
      .filter((r) => status === "all" || view.statusOf(r) === status)
      .filter((r) => type === "all" || r.requirement_type === type)
      .filter((r) => area === "all" || areas.keyOf(r) === area)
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
    const pinned = { [NO_SCREEN]: 1 };
    // 화면별은 기획서 순서(그 화면의 가장 앞 요구사항 ID)로, 나머지는 이름순
    const firstId = (items) => items.map((r) => r.id).sort(collator.compare)[0];
    const order = groupBy === "screen" ? ([, a], [, b]) => collator.compare(firstId(a), firstId(b)) : ([a], [b]) => collator.compare(a, b);
    return [...byKey.entries()]
      .sort((x, y) => (pinned[x[0]] ?? 0) - (pinned[y[0]] ?? 0) || order(x, y))
      .map(([key, items]) => ({ key, label: key, items }));
  }, [requirements, view, status, type, area, areas, groupBy, appliedQuery]);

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
    area,
    setArea,
    areaNames: areas.labels,
    areaCounts,
    areaOf,
    groups,
  };
}
