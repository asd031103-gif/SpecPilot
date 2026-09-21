import { useCallback, useState } from "react";
import { analyzeSpec, compareCode, generateTests } from "../api/pipeline";

const STORAGE_PREFIX = "specpilot_pipeline_";

/**
 * Pipeline stages, in order:
 *  idle -> uploaded -> analyzing -> requirements_ready
 *       -> comparing -> compared
 *       -> generating_tests -> tests_ready
 */
const INITIAL_STATE = {
  stage: "idle",
  specFileName: null,
  codeFileName: null,
  requirements: [],
  comparisonResults: [],
  testCases: [],
};

function load(projectId) {
  try {
    const raw = localStorage.getItem(STORAGE_PREFIX + projectId);
    if (!raw) return INITIAL_STATE;
    return { ...INITIAL_STATE, ...JSON.parse(raw) };
  } catch {
    return INITIAL_STATE;
  }
}

function save(projectId, state) {
  localStorage.setItem(STORAGE_PREFIX + projectId, JSON.stringify(state));
}

export function useProjectPipeline(projectId) {
  const [loadedProjectId, setLoadedProjectId] = useState(projectId);
  const [state, setState] = useState(() => load(projectId));

  // Reset local state when navigating to a different project, following React's
  // guidance to adjust state during render instead of in an effect.
  if (projectId !== loadedProjectId) {
    setLoadedProjectId(projectId);
    setState(load(projectId));
  }

  const update = useCallback(
    (partial) => {
      setState((prev) => {
        const next =
          typeof partial === "function" ? partial(prev) : { ...prev, ...partial };
        save(projectId, next);
        return next;
      });
    },
    [projectId]
  );

  const uploadFiles = useCallback(
    ({ specFileName, codeFileName }) => {
      update({ stage: "uploaded", specFileName, codeFileName });
    },
    [update]
  );

  const runSpecAnalysis = useCallback(async () => {
    update({ stage: "analyzing" });
    const requirements = await analyzeSpec({
      projectId,
      specFileName: state.specFileName,
    });
    update({ stage: "requirements_ready", requirements });
  }, [projectId, state.specFileName, update]);

  const toggleRequirementConfirmed = useCallback(
    (id) => {
      update((prev) => ({
        ...prev,
        requirements: prev.requirements.map((r) =>
          r.id === id ? { ...r, confirmed: !r.confirmed } : r
        ),
      }));
    },
    [update]
  );

  const editRequirementText = useCallback(
    (id, text) => {
      update((prev) => ({
        ...prev,
        requirements: prev.requirements.map((r) =>
          r.id === id ? { ...r, text } : r
        ),
      }));
    },
    [update]
  );

  const runCodeComparison = useCallback(async () => {
    update({ stage: "comparing" });
    const comparisonResults = await compareCode({
      projectId,
      requirements: state.requirements,
      codeFileName: state.codeFileName,
    });
    update({ stage: "compared", comparisonResults });
  }, [projectId, state.requirements, state.codeFileName, update]);

  const runTestGeneration = useCallback(async () => {
    update({ stage: "generating_tests" });
    const testCases = await generateTests({
      projectId,
      comparisonResults: state.comparisonResults,
    });
    update({ stage: "tests_ready", testCases });
  }, [projectId, state.comparisonResults, update]);

  const resetPipeline = useCallback(() => {
    update({ ...INITIAL_STATE });
  }, [update]);

  return {
    ...state,
    uploadFiles,
    runSpecAnalysis,
    toggleRequirementConfirmed,
    editRequirementText,
    runCodeComparison,
    resetPipeline,
    runTestGeneration,
  };
}
