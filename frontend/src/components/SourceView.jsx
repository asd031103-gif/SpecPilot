import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { getSource } from "../api/analysis";

// 코드 지도 노드의 원문 (줄번호 포함). 코드 지도 탭과 검증 결과 탭이 같이 쓴다.
export default function SourceView({ projectId, node }) {
  const [source, setSource] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getSource(projectId, { file: node.file, start: node.start_line, end: node.end_line })
      .then(setSource)
      .catch((err) => setError(err.message));
  }, [projectId, node.file, node.start_line, node.end_line]);

  if (error) return <p className="px-3 pb-3 text-xs text-rose-500">{error}</p>;
  if (!source) {
    return (
      <p className="flex items-center gap-2 px-3 pb-3 text-xs text-slate-400">
        <Loader2 className="h-3.5 w-3.5 animate-spin" /> 코드를 불러오는 중...
      </p>
    );
  }
  return (
    <div className="mx-3 mb-3 max-h-80 overflow-auto rounded-xl bg-[#0b1020] p-3 font-mono text-[11px] leading-5 text-slate-100 ring-1 ring-white/5">
      {source.lines.map((line) => (
        <div key={line.line} className="whitespace-pre">
          <span className="mr-3 inline-block w-8 select-none text-right text-slate-500">{line.line}</span>
          {line.text}
        </div>
      ))}
      {source.end_line < node.end_line && (
        <p className="mt-2 text-slate-500">… {node.end_line - source.end_line}줄 더 있음</p>
      )}
    </div>
  );
}
