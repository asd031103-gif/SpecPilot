// 코드 수정 탭: 검증 판정을 코드 위에 VS Code 방식으로 보여 주고, 코드를 고친 뒤 고른 요구사항만 다시 판정한다.
// - 편집기에서 고치고 저장하면 새 코드 버전이 생긴다 (코드를 다시 올린 것과 같다).
// - 바뀐 파일을 근거로 쓴 요구사항이 왼쪽 위에 모이고, 하나씩 또는 모두 다시 판정한다.
// - 틀린 요구사항은 AI 수정 코드 추천을 받아 미리 보고, 적용해야 코드에 들어간다.
// 코드 구조는 "코드 지도" 탭이 맡으므로 여기서는 파일 목록에만 쓴다.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronRight, Download, Maximize2, Minimize2, Upload, X } from "lucide-react";
import { downloadCode, getCodeChanges, getCodemap, getSource, saveCodeFiles, suggestFix, uploadCodeVersion, verifyRequirement } from "../../api/analysis";
import { loadMonaco } from "./monaco";
import { entriesFromInput, selectCodeFiles, zipCodeFiles } from "../../utils/codeFolder";
import { batchStatusText, usd } from "../../utils/halfPrice";
import { HalfPriceDialog } from "../RunChoice";
import "./codeReview.css";

const STATUS_COLOR = { "구현": "#10b981", "부분구현": "#f59e0b", "불일치": "#f43f5e", "미구현 후보": "#be123c", "확인필요": "#8b5cf6", "미판정": "#64748b" };
const STATUS_RANK = { "미구현 후보": 0, "불일치": 1, "확인필요": 2, "부분구현": 3, "미판정": 4, "구현": 5 };
const PROBLEM_ORDER = ["미구현 후보", "불일치", "확인필요", "부분구현"];
const GLYPH = { "구현": "done", "부분구현": "partial", "확인필요": "review", "불일치": "bad", "미구현 후보": "bad" };
// AI 수정 코드 추천은 틀린 요구사항에만. 확인필요는 근거가 모자란 경우라 추천 대신 사람이 확인한다.
const AI_OK = new Set(["불일치", "부분구현", "미구현 후보"]);
const SOURCE_LABEL = { upload: "다시 올림", editor: "편집기에서 저장" };
const JUDGE_PARALLEL = 3;   // 모두 다시 판정에서 동시에 돌릴 요구사항 수 (서버 LLM 병렬 기본값 4 보다 작게)
const ERR = "#f87171", WARN = "#fbbf24", STALE = "#94a3b8", TEAL = "#5eead4";
const sevOf = (s) => (s === "불일치" || s === "미구현 후보" ? "error" : s === "부분구현" || s === "확인필요" ? "warning" : null);
const sevColor = (s) => (s === "error" ? "#fb7185" : s === "warning" ? WARN : undefined);
const worstOf = (list) => [...list].sort((a, b) => (STATUS_RANK[a] ?? 9) - (STATUS_RANK[b] ?? 9))[0];
const LANG = { java: "java", js: "javascript", jsx: "javascript", mjs: "javascript", ts: "typescript", tsx: "typescript", html: "html", vue: "html", css: "css", scss: "scss", yml: "yaml", yaml: "yaml", xml: "xml", json: "json", properties: "ini", md: "markdown", py: "python" };
const LANG_LABEL = { java: "Java", javascript: "JavaScript", typescript: "TypeScript", html: "HTML", css: "CSS", scss: "SCSS", yaml: "YAML", xml: "XML", json: "JSON", ini: "Properties", markdown: "Markdown", python: "Python", plaintext: "텍스트" };
const langOf = (p) => LANG[p.split(".").pop().toLowerCase()] ?? "plaintext";
const base = (p) => p.split("/").pop();
const hhmm = (d) => new Date(d).toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit", hour12: false });

/* ---------- 데이터 ---------- */
function derive(reqs, cmFiles) {
  const problems = [], evidence = [];
  for (const r of reqs) {
    for (const it of r.checklist) {
      const v = it.verification;
      if (!v) continue;
      for (const e of v.evidence) evidence.push({ file: e.file, start: e.start_line, end: e.end_line, note: e.note, req: r, item: it, v });
      const sev = sevOf(v.status);
      if (!sev) continue;
      if (v.evidence.length) v.evidence.forEach((e) => problems.push({ file: e.file, start: e.start_line, end: e.end_line, sev, req: r, item: it, v }));
      else problems.push({ file: null, start: 0, end: 0, sev, req: r, item: it, v });
    }
  }
  const files = [...new Set([...cmFiles, ...evidence.map((e) => e.file)])].sort();
  const fileSev = {};
  for (const p of problems) if (p.file) { const f = (fileSev[p.file] ??= { n: 0, sev: "warning" }); f.n++; if (p.sev === "error") f.sev = "error"; }
  const verified = reqs.some((r) => r.checklist.some((it) => it.verification));
  return { problems, evidence, files, fileSev, verified };
}

// 요구사항의 "먼저 볼 근거": 틀린 항목의 근거 → 없으면 아무 근거
function firstEvidence(req) {
  const items = [...req.checklist].filter((it) => it.verification?.evidence.length)
    .sort((a, b) => STATUS_RANK[a.verification.status] - STATUS_RANK[b.verification.status]);
  const e = items[0]?.verification.evidence[0];
  return e ? { file: e.file, start: e.start_line, end: e.end_line } : null;
}
const evidenceFiles = (req) => new Set(req.checklist.flatMap((it) => it.verification?.evidence.map((e) => e.file) ?? []));

async function fetchFile(projectId, file) {
  const first = await getSource(projectId, { file, start: 1, end: 400 });
  const lines = first.lines.map((l) => l.text);
  let next = first.end_line + 1;
  while (next <= first.total_lines) {
    const page = await getSource(projectId, { file, start: next, end: next + 399 });
    lines.push(...page.lines.map((l) => l.text));
    next = page.end_line + 1;
  }
  return lines.join("\n");
}

/* ---------- 작은 조각 ---------- */
function FileIcon({ path }) {
  const l = langOf(path);
  const [t, c] = l === "java" ? ["J", "#f0883e"] : l === "javascript" ? ["JS", "#cbcb41"] : l === "typescript" ? ["TS", "#3178c6"] : l === "html" ? ["<>", "#e37933"] : l === "css" || l === "scss" ? ["#", "#519aba"] : l === "yaml" ? ["Y", "#a074c4"] : ["·", "#7c8aa5"];
  return <span className="w-4 shrink-0 text-center text-[10px] font-bold" style={{ color: c }}>{t}</span>;
}
const Dot = ({ status }) => status ? <i className="h-2 w-2 shrink-0 rounded-full" style={{ background: STATUS_COLOR[status] }} title={status} /> : null;
const SevIcon = ({ sev, stale }) => <span style={{ color: stale ? STALE : sev === "error" ? ERR : WARN }}>{sev === "error" ? "ⓧ" : "⚠"}</span>;
const Chip = ({ status, strike }) => <span className={`shrink-0 rounded px-1.5 text-[11px] ${strike ? "line-through" : ""}`} style={{ color: strike ? STALE : STATUS_COLOR[status], background: (strike ? STALE : STATUS_COLOR[status]) + "22" }}>{status}</span>;
const Tag = ({ color, children }) => <span className="shrink-0 rounded px-1.5 text-[11px] leading-[18px]" style={{ color, background: color + "22" }}>{children}</span>;

const BTN = "inline-flex h-[30px] shrink-0 items-center gap-1.5 rounded-md px-3 text-[12px] font-semibold disabled:cursor-default";
const BTN_PRIMARY = `${BTN} bg-blue-600 text-white hover:bg-blue-500 disabled:bg-[#1e293b] disabled:text-[#7c8aa5]`;
const BTN_GHOST = `${BTN} font-normal text-[#cbd5e1] ring-1 ring-[#334155] hover:bg-white/5 disabled:text-[#7c8aa5]`;
const BTN_AI = `${BTN} text-[#5eead4] ring-1 ring-[#5eead4]/40 bg-[#5eead4]/[0.08] hover:bg-[#5eead4]/[0.15] disabled:bg-[#1e293b] disabled:text-[#7c8aa5] disabled:ring-[#1e293b]`;

function Section({ title, open, onToggle, children }) {
  return (
    <>
      <button onClick={onToggle} className="flex h-[22px] w-full shrink-0 items-center gap-1 border-t border-white/10 px-1 text-[11px] font-bold first:border-t-0">
        {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}{title}
      </button>
      {open && children}
    </>
  );
}

