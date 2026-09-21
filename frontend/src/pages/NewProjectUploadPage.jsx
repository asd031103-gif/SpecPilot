import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import Header from "../components/Header";
import UploadDropzone from "../components/UploadDropzone";
import { createProject } from "../api/analysis";

export default function NewProjectUploadPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const name = location.state?.name;

  const [specFile, setSpecFile] = useState(null);
  const [codeFile, setCodeFile] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  if (!name) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-slate-50 text-center">
        <p className="text-sm text-slate-500">
          프로젝트 이름 정보가 없어요. 목록에서 다시 시작해 주세요.
        </p>
        <button
          onClick={() => navigate("/project")}
          className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
        >
          프로젝트 목록으로 이동
        </button>
      </div>
    );
  }

  const canSubmit = specFile && codeFile && !submitting;

  const handleSubmit = async () => {
    setSubmitting(true);
    setError("");

    try {
      const project = await createProject({ name, specFile, codeZipFile: codeFile });
      navigate(`/project/${project.id}`);
    } catch (err) {
      setError(err.message);
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50">
      <Header showBack onBack={() => navigate("/project")} />

      <main className="mx-auto max-w-xl px-6 py-12">
        <h1 className="text-xl font-semibold text-slate-900">{name}</h1>
        <p className="mt-1 text-sm text-slate-500">
          기획서와 코드를 함께 업로드하면 프로젝트가 만들어져요.
        </p>

        <div className="mt-6 space-y-4 rounded-xl border border-slate-200 bg-white p-6">
          <UploadDropzone
            label="요구사항 문서"
            required
            fileName={specFile?.name}
            placeholder="기획서 · 요구사항 문서를 업로드하세요"
            hint="PDF, Word, 엑셀, 파워포인트, 텍스트, 마크다운"
            accept=".pdf,.docx,.xlsx,.xlsm,.pptx,.txt,.md"
            onFileSelected={setSpecFile}
          />
          <UploadDropzone
            label="코드 파일"
            required
            fileName={codeFile?.name}
            placeholder="ZIP 파일을 업로드하세요"
            hint="소스 코드 디렉토리가 포함된 아카이브"
            accept=".zip"
            onFileSelected={setCodeFile}
          />
        </div>

        {error && <p className="mt-4 text-sm text-red-500">{error}</p>}

        <button
          onClick={handleSubmit}
          disabled={!canSubmit}
          className="mt-6 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {submitting ? "프로젝트 생성 중..." : "프로젝트 생성"}
        </button>
      </main>
    </div>
  );
}
