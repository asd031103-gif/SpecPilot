import {
    Eye,
    EyeOff,
  } from "lucide-react";
  
  function FormField({
    label,
    type = "text",
    value,
    onChange,
    placeholder,
    showToggle,
    visible,
    onToggle,
  }) {
    return (
      <div>
        <label className="block text-sm text-gray-700 mb-1.5">
          {label}
        </label>
  
        <div className="relative">
          <input
            type={
              showToggle
                ? visible
                  ? "text"
                  : "password"
                : type
            }
            value={value}
            onChange={onChange}
            placeholder={placeholder}
            className="w-full border border-gray-200 rounded-lg px-4 py-2.5 text-sm text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-indigo-200 focus:border-indigo-400 transition-colors"
          />
  
          {showToggle && (
            <button
              type="button"
              onClick={onToggle}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600"
              aria-label={
                visible
                  ? "비밀번호 숨기기"
                  : "비밀번호 표시"
              }
            >
              {visible ? (
                <EyeOff size={16} />
              ) : (
                <Eye size={16} />
              )}
            </button>
          )}
        </div>
      </div>
    );
  }
  
  export default FormField;