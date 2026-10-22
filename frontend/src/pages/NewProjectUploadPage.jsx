import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import Header from "../components/Header";
import UploadDropzone from "../components/UploadDropzone";
import PageHero from "../components/PageHero";
import { Button, Card } from "../components/ui";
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
        <Button onClick={() => navigate("/project")}>프로젝트 목록으로 이동</Button>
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
      <Header showBack onBack={() => navigate("/project")} overlay />

      <PageHero
        eyebrow="NEW PROJECT · 2 / 2"
        title={name}
        description="기획서와 코드를 함께 업로드하면 프로젝트가 만들어져요."
      />

      <main className="relative mx-auto -mt-16 max-w-3xl px-6 pb-20">
        <Card className="animate-rise p-6 sm:p-8">
          <div className="grid gap-5 sm:grid-cols-2">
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

          {error && (
            <p className="mt-5 animate-fade-in rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-600">
              {error}
            </p>
          )}

          <div className="mt-8 flex items-center justify-between gap-4 border-t border-slate-100 pt-6">
            <p className="text-xs text-slate-400">
              {specFile && codeFile ? "준비 완료! 프로젝트를 만들어 보세요." : "두 파일을 모두 올려 주세요."}
            </p>
            <Button size="lg" onClick={handleSubmit} disabled={!canSubmit}>
              {submitting ? "프로젝트 생성 중..." : "프로젝트 생성"}
            </Button>
          </div>
        </Card>
      </main>
    </div>
  );
}
