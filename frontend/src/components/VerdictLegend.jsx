import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { ResultTone } from "./ui";
import { VERIFICATION_STATUS_TONE } from "../data/mockData";
import { VERDICT_GUIDE } from "../data/verdictGuide";

// 판정 옆 (?) 를 누르면 판정 뜻·할 일 범례가 열린다. align: 팝업을 버튼의 왼쪽(left)·오른쪽(right) 끝에 맞춘다
export default function VerdictHelp({ align = "right" }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    const onKey = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [open]);

  return (
    <span ref={ref} className="relative inline-flex align-middle">
      <button
        type="button"
        aria-label="판정 뜻 보기"
        title="판정 뜻 보기"
        onClick={() => setOpen((v) => !v)}
        className={`flex h-5 w-5 items-center justify-center rounded-full text-[11px] font-bold ring-1 ring-inset transition ${open ? "bg-blue-600 text-white ring-blue-600" : "bg-white text-slate-400 ring-slate-300 hover:text-blue-600 hover:ring-blue-400"}`}
      >
        ?
      </button>
      {open && (
        <div role="dialog" aria-label="판정은 이렇게 읽어요"
          className={`absolute top-7 z-40 w-[min(560px,calc(100vw-2rem))] rounded-2xl bg-white p-5 text-left font-normal shadow-xl ring-1 ring-slate-200 ${align === "left" ? "left-0" : "right-0"}`}>
          <div className="flex items-center justify-between">
            <p className="text-sm font-bold text-slate-900">판정은 이렇게 읽어요</p>
            <button type="button" aria-label="닫기" onClick={() => setOpen(false)} className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600">
              <X className="h-4 w-4" />
            </button>
          </div>
          <p className="mt-1 text-xs leading-relaxed text-slate-500">
            AI가 체크리스트 항목마다 코드를 보고 매겨요. 요구사항의 판정은 항목 중 가장 문제인 것을 따라가요.
          </p>
          <table className="mt-3 w-full border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-left text-slate-400">
                <th className="py-1.5 pr-3 font-medium">판정</th>
                <th className="py-1.5 pr-3 font-medium">뜻</th>
                <th className="py-1.5 font-medium">할 일</th>
              </tr>
            </thead>
            <tbody>
              {VERDICT_GUIDE.map((g) => (
                <tr key={g.status} className="border-b border-slate-100 align-top last:border-0">
                  <td className="whitespace-nowrap py-2 pr-3"><ResultTone tone={VERIFICATION_STATUS_TONE[g.status]}>{g.status}</ResultTone></td>
                  <td className="py-2 pr-3 leading-relaxed text-slate-600">{g.meaning}</td>
                  <td className={`py-2 leading-relaxed ${g.status === "구현" ? "text-slate-400" : "font-medium text-slate-700"}`}>{g.todo}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </span>
  );
}
