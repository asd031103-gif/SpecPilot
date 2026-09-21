import { Check, X } from "lucide-react";

const STEPS = [
  { key: "extract", label: "요구사항 추출" },
  { key: "checklist", label: "체크리스트 생성" },
  { key: "verify", label: "코드 비교 검증" },
  { key: "tests", label: "테스트 생성" },
];

export default function PipelineStepper({ status, stage }) {
  const currentIndex =
    status === "done"
      ? STEPS.length
      : status === "created"
      ? -1
      : Math.max(STEPS.findIndex((s) => s.key === stage), 0);
  const hasError = status === "error";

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
                  active && hasError
                    ? "border-2 border-rose-500 text-rose-500"
                    : done
                    ? "bg-blue-600 text-white"
                    : active
                    ? "border-2 border-blue-600 text-blue-600"
                    : "border border-slate-200 text-slate-400"
                }`}
              >
                {active && hasError ? (
                  <X className="h-3.5 w-3.5" />
                ) : done ? (
                  <Check className="h-3.5 w-3.5" />
                ) : (
                  index + 1
                )}
              </span>
              <span
                className={`whitespace-nowrap text-xs ${
                  active
                    ? hasError
                      ? "font-medium text-rose-500"
                      : "font-medium text-blue-600"
                    : "text-slate-400"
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
