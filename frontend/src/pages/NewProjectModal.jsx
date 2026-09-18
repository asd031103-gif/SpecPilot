import { useState, useRef } from "react";
import { X, UploadCloud, ChevronDown } from "lucide-react";
import FormField from "../components/FormField";
import { STACKS } from "../data/mockData";

// Same visual language as FormField's <input>, for field types FormField
// doesn't support directly (textarea, select, file dropzone).
const fieldInputClass =
  "w-full border border-gray-200 rounded-lg px-4 py-2.5 text-sm text-gray-900 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-indigo-200 focus:border-indigo-400 transition-colors";

export default function NewProjectModal({ onClose, onCreate, submitting = false }) {
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [stack, setStack] = useState("Spring Boot");
  const [fileName, setFileName] = useState(null);
  const fileInputRef = useRef(null);
  const [requirementsFileName, setRequirementsFileName] = useState(null);
  const requirementsInputRef = useRef(null);

  const handleFile = (e) => {
    const f = e.target.files?.[0];
    if (f) setFileName(f.name);
  };

  const handleRequirementsFile = (e) => {
    const f = e.target.files?.[0];
    if (f) setRequirementsFileName(f.name);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-gray-900/40 px-4 py-8">
      <div className="flex w-full max-w-lg max-h-full flex-col rounded-2xl bg-white shadow-xl">
        <div className="flex shrink-0 items-center justify-between px-6 pt-6">
          <h3 className="text-lg font-semibold text-gray-900">
            새 프로젝트 만들기
          </h3>
          <button
            onClick={onClose}
            className="text-gray-400 hover:text-gray-600"
            aria-label="닫기"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-5 min-h-0 flex-1 space-y-4 overflow-y-auto px-6 pb-1">
          <FormField
            label={
              <>
                프로젝트 이름 <span className="text-rose-500">*</span>
              </>
            }
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="프로젝트 이름을 입력하세요"
          />

          <div>
            <label className="mb-1.5 block text-sm text-gray-700">
              설명
            </label>
            <textarea
              value={desc}
              onChange={(e) => setDesc(e.target.value)}
              rows={3}
              className={`${fieldInputClass} resize-none`}
            />
          </div>

          <div>
            <label className="mb-1.5 block text-sm text-gray-700">
              기술 스택
            </label>
            <div className="relative">
              <select
                value={stack}
                onChange={(e) => setStack(e.target.value)}
                className={`${fieldInputClass} appearance-none`}
              >
                {STACKS.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
              <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400" />
            </div>
          </div>

          <div>
            <label className="mb-1.5 block text-sm text-gray-700">
              요구사항 문서 <span className="text-rose-500">*</span>
            </label>
            <button
              type="button"
              onClick={() => requirementsInputRef.current?.click()}
              className="flex w-full flex-col items-center justify-center gap-1.5 rounded-lg border border-dashed border-gray-300 bg-gray-50 py-5 text-center hover:bg-gray-100"
            >
              <UploadCloud className="h-5 w-5 text-blue-500" />
              <span className="text-sm font-medium text-blue-600">
                {requirementsFileName ? requirementsFileName : "기획서 · 요구사항 문서를 업로드하세요"}
              </span>
              <span className="text-xs text-gray-400">
                최대 50MB · PDF, Word, 텍스트, 마크다운
              </span>
            </button>
            <input
              ref={requirementsInputRef}
              type="file"
              accept=".pdf,.doc,.docx,.txt,.md"
              onChange={handleRequirementsFile}
              className="hidden"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-sm text-gray-700">
              코드 파일 <span className="text-rose-500">*</span>
            </label>
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="flex w-full flex-col items-center justify-center gap-1.5 rounded-lg border border-dashed border-gray-300 bg-gray-50 py-5 text-center hover:bg-gray-100"
            >
              <UploadCloud className="h-5 w-5 text-blue-500" />
              <span className="text-sm font-medium text-blue-600">
                {fileName ? fileName : "ZIP 파일을 업로드하세요"}
              </span>
              <span className="text-xs text-gray-400">
                최대 50MB · 소스 코드 디렉토리가 포함된 아카이브
              </span>
            </button>
            <input
              ref={fileInputRef}
              type="file"
              accept=".zip"
              onChange={handleFile}
              className="hidden"
            />
          </div>
        </div>

        <div className="mt-4 flex shrink-0 justify-end gap-2 border-t border-gray-100 px-6 py-4">
          <button
            onClick={onClose}
            disabled={submitting}
            className="rounded-lg border border-gray-200 px-4 py-2.5 text-sm font-medium text-gray-600 hover:bg-gray-50 disabled:opacity-60"
          >
            취소
          </button>
          <button
            onClick={() => onCreate({ name, desc, stack, fileName, requirementsFileName })}
            disabled={submitting || !name.trim()}
            className="rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-60"
          >
            {submitting ? "생성 중..." : "프로젝트 생성"}
          </button>
        </div>
      </div>
    </div>
  );
}
