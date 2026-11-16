import { useCallback, useEffect, useState } from "react";
import { getSpecVersions } from "../api/analysis";

// 기획서 버전 기록 + 올려 둔 수정본. 분석이 끝날 때마다 새로 읽는다.
export function useSpecVersions(projectId, status) {
  const [data, setData] = useState(null);
  const reload = useCallback(async () => {
    try { setData(await getSpecVersions(projectId)); } catch { /* 기록을 못 읽어도 화면은 그대로 쓴다 */ }
  }, [projectId]);
  useEffect(() => {
    if (status === "running") return;
    let off = false;
    getSpecVersions(projectId).then((d) => !off && setData(d)).catch(() => {});
    return () => { off = true; };
  }, [projectId, status]);
  return { data, reload, latest: data?.versions?.[0] ?? null };
}

// 마지막 수정본에서 요구사항마다 바뀐 종류 { id: "added" | "changed" }
export function specChangeOf(latest) {
  const out = {};
  for (const id of latest?.added ?? []) out[id] = "added";
  for (const id of latest?.changed ?? []) out[id] = "changed";
  return out;
}
export const SPEC_CHANGE_LABEL = { added: "새로 생김", changed: "바뀜" };
