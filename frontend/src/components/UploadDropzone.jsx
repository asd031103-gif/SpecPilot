import { useRef, useState } from "react";
import { CheckCircle2, UploadCloud } from "lucide-react";

const matchesAccept = (file, accept) =>
  !accept ||
  accept
    .split(",")
    .some((ext) => file.name.toLowerCase().endsWith(ext.trim().toLowerCase()));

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
  const [dragging, setDragging] = useState(false);

  const handleChange = (e) => {
    const file = e.target.files?.[0];
    if (file) onFileSelected(file);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file && matchesAccept(file, accept)) onFileSelected(file);
  };

  const state = dragging
    ? "scale-[1.01] border-blue-500 bg-blue-50"
    : fileName
    ? "border-solid border-emerald-300 bg-emerald-50/50"
    : "border-slate-200 bg-slate-50/60 hover:border-blue-400 hover:bg-blue-50/40";

  return (
    <div>
      <label className="mb-2 block text-sm font-medium text-slate-700">
        {label} {required && <span className="text-rose-500">*</span>}
      </label>
      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        className={`group flex w-full flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed px-4 py-8 text-center transition-all duration-300 ${state}`}
      >
        <span
          className={`flex h-11 w-11 items-center justify-center rounded-full bg-white shadow-sm ring-1 ring-slate-900/5 transition-transform duration-300 group-hover:-translate-y-0.5 ${
            fileName ? "text-emerald-500" : "text-blue-500"
          }`}
        >
          {fileName ? <CheckCircle2 className="h-5 w-5" /> : <UploadCloud className="h-5 w-5" />}
        </span>
        <span
          className={`max-w-full truncate text-sm font-semibold ${
            fileName ? "text-emerald-700" : "text-slate-700"
          }`}
        >
          {fileName || placeholder}
        </span>
        <span className="text-xs text-slate-400">
          {fileName ? "클릭하거나 끌어다 놓아 바꾸기" : hint}
        </span>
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
