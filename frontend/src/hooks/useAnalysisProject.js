import { useCallback, useEffect, useRef, useState } from "react";
import {
  ALL_STAGES,
  getProject,
  getRequirements,
  getTestCases,
  runProject as runProjectApi,
} from "../api/analysis";

const ACTIVE_STATUSES = new Set(["running"]);
const POLL_INTERVAL_MS = 1500;

// 서버는 단계가 끝날 때마다 결과를 저장하고 project.counts 로 몇 개씩 있는지 알려 준다.
// counts 가 바뀌면 (= 어떤 단계가 끝나면) 요구사항·테스트 케이스를 다시 불러와, 전체가 끝나기 전에도 탭이 채워진다.
const countsKey = (project) => JSON.stringify(project?.counts ?? {});

export function useAnalysisProject(projectId) {
  const [project, setProject] = useState(null);
  const [requirements, setRequirements] = useState(null);
  const [testCases, setTestCases] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const loadedKeyRef = useRef(null);
  const timerRef = useRef(null);
  const cancelledRef = useRef(false);
  const pollRef = useRef(() => {});

  const loadResults = useCallback(async (key) => {
    if (loadedKeyRef.current === key) return;
    loadedKeyRef.current = key;
    const [reqs, tests] = await Promise.all([
      getRequirements(projectId),
      getTestCases(projectId),
    ]);
    if (cancelledRef.current) return;
    setRequirements(reqs);
    setTestCases(tests);
  }, [projectId]);

  const poll = useCallback(async () => {
    try {
      const data = await getProject(projectId);
      if (cancelledRef.current) return;
      setProject(data);
      setLoading(false);

      if (data.counts?.requirements > 0) {
        await loadResults(countsKey(data));
      }
      if (ACTIVE_STATUSES.has(data.status)) {
        timerRef.current = setTimeout(() => pollRef.current(), POLL_INTERVAL_MS);
      }
    } catch (err) {
      if (!cancelledRef.current) {
        setError(err.message);
        setLoading(false);
      }
    }
  }, [projectId, loadResults]);

  useEffect(() => {
    pollRef.current = poll;
  }, [poll]);

  useEffect(() => {
    cancelledRef.current = false;
    pollRef.current();
    return () => {
      cancelledRef.current = true;
      clearTimeout(timerRef.current);
    };
  }, [poll]);

  // 단계 일부만 돌린다 (탭마다 버튼). 이미 있는 결과는 새 결과가 저장될 때까지 그대로 보여 준다.
  const runStages = useCallback(async (stages) => {
    setError("");
    try {
      await runProjectApi(projectId, stages);
      clearTimeout(timerRef.current);
      pollRef.current();
    } catch (err) {
      // 앞 단계가 없을 때 같은 실행 거절은 화면 전체를 막지 않도록 alert 로만 알린다
      window.alert(err.message);
    }
  }, [projectId]);

  const runPipeline = useCallback(() => runStages(ALL_STAGES), [runStages]);

  return { project, requirements, testCases, loading, error, runStages, runPipeline, setProject };
}
