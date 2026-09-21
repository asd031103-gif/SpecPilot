import { Check } from "lucide-react";

const STEPS = [
  { key: "prep", label: "준비" },
  { key: "checklist", label: "요구사항 체크리스트" },
  { key: "compare", label: "코드 비교 검증" },
  { key: "tests", label: "테스트 사양" },
];

const STAGE_TO_STEP_INDEX = {
  idle: 0,
  uploaded: 0,
  analyzing: 0,
  requirements_ready: 1,
  comparing: 1,
  compared: 2,
  generating_tests: 2,
  tests_ready: 3,
};

export default function PipelineStepper({ stage }) {
  const currentIndex = STAGE_TO_STEP_INDEX[stage] ?? 0;

  return (
    <div className="flex items-center">
      {STEPS.map((step, index) => {
        const done = index < currentIndex;
        const active = index === currentIndex;
        return (
          <div key={step.key} className="flex items-center">
            <div className="flex flex-col items-center gap-1.5">
              <span
                className={`flex h-6 w-6 items-center justify-center rounded-full text-xs font-medium ${
                  done
                    ? "bg-blue-600 text-white"
                    : active
                    ? "border-2 border-blue-600 text-blue-600"
                    : "border border-slate-200 text-slate-400"
                }`}
              >
                {done ? <Check className="h-3.5 w-3.5" /> : index + 1}
              </span>
              <span
                className={`whitespace-nowrap text-xs ${
                  active ? "font-medium text-blue-600" : "text-slate-400"
                }`}
              >
                {step.label}
              </span>
            </div>
            {index < STEPS.length - 1 && (
              <div
                className={`mx-2 mb-4 h-px w-10 ${
                  done ? "bg-blue-600" : "bg-slate-200"
                }`}
              />
            )}
          </div>
        );
      })}
    </div>
  );
}
