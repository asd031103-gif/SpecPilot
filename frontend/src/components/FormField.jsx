import { useId } from "react";
import { Eye, EyeOff } from "lucide-react";

function FormField({
  label,
  type = "text",
  value,
  onChange,
  onBlur,
  placeholder,
  showToggle,
  visible,
  onToggle,
  // 칸 아래 빨간 안내. 있으면 테두리도 빨갛게 바뀐다
  error,
  // 브라우저 자동완성·비밀번호 저장용 (email, current-password, new-password, name)
  autoComplete,
  name,
  autoFocus,
}) {
  const id = useId();
  const errorId = `${id}-error`;

  return (
    <div>
      <label htmlFor={id} className="mb-2 block text-sm font-medium text-slate-700">
        {label}
      </label>

      <div className="relative">
        <input
          id={id}
          name={name}
          type={showToggle ? (visible ? "text" : "password") : type}
          value={value}
          onChange={onChange}
          onBlur={onBlur}
          placeholder={placeholder}
          autoComplete={autoComplete}
          autoFocus={autoFocus}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          className={`w-full rounded-xl border bg-slate-50/60 px-4 py-3 text-sm text-slate-900 placeholder-slate-400 outline-none transition-all duration-200 focus:bg-white focus:ring-4 ${
            showToggle ? "pr-11" : ""
          } ${
            error
              ? "border-rose-300 focus:border-rose-500 focus:ring-rose-500/10"
              : "border-slate-200 hover:border-slate-300 focus:border-blue-500 focus:ring-blue-500/10"
          }`}
        />

        {showToggle && (
          <button
            type="button"
            onClick={onToggle}
            className="absolute right-3.5 top-1/2 -translate-y-1/2 text-slate-400 transition-colors hover:text-slate-600"
            aria-label={visible ? "비밀번호 숨기기" : "비밀번호 표시"}
          >
            {visible ? <EyeOff size={16} /> : <Eye size={16} />}
          </button>
        )}
      </div>

      {error && (
        <p id={errorId} className="mt-1.5 animate-fade-in text-xs text-rose-600">
          {error}
        </p>
      )}
    </div>
  );
}

export default FormField;
