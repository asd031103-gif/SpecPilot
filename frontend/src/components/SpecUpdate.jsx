import { useRef, useState } from "react";
import { AlertTriangle, ChevronDown, FileText, History, Upload } from "lucide-react";
import { Button, Card, Modal } from "./ui";
import { HalfButton } from "./RunChoice";
import { usd } from "../utils/halfPrice";
import { applySpecVersion, discardPendingSpec, uploadSpecVersion } from "../api/analysis";

// 기획서 수정본: 올리면 AI 없이 비교만 해서 미리보기를 띄우고, [바뀐 부분만 추출]을 눌러야 추출한다.
// 추출이 끝나면 새로 생기거나 바뀐 요구사항은 "다시 판정 필요"로 표시만 된다 (판정은 사용자가 누른다).

const SPEC_ACCEPT = ".pdf,.docx,.xlsx,.xlsm,.pptx,.txt,.md";
const UNIT_NAME = { slide: "슬라이드", page: "페이지", document: "문서" };
const UNIT_TONE = {
  modified: { label: "수정", cls: "bg-amber-50 text-amber-700 ring-amber-600/20" },
  added: { label: "추가", cls: "bg-emerald-50 text-emerald-700 ring-emerald-600/20" },
  deleted: { label: "삭제", cls: "bg-rose-50 text-rose-700 ring-rose-600/20" },
};
const UNIT_NOTE = {
  modified: "다시 추출해요",
  added: "새로 추출해요",
  deleted: "이 부분의 요구사항은 없어져요",
};
const ymd = (iso) => (iso ? iso.slice(0, 10) : "");

function unitWhere(u) {
  const name = UNIT_NAME[(u.new ?? u.old).kind] ?? "";
  if (u.old && u.new && u.old.number !== u.new.number) return `${name} ${u.old.number} → ${u.new.number}`;
  return `${name} ${(u.new ?? u.old).number}`;
}

function IdChips({ ids, max = 6 }) {
  if (!ids.length) return null;
  return (
    <span className="mt-1 flex flex-wrap gap-1">
      {ids.slice(0, max).map((id) => (
        <span key={id} className="rounded bg-slate-100 px-1.5 font-mono text-[10px] text-slate-500">{id}</span>
      ))}
      {ids.length > max && <span className="text-[10px] text-slate-400">외 {ids.length - max}개</span>}
    </span>
  );
}

