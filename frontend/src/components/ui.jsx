import { useEffect } from "react";
import { Loader2 } from "lucide-react";

const BUTTON_VARIANTS = {
  primary:
    "bg-linear-to-b from-blue-500 to-blue-600 text-white shadow-md shadow-blue-600/30 ring-1 ring-inset ring-white/10 hover:from-blue-400 hover:to-blue-600 hover:shadow-lg hover:shadow-blue-600/35",
  secondary:
    "bg-blue-50 text-blue-700 ring-1 ring-inset ring-blue-600/15 hover:bg-blue-100 hover:ring-blue-600/25",
  light: "bg-white text-slate-900 shadow-lg shadow-blue-500/20 hover:bg-blue-50",
  danger: "bg-rose-600 text-white hover:bg-rose-500",
};

const BUTTON_SIZES = {
  sm: "px-3 py-2 text-sm",
  md: "px-4 py-2.5 text-sm",
  lg: "px-5 py-3 text-sm",
};

export function Button({
  variant = "primary",
  size = "md",
  type = "button",
  className = "",
  // true 면 앞에 도는 아이콘을 붙이고 누르지 못하게 한다
  loading = false,
  disabled,
  children,
  ...props
}) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={`inline-flex items-center justify-center gap-1.5 rounded-xl font-semibold transition-all duration-200 active:scale-[0.98] disabled:active:scale-100 ${
        loading ? "cursor-wait" : "disabled:cursor-not-allowed disabled:opacity-50"
      } ${BUTTON_VARIANTS[variant]} ${BUTTON_SIZES[size]} ${className}`}
      {...props}
    >
      {loading && <Loader2 size={16} className="animate-spin" aria-hidden="true" />}
      {children}
    </button>
  );
}

export function Card({ as: Tag = "div", className = "", ...props }) {
  return (
    <Tag
      className={`rounded-2xl bg-white shadow-sm shadow-slate-900/[0.03] ring-1 ring-slate-900/[0.06] ${className}`}
      {...props}
    />
  );
}

export function Skeleton({ className = "" }) {
  return <div className={`animate-pulse rounded-xl bg-slate-200/60 ${className}`} />;
}

export function Modal({ onClose, className = "", children }) {
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center px-4 py-8">
      <div className="absolute inset-0 animate-fade-in bg-slate-950/50 backdrop-blur-sm" />
      <div
        role="dialog"
        aria-modal="true"
        className={`relative w-full animate-modal-in rounded-3xl bg-white shadow-2xl shadow-slate-900/20 ring-1 ring-slate-900/5 ${className}`}
      >
        {children}
      </div>
    </div>
  );
}

export function StatusBadge({ tone, children }) {
  const styles = {
    progress: "bg-blue-50 text-blue-700 ring-blue-600/15",
    done: "bg-emerald-50 text-emerald-700 ring-emerald-600/15",
    todo: "bg-amber-50 text-amber-700 ring-amber-600/15",
    partial: "bg-amber-50 text-amber-700 ring-amber-600/15",
    missing: "bg-rose-50 text-rose-700 ring-rose-600/15",
  };
  const dots = {
    progress: "bg-blue-500",
    done: "bg-emerald-500",
    todo: "bg-amber-500",
    partial: "bg-amber-500",
    missing: "bg-rose-500",
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${styles[tone]}`}
    >
      <span className="relative flex h-1.5 w-1.5">
        {tone === "progress" && (
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-blue-400 opacity-75" />
        )}
        <span className={`relative inline-flex h-1.5 w-1.5 rounded-full ${dots[tone]}`} />
      </span>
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
        className={`h-full rounded-full transition-[width] duration-700 ease-expo ${colors[tone]}`}
        style={{ width: `${value}%` }}
      />
    </div>
  );
}

export function StatCard({
  label,
  value,
  sub,
  valueClass = "text-slate-900",
  icon: Icon,
  delay = 0,
}) {
  return (
    <div
      style={{ animationDelay: `${delay}ms` }}
      className="group animate-rise rounded-2xl bg-white p-5 shadow-sm shadow-slate-900/[0.03] ring-1 ring-slate-900/[0.06] transition-all duration-300 hover:-translate-y-0.5 hover:shadow-lg hover:shadow-slate-900/[0.06]"
    >
      <div className="flex items-center justify-between">
        <p className="text-sm text-slate-500">{label}</p>
        {Icon && (
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-slate-50 text-slate-400 transition-colors duration-300 group-hover:bg-blue-50 group-hover:text-blue-600">
            <Icon className="h-4 w-4" />
          </span>
        )}
      </div>
      <p className={`mt-3 truncate font-display text-3xl font-semibold tracking-tight ${valueClass}`}>
        {value}
      </p>
      <p className="mt-1 text-xs text-slate-400">{sub}</p>
    </div>
  );
}

export function ResultTone({ tone, children }) {
  const styles = {
    done: "text-emerald-700 bg-emerald-50 ring-emerald-600/15",
    partial: "text-amber-700 bg-amber-50 ring-amber-600/15",
    missing: "text-rose-700 bg-rose-50 ring-rose-600/15",
    idle: "text-slate-500 bg-slate-100 ring-slate-500/10",
  };
  return (
    <span className={`rounded-md px-2 py-1 text-xs font-medium ring-1 ring-inset ${styles[tone]}`}>
      {children}
    </span>
  );
}
