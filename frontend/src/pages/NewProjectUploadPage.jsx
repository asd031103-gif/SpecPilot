import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import Header from "../components/Header";
import UploadDropzone from "../components/UploadDropzone";
import CodeFolderDropzone from "../components/CodeFolderDropzone";
import PageHero from "../components/PageHero";
import { Button, Card } from "../components/ui";
import { createProject } from "../api/analysis";
import { zipCodeFiles } from "../utils/codeFolder";

export default function NewProjectUploadPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const name = location.state?.name;

  const [specFile, setSpecFile] = useState(null);
  const [codeFolder, setCodeFolder] = useState(null);
  const [phase, setPhase] = useState(null); // null | "zipping" | "uploading"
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

  const submitting = phase !== null;
  const canSubmit = specFile && codeFolder && !submitting;

  const handleSubmit = async () => {
    setError("");

    try {
      // 폴더는 브라우저에서 코드 파일만 압축해 기존 code_zip 으로 보낸다
      setPhase("zipping");
      const codeZipFile = await zipCodeFiles(codeFolder.files);
      setPhase("uploading");
      const project = await createProject({ name, specFile, codeZipFile });
      navigate(`/project/${project.id}`);
    } catch (err) {
      setError(err.message);
      setPhase(null);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50">
      <Header showBack onBack={() => navigate("/project")} overlay wide />

      <PageHero
        eyebrow="NEW PROJECT · 2 / 2"
        title={name}
        description="기획서와 코드 폴더를 함께 올리면 프로젝트가 만들어져요."
        wide
      />

      {/* 헤더·제목은 다른 화면과 같은 1320px, 업로드 카드는 읽기 좋은 폭으로 가운데에 둔다 */}
      <main className="relative mx-auto -mt-16 max-w-[1320px] px-6 pb-20 *:mx-auto *:max-w-3xl">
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
            <CodeFolderDropzone
              label="코드 폴더"
              required
              value={codeFolder}
              onChange={setCodeFolder}
            />
          </div>

          {error && (
            <p className="mt-5 animate-fade-in rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-600">
              {error}
            </p>
          )}

          <div className="mt-8 flex items-center justify-between gap-4 border-t border-slate-100 pt-6">
            <p className="text-xs text-slate-400">
              {specFile && codeFolder ? "준비 완료! 프로젝트를 만들어 보세요." : "기획서와 코드 폴더를 모두 올려 주세요."}
            </p>
            <Button size="lg" onClick={handleSubmit} disabled={!canSubmit}>
              {phase === "zipping" ? "코드 압축 중..." : phase === "uploading" ? "업로드 중..." : "프로젝트 생성"}
            </Button>
          </div>
        </Card>
      </main>
    </div>
  );
}
