import { useRef } from "react";
import { UploadCloud } from "lucide-react";

export default function UploadDropzone({
  label,
  required,
  fileName,
  placeholder,
  hint,
  accept,
  onFileSelected,
}) {
  const inputRef = useRef(null);

  const handleChange = (e) => {
    const file = e.target.files?.[0];
    if (file) onFileSelected(file);
  };

  return (
    <div>
      <label className="mb-1.5 block text-sm text-gray-700">
        {label} {required && <span className="text-rose-500">*</span>}
      </label>
      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        className="flex w-full flex-col items-center justify-center gap-1.5 rounded-lg border border-dashed border-gray-300 bg-gray-50 py-5 text-center hover:bg-gray-100"
      >
        <UploadCloud className="h-5 w-5 text-blue-500" />
        <span className="text-sm font-medium text-blue-600">
          {fileName || placeholder}
        </span>
        {hint && <span className="text-xs text-gray-400">{hint}</span>}
      </button>
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        onChange={handleChange}
        className="hidden"
      />
    </div>
  );
}
