import { useRef, useState } from "react";
import { CheckCircle2, FolderUp, Loader2 } from "lucide-react";
import {
  entriesFromDrop,
  entriesFromInput,
  formatBytes,
  selectCodeFiles,
} from "../utils/codeFolder";

// 코드 폴더를 고르면 코드 파일만 추려서 onChange({ folderName, files, totalBytes }) 로 넘긴다.
export default function CodeFolderDropzone({ label, required, value, onChange }) {
  const inputRef = useRef(null);
  const [dragging, setDragging] = useState(false);
  const [reading, setReading] = useState(false);
  const [error, setError] = useState("");

  const accept = (entries) => {
    const selection = selectCodeFiles(entries);
    if (selection.files.length === 0) {
      setError("코드 파일을 찾지 못했어요. 프로젝트 폴더를 선택했는지 확인해 주세요.");
      onChange(null);
      return;
    }
    setError("");
    onChange(selection);
  };

  const handleChange = (e) => {
    if (e.target.files?.length) accept(entriesFromInput(e.target.files));
    e.target.value = "";
  };

  const handleDrop = async (e) => {
    e.preventDefault();
    setDragging(false);
    setReading(true);
    try {
      accept(await entriesFromDrop(e.dataTransfer));
    } catch {
      setError("폴더를 읽지 못했어요. 클릭해서 선택해 주세요.");
    } finally {
      setReading(false);
    }
  };

  const selected = Boolean(value);
  const state = dragging
    ? "scale-[1.01] border-blue-500 bg-blue-50"
    : selected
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
        disabled={reading}
        className={`group flex w-full flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed px-4 py-8 text-center transition-all duration-300 ${state}`}
      >
        <span
          className={`flex h-11 w-11 items-center justify-center rounded-full bg-white shadow-sm ring-1 ring-slate-900/5 transition-transform duration-300 group-hover:-translate-y-0.5 ${
            selected ? "text-emerald-500" : "text-blue-500"
          }`}
        >
          {reading ? (
            <Loader2 className="h-5 w-5 animate-spin" />
          ) : selected ? (
            <CheckCircle2 className="h-5 w-5" />
          ) : (
            <FolderUp className="h-5 w-5" />
          )}
        </span>
        <span
          className={`max-w-full truncate text-sm font-semibold ${
            selected ? "text-emerald-700" : "text-slate-700"
          }`}
        >
          {reading
            ? "폴더를 읽는 중..."
            : selected
            ? value.folderName || "선택한 폴더"
            : "프로젝트 폴더를 선택하세요"}
        </span>
        <span className="text-xs text-slate-400">
          {selected
            ? `코드 파일 ${value.files.length.toLocaleString()}개 · ${formatBytes(value.totalBytes)} · 클릭하거나 끌어다 놓아 바꾸기`
            : "클릭하거나 폴더를 끌어다 놓으세요 · node_modules 등은 자동 제외"}
        </span>
      </button>
      {error && <p className="mt-2 text-xs text-rose-500">{error}</p>}
      <input
        ref={inputRef}
        type="file"
        webkitdirectory=""
        multiple
        onChange={handleChange}
        className="hidden"
      />
    </div>
  );
}
