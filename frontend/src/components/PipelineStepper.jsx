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
    <ol className="flex w-full min-w-[520px] items-start">
      {STEPS.map((step, index) => {
        const done = index < currentIndex;
        const active = index === currentIndex;
        const last = index === STEPS.length - 1;
        return (
          <li key={step.key} className={`flex items-start ${last ? "" : "flex-1"}`}>
            <div className="flex flex-col items-center gap-2.5">
              <span className="relative flex h-10 w-10 items-center justify-center">
                {active && !hasError && (
                  <span className="absolute inset-0 animate-ping rounded-full bg-blue-400/30" />
                )}
                <span
                  className={`relative flex h-10 w-10 items-center justify-center rounded-full text-sm font-semibold transition-all duration-500 ${
                    active && hasError
                      ? "bg-rose-50 text-rose-500 ring-2 ring-rose-500"
                      : done
                      ? "bg-linear-to-br from-blue-500 to-indigo-600 text-white shadow-md shadow-blue-600/30"
                      : active
                      ? "bg-white text-blue-600 ring-2 ring-blue-600"
                      : "bg-slate-50 text-slate-400 ring-1 ring-slate-200"
                  }`}
                >
                  {active && hasError ? (
                    <X className="h-4 w-4" />
                  ) : done ? (
                    <Check className="h-4 w-4" />
                  ) : (
                    index + 1
                  )}
                </span>
              </span>
              <span
                className={`whitespace-nowrap text-xs ${
                  active
                    ? hasError
                      ? "font-semibold text-rose-500"
                      : "font-semibold text-blue-600"
                    : done
                    ? "text-slate-600"
                    : "text-slate-400"
                }`}
              >
                {step.label}
              </span>
            </div>
            {!last && (
              <div className="mx-3 mt-5 h-0.5 flex-1 overflow-hidden rounded-full bg-slate-100">
                <div
                  className={`h-full rounded-full bg-linear-to-r from-blue-500 to-indigo-500 transition-all duration-1000 ease-expo ${
                    done ? "w-full" : "w-0"
                  }`}
                />
              </div>
            )}
          </li>
        );
      })}
    </ol>
  );
}
