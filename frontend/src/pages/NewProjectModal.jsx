import { useState } from "react";
import { FolderPlus, X } from "lucide-react";
import FormField from "../components/FormField";
import { Button, Modal } from "../components/ui";

export default function NewProjectModal({ onClose, onCreate }) {
  const [name, setName] = useState("");

  const submit = (e) => {
    e.preventDefault();
    if (name.trim()) onCreate({ name: name.trim() });
  };

  return (
    <Modal onClose={onClose} className="flex max-h-full max-w-lg flex-col">
      <form onSubmit={submit} className="flex min-h-0 flex-col">
        <div className="flex shrink-0 items-start justify-between px-7 pt-7">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-linear-to-br from-blue-500 to-indigo-600 text-white shadow-md shadow-blue-600/30">
              <FolderPlus className="h-5 w-5" />
            </span>
            <div>
              <h3 className="text-lg font-bold text-slate-900">새 프로젝트 만들기</h3>
              <p className="text-xs text-slate-400">1 / 2 · 이름 정하기</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-600"
            aria-label="닫기"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-6 min-h-0 flex-1 space-y-3 overflow-y-auto px-7 pb-1">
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

          <p className="text-xs text-slate-400">
            기획서와 코드 폴더는 다음 화면에서 함께 올려요.
          </p>
        </div>

        <div className="mt-6 flex shrink-0 justify-end gap-2 border-t border-slate-100 px-7 py-5">
          <Button variant="secondary" onClick={onClose}>
            취소
          </Button>
          <Button type="submit" disabled={!name.trim()}>
            다음: 파일 업로드
          </Button>
        </div>
      </form>
    </Modal>
  );
}