// 올린 직후 뜨는 미리보기. [취소]는 수정본을 버리고, 바깥을 누르거나 Esc 는 닫기만 한다 (나중에 다시 열 수 있다).
function SpecPreviewDialog({ preview: pv, onClose, onDiscard, onApply }) {
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState("");
  const full = pv.mode === "full";
  const c = pv.counts ?? {};
  const kind = UNIT_NAME[pv.units[0]?.new?.kind ?? pv.units[0]?.old?.kind] ?? "슬라이드";
  const total = (c.unchanged ?? 0) + (c.modified ?? 0) + (c.added ?? 0);
  const changedN = (c.modified ?? 0) + (c.added ?? 0) + (c.deleted ?? 0);
  const run = (key, fn) => async () => {
    setBusy(key); setError("");
    try { await fn(); } catch (e) { setError(e.message); setBusy(null); }
  };

  return (
    <Modal onClose={busy ? () => {} : onClose} className="max-w-xl p-6">
      <p className="text-[11px] font-semibold text-blue-600">기획서 v{pv.version} 미리보기 · AI 없이 비교만 했어요</p>
      <h2 className="mt-1 truncate text-base font-bold text-slate-900" title={pv.filename}>{pv.filename}</h2>

      {full ? (
        <div className="mt-4 flex items-start gap-2.5 rounded-xl bg-amber-50 px-4 py-3 ring-1 ring-amber-200">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
          <div className="text-sm">
            <p className="font-semibold text-amber-800">기획서 전체를 다시 추출해요</p>
            <p className="mt-0.5 text-amber-700">{pv.mode_reason}</p>
            <p className="mt-1 text-amber-700">다시 뽑은 요구사항이 예전과 같으면 판정은 그대로 써요.</p>
          </div>
        </div>
      ) : (
        <p className="mt-4 text-sm text-slate-700">
          {kind} <b className="text-slate-900">{changedN}장</b>이 바뀌었어요
          <span className="text-slate-400"> ({[["modified", "수정"], ["added", "추가"], ["deleted", "삭제"]].filter(([k]) => c[k]).map(([k, l]) => `${l} ${c[k]}`).join(" · ")}, 전체 {total}장)</span>
          {pv.unchanged_count > 0 && <> · 요구사항 <b className="text-slate-900">{pv.unchanged_count}개</b>는 그대로 써요</>}
        </p>
      )}

      {!full && pv.units.length > 0 && (
        <ul className="mt-3 max-h-[40vh] space-y-2 overflow-auto pr-1">
          {pv.units.map((u, i) => {
            const tone = UNIT_TONE[u.status];
            return (
              <li key={i} className="rounded-xl px-3 py-2.5 ring-1 ring-slate-200">
                <div className="flex items-center gap-2">
                  <span className={`shrink-0 rounded-md px-1.5 py-0.5 text-[11px] font-semibold ring-1 ring-inset ${tone.cls}`}>{tone.label}</span>
                  <span className="shrink-0 text-xs font-semibold text-slate-700">{unitWhere(u)}</span>
                  <span className="min-w-0 flex-1 truncate text-xs text-slate-500" title={u.title}>{u.title}</span>
                </div>
                <p className="mt-1 text-[11px] text-slate-400">
                  {UNIT_NOTE[u.status]}
                  {u.requirements.length > 0 && ` · 지금 요구사항 ${u.requirements.length}개`}
                  {u.with?.length > 0 && ` · 같은 화면이라 ${u.with.map((w) => unitWhere({ new: w })).join(", ")}도 함께 읽어요 (그쪽 요구사항은 그대로)`}
                </p>
                <IdChips ids={u.requirements} />
              </li>
            );
          })}
        </ul>
      )}

      <ul className="mt-4 space-y-1 text-xs text-slate-500">
        <li>
          · 예상 비용: {pv.estimate_usd != null
            ? <><b className="text-slate-800">약 {usd(pv.estimate_usd)}</b> (반값이면 약 {usd(pv.estimate_usd / 2)})</>
            : "이전 기록이 없어 어림할 수 없어요"}
          {!full && ` · AI 추출 ${pv.extract_units}번`}
        </li>
        <li>· 새로 생기거나 내용이 바뀐 요구사항은 판정이 비워지고 <b className="text-slate-700">다시 판정 필요</b>로 표시돼요. 판정은 따로 눌러야 해요.</li>
        <li>· 바뀌지 않은 요구사항의 체크리스트·판정·테스트 케이스는 그대로 남아요.</li>
      </ul>

      {error && <p className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-600">{error}</p>}

      <div className="mt-6 flex flex-wrap items-center justify-end gap-2">
        <Button variant="secondary" disabled={!!busy} loading={busy === "discard"} onClick={run("discard", onDiscard)}>취소</Button>
        <HalfButton label="반값으로" fullCost={pv.estimate_usd} disabled={!!busy}
          halfTime="보통 수 분, 길면 1시간쯤" onRunHalf={run("half", () => onApply(true))} />
        <Button disabled={!!busy} loading={busy === "full"} onClick={run("full", () => onApply(false))}>
          {full ? "전체 다시 추출" : "바뀐 부분만 추출"}
          {pv.estimate_usd != null && <span className="font-normal opacity-80">· 약 {usd(pv.estimate_usd)}</span>}
        </Button>
      </div>
    </Modal>
  );
}

function versionLine(v) {
  const parts = [];
  if (v.added?.length) parts.push(`새로 생김 ${v.added.length}`);
  if (v.changed?.length) parts.push(`바뀜 ${v.changed.length}`);
  if (v.removed?.length) parts.push(`없어짐 ${v.removed.length}`);
  parts.push(`그대로 ${(v.unchanged_count ?? 0) + (v.kept?.length ?? 0)}`);
  return parts.join(" · ");
}

// 요구사항 탭: 지금 기획서 버전 · [기획서 다시 올리기] · 올려 둔 수정본 · 버전 기록
export function SpecUpdatePanel({ projectId, specVersions, running, onStarted }) {
  const { data, reload, latest } = specVersions;
  const inputRef = useRef(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState(null);
  const [showHistory, setShowHistory] = useState(false);
  const pending = data?.pending ?? null;

  const upload = async (file) => {
    if (!file) return;
    setUploading(true); setError("");
    try {
      const pv = await uploadSpecVersion(projectId, file);
      setPreview(pv);
      await reload();
    } catch (e) { setError(e.message); }
    finally { setUploading(false); }
  };
  const discard = async () => {
    await discardPendingSpec(projectId);
    setPreview(null);
    await reload();
  };
  const apply = async (batch) => {
    await applySpecVersion(projectId, { batch });
    setPreview(null);
    await onStarted();
  };

  return (
    <Card className="mt-3 px-5 py-3.5">
      <div className="flex flex-wrap items-center gap-3">
        <FileText className="h-4 w-4 shrink-0 text-slate-400" />
        <div className="min-w-0 flex-1 text-xs text-slate-500">
          <span className="font-semibold text-slate-700">기획서 v{data?.current ?? 1}</span>
          {latest && <> · {latest.filename} · {ymd(latest.applied_at)} 반영 ({versionLine(latest)})</>}
          {!latest && " · 수정본을 올리면 바뀐 슬라이드·페이지만 다시 추출해요"}
        </div>
        {(data?.versions?.length ?? 0) > 0 && (
          <button onClick={() => setShowHistory((v) => !v)} className="flex items-center gap-1 text-xs text-slate-400 hover:text-slate-700">
            <History className="h-3.5 w-3.5" />버전 기록
            <ChevronDown className={`h-3.5 w-3.5 transition-transform ${showHistory ? "rotate-180" : ""}`} />
          </button>
        )}
        <input ref={inputRef} type="file" accept={SPEC_ACCEPT} className="hidden"
          onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
        <Button variant="secondary" size="sm" disabled={running} loading={uploading} onClick={() => inputRef.current?.click()}>
          {!uploading && <Upload className="h-4 w-4" />}{uploading ? "비교하는 중" : "기획서 다시 올리기"}
        </Button>
      </div>

      {error && <p className="mt-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-600">{error}</p>}

      {pending && !preview && (
        <p className="mt-2 flex flex-wrap items-center gap-2 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-700">
          올려 두고 아직 추출하지 않은 수정본 v{pending.version}({pending.filename})이 있어요.
          <button onClick={() => setPreview(pending)} disabled={running} className="font-semibold underline disabled:opacity-50">미리보기 열기</button>
        </p>
      )}

      {showHistory && (
        <ol className="mt-3 space-y-1 border-t border-slate-100 pt-3 text-xs text-slate-500">
          {data.versions.map((v) => (
            <li key={v.version} className="flex flex-wrap gap-x-2">
              <span className="w-8 font-semibold text-slate-700">v{v.version}</span>
              <span className="text-slate-400">{ymd(v.applied_at)}</span>
              <span className="max-w-[16rem] truncate" title={v.filename}>{v.filename}</span>
              <span>{v.mode === "full" ? "전체 다시 추출" : "바뀐 부분만"} · {versionLine(v)}</span>
            </li>
          ))}
          <li className="flex gap-x-2">
            <span className="w-8 font-semibold text-slate-700">v1</span>
            <span>처음 올린 기획서</span>
          </li>
        </ol>
      )}

      {preview && (
        <SpecPreviewDialog preview={preview} onClose={() => setPreview(null)} onDiscard={discard} onApply={apply} />
      )}
    </Card>
  );
}

// 기획서 수정본 때문에 다시 판정이 필요한 요구사항 배너. 판정한 적이 있는 프로젝트에서만 보인다.
// onOpenReview: 코드 수정 탭에서 하나씩/바로 판정. onJudgeHalf(ids): 반값으로 모아서 판정
export function SpecStaleBanner({ stale, latest, running, rejudgeCost, onOpenReview, onJudgeHalf }) {
  const ids = stale.map((x) => x.id);
  if (!ids.length) return null;
  const versions = [...new Set(stale.flatMap((x) => x.spec_versions ?? []))].sort((a, b) => a - b);
  const fullCost = rejudgeCost == null ? null : rejudgeCost * ids.length;
  return (
    <div className="mt-3 flex flex-col gap-3 rounded-2xl bg-amber-50 px-5 py-4 ring-1 ring-amber-200 sm:flex-row sm:items-center">
      <AlertTriangle className="hidden h-5 w-5 shrink-0 text-amber-600 sm:block" />
      <div className="min-w-0 flex-1 text-sm">
        <p className="font-semibold text-amber-900">
          기획서 {versions.map((v) => `v${v}`).join(", ")}에서 바뀐 요구사항 {ids.length}개는 다시 판정이 필요해요
        </p>
        <p className="mt-0.5 text-xs text-amber-700">
          {latest ? `${versionLine(latest)} · ` : ""}판정이 비어 있어 검증 결과·테스트 케이스에 아직 반영되지 않았어요.
        </p>
      </div>
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        <HalfButton label="반값으로 판정" size="sm" fullCost={fullCost} disabled={running}
          halfTime="보통 수 분, 길면 1시간쯤" onRunHalf={() => onJudgeHalf(ids)} />
        <Button size="sm" disabled={running} onClick={onOpenReview}>코드 수정 탭에서 판정</Button>
      </div>
    </div>
  );
}
