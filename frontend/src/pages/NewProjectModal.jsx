import { useState } from "react";
import { X } from "lucide-react";
import FormField from "../components/FormField";

export default function NewProjectModal({ onClose, onCreate }) {
  const [name, setName] = useState("");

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

          <p className="text-xs text-gray-400">
            기획서와 코드는 다음 화면에서 함께 업로드해요.
          </p>
        </div>

        <div className="mt-4 flex shrink-0 justify-end gap-2 border-t border-gray-100 px-6 py-4">
          <button
            onClick={onClose}
            className="rounded-lg border border-gray-200 px-4 py-2.5 text-sm font-medium text-gray-600 hover:bg-gray-50"
          >
            취소
          </button>
          <button
            onClick={() => onCreate({ name: name.trim() })}
            disabled={!name.trim()}
            className="rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-60"
          >
            다음: 파일 업로드
          </button>
        </div>
      </div>
    </div>
  );
}
