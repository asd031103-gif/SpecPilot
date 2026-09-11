export function StatusBadge({ tone, children }) {
  const styles = {
    progress: "bg-blue-50 text-blue-600",
    done: "bg-emerald-50 text-emerald-600",
    todo: "bg-amber-50 text-amber-600",
    partial: "bg-amber-50 text-amber-600",
    missing: "bg-rose-50 text-rose-600",
  };
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${styles[tone]}`}
    >
      {children}
    </span>
  );
}

export function ProgressBar({ value, tone = "blue", className = "w-40" }) {
  const colors = {
    blue: "bg-blue-600",
    green: "bg-emerald-500",
    amber: "bg-amber-500",
  };
  return (
    <div className={`h-1.5 overflow-hidden rounded-full bg-slate-100 ${className}`}>
      <div
        className={`h-full rounded-full ${colors[tone]}`}
        style={{ width: `${value}%` }}
      />
    </div>
  );
}

export function StatCard({ label, value, sub, valueClass = "text-slate-900" }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5">
      <p className="text-sm text-slate-500">{label}</p>
      <p className={`mt-2 text-2xl font-semibold ${valueClass}`}>{value}</p>
      <p className="mt-1 text-xs text-slate-400">{sub}</p>
    </div>
  );
}

export function ResultTone({ tone, children }) {
  const styles = {
    done: "text-emerald-600 bg-emerald-50",
    partial: "text-amber-600 bg-amber-50",
    missing: "text-rose-600 bg-rose-50",
  };
  return (
    <span className={`rounded-md px-2 py-1 text-xs font-medium ${styles[tone]}`}>
      {children}
    </span>
  );
}
