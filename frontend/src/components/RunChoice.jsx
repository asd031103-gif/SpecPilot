import { useState } from "react";
import { Hourglass, Loader2, Play } from "lucide-react";
import { Button, Modal } from "./ui";
import { usd } from "../utils/halfPrice";

// 반값 실행 전에 띄우는 확인 팝업. 결과가 늦게 온다는 점을 먼저 보여 주고, [반값으로 시작]을 눌러야 실행한다.
// time: 걸리는 시간 안내 (곳마다 다름). fullCost: 정가 예상 비용 (모르면 null)
export function HalfPriceDialog({ fullCost, time = "단계마다 보통 수 분, 길면 1시간쯤", onConfirm, onClose }) {
  return (
    <Modal onClose={onClose} className="max-w-sm p-6">
      <h2 className="text-base font-bold text-slate-900">반값으로 실행할까요?</h2>
      <div className="mt-4 flex items-start gap-2.5 rounded-xl bg-amber-50 px-4 py-3 ring-1 ring-amber-200">
        <Hourglass className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
        <div>
          <p className="text-sm font-semibold text-amber-800">결과가 늦게 와요</p>
          <p className="mt-0.5 text-sm text-amber-700">{time} 걸려요.</p>
        </div>
      </div>
      <ul className="mt-4 space-y-1.5 text-sm text-slate-600">
        <li>· 비용: {fullCost != null ? <><b className="text-slate-900">약 {usd(fullCost / 2)}</b> (바로 실행하면 약 {usd(fullCost)})</> : "바로 실행의 절반쯤"}</li>
        <li>· 그동안 이 프로젝트의 다른 분석·다시 판정은 할 수 없어요.</li>
        <li>· 창을 닫아도 서버에서 계속 돌아요. 서버가 꺼지면 [이어서 실행]으로 이미 보낸 배치의 결과를 다시 써요.</li>
      </ul>
      <div className="mt-6 flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>취소</Button>
        <Button onClick={() => { onClose(); onConfirm(); }}>반값으로 시작</Button>
      </div>
    </Modal>
  );
}

// 반값 버튼 하나 (누르면 HalfPriceDialog 로 한 번 확인한다). label: 버튼 글자
export function HalfButton({ label = "반값으로 실행", fullCost, onRunHalf, disabled = false, size = "md", halfTime }) {
  const [asking, setAsking] = useState(false);
  return (
    <>
      <Button variant="light" size={size} disabled={disabled} onClick={() => setAsking(true)}
        className="shadow-none! ring-1 ring-emerald-500/60 hover:bg-emerald-50!">
        {label}
        {fullCost != null && <span className="font-normal opacity-80">· 약 {usd(fullCost / 2)}</span>}
        <span className="rounded-md bg-emerald-100 px-1.5 py-0.5 text-[11px] font-bold text-emerald-700">50%↓</span>
      </Button>
      {asking && <HalfPriceDialog fullCost={fullCost} time={halfTime} onConfirm={onRunHalf} onClose={() => setAsking(false)} />}
    </>
  );
}

// 바로 실행 버튼 옆에 같은 크기의 반값 버튼. 반값은 누르면 HalfPriceDialog 로 한 번 확인한다.
// variant/size: 바로 실행 버튼 모양 (곳마다 원래 쓰던 값). onRunHalf 가 없으면 바로 실행 버튼만 보인다.
export default function RunChoice({ label, fullCost, onRun, onRunHalf, running = false, disabled = false, variant = "primary", size = "md", halfTime }) {
  return (
    <div className="flex flex-wrap items-center justify-end gap-2">
      {onRunHalf && !running && (
        <HalfButton fullCost={fullCost} onRunHalf={onRunHalf} disabled={disabled} size={size} halfTime={halfTime} />
      )}
      <Button variant={variant} size={size} disabled={running || disabled} onClick={onRun}>
        {running ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
        {running ? "실행 중" : label}
        {!running && fullCost != null && <span className="font-normal opacity-80">· 약 {usd(fullCost)}</span>}
      </Button>
    </div>
  );
}
