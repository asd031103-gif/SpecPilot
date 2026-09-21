import { useCallback, useEffect, useRef, useState } from "react";
import {
  getProject,
  getRequirements,
  getTestCases,
  runProject as runProjectApi,
} from "../api/analysis";

const ACTIVE_STATUSES = new Set(["running"]);
const POLL_INTERVAL_MS = 1500;

export function useAnalysisProject(projectId) {
  const [project, setProject] = useState(null);
  const [requirements, setRequirements] = useState(null);
  const [testCases, setTestCases] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const loadedResultsRef = useRef(false);
  const timerRef = useRef(null);
  const cancelledRef = useRef(false);
  const pollRef = useRef(() => {});

  const loadResults = useCallback(async () => {
    if (loadedResultsRef.current) return;
    loadedResultsRef.current = true;
    const [reqs, tests] = await Promise.all([
      getRequirements(projectId),
      getTestCases(projectId),
    ]);
    setRequirements(reqs);
    setTestCases(tests);
  }, [projectId]);

  const poll = useCallback(async () => {
    try {
      const data = await getProject(projectId);
      if (cancelledRef.current) return;
      setProject(data);
      setLoading(false);

      if (data.status === "done") {
        await loadResults();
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

  const runPipeline = useCallback(async () => {
    setError("");
    loadedResultsRef.current = false;
    setRequirements(null);
    setTestCases(null);
    try {
      await runProjectApi(projectId);
      clearTimeout(timerRef.current);
      pollRef.current();
    } catch (err) {
      setError(err.message);
    }
  }, [projectId]);

  return { project, requirements, testCases, loading, error, runPipeline, setProject };
}