/* ---------- 탐색기: 파일 트리 (compact folders) ---------- */
function FileTree({ files, active, fileSev, mods, onOpen }) {
  const [closed, setClosed] = useState(() => new Set());
  const root = useMemo(() => {
    const r = {};
    for (const f of files) { let n = r; const parts = f.split("/"); parts.slice(0, -1).forEach((d) => (n = n[d] ??= {})); n[parts.at(-1)] = f; }
    return r;
  }, [files]);
  const rows = [];
  const walk = (node, depth, prefix) => {
    const entries = Object.entries(node).sort(([a, x], [b, y]) => (typeof x === "string") - (typeof y === "string") || a.localeCompare(b));
    for (let [name, child] of entries) {
      if (typeof child === "string") {
        const s = fileSev[child], m = mods[child];
        rows.push(
          <li key={child}><button onClick={() => onOpen(child)} className={`flex h-[22px] w-full items-center gap-1.5 pr-3 text-left ${child === active ? "bg-[#1d2b4a] text-white" : "hover:bg-[#16213a]"}`} style={{ paddingLeft: 12 + depth * 10 }}>
            <FileIcon path={child} /><span className="truncate" style={{ color: sevColor(s?.sev) }}>{name}</span>
            <span className="ml-auto flex items-center gap-2">
              {s && <span className="text-[12px]" style={{ color: sevColor(s.sev) }}>{s.n}</span>}
              {m && <span className="text-[11px] font-bold" style={{ color: m === "●" ? "#fff" : "#e2c08d" }} title={m === "●" ? "저장 안 함" : "이번 버전에서 바뀜"}>{m}</span>}
            </span>
          </button></li>,
        );
        continue;
      }
      let label = name, path = prefix + name;
      while (Object.keys(child).length === 1 && typeof Object.values(child)[0] === "object") { const [k, v] = Object.entries(child)[0]; label += "/" + k; path += "/" + k; child = v; }
      const open = !closed.has(path);
      const hasErr = files.some((f) => f.startsWith(path + "/") && fileSev[f]?.sev === "error"), hasWarn = files.some((f) => f.startsWith(path + "/") && fileSev[f]);
      const c = hasErr ? sevColor("error") : hasWarn ? WARN : undefined;
      rows.push(
        <li key={path}><button onClick={() => setClosed((s) => { const n = new Set(s); n.has(path) ? n.delete(path) : n.add(path); return n; })} className="flex h-[22px] w-full items-center gap-1 pr-3 text-left hover:bg-[#16213a]" style={{ paddingLeft: 4 + depth * 10 }}>
          {open ? <ChevronDown className="h-3.5 w-3.5 shrink-0" /> : <ChevronRight className="h-3.5 w-3.5 shrink-0" />}
          <span className="truncate" style={{ color: c }}>{label}</span>{c && <i className="ml-auto h-1.5 w-1.5 shrink-0 rounded-full" style={{ background: c }} />}
        </button></li>,
      );
      if (open) walk(child, depth + 1, path + "/");
    }
  };
  walk(root, 0, "");
  return <ul className="pb-1">{rows}</ul>;
}

/* ---------- 탐색기 맨 위: 다시 판정 필요 ---------- */
// 예상 시간·비용: 판정 1번의 평균 × 개수 (시간은 JUDGE_PARALLEL 개씩 동시에)
function estimateText(est, n) {
  if (!est || !n) return "";
  return " · " + estimateParts(est, n);
}
function estimateParts(est, n) {
  const parts = [];
  if (est.seconds) {
    const sec = Math.ceil(n / JUDGE_PARALLEL) * est.seconds;
    parts.push(sec < 60 ? `약 ${Math.max(5, Math.round(sec / 5) * 5)}초` : `약 ${Math.round(sec / 60)}분`);
  }
  parts.push(`약 $${(n * est.cost_usd).toFixed(2)}`);
  return parts.join(" · ");
}

// 버전 목록을 짧게: [2,3,4,6] -> "v2–4,6"
function versionsText(vs) {
  const out = [];
  for (let i = 0; i < vs.length; i++) {
    let j = i;
    while (j + 1 < vs.length && vs[j + 1] === vs[j] + 1) j++;
    out.push(j > i ? `${vs[i]}–${vs[j]}` : `${vs[i]}`);
    i = j;
  }
  return "v" + out.join(",");
}

// 꼭 다시 판정할 것: 판정에 쓴 코드가 바뀜(changed) 또는 기획서 수정본에서 새로 생기거나 바뀜(spec)
const isMust = (x) => x.reason === "changed" || x.reason === "spec";
const SPEC_GROUP = "\u0000spec";   // 파일별 묶음에서 기획서 때문에 걸린 요구사항을 모으는 키

const JUDGE_SMALL = "h-[22px] shrink-0 rounded px-2 text-[11px] text-[#93c5fd] ring-1 ring-blue-500/40 bg-blue-500/10 hover:bg-blue-500/20 disabled:opacity-50";

function StaleRow({ req, judging, busy, onJudge, onPick }) {
  return (
    <li className="flex h-[24px] items-center gap-1.5 pl-1">
      <Dot status={req.status} />
      <button onClick={() => onPick(req)} title={`${req.id} ${req.feature}`} className="min-w-0 flex-1 truncate text-left text-[12px] hover:text-white">{req.feature}</button>
      {judging[req.id] ? <span className="shrink-0 text-[11px] text-[#7c8aa5]">판정 중…</span>
        : <button onClick={() => onJudge(req.id)} disabled={busy} className={JUDGE_SMALL} title="이 요구사항만 다시 판정">↻</button>}
    </li>
  );
}

// 아직 다시 판정하지 않은 요구사항 (코드 버전이 여러 번 바뀌어도 쌓인다). 기본은 한 줄로 접고, 펼치면 파일별로 묶는다.
// compact: 기본 화면(좁은 탐색기). 설명은 줄이고 목록 높이를 낮춘다.
function ChangedSection({ changes, reqs, judging, results, onJudge, onJudgeAll, onPick, onOpenFile, busy, compact, halfStatus, rejudgeCost, onJudgeHalf }) {
  const [open, setOpen] = useState(false);
  const [openFiles, setOpenFiles] = useState({});
  const [showMaybe, setShowMaybe] = useState(false);
  const [showDoneList, setShowDoneList] = useState(false);
  const [showFiles, setShowFiles] = useState(false);
  const [askHalf, setAskHalf] = useState(false);
  const byId = Object.fromEntries(reqs.map((r) => [r.id, r]));
  const stale = (changes.stale ?? []).filter((x) => byId[x.id] && !results[x.id]);
  const must = stale.filter(isMust), maybe = stale.filter((x) => x.reason === "new_code");
  const done = Object.keys(results).filter((id) => byId[id]);
  if (!must.length && !maybe.length && !done.length && !halfStatus) return null;
  const idle = (xs) => xs.map((x) => x.id).filter((id) => !judging[id]);
  const mustIdle = idle(must), maybeIdle = idle(maybe);
  const halfCost = rejudgeCost == null ? null : rejudgeCost * mustIdle.length;   // 바로 판정했을 때 예상 비용

  // 요구사항마다 첫 번째 바뀐 파일 하나에만 넣어 같은 줄이 두 번 나오지 않게 한다. 많이 걸린 파일부터.
  const groups = Object.entries(must.reduce((g, x) => { (g[x.reason === "spec" ? SPEC_GROUP : x.files[0] ?? ""] ??= []).push(x); return g; }, {}))
    .sort(([, a], [, b]) => b.length - a.length);
  const fileOpen = (f, i) => openFiles[f] ?? i === 0;

  return (
    <div className="border-b border-white/10 bg-blue-500/[0.07] px-3 pb-2.5 pt-2">
      <p className="flex items-center gap-1.5 text-[11px] font-bold text-white">
        <span className="rounded bg-blue-500/20 px-1.5 text-[#93c5fd]">{changes.version ? `v${changes.version}` : "기획서"}</span>
        {must.length ? <>다시 판정 필요 · {must.length}</> : "다시 판정할 요구사항 없음"}
        {must.length > 0 && (
          <button onClick={() => setOpen((v) => !v)} className="ml-auto text-[11px] font-normal text-[#93c5fd] hover:underline">{open ? "접기 ▴" : "펼치기 ▾"}</button>
        )}
      </p>
      {!compact && (
        <p className="mt-1 text-[11px] leading-4 text-[#7c8aa5]">
          코드나 기획서가 바뀐 뒤 아직 다시 판정하지 않은 요구사항이에요. 여러 번 고쳐도 쌓이고, 판정하면 빠져요.
        </p>
      )}
      {mustIdle.length > 0 && (
        <button onClick={() => onJudgeAll(mustIdle)} disabled={busy}
          title="코드나 기획서가 바뀐 뒤 아직 다시 판정하지 않은 요구사항이에요. 여러 번 고쳐도 쌓이고, 판정하면 빠져요."
          className="mt-2 flex w-full flex-col items-center rounded-md bg-blue-600 px-2 py-1 text-white hover:bg-blue-500 disabled:bg-[#1e293b] disabled:text-[#7c8aa5]">
          <span className="text-[12px] font-semibold">↻ 모두 다시 판정 · {mustIdle.length}개</span>
          {changes.estimate && <span className="text-[11px] text-white/70">{estimateParts(changes.estimate, mustIdle.length)}</span>}
        </button>
      )}
      {mustIdle.length > 1 && onJudgeHalf && !busy && (
        <button onClick={() => setAskHalf(true)}
          className="mt-1.5 flex w-full items-center justify-center gap-1.5 rounded-md px-2 py-1 text-[12px] font-semibold text-white ring-1 ring-emerald-500/60 hover:bg-emerald-500/10">
          반값으로 판정{halfCost != null && <span className="font-normal text-white/70">· 약 {usd(halfCost / 2)}</span>}
          <span className="rounded bg-emerald-500/20 px-1 text-[10px] font-bold text-emerald-300">50%↓</span>
        </button>
      )}
      {askHalf && <HalfPriceDialog fullCost={halfCost} time="보통 수 분, 길면 1시간쯤" onConfirm={() => onJudgeHalf(mustIdle)} onClose={() => setAskHalf(false)} />}
      {halfStatus && <p className="mt-2 rounded bg-amber-500/10 px-2 py-1.5 text-[11px] leading-4 text-[#fbbf24]">⏳ {halfStatus}</p>}

      {open && must.length > 0 && (
        <div className={`sp-scroll mt-2 overflow-auto rounded bg-[#0b1120]/70 px-2 py-1.5 ${compact ? "max-h-[180px]" : "max-h-[40vh]"}`}>
          {changes.files.length > 0 && (
            <div className="mb-1.5">
              <button onClick={() => setShowFiles((v) => !v)} className="text-[11px] text-[#7c8aa5] hover:text-white">
                {showFiles ? "▾" : "▸"} v{changes.version}에서 바뀐 파일 {changes.files.length}개
              </button>
              {showFiles && (
                <ul className="mt-0.5 space-y-0.5">
                  {changes.files.map((f) => (
                    <li key={f.file}>
                      <button onClick={() => f.status !== "deleted" && onOpenFile(f.file)} className="flex w-full items-center gap-1.5 pl-3 text-left text-[12px] hover:text-white" title={f.file}>
                        <span className={`min-w-0 flex-1 truncate ${f.status === "deleted" ? "line-through text-[#7c8aa5]" : ""}`}>{base(f.file)}</span>
                        {f.status === "added" && <span className="text-[11px] text-[#34d399]">새 파일</span>}
                        {f.added > 0 && <span className="font-mono text-[11px] text-[#34d399]">+{f.added}</span>}
                        {f.removed > 0 && <span className="font-mono text-[11px] text-[#fb7185]">−{f.removed}</span>}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {groups.map(([file, xs], i) => {
            const isOpen = fileOpen(file, i), ids = idle(xs), isSpec = file === SPEC_GROUP;
            const versionsOf = [...new Set(xs.flatMap((x) => (isSpec ? x.spec_versions ?? [] : x.versions)))].sort((a, b) => a - b);
            const label = isSpec ? "기획서가 바뀜" : file ? base(file) : "그 외";
            return (
              <div key={file} className="mb-1">
                <div className="flex h-[24px] items-center gap-1.5">
                  <button onClick={() => setOpenFiles((m) => ({ ...m, [file]: !isOpen }))} title={isSpec ? `기획서 ${versionsText(versionsOf)}에서 새로 생기거나 내용이 바뀐 요구사항` : `${file} · ${versionsText(versionsOf)}에서 바뀜`} className="flex min-w-0 flex-1 items-center gap-1.5 text-left text-[12px] text-white hover:underline">
                    <span className="text-[10px] text-[#7c8aa5]">{isOpen ? "▾" : "▸"}</span>
                    <span className="truncate">{label}</span>
                    <span className="shrink-0 text-[11px] text-[#7c8aa5]">{xs.length}{compact ? "" : ` · ${versionsText(versionsOf)}`}</span>
                  </button>
                  {ids.length > 0 && groups.length > 1 && (
                    <button onClick={() => onJudgeAll(ids)} disabled={busy} className={JUDGE_SMALL} title={`${label} 때문에 걸린 요구사항 ${ids.length}개만 다시 판정${estimateText(changes.estimate, ids.length)}`}>{compact ? "↻" : isSpec ? "이것만" : "이 파일만"}</button>
                  )}
                </div>
                {isOpen && <ul>{xs.map((x) => <StaleRow key={x.id} req={byId[x.id]} judging={judging} busy={busy} onJudge={onJudge} onPick={onPick} />)}</ul>}
              </div>
            );
          })}
        </div>
      )}

      {maybe.length > 0 && (
        <div className="mt-2">
          <button onClick={() => setShowMaybe((v) => !v)} className="text-left text-[11px] leading-4 text-[#94a3b8] hover:text-white">
            {showMaybe ? "▾" : "▸"} 미구현 후보 {maybe.length}개도 확인해볼 만해요{!compact && <span className="text-[#7c8aa5]"> (새 코드가 생겼어요)</span>}
          </button>
          {showMaybe && (
            <div className="mt-1 rounded bg-[#0b1120]/70 px-2 py-1.5">
              <p className="text-[11px] leading-4 text-[#7c8aa5]">판정 때 못 본 새 파일·함수에 구현됐을 수 있어요: {[...new Set(maybe.flatMap((x) => x.files))].map(base).join(", ")}</p>
              <ul className="mt-1">{maybe.map((x) => <StaleRow key={x.id} req={byId[x.id]} judging={judging} busy={busy} onJudge={onJudge} onPick={onPick} />)}</ul>
              {maybeIdle.length > 1 && (
                <button onClick={() => onJudgeAll(maybeIdle)} disabled={busy} className={`${JUDGE_SMALL} mt-1`}>
                  {maybeIdle.length}개 모두 판정{compact ? "" : estimateText(changes.estimate, maybeIdle.length)}
                </button>
              )}
            </div>
          )}
        </div>
      )}

      {done.length > 0 && (
        <div className="mt-2">
          <button onClick={() => setShowDoneList((v) => !v)} className="text-[11px] text-[#94a3b8] hover:text-white">
            {showDoneList ? "▾" : "▸"} 이번 화면에서 다시 판정함 {done.length}개
          </button>
          {showDoneList && (
            <ul className="mt-0.5">
              {done.map((id) => {
                const res = results[id];
                return (
                  <li key={id} className="flex h-[24px] items-center gap-1.5 pl-1">
                    <Dot status={byId[id].status} />
                    <button onClick={() => onPick(byId[id])} title={`${id} ${byId[id].feature}`} className="min-w-0 flex-1 truncate text-left text-[12px] hover:text-white">{byId[id].feature}</button>
                    <Tag color={res.from === res.to ? STALE : STATUS_COLOR[res.to]}>{res.from === res.to ? "그대로" : `${res.from} → ${res.to}`}</Tag>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

/* ---------- 아래 패널: 판정 상세 ---------- */
function ReqDetail({ req, onOpenFile, act }) {
  if (!req) return <p className="px-3 py-2 text-[#7c8aa5]">왼쪽 "고칠 요구사항", 줄 번호 옆 점, 문제 줄을 누르면 여기에 판정이 나와요.</p>;
  const res = act.result;
  return (
    <div className="space-y-2 px-3 py-2">
      <div className="flex flex-wrap items-center gap-2">
        <Dot status={req.status} /><span className="font-mono text-[12px] text-[#7c8aa5]">{req.id}</span><b className="text-[15px] text-white">{req.feature}</b><Chip status={req.status} />
        <span className="ml-auto flex flex-wrap gap-2">
          <button onClick={act.judge.on} disabled={act.judge.disabled} className={BTN_PRIMARY}>{act.judge.label}</button>
          {act.ai && <button onClick={act.ai.on} disabled={act.ai.disabled} className={BTN_AI}>{act.ai.label}</button>}
        </span>
      </div>
      <p className="text-[12px] text-[#7c8aa5]">{act.help}</p>
      {req.expected_result && <p className="text-[12px] text-[#94a3b8]">기대 결과 · {req.expected_result}</p>}
      {res && (
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 rounded border px-3 py-2" style={{ borderColor: STATUS_COLOR[res.to] + "66", background: STATUS_COLOR[res.to] + "14" }}>
          <b style={{ color: STATUS_COLOR[res.to] }}>{res.from === res.to ? `다시 판정했지만 그대로 ${res.to}` : `${res.from} → ${res.to}`}</b>
          <span className="text-[12px] text-[#94a3b8]">{hhmm(res.at)} 다시 판정{res.count > 1 ? ` (이 화면에서 ${res.count}번째, 처음 판정과 비교)` : ""} · 이전 판정은 버전 기록에 남아요</span>
        </div>
      )}
      {act.more && (
        <div className="flex flex-wrap items-center gap-2 rounded border border-blue-500/30 bg-blue-500/[0.07] px-3 py-1.5">
          <span className="text-[12px] text-[#93c5fd]">같은 파일을 쓰는 요구사항 {act.more.n}개도 다시 판정이 필요해요.</span>
          <button onClick={act.more.on} disabled={act.more.disabled} className={JUDGE_SMALL}>모두 다시 판정</button>
        </div>
      )}
      {req.checklist.map((it) => {
        const v = it.verification, st = v?.status ?? "미판정", old = res?.items?.[it.id];
        return (
          <div key={it.id} className="rounded border border-white/10 px-3 py-2">
            <p className="flex flex-wrap items-baseline gap-2">{old && old !== st && <Chip status={old} strike />}<Chip status={st} /><span className="text-white">{it.description}</span></p>
            {v && <p className="mt-1 text-[12px] leading-5 text-[#94a3b8]">{v.reason}</p>}
            {v?.evidence.map((e, i) => <button key={i} onClick={() => onOpenFile(e.file, e.start_line, e.end_line)} className="mt-1 block text-left font-mono text-[12px] text-[#60a5fa] hover:underline">{e.file.split("/").slice(-2).join("/")}:{e.start_line}–{e.end_line} <span className="font-sans text-[#7c8aa5]">{e.note}</span></button>)}
          </div>
        );
      })}
    </div>
  );
}

/* ---------- 아래 패널: AI 추천 ---------- */
function hunkRows(h, texts) {
  const oldLines = (h.old_text ?? (texts[h.file] ?? "").split("\n").slice(h.start_line - 1, h.end_line).join("\n")).split("\n");
  const newLines = h.new_text === "" ? [] : h.new_text.split("\n");
  const rows = [];
  if (h.end_line >= h.start_line) oldLines.forEach((t, i) => rows.push({ sign: "-", n: h.start_line + i, t }));
  newLines.forEach((t, i) => rows.push({ sign: "+", n: h.start_line + i, t }));
  return rows;
}

function AiPanel({ order, sugs, sel, reqs, texts, results, onSel, onApply, onDiscard, onShowDetail, judgeBtn }) {
  if (!order.length) return <p className="max-w-[62ch] px-4 py-3 leading-6 text-[#7c8aa5]">판정 상세에서 [✦ AI 수정 코드 추천]을 누른 요구사항만 여기에 추천이 쌓여요. 한꺼번에 돌리지 않아요.</p>;
  const byId = Object.fromEntries(reqs.map((r) => [r.id, r]));
  const s = sel ? sugs[sel] : null, req = sel ? byId[sel] : null;
  const files = s?.data ? [...new Set(s.data.hunks.map((h) => h.file))] : [];
  return (
    <div className="flex min-h-full flex-wrap">
      <ul className="w-60 shrink-0 border-r border-[#1e293b] py-1">
        {order.map((id) => {
          const x = sugs[id];
          const label = x.state === "running" ? "받는 중…" : x.state === "error" ? "실패" : x.state === "applied" ? "적용함" : "도착";
          return (
            <li key={id}><button onClick={() => onSel(id)} className={`flex w-full flex-col items-start gap-0.5 px-3 py-1.5 text-left ${sel === id ? "bg-[#1d2b4a] text-white" : "hover:bg-[#16213a]"}`}>
              <span className="font-mono text-[11px] text-[#7c8aa5]">{id}</span>
              <span className="flex w-full items-baseline gap-2"><span className="min-w-0 flex-1 truncate">{byId[id]?.feature ?? id}</span><span className="shrink-0 text-[11px]" style={{ color: x.state === "error" ? ERR : x.state === "running" ? "#7c8aa5" : TEAL }}>{label}</span></span>
            </button></li>
          );
        })}
      </ul>
      <div className="min-w-0 flex-1 space-y-2.5 px-4 py-2.5">
        {s?.state === "running" && <p className="text-[#5eead4]">추천 코드를 만드는 중이에요… 틀린 항목과 근거 코드만 보내요.</p>}
        {s?.state === "error" && <p className="text-[#fca5a5]">추천을 받지 못했어요: {s.error}</p>}
        {s?.data && (
          <>
            <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
              <span className="font-mono text-[12px] text-[#7c8aa5]">{sel}</span><b className="text-white">{req?.feature}</b>
              {s.data.usage && <span className="ml-auto font-mono text-[11px] text-[#7c8aa5]">{s.data.usage.model} · {s.data.usage.seconds}초 · ${s.data.usage.cost_usd}</span>}
            </div>
            <p className="leading-6">{s.data.summary}</p>
            {files.map((f) => (
              <div key={f} className="overflow-hidden rounded ring-1 ring-[#1e293b]">
                <p className="bg-[#0f172a] px-2.5 py-1 text-[12px] text-[#94a3b8]">{f}</p>
                <div className="sp-scroll overflow-x-auto font-mono text-[12px] leading-5">
                  <div className="w-max min-w-full">
                    {s.data.hunks.filter((h) => h.file === f).map((h, hi) => (
                      <div key={hi} className={hi ? "border-t border-[#1e293b]" : ""}>
                        {hunkRows(h, texts).map((r, i) => (
                          <div key={i} className="flex gap-2.5 whitespace-pre pl-1 pr-3" style={{ background: r.sign === "+" ? "#10b98124" : "#f43f5e24" }}>
                            <span className="w-8 shrink-0 text-right text-[#64748b]">{r.n}</span>
                            <span className="w-2.5 shrink-0" style={{ color: r.sign === "+" ? "#34d399" : "#fb7185" }}>{r.sign}</span>
                            <span>{r.t || " "}</span>
                          </div>
                        ))}
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            ))}
            {s.state === "ready" && (
              <div className="flex flex-wrap items-center gap-2">
                <button onClick={() => onApply(sel)} className={BTN_PRIMARY}>에디터에 적용</button>
                <button onClick={() => onDiscard(sel)} className={BTN_GHOST}>버리기</button>
                <span className="text-[12px] text-[#7c8aa5]">적용하기 전에는 코드가 바뀌지 않아요.</span>
              </div>
            )}
            {s.state === "applied" && req && s.judged && results[sel] && (() => {
              const res = results[sel];
              return (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[12px] text-[#5eead4]">적용하고 다시 판정했어요.</span>
                  <Tag color={STATUS_COLOR[res.to]}>{res.from === res.to ? `${res.to} 그대로` : `${res.from} → ${res.to}`}</Tag>
                  <button onClick={() => onShowDetail(sel)} className="text-[12px] text-[#60a5fa] hover:underline">판정 상세 보기</button>
                </div>
              );
            })()}
            {s.state === "applied" && req && !s.judged && (() => {
              const jb = judgeBtn(req);
              return (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[12px] text-[#5eead4]">{jb.dirty ? "에디터에 들어갔어요. 아직 저장 전이에요." : "적용했어요. 다시 판정하면 결과가 바뀌는지 볼 수 있어요."}</span>
                  <button onClick={jb.on} disabled={jb.disabled} className={BTN_PRIMARY}>{jb.label}</button>
                </div>
              );
            })()}
          </>
        )}
      </div>
    </div>
  );
}

/* ---------- 메인 ---------- */
function Center({ children }) {
  return <div className="flex h-[60vh] flex-col items-center justify-center gap-2 rounded-2xl bg-[#0b1120] text-sm text-[#cbd5e1]">{children}</div>;
}

// requirements: 페이지가 이미 불러온 요구사항 목록 (checklist[].verification 포함)
// onNeedVerify: 검증 결과가 없을 때 안내 버튼 (검증 결과 탭으로)
// onFullChange: 전체 화면 여부를 페이지에 알려 고정 헤더보다 위에 그리게 한다
// onReload: 다시 판정·새 코드 버전 뒤 페이지의 요구사항을 새로 읽는다
// running/progress: 프로젝트에서 분석(반값 다시 판정 포함)이 돌고 있으면 판정·저장 버튼을 막고 상태를 보여 준다
// onJudgeHalf(ids): 반값으로 다시 판정 (서버 백그라운드). 시작했으면 true
// stale: /requirements 의 다시 판정 필요 목록. 코드 버전이 하나뿐이어도 기획서 수정본으로 생길 수 있어 따로 받는다
export default function CodeReview({ projectId, projectName, requirements: reqs, stale: reqStale = [], onNeedVerify, onFullChange, onReload, running = false, progress, rejudgeCost, onJudgeHalf }) {
  const [codeRev, setCodeRev] = useState(0);         // 코드를 다시 올리면 늘려서 파일 목록·내용을 새로 읽는다
  // 코드 지도는 파일 목록을 채우는 데만 쓴다. 지원하지 않는 프로젝트면 근거 파일만 보여 준다.
  const [cmFiles, setCmFiles] = useState(null);
  useEffect(() => {
    let off = false;
    getCodemap(projectId)
      .then((cm) => !off && setCmFiles(cm?.supported ? Object.values(cm.nodes).map((n) => n.file) : []))
      .catch(() => !off && setCmFiles([]));
    return () => { off = true; };
  }, [projectId, codeRev]);
  const D = useMemo(() => (reqs && cmFiles ? derive(reqs, cmFiles) : null), [reqs, cmFiles]);

  const [tabs, setTabs] = useState([]);              // 열린 파일 경로
  const [active, setActive] = useState(null);
  const [sec, setSec] = useState({ reqs: true, files: true });
  const [panel, setPanel] = useState("problems");
  const [reqId, setReqId] = useState(null);
  const [cursor, setCursor] = useState({ line: 1, col: 1 });
  const [toast, setToast] = useState(null);
  const [monacoReady, setMonacoReady] = useState(false);
  const [loadingFile, setLoadingFile] = useState(null);
  const [revealTick, setRevealTick] = useState(0);
  const [showDone, setShowDone] = useState(false);   // 구현된 요구사항도 보일지 (기본: 숨김)
  // 편집·버전·다시 판정·AI 추천
  const [dirty, setDirty] = useState({});            // 파일 → 저장 안 한 수정이 있는지
  const [changes, setChanges] = useState(null);      // 최신 코드 버전의 변경 (api/analysis.js CodeChanges)
  const [busy, setBusy] = useState(null);            // "save" | "upload" — 그동안 다른 저장·판정을 막는다
  const [judging, setJudging] = useState({});        // 요구사항 → 판정 중
  const [results, setResults] = useState({});        // 요구사항 → { from, to, at, items: {항목: 이전 판정} } (이번 화면에서 다시 판정한 것)
  const [sugs, setSugs] = useState({});              // 요구사항 → { state: running|ready|applied|error, data, error }
  const [sugOrder, setSugOrder] = useState([]);
  const [aiSel, setAiSel] = useState(null);
  const [spent, setSpent] = useState({ calls: 0, cost: 0 }); // 이번 화면에서 쓴 LLM
  // 아래 패널 높이: 경계선을 끌어서 조절, 두 번 누르거나 버튼으로 크게/원래대로. 높이는 이 브라우저에 기억
  const [panelH, setPanelH] = useState(() => { try { return Number(localStorage.getItem("sp-ide-panel-h")) || 260; } catch { return 260; } });
  const [panelMax, setPanelMax] = useState(false);
  const [full, setFull] = useState(false);           // 전체 화면
  useEffect(() => { onFullChange?.(full); return () => onFullChange?.(false); }, [full, onFullChange]);
  useEffect(() => {
    if (!full) return;
    const onKey = (e) => { if (e.key === "Escape") setFull(false); };
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => { window.removeEventListener("keydown", onKey); document.body.style.overflow = ""; };
  }, [full]);

  // 최신 코드 버전의 변경. 아직 버전이 하나뿐이거나 서버가 모르면 없음
  useEffect(() => {
    let off = false;
    // 반값 다시 판정이 끝나면(running 이 꺼지면) 다시 판정 필요 목록을 새로 읽는다
    if (!running) getCodeChanges(projectId).then((c) => !off && setChanges(c ?? null)).catch(() => {});
    return () => { off = true; };
  }, [projectId, running]);

  const colRef = useRef(null), edDiv = useRef(null), edRef = useRef(null), monacoRef = useRef(null), uploadRef = useRef(null), folderRef = useRef(null);
  const [uploadMenu, setUploadMenu] = useState(false);
  const [downloadMenu, setDownloadMenu] = useState(false);
  const startReveal = useRef(false), models = useRef({}), texts = useRef({}), broken = useRef(new Set()), decos = useRef(null), reveal = useRef(null);
  const handlers = useRef({});

  const openFile = useCallback((file, start, end) => {
    if (start) { reveal.current = { file, start, end: end ?? start }; setRevealTick((n) => n + 1); }
    setTabs((ts) => (ts.includes(file) ? ts : [...ts, file])); setActive(file);
  }, []);
  const showReq = useCallback((id) => { setReqId(id); setPanel("detail"); }, []);
  const openReq = useCallback((r) => { showReq(r.id); const e = firstEvidence(r); if (e) openFile(e.file, e.start, e.end); }, [showReq, openFile]);

  // 코드가 바뀌어 아직 다시 판정하지 않은 요구사항: 물결 줄을 회색으로 낮춘다
  const dirtyFiles = useMemo(() => Object.keys(dirty).filter((f) => dirty[f]), [dirty]);
  const staleIds = useMemo(() => {
    const s = new Set((changes?.stale ?? []).filter((x) => x.reason === "changed" && !results[x.id]).map((x) => x.id));   // 편집기 표시는 코드가 바뀐 것만
    if (dirtyFiles.length && reqs) for (const r of reqs) { const fs = evidenceFiles(r); if (dirtyFiles.some((f) => fs.has(f))) s.add(r.id); }
    return s;
  }, [changes, results, dirtyFiles, reqs]);

  const setMarkers = (model, file) => {
    const monaco = monacoRef.current, d = handlers.current.D, stale = handlers.current.staleIds;
    if (!monaco || !d) return;
    const lc = model.getLineCount(), clamp = (n) => Math.max(1, Math.min(n, lc));
    monaco.editor.setModelMarkers(model, "specpilot", d.problems.filter((p) => p.file === file).map((p) => {
      const old = stale.has(p.req.id);
      return {
        startLineNumber: clamp(p.start), endLineNumber: clamp(p.end),
        startColumn: model.getLineFirstNonWhitespaceColumn(clamp(p.start)) || 1, endColumn: model.getLineMaxColumn(clamp(p.end)),
        severity: old ? monaco.MarkerSeverity.Info : p.sev === "error" ? monaco.MarkerSeverity.Error : monaco.MarkerSeverity.Warning,
        message: `${old ? "코드가 바뀌어 다시 판정 전이에요\n" : ""}${p.item.description}\n판정: ${p.v.status} — ${p.v.reason}`, source: `SpecPilot(${p.req.id})`,
      };
    }));
  };

  // 파일 내용을 읽어 모델을 만든다 (한 번만). 고치면 저장 안 한 수정으로 표시한다.
  const ensureModel = async (file) => {
    const monaco = monacoRef.current;
    if (models.current[file]) return models.current[file];
    if (texts.current[file] === undefined) {
      setLoadingFile(file);
      try { texts.current[file] = await fetchFile(projectId, file); broken.current.delete(file); }
      catch (e) { texts.current[file] = `// 파일을 읽지 못했어요: ${e.message}`; broken.current.add(file); }
      setLoadingFile(null);
    }
    if (models.current[file]) return models.current[file];
    const uri = monaco.Uri.parse("file:///" + file);
    monaco.editor.getModel(uri)?.dispose();
    const model = monaco.editor.createModel(texts.current[file], langOf(file), uri);
    model.onDidChangeContent(() => {
      const d = model.getValue() !== texts.current[file];
      setDirty((prev) => (!!prev[file] === d ? prev : { ...prev, [file]: d }));
    });
    models.current[file] = model;
    setMarkers(model, file);
    return model;
  };

  const flash = (m) => setToast(m);
  const addSpent = (u) => u && setSpent((s) => ({ calls: s.calls + 1, cost: s.cost + (u.cost_usd ?? 0) }));

  // 저장: 고친 파일을 모두 새 코드 버전으로 올린다 (코드를 다시 올린 것과 같다)
  const save = async () => {
    const files = Object.keys(dirty).filter((f) => dirty[f] && models.current[f] && !broken.current.has(f));
    if (!files.length || busy) return false;
    setBusy("save");
    try {
      const payload = files.map((f) => ({ file: f, content: models.current[f].getValue() }));
      const res = await saveCodeFiles(projectId, payload);
      payload.forEach((p) => { texts.current[p.file] = p.content; });
      setDirty({});
      setChanges(res);
      const n = (res.stale ?? []).filter(isMust).length;
      flash(`v${res.version}으로 저장했어요. ${n ? `다시 판정할 요구사항이 모두 ${n}개예요 (왼쪽 위).` : "다시 판정할 요구사항은 없어요."}`);
      return true;
    } catch (e) { flash(`저장하지 못했어요: ${e.message}`); return false; }
    finally { setBusy(null); }
  };

  const revert = () => {
    for (const f of Object.keys(dirty)) if (dirty[f] && models.current[f]) models.current[f].setValue(texts.current[f]);
    // 되돌린 파일에 적용했던 추천은 다시 "도착" 상태로
    setSugs((s) => Object.fromEntries(Object.entries(s).map(([id, x]) => [id, x.state === "applied" && x.data?.hunks.some((h) => dirty[h.file]) ? { ...x, state: "ready" } : x])));
  };

  // 코드 다시 올리기: zip 하나를 새 코드 버전으로
  const reupload = async (file) => {
    if (!file || busy) return;
    if (dirtyFiles.length && !window.confirm("저장 안 한 수정이 있어요. 새 코드를 올리면 그 수정은 사라져요. 계속할까요?")) return;
    setBusy("upload");
    try {
      const res = await uploadCodeVersion(projectId, file);
      Object.values(models.current).forEach((m) => m.dispose());
      models.current = {}; texts.current = {}; broken.current = new Set();
      setDirty({}); setSugs({}); setSugOrder([]); setAiSel(null);   // 이전 코드 기준 추천은 더 맞지 않는다
      setChanges(res);
      setCodeRev((n) => n + 1);
      await onReload?.();
      flash(`v${res.version} 코드를 올렸어요. 바뀐 파일 ${res.files.length}개, 다시 판정할 요구사항은 모두 ${(res.stale ?? []).filter(isMust).length}개예요.`);
    } catch (e) { flash(`코드를 올리지 못했어요: ${e.message}`); }
    finally { setBusy(null); }
  };

  // 폴더 올리기: 새 프로젝트 화면과 같은 기준으로 코드 파일만 골라 zip 으로 묶어 올린다
  const reuploadFolder = async (fileList) => {
    if (!fileList?.length || busy) return;
    const { files } = selectCodeFiles(entriesFromInput(fileList));
    if (!files.length) { flash("고른 폴더에 코드 파일이 없어요."); return; }
    setBusy("upload");
    let zipped;
    try { zipped = await zipCodeFiles(files); }
    catch (e) { flash(`폴더를 묶지 못했어요: ${e.message}`); return; }
    finally { setBusy(null); }
    await reupload(zipped);
  };

  // 고친 코드를 내 PC 로: 서버의 코드만 바뀌고 내 PC 파일은 그대로이므로
  const download = async (changedOnly) => {
    setDownloadMenu(false);
    if (dirtyFiles.length) flash("저장 안 한 수정은 들어가지 않아요. 저장한 코드만 받아요.");
    try { await downloadCode(projectId, { changedOnly }); }
    catch (e) { flash(`내려받지 못했어요: ${e.message}`); }
  };

  // 요구사항 하나 다시 판정. 근거 파일에 저장 안 한 수정이 있으면 먼저 저장한다.
  // reload: 끝나고 페이지의 요구사항을 새로 읽을지 (모두 다시 판정은 다 끝난 뒤 한 번만 읽는다)
  // queued: 모두 다시 판정이 미리 "판정 중"으로 표시해 둔 것 (이미 판정 중이라고 건너뛰지 않는다)
  const judge = async (id, { reload = true, queued = false } = {}) => {
    const r = handlers.current.reqs.find((x) => x.id === id);
    if (!r || (!queued && handlers.current.judging[id])) return;
    if (dirtyFiles.some((f) => evidenceFiles(r).has(f))) { if (!(await save())) return; }
    setJudging((j) => ({ ...j, [id]: true }));
    try {
      const prevItems = Object.fromEntries(r.checklist.map((it) => [it.id, it.verification?.status ?? "미판정"]));
      const res = await verifyRequirement(projectId, id);
      addSpent(res.usage);
      // 이 화면에서 여러 번 다시 판정해도 처음 판정과 비교한다 (두 번째 판정이 "그대로"로 덮어쓰지 않게)
      setResults((m) => ({ ...m, [id]: {
        from: m[id]?.from ?? res.previous_status ?? r.status, to: res.requirement.status, at: new Date().toISOString(),
        items: m[id]?.items ?? prevItems, count: (m[id]?.count ?? 0) + 1,
      } }));
      setSugs((m) => (m[id]?.state === "applied" ? { ...m, [id]: { ...m[id], judged: true } } : m));
      setChanges((c) => (c ? { ...c, affected: c.affected.map((a) => (a.id === id ? { ...a, rejudged: true } : a)),
                                stale: (c.stale ?? []).filter((x) => x.id !== id) } : c));
      if (reload) await onReload?.();
    } catch (e) { flash(`${id} 판정을 못 했어요: ${e.message}`); }
    finally { setJudging((j) => { const n = { ...j }; delete n[id]; return n; }); }
  };
  // 모두 다시 판정: JUDGE_PARALLEL 개씩 동시에 돌리고, 다 끝나면 결과를 한 번만 새로 읽는다
  const judgeAll = async (ids) => {
    if (dirtyFiles.length && !(await save())) return;
    setJudging((j) => ({ ...j, ...Object.fromEntries(ids.map((id) => [id, true])) }));   // 기다리는 것도 바로 "판정 중"으로
    const queue = [...ids];
    const worker = async () => { while (queue.length) await judge(queue.shift(), { reload: false, queued: true }); };
    await Promise.all(Array.from({ length: Math.min(JUDGE_PARALLEL, ids.length) }, worker));
    await onReload?.();
  };

  const askAI = async (id) => {
    setSugs((s) => ({ ...s, [id]: { state: "running" } }));
    setSugOrder((o) => (o.includes(id) ? o : [...o, id]));
    setAiSel(id); setPanel("ai");
    try {
      const data = await suggestFix(projectId, id);
      addSpent(data.usage);
      setSugs((s) => ({ ...s, [id]: { state: data.hunks.length ? "ready" : "error", data: data.hunks.length ? data : null, error: data.hunks.length ? null : data.summary || "고칠 코드를 찾지 못했어요" } }));
    } catch (e) { setSugs((s) => ({ ...s, [id]: { state: "error", error: e.message } })); }
  };
  const applySug = async (id) => {
    const data = sugs[id]?.data;
    if (!data || !monacoRef.current) return;
    const monaco = monacoRef.current;
    for (const f of [...new Set(data.hunks.map((h) => h.file))]) {
      const model = await ensureModel(f);
      if (broken.current.has(f)) { flash(`${base(f)}를 읽지 못해 적용할 수 없어요.`); return; }
      // 뒤쪽 줄부터 바꿔야 앞쪽 줄 번호가 밀리지 않는다
      const hs = data.hunks.filter((h) => h.file === f).sort((a, b) => b.start_line - a.start_line);
      model.pushEditOperations([], hs.map((h) => {
        const lc = model.getLineCount(), s = Math.min(h.start_line, lc + 1);
        const range = h.end_line < h.start_line
          ? new monaco.Range(s, 1, s, 1)                                  // 끼워 넣기
          : new monaco.Range(s, 1, Math.min(h.end_line, lc), model.getLineMaxColumn(Math.min(h.end_line, lc)));
        return { range, text: h.end_line < h.start_line ? h.new_text + "\n" : h.new_text };
      }), () => null);
    }
    const h0 = data.hunks[0];
    openFile(h0.file, h0.start_line, h0.start_line + Math.max(0, h0.new_text.split("\n").length - 1));
    setSugs((s) => ({ ...s, [id]: { ...s[id], state: "applied", judged: false } }));
  };
  const discardSug = (id) => {
    setSugs((s) => { const n = { ...s }; delete n[id]; return n; });
    setSugOrder((o) => { const n = o.filter((x) => x !== id); setAiSel(n[0] ?? null); return n; });
  };

  const reqIsDirty = (r) => dirtyFiles.some((f) => evidenceFiles(r).has(f));
  const judgeBtn = (r) => {
    const d = reqIsDirty(r);
    if (judging[r.id]) return { label: "판정 중…", disabled: true, dirty: d };
    return { label: d ? "저장하고 다시 판정" : "↻ 다시 판정", disabled: !!busy || running, on: () => judge(r.id), dirty: d };
  };

  useEffect(() => { handlers.current = { showReq, D, active, showDone, reqs, judging, staleIds, save }; });

  // 처음: 가장 심각한 문제의 파일과 그 판정 상세를 연다 (데이터가 온 첫 렌더에서 한 번)
  const [inited, setInited] = useState(false);
  if (D && !inited) {
    setInited(true);
    const first = [...D.problems].filter((p) => p.file).sort((a, b) => STATUS_RANK[a.v.status] - STATUS_RANK[b.v.status])[0];
    if (first) { setTabs([first.file]); setActive(first.file); setReqId(first.req.id); setPanel("detail"); }
  }

  // 판정이 바뀌거나(다시 판정) 코드가 바뀌면 열린 모델의 물결 줄을 다시 그린다 (고친 내용은 그대로 둔다)
  useEffect(() => {
    if (!monacoReady) return;
    Object.entries(models.current).forEach(([f, m]) => setMarkers(m, f));
  }, [D, staleIds, monacoReady]);

  // Monaco 한 번 만들기 (편집 영역이 그려진 뒤)
  const ready = !!D;   // 판정 전에도 코드는 열 수 있다
  useEffect(() => {
    if (!ready) return;
    let disposed = false;
    loadMonaco().then((monaco) => {
      if (disposed || !edDiv.current) return;
      monacoRef.current = monaco;
      // 문법 색은 익숙한 Dark+ 그대로, 바탕·줄 번호·위젯은 SpecPilot 남색으로
      monaco.editor.defineTheme("specpilot-dark", {
        base: "vs-dark", inherit: true, rules: [],
        colors: {
          "editor.background": "#0b1120", "editorGutter.background": "#0b1120",
          "editor.lineHighlightBackground": "#ffffff08", "editor.lineHighlightBorder": "#00000000",
          "editorLineNumber.foreground": "#475569", "editorLineNumber.activeForeground": "#cbd5e1",
          "editor.selectionBackground": "#2563eb55", "editor.inactiveSelectionBackground": "#2563eb30",
          "editorIndentGuide.background1": "#1e293b",
          "editorWidget.background": "#0f172a", "editorWidget.border": "#1e293b",
          "editorHoverWidget.background": "#0f172a", "editorHoverWidget.border": "#1e293b",
          "editorStickyScroll.background": "#0b1120", "editorStickyScrollHover.background": "#16213a",
          "scrollbarSlider.background": "#33415566", "scrollbarSlider.hoverBackground": "#475569aa",
          "editorError.foreground": "#f87171", "editorWarning.foreground": "#fbbf24", "editorInfo.foreground": "#64748b",
        },
      });
      const ed = monaco.editor.create(edDiv.current, {
        theme: "specpilot-dark", automaticLayout: true, glyphMargin: true, fontSize: 13, lineHeight: 20,
        fontFamily: '"JetBrains Mono", Menlo, Consolas, monospace', fontLigatures: false, model: null,
        minimap: { enabled: false }, scrollBeyondLastLine: false, renderLineHighlight: "all",
      });
      edRef.current = ed;
      ed.onDidChangeCursorPosition((e) => setCursor({ line: e.position.lineNumber, col: e.position.column }));
      ed.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => handlers.current.save());   // Ctrl/⌘+S 로 저장
      // 줄 번호 옆 점을 누르면 그 줄을 근거로 쓴 요구사항의 판정 상세
      ed.onMouseDown((e) => {
        if (e.target.type !== monaco.editor.MouseTargetType.GUTTER_GLYPH_MARGIN) return;
        const { D: d, active: f, showDone: sd } = handlers.current;
        const line = e.target.position.lineNumber;
        const hit = d.evidence.filter((x) => x.file === f && x.start === line && (sd || x.v.status !== "구현"))
          .sort((a, b) => STATUS_RANK[a.v.status] - STATUS_RANK[b.v.status])[0];
        if (hit) handlers.current.showReq(hit.req.id);
      });
      setMonacoReady(true);
    }).catch((e) => setToast(e.message));
    return () => { disposed = true; decos.current = null; edRef.current?.dispose(); edRef.current = null; setMonacoReady(false); };
  }, [ready]);

  // 파일 열기: 모델 → 근거 줄 점
  useEffect(() => {
    if (!monacoReady || !active || !D) return;
    let cancelled = false;
    const monaco = monacoRef.current, ed = edRef.current;
    (async () => {
      const model = await ensureModel(active);
      if (cancelled || !edRef.current) return;
      if (!startReveal.current) {
        startReveal.current = true;
        if (!reveal.current) {
          const p = D.problems.find((x) => x.file === active && x.req.id === reqId);
          if (p) reveal.current = { file: active, start: p.start, end: p.end };
        }
      }
      if (ed.getModel() !== model) ed.setModel(model);
      ed.updateOptions({ readOnly: broken.current.has(active) });
      const lc = model.getLineCount(), clamp = (n) => Math.max(1, Math.min(n, lc));
      const byLine = {};
      D.evidence.filter((e) => e.file === active && (showDone || e.v.status !== "구현")).forEach((e) => (byLine[e.start] ??= []).push(e));
      const list = Object.entries(byLine).map(([line, es]) => ({
        range: new monaco.Range(clamp(+line), 1, clamp(+line), 1),
        options: {
          glyphMarginClassName: `sp-glyph sp-g-${GLYPH[worstOf(es.map((e) => e.v.status))]}`,
          glyphMarginHoverMessage: es.map((e) => ({ value: `**${e.req.id}** ${e.req.feature} — ${e.v.status}\n\n${e.item.description}\n\n_클릭하면 판정 상세_` })),
          stickiness: monaco.editor.TrackedRangeStickiness.NeverGrowsWhenTypingAtEdges,
        },
      }));
      decos.current?.clear();
      decos.current = ed.createDecorationsCollection(list);
      if (reveal.current?.file === active) {
        const { start, end } = reveal.current; reveal.current = null;
        ed.setSelection(new monaco.Range(clamp(start), 1, clamp(end), model.getLineMaxColumn(clamp(end))));
        ed.revealLinesInCenterIfOutsideViewport(clamp(start), clamp(end));
      }
    })();
    return () => { cancelled = true; };
  }, [monacoReady, active, D, projectId, revealTick, showDone, reqId, codeRev]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { try { localStorage.setItem("sp-ide-panel-h", String(panelH)); } catch { /* 저장 못 해도 동작에는 상관없음 */ } }, [panelH]);
  const startResize = (e) => {
    e.preventDefault();
    const col = colRef.current.getBoundingClientRect();
    const move = (ev) => { setPanelMax(false); setPanelH(Math.round(Math.max(120, Math.min(col.bottom - ev.clientY, col.height - 120)))); };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); document.body.style.cursor = ""; };
    document.body.style.cursor = "row-resize";
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };
  useEffect(() => { if (!toast) return; const t = setTimeout(() => setToast(null), 5000); return () => clearTimeout(t); }, [toast]);
  // 저장 안 한 수정이 있으면 페이지를 떠날 때 묻는다
  useEffect(() => {
    if (!dirtyFiles.length) return;
    const onLeave = (e) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", onLeave);
    return () => window.removeEventListener("beforeunload", onLeave);
  }, [dirtyFiles.length]);

  if (!D) return <Center><p className="text-[#7c8aa5]">코드를 불러오는 중…</p></Center>;
  // 판정 전에도 올린 코드는 보고 고칠 수 있다. 판정하면 문제 위치가 코드 위에 표시된다
  const unverified = !D.verified;

  const errs = D.problems.filter((p) => p.sev === "error").length, warns = D.problems.length - errs;
  const closeTab = (f) => {
    if (dirty[f] && !window.confirm(`${base(f)}에 저장 안 한 수정이 있어요. 탭을 닫아도 수정은 남아 있고, 다시 열면 보여요.`)) return;
    const i = tabs.indexOf(f); const next = tabs.filter((x) => x !== f);
    setTabs(next); if (active === f) setActive(next.length ? next[Math.max(0, i - 1)] : null);
  };
  const req = reqId ? reqs.find((r) => r.id === reqId) : null;
  const probGroups = Object.entries(D.problems.reduce((g, p, i) => { (g[p.file ?? ""] ??= []).push([p, i]); return g; }, {})).sort(([a], [b]) => (a === "") - (b === "") || a.localeCompare(b));
  const shownReqs = reqs.filter((r) => showDone ? r.status !== "미판정" : sevOf(r.status) || results[r.id]);
  const order = showDone ? [...PROBLEM_ORDER, "구현"] : PROBLEM_ORDER;
  const doneN = reqs.filter((r) => r.status === "구현").length;
  // 바뀐 파일 표시: 저장 안 함(●), 이번 버전에서 바뀜(M)
  const mods = {};
  for (const f of changes?.files ?? []) if (f.status !== "deleted") mods[f.file] = "M";
  for (const f of dirtyFiles) mods[f] = "●";
  // 코드 버전이 없으면(처음 올린 코드만) 기획서 수정본으로 생긴 목록만 보여 준다
  const staleView = changes ?? (reqStale.length ? { version: null, source: null, files: [], affected: [], stale: reqStale, estimate: null } : null);
  const pendingN = (changes?.stale ?? []).filter((x) => isMust(x) && !results[x.id]).length;

  // 요구사항 줄 옆 상태: 판정 중 / 추천 중 / 다시 판정 결과 / 추천 도착
  const badgeOf = (r) => {
    const a = sugs[r.id]?.state, res = results[r.id];
    if (judging[r.id]) return <span className="shrink-0 text-[11px] text-[#7c8aa5]">판정 중…</span>;
    if (a === "running") return <span className="shrink-0 text-[11px] text-[#5eead4]">추천 받는 중…</span>;
    if (res) return <Tag color={res.from === res.to ? STALE : STATUS_COLOR[res.to]}>{res.from === res.to ? "그대로" : `→ ${res.to}`}</Tag>;
    if (a === "ready") return <Tag color={TEAL}>추천 도착</Tag>;
    if (a === "applied") return <Tag color={TEAL}>추천 적용</Tag>;
    return null;
  };

  // 판정 상세의 버튼과 안내
  const actFor = (r) => {
    const s = sugs[r.id];
    const canAI = AI_OK.has(r.status);
    return {
      judge: judgeBtn(r),
      ai: canAI ? (!s || s.state === "error" ? { label: "✦ AI 수정 코드 추천", on: () => askAI(r.id) }
        : s.state === "running" ? { label: "추천 받는 중…", disabled: true }
        : { label: "추천 보기", on: () => { setAiSel(r.id); setPanel("ai"); } }) : null,
      help: r.status === "확인필요"
        ? "확인필요는 근거가 모자란 경우라 AI 추천이 없어요. 코드 위치를 직접 확인해 주세요. 다시 판정은 이 요구사항 하나만 돌려요."
        : canAI ? "다시 판정은 이 요구사항 하나만 돌려요. 추천 코드는 [에디터에 적용]을 눌러야 코드에 들어가요." : "다시 판정은 이 요구사항 하나만 돌려요.",
      result: results[r.id] ?? null,
      more: (() => {
        if (!results[r.id]) return null;
        const fs = evidenceFiles(r);
        const ids = (changes?.stale ?? []).filter((x) => x.reason === "changed" && x.id !== r.id && !results[x.id] && !judging[x.id]
          && x.files.some((f) => fs.has(f))).map((x) => x.id);
        return ids.length ? { n: ids.length, on: () => judgeAll(ids), disabled: !!busy || running } : null;
      })(),
    };
  };

  return (
    <div className={`flex flex-col overflow-hidden bg-[#0b1120] text-[13px] text-[#cbd5e1] ${full ? "fixed inset-0 z-[60]" : "h-[calc(100vh-96px)] min-h-[560px] rounded-2xl shadow-lg shadow-slate-900/10 ring-1 ring-slate-900/10"}`}>
      <div className="flex min-h-11 shrink-0 flex-wrap items-center gap-x-3 gap-y-1 border-b border-[#1e293b] bg-[#0f172a] px-4 py-1.5">
        <span className="font-semibold text-white">코드 수정</span>
        <span className="text-[12px] text-[#7c8aa5]">판정을 코드 위에서 보고, 고친 뒤 고른 요구사항만 다시 판정해요</span>
        {full && <span className="truncate text-[12px] text-[#94a3b8]">· {projectName}</span>}
        <span className="ml-auto flex flex-wrap items-center gap-2">
          {dirtyFiles.length > 0 ? (
            <>
              <span className="text-[12px] text-[#fbbf24]">● 저장 안 한 수정 · {dirtyFiles.map(base).join(", ")}</span>
              <button onClick={revert} disabled={!!busy} className={BTN_GHOST}>되돌리기</button>
              <button onClick={save} disabled={!!busy} className={BTN_PRIMARY} title="Ctrl/⌘+S">{busy === "save" ? "저장 중…" : "저장"}</button>
            </>
          ) : changes && (
            <span className="text-[12px] text-[#7c8aa5]">코드 v{changes.version} · {SOURCE_LABEL[changes.source] ?? changes.source} {hhmm(changes.created_at)}{pendingN ? ` · 다시 판정 안 한 요구사항 ${pendingN}개` : ""}</span>
          )}
          <span className="relative">
            {downloadMenu && <span className="fixed inset-0 z-10" onClick={() => setDownloadMenu(false)} />}
            {downloadMenu && (
              <span className="absolute right-0 top-[34px] z-20 flex w-52 flex-col rounded-md bg-[#0f172a] py-1 shadow-lg ring-1 ring-[#334155]">
                <button onClick={() => download(true)} className="px-3 py-1.5 text-left text-[12px] text-[#cbd5e1] hover:bg-white/5">바뀐 파일만
                  <span className="block text-[11px] text-[#7c8aa5]">마지막으로 올린 코드 이후 고친 파일. 내 폴더에 덮어쓰면 돼요</span></button>
                <button onClick={() => download(false)} className="px-3 py-1.5 text-left text-[12px] text-[#cbd5e1] hover:bg-white/5">전체 코드</button>
              </span>
            )}
            <button onClick={() => setDownloadMenu((v) => !v)} disabled={!!busy || !changes} title={changes ? "서버에서 고친 코드를 내 PC 로 받아요" : "아직 고친 코드가 없어요"}
              className="flex h-[30px] items-center gap-1.5 rounded-md px-2.5 text-[12px] text-[#94a3b8] ring-1 ring-[#1e293b] hover:text-white disabled:opacity-50">
              <Download className="h-3.5 w-3.5" />내려받기 ▾
            </button>
          </span>
          <input ref={uploadRef} type="file" accept=".zip" className="hidden" onChange={(e) => { reupload(e.target.files?.[0]); e.target.value = ""; }} />
          <input ref={folderRef} type="file" webkitdirectory="" directory="" multiple className="hidden" onChange={(e) => { reuploadFolder(e.target.files); e.target.value = ""; }} />
          <span className="relative">
          {uploadMenu && <span className="fixed inset-0 z-10" onClick={() => setUploadMenu(false)} />}
          {uploadMenu && (
            <span className="absolute right-0 top-[34px] z-20 flex w-44 flex-col rounded-md bg-[#0f172a] py-1 shadow-lg ring-1 ring-[#334155]">
              <button onClick={() => { setUploadMenu(false); uploadRef.current?.click(); }} className="px-3 py-1.5 text-left text-[12px] text-[#cbd5e1] hover:bg-white/5">zip 파일 고르기</button>
              <button onClick={() => { setUploadMenu(false); folderRef.current?.click(); }} className="px-3 py-1.5 text-left text-[12px] text-[#cbd5e1] hover:bg-white/5">폴더 고르기
                <span className="block text-[11px] text-[#7c8aa5]">코드 파일만 묶어서 올려요</span></button>
            </span>
          )}
          <button onClick={() => setUploadMenu((v) => !v)} disabled={!!busy} className="flex h-[30px] items-center gap-1.5 rounded-md bg-blue-500/10 px-2.5 text-[12px] text-[#93c5fd] ring-1 ring-blue-500/40 hover:bg-blue-500/20 disabled:opacity-50">
            <Upload className="h-3.5 w-3.5" />{busy === "upload" ? "올리는 중…" : "코드 다시 올리기 ▾"}
          </button>
          </span>
          {!unverified && <button onClick={() => setShowDone((v) => !v)} className={`h-[30px] rounded-md px-2.5 text-[12px] ring-1 ${showDone ? "bg-white/10 text-white ring-white/20" : "text-[#94a3b8] ring-[#1e293b] hover:text-white"}`}>{showDone ? "✓ 구현도 보는 중" : `구현 ${doneN}개 숨김`}</button>}
          <button onClick={() => setFull((v) => !v)} className="flex h-[30px] items-center gap-1.5 rounded-md px-2.5 text-[12px] text-[#94a3b8] ring-1 ring-[#1e293b] hover:text-white" title={full ? "원래대로 (Esc)" : "화면을 꽉 채워 보기"}>
            {full ? <><Minimize2 className="h-3.5 w-3.5" />원래대로 <kbd className="text-[10px] text-[#64748b]">Esc</kbd></> : <><Maximize2 className="h-3.5 w-3.5" />전체 화면</>}
          </button>
        </span>
      </div>
      <div className="flex min-h-0 flex-1">
        {/* 탐색기 */}
        <div className={`flex ${full ? "w-72" : "w-64"} shrink-0 flex-col bg-[#0f172a]`}>
          <div className="sp-scroll min-h-0 flex-1 overflow-auto pb-2">
            {staleView && (
              <ChangedSection changes={staleView} reqs={reqs} judging={judging} results={results} busy={!!busy || running} compact={!full}
                onJudge={judge} onJudgeAll={judgeAll} onPick={openReq} onOpenFile={(f) => openFile(f)}
                halfStatus={running ? batchStatusText(progress) : null} rejudgeCost={rejudgeCost}
                onJudgeHalf={onJudgeHalf && (async (ids) => {
                  if (dirtyFiles.length && !(await save())) return;   // 서버는 저장된 코드로 판정한다
                  await onJudgeHalf(ids);
                })} />
            )}
            {unverified ? (
              <div className="border-b border-white/10 px-4 py-3 text-[12px] leading-5 text-[#94a3b8]">
                <p className="font-semibold text-white">아직 판정 전이에요</p>
                <p className="mt-0.5">올린 코드는 지금 보고 고치거나 새로 올릴 수 있어요. 판정하면 문제 위치가 코드 위에 표시돼요.</p>
                {onNeedVerify && <button onClick={onNeedVerify} className="mt-1 text-[#60a5fa] hover:underline">검증 결과 탭에서 판정하기 →</button>}
              </div>
            ) : (
            <Section title={`${showDone ? "요구사항" : "고칠 요구사항"} · ${shownReqs.length}`} open={sec.reqs} onToggle={() => setSec((s) => ({ ...s, reqs: !s.reqs }))}>
              <ul className="pb-1">
                {order.map((st) => {
                  // 다시 판정해서 구현이 된 요구사항도 원래 자리에 남겨 결과를 보여 준다
                  const list = shownReqs.filter((r) => (results[r.id] && !showDone ? results[r.id].from : r.status) === st);
                  if (!list.length) return null;
                  return (
                    <li key={st}>
                      <p className="flex h-[20px] items-center gap-1.5 pl-4 text-[11px]" style={{ color: STATUS_COLOR[st] }}>{st} <span className="text-[#7c8aa5]">{list.length}</span></p>
                      {list.map((r) => (
                        <button key={r.id} onClick={() => openReq(r)} title={r.feature} className={`flex h-[22px] w-full items-center gap-1.5 pl-5 pr-3 text-left ${reqId === r.id ? "bg-[#1d2b4a] text-white" : "hover:bg-[#16213a]"}`}>
                          <Dot status={r.status} /><span className="w-24 shrink-0 truncate font-mono text-[11px] text-[#7c8aa5]">{r.id}</span><span className="min-w-0 flex-1 truncate">{r.feature}</span>{badgeOf(r)}
                        </button>
                      ))}
                    </li>
                  );
                })}
                {!shownReqs.length && <li className="px-5 py-1 text-[12px] text-[#7c8aa5]">고칠 요구사항이 없어요 ✓</li>}
                {doneN > 0 && <li><button onClick={() => setShowDone((v) => !v)} className="px-5 py-1 text-[12px] text-[#60a5fa] hover:underline">{showDone ? "구현 숨기기" : `구현 ${doneN}개 숨김 · 보기`}</button></li>}
              </ul>
            </Section>
            )}
            <Section title={`파일 · ${D.files.length}`} open={sec.files} onToggle={() => setSec((s) => ({ ...s, files: !s.files }))}>
              <FileTree files={D.files} active={active} fileSev={D.fileSev} mods={mods} onOpen={(f) => openFile(f)} />
              {!D.files.length && <p className="px-5 py-1 text-[12px] leading-5 text-[#7c8aa5]">이 코드 형식은 판정 전에는 파일 목록을 만들 수 없어요. 판정하면 근거로 쓴 파일이 여기에 나와요.</p>}
            </Section>
          </div>
        </div>
        {/* 편집 영역 */}
        <div ref={colRef} className="flex min-w-0 flex-1 flex-col">
          <div className="sp-scroll flex h-[35px] shrink-0 overflow-x-auto bg-[#0f172a]">
            {tabs.map((f) => {
              const on = f === active, s = D.fileSev[f];
              return (
                <div key={f} className={`group flex h-full shrink-0 items-center gap-1.5 border-r border-[#0f172a] pl-3 pr-1.5 ${on ? "bg-[#0b1120] text-white" : "bg-[#111a2e] text-[#7c8aa5]"}`} style={on ? { boxShadow: "inset 0 1px 0 #3b82f6" } : undefined}>
                  <button onClick={() => setActive(f)} className="flex items-center gap-1.5"><FileIcon path={f} /><span style={{ color: sevColor(s?.sev) }}>{base(f)}</span></button>
                  <button aria-label={dirty[f] ? "저장 안 함 · 닫기" : "닫기"} onClick={() => closeTab(f)} className={`flex h-5 w-5 items-center justify-center rounded hover:bg-white/10 ${on || dirty[f] ? "" : "invisible group-hover:visible"}`}>
                    {dirty[f] ? <span className="text-white group-hover:hidden">●</span> : null}<X className={`h-3.5 w-3.5 ${dirty[f] ? "hidden group-hover:block" : ""}`} />
                  </button>
                </div>
              );
            })}
          </div>
          <div className="flex h-[22px] shrink-0 items-center gap-1 overflow-hidden px-4 text-[12px] text-[#94a3b8]">
            {active && active.split("/").map((p, i, a) => <span key={i} className="flex items-center gap-1"><span className={i === a.length - 1 ? "text-[#cbd5e1]" : ""}>{p}</span>{i < a.length - 1 && <span className="text-[#475569]">›</span>}</span>)}
          </div>
          <div className="relative min-h-0 flex-1">
            <div ref={edDiv} className="absolute inset-0" />
            {!active && <div className="absolute inset-0 z-10 flex items-center justify-center bg-[#0b1120] text-[#7c8aa5]">{unverified ? "왼쪽에서 파일을 여세요" : "왼쪽에서 요구사항이나 파일을 여세요"}</div>}
            {loadingFile && <div className="absolute right-4 top-2 z-20 rounded bg-[#0f172a] px-2 py-1 text-[12px] text-[#7c8aa5] ring-1 ring-white/10">불러오는 중… {base(loadingFile)}</div>}
            {toast && <div className="absolute bottom-3 right-3 z-30 w-96 rounded bg-[#0f172a] p-3 shadow-2xl ring-1 ring-[#1e293b]"><span className="text-[#60a5fa]">ⓘ</span> {toast}</div>}
          </div>
          {/* 아래 패널 */}
          <div className="relative flex shrink-0 flex-col border-t border-[#1e293b]" style={panelMax ? { height: "calc(100% - 57px)" } : { height: panelH }}>
            <div role="separator" aria-orientation="horizontal" aria-label="패널 높이 조절" title="끌어서 높이 조절 · 두 번 누르면 크게/원래대로"
              onPointerDown={startResize} onDoubleClick={() => setPanelMax((v) => !v)}
              className="absolute -top-[3px] left-0 right-0 z-20 h-[6px] cursor-row-resize transition-colors hover:bg-blue-500/70" />
            <div className="flex h-[35px] shrink-0 items-center gap-6 px-5 text-[11px]">
              {[["problems", <>문제 <span className="ml-1 rounded-full bg-[#1e293b] px-1.5 text-white">{D.problems.length}</span></>], ["detail", "판정 상세"], ["ai", <>AI 추천 {sugOrder.length > 0 && <span className="ml-1 rounded-full bg-[#5eead4]/20 px-1.5 text-[#5eead4]">{sugOrder.length}</span>}</>]].map(([k, label]) => (
                <button key={k} onClick={() => setPanel(k)} className={`h-full border-b ${panel === k ? "border-white text-white" : "border-transparent text-[#7c8aa5] hover:text-[#cbd5e1]"}`}>{label}</button>
              ))}
              <button onClick={() => setPanelMax((v) => !v)} className="ml-auto rounded px-2 py-0.5 text-[12px] text-[#94a3b8] hover:bg-white/10 hover:text-white" title={panelMax ? "원래 크기로" : "패널을 크게"}>{panelMax ? "⤡ 원래대로" : "⤢ 크게 보기"}</button>
            </div>
            <div className="sp-scroll min-h-0 flex-1 overflow-auto px-2 pb-2">
              {panel === "detail" ? <ReqDetail req={req} onOpenFile={openFile} act={req ? actFor(req) : null} />
                : panel === "ai" ? <AiPanel order={sugOrder} sugs={sugs} sel={aiSel} reqs={reqs} texts={texts.current} results={results} onSel={setAiSel} onApply={applySug} onDiscard={discardSug} onShowDetail={showReq} judgeBtn={judgeBtn} />
                : unverified ? <p className="px-3 py-2 text-[12px] text-[#7c8aa5]">판정하면 기획서와 다른 곳이 여기에 문제로 나와요.</p>
                : probGroups.map(([file, ps]) => (
                <div key={file}>
                  <p className="flex items-center gap-1.5 px-2 py-0.5"><ChevronDown className="h-3.5 w-3.5" />{file ? <><FileIcon path={file} /><span className="text-white">{base(file)}</span><span className="text-[12px] text-[#7c8aa5]">{file.split("/").slice(-2, -1)}</span></> : <span className="text-white">근거 코드를 못 찾은 항목</span>}<span className="rounded-full bg-[#1e293b] px-1.5 text-[11px] text-white">{ps.length}</span></p>
                  {ps.map(([p, i]) => (
                    <button key={i} onClick={() => { if (p.file) openFile(p.file, p.start, p.end); setReqId(p.req.id); }} className="flex w-full items-baseline gap-2 py-0.5 pl-9 pr-2 text-left hover:bg-[#16213a]">
                      <SevIcon sev={p.sev} stale={staleIds.has(p.req.id)} /><span className="truncate">{p.item.description}</span>
                      {staleIds.has(p.req.id) && <span className="shrink-0 text-[11px] text-[#94a3b8]">코드 바뀜 · 다시 판정 전</span>}
                      <span className="shrink-0 text-[#7c8aa5]">SpecPilot({p.req.id})</span>{p.file && <span className="shrink-0 text-[#7c8aa5]">[줄 {p.start}]</span>}
                    </button>
                  ))}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
      {/* 상태 표시줄 */}
      <div className="flex h-[22px] shrink-0 items-center bg-blue-600 text-[12px] text-white">
        <button onClick={() => setPanel("problems")} className="px-2 hover:bg-white/10">ⓧ {errs}&nbsp; ⚠ {warns}</button>
        <span className="px-2">요구사항 {reqs.length} · 고칠 것 {reqs.filter((r) => sevOf(r.status)).length}</span>
        <span className="ml-auto flex items-center">
          {spent.calls > 0 && <span className="px-2" title="이 화면에서 다시 판정·AI 추천에 쓴 LLM">LLM {spent.calls}회 · ${spent.cost.toFixed(3)}</span>}
          {active && <span className="px-2">줄 {cursor.line}, 열 {cursor.col}</span>}
          {active && <span className="px-2">{`{ } ${LANG_LABEL[langOf(active)]}`}</span>}
        </span>
      </div>
    </div>
  );
}
