// 코드 검토 탭: 검증 판정을 코드 위에 VS Code 방식으로 보여 준다 (읽기 전용).
// 코드 구조(코드 지도)는 "코드 분석" 탭이 맡으므로 여기서는 파일 목록에만 쓴다.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronRight, Maximize2, Minimize2, X } from "lucide-react";
import { getCodemap, getSource } from "../../api/analysis";
import { loadMonaco } from "./monaco";
import "./codeReview.css";

const STATUS_COLOR = { "구현": "#10b981", "부분구현": "#f59e0b", "불일치": "#f43f5e", "미구현 후보": "#be123c", "확인필요": "#8b5cf6", "미판정": "#64748b" };
const STATUS_RANK = { "미구현 후보": 0, "불일치": 1, "확인필요": 2, "부분구현": 3, "미판정": 4, "구현": 5 };
const PROBLEM_ORDER = ["미구현 후보", "불일치", "확인필요", "부분구현"];
const GLYPH = { "구현": "done", "부분구현": "partial", "확인필요": "review", "불일치": "bad", "미구현 후보": "bad" };
const ERR = "#f87171", WARN = "#fbbf24";
const sevOf = (s) => (s === "불일치" || s === "미구현 후보" ? "error" : s === "부분구현" || s === "확인필요" ? "warning" : null);
const sevColor = (s) => (s === "error" ? "#fb7185" : s === "warning" ? WARN : undefined);
const worstOf = (list) => [...list].sort((a, b) => (STATUS_RANK[a] ?? 9) - (STATUS_RANK[b] ?? 9))[0];
const LANG = { java: "java", js: "javascript", jsx: "javascript", mjs: "javascript", ts: "typescript", tsx: "typescript", html: "html", vue: "html", css: "css", scss: "scss", yml: "yaml", yaml: "yaml", xml: "xml", json: "json", properties: "ini", md: "markdown", py: "python" };
const LANG_LABEL = { java: "Java", javascript: "JavaScript", typescript: "TypeScript", html: "HTML", css: "CSS", scss: "SCSS", yaml: "YAML", xml: "XML", json: "JSON", ini: "Properties", markdown: "Markdown", python: "Python", plaintext: "텍스트" };
const langOf = (p) => LANG[p.split(".").pop().toLowerCase()] ?? "plaintext";
const base = (p) => p.split("/").pop();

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
const SevIcon = ({ sev }) => <span style={{ color: sev === "error" ? ERR : WARN }}>{sev === "error" ? "ⓧ" : "⚠"}</span>;
const Chip = ({ status }) => <span className="shrink-0 rounded px-1.5 text-[11px]" style={{ color: STATUS_COLOR[status], background: STATUS_COLOR[status] + "22" }}>{status}</span>;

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
function FileTree({ files, active, fileSev, onOpen }) {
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
        const s = fileSev[child];
        rows.push(
          <li key={child}><button onClick={() => onOpen(child)} className={`flex h-[22px] w-full items-center gap-1.5 pr-3 text-left ${child === active ? "bg-[#1d2b4a] text-white" : "hover:bg-[#16213a]"}`} style={{ paddingLeft: 12 + depth * 10 }}>
            <FileIcon path={child} /><span className="truncate" style={{ color: sevColor(s?.sev) }}>{name}</span>
            {s && <span className="ml-auto text-[12px]" style={{ color: sevColor(s.sev) }}>{s.n}</span>}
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

/* ---------- 아래 패널: 판정 상세 ---------- */
function ReqDetail({ req, onOpenFile }) {
  if (!req) return <p className="px-3 py-2 text-[#7c8aa5]">왼쪽 "고칠 요구사항", 줄 번호 옆 점, 문제 줄을 누르면 여기에 판정이 나와요.</p>;
  return (
    <div className="space-y-2 px-3 py-2">
      <p className="flex flex-wrap items-center gap-2"><Dot status={req.status} /><span className="font-mono text-[12px] text-[#7c8aa5]">{req.id}</span><b className="text-[15px] text-white">{req.feature}</b><Chip status={req.status} /></p>
      {req.expected_result && <p className="text-[12px] text-[#94a3b8]">기대 결과 · {req.expected_result}</p>}
      {req.checklist.map((it) => {
        const v = it.verification, st = v?.status ?? "미판정";
        return (
          <div key={it.id} className="rounded border border-white/10 px-3 py-2">
            <p className="flex items-baseline gap-2"><Chip status={st} /><span className="text-white">{it.description}</span></p>
            {v && <p className="mt-1 text-[12px] leading-5 text-[#94a3b8]">{v.reason}</p>}
            {v?.evidence.map((e, i) => <button key={i} onClick={() => onOpenFile(e.file, e.start_line, e.end_line)} className="mt-1 block text-left font-mono text-[12px] text-[#60a5fa] hover:underline">{e.file.split("/").slice(-2).join("/")}:{e.start_line}–{e.end_line} <span className="font-sans text-[#7c8aa5]">{e.note}</span></button>)}
          </div>
        );
      })}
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
export default function CodeReview({ projectId, projectName, requirements: reqs, onNeedVerify, onFullChange }) {
  // 코드 지도는 파일 목록을 채우는 데만 쓴다. 지원하지 않는 프로젝트면 근거 파일만 보여 준다.
  const [cmFiles, setCmFiles] = useState(null);
  useEffect(() => {
    let off = false;
    getCodemap(projectId)
      .then((cm) => !off && setCmFiles(cm?.supported ? Object.values(cm.nodes).map((n) => n.file) : []))
      .catch(() => !off && setCmFiles([]));
    return () => { off = true; };
  }, [projectId]);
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

  const colRef = useRef(null), edDiv = useRef(null), edRef = useRef(null), monacoRef = useRef(null);
  const startReveal = useRef(false), models = useRef({}), texts = useRef({}), decos = useRef(null), reveal = useRef(null);
  const handlers = useRef({});

  const openFile = useCallback((file, start, end) => {
    if (start) { reveal.current = { file, start, end: end ?? start }; setRevealTick((n) => n + 1); }
    setTabs((ts) => (ts.includes(file) ? ts : [...ts, file])); setActive(file);
  }, []);
  const showReq = useCallback((id) => { setReqId(id); setPanel("detail"); }, []);
  const openReq = useCallback((r) => { showReq(r.id); const e = firstEvidence(r); if (e) openFile(e.file, e.start, e.end); }, [showReq, openFile]);
  useEffect(() => { handlers.current = { showReq, D, active, showDone }; });

  // 처음: 가장 심각한 문제의 파일과 그 판정 상세를 연다 (데이터가 온 첫 렌더에서 한 번)
  const [inited, setInited] = useState(false);
  if (D && !inited) {
    setInited(true);
    const first = [...D.problems].filter((p) => p.file).sort((a, b) => STATUS_RANK[a.v.status] - STATUS_RANK[b.v.status])[0];
    if (first) { setTabs([first.file]); setActive(first.file); setReqId(first.req.id); setPanel("detail"); }
  }

  // 판정 데이터가 바뀌면(다시 검증) 만들어 둔 모델의 물결 줄이 낡으므로 버린다
  useEffect(() => () => { Object.values(models.current).forEach((m) => m.dispose()); models.current = {}; }, [D]);

  // Monaco 한 번 만들기 (편집 영역이 그려진 뒤)
  const ready = !!D?.verified;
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
          "editorError.foreground": "#f87171", "editorWarning.foreground": "#fbbf24",
        },
      });
      const ed = monaco.editor.create(edDiv.current, {
        theme: "specpilot-dark", automaticLayout: true, glyphMargin: true, fontSize: 13, lineHeight: 20,
        fontFamily: '"JetBrains Mono", Menlo, Consolas, monospace', fontLigatures: false, model: null,
        minimap: { enabled: false }, scrollBeyondLastLine: false, renderLineHighlight: "all", readOnly: true,
      });
      edRef.current = ed;
      ed.onDidChangeCursorPosition((e) => setCursor({ line: e.position.lineNumber, col: e.position.column }));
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

  // 파일 열기: 내용 읽기 → 모델 → 물결 줄 + 근거 줄 점
  useEffect(() => {
    if (!monacoReady || !active || !D) return;
    let cancelled = false;
    const monaco = monacoRef.current, ed = edRef.current;
    (async () => {
      if (texts.current[active] === undefined) {
        setLoadingFile(active);
        try { texts.current[active] = await fetchFile(projectId, active); }
        catch (e) { texts.current[active] = `// 파일을 읽지 못했어요: ${e.message}`; }
        setLoadingFile(null);
      }
      if (cancelled || !edRef.current) return;
      if (!startReveal.current) {
        startReveal.current = true;
        if (!reveal.current) {
          const p = D.problems.find((x) => x.file === active && x.req.id === reqId);
          if (p) reveal.current = { file: active, start: p.start, end: p.end };
        }
      }
      let model = models.current[active];
      if (!model) {
        const uri = monaco.Uri.parse("file:///" + active);
        monaco.editor.getModel(uri)?.dispose();
        model = monaco.editor.createModel(texts.current[active], langOf(active), uri);
        models.current[active] = model;
        const lc = model.getLineCount(), clamp = (n) => Math.max(1, Math.min(n, lc));
        monaco.editor.setModelMarkers(model, "specpilot", D.problems.filter((p) => p.file === active).map((p) => ({
          startLineNumber: clamp(p.start), endLineNumber: clamp(p.end),
          startColumn: model.getLineFirstNonWhitespaceColumn(clamp(p.start)) || 1, endColumn: model.getLineMaxColumn(clamp(p.end)),
          severity: p.sev === "error" ? monaco.MarkerSeverity.Error : monaco.MarkerSeverity.Warning,
          message: `${p.item.description}\n판정: ${p.v.status} — ${p.v.reason}`, source: `SpecPilot(${p.req.id})`,
        })));
      }
      ed.setModel(model);
      const lc = model.getLineCount(), clamp = (n) => Math.max(1, Math.min(n, lc));
      const byLine = {};
      D.evidence.filter((e) => e.file === active && (showDone || e.v.status !== "구현")).forEach((e) => (byLine[e.start] ??= []).push(e));
      const list = Object.entries(byLine).map(([line, es]) => ({
        range: new monaco.Range(clamp(+line), 1, clamp(+line), 1),
        options: {
          glyphMarginClassName: `sp-glyph sp-g-${GLYPH[worstOf(es.map((e) => e.v.status))]}`,
          glyphMarginHoverMessage: es.map((e) => ({ value: `**${e.req.id}** ${e.req.feature} — ${e.v.status}\n\n${e.item.description}\n\n_클릭하면 판정 상세_` })),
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
  }, [monacoReady, active, D, projectId, revealTick, showDone, reqId]);

  useEffect(() => { try { localStorage.setItem("sp-ide-panel-h", String(panelH)); } catch { /* 저장 못 해도 동작에는 상관없음 */ } }, [panelH]);
  const startResize = (e) => {
    e.preventDefault();
    const col = colRef.current.getBoundingClientRect();
    const move = (ev) => { setPanelMax(false); setPanelH(Math.round(Math.max(120, Math.min(col.bottom - ev.clientY, col.height - 120)))); };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); document.body.style.cursor = ""; };
    document.body.style.cursor = "row-resize";
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };
  useEffect(() => { if (!toast) return; const t = setTimeout(() => setToast(null), 4000); return () => clearTimeout(t); }, [toast]);

  if (!D) return <Center><p className="text-[#7c8aa5]">코드를 불러오는 중…</p></Center>;
  if (!D.verified) return (
    <Center>
      <p className="text-white">아직 검증 결과가 없어요.</p>
      <p className="text-[#7c8aa5]">검증을 실행하면 여기서 코드 위에 판정이 보여요.</p>
      {onNeedVerify && <button onClick={onNeedVerify} className="mt-1 text-[#60a5fa] hover:underline">검증 결과 탭으로 →</button>}
    </Center>
  );

  const errs = D.problems.filter((p) => p.sev === "error").length, warns = D.problems.length - errs;
  const closeTab = (f) => {
    const i = tabs.indexOf(f); const next = tabs.filter((x) => x !== f);
    setTabs(next); if (active === f) setActive(next.length ? next[Math.max(0, i - 1)] : null);
  };
  const req = reqId ? reqs.find((r) => r.id === reqId) : null;
  const probGroups = Object.entries(D.problems.reduce((g, p, i) => { (g[p.file ?? ""] ??= []).push([p, i]); return g; }, {})).sort(([a], [b]) => (a === "") - (b === "") || a.localeCompare(b));
  const shownReqs = reqs.filter((r) => showDone ? r.status !== "미판정" : sevOf(r.status));
  const order = showDone ? [...PROBLEM_ORDER, "구현"] : PROBLEM_ORDER;
  const doneN = reqs.filter((r) => r.status === "구현").length;

  return (
    <div className={`flex flex-col overflow-hidden bg-[#0b1120] text-[13px] text-[#cbd5e1] ${full ? "fixed inset-0 z-[60]" : "h-[calc(100vh-96px)] min-h-[560px] rounded-2xl shadow-lg shadow-slate-900/10 ring-1 ring-slate-900/10"}`}>
      <div className="flex h-11 shrink-0 items-center gap-3 border-b border-[#1e293b] bg-[#0f172a] px-4">
        <span className="font-semibold text-white">코드 검토</span>
        <span className="text-[12px] text-[#7c8aa5]">검증 판정을 코드 위에서 봐요 · 읽기 전용</span>
        {full && <span className="truncate text-[12px] text-[#94a3b8]">· {projectName}</span>}
        <button onClick={() => setShowDone((v) => !v)} className={`ml-auto rounded-md px-2.5 py-1 text-[12px] ring-1 ${showDone ? "bg-white/10 text-white ring-white/20" : "text-[#94a3b8] ring-[#1e293b] hover:text-white"}`}>{showDone ? "✓ 구현도 보는 중" : `구현 ${doneN}개 숨김`}</button>
        <button onClick={() => setFull((v) => !v)} className="flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[12px] text-[#94a3b8] ring-1 ring-[#1e293b] hover:text-white" title={full ? "원래대로 (Esc)" : "화면을 꽉 채워 보기"}>
          {full ? <><Minimize2 className="h-3.5 w-3.5" />원래대로 <kbd className="text-[10px] text-[#64748b]">Esc</kbd></> : <><Maximize2 className="h-3.5 w-3.5" />전체 화면</>}
        </button>
      </div>
      <div className="flex min-h-0 flex-1">
        {/* 탐색기 */}
        <div className={`flex ${full ? "w-72" : "w-64"} shrink-0 flex-col bg-[#0f172a]`}>
          <div className="sp-scroll min-h-0 flex-1 overflow-auto pb-2">
            <Section title={`${showDone ? "요구사항" : "고칠 요구사항"} · ${shownReqs.length}`} open={sec.reqs} onToggle={() => setSec((s) => ({ ...s, reqs: !s.reqs }))}>
              <ul className="pb-1">
                {order.map((st) => {
                  const list = shownReqs.filter((r) => r.status === st);
                  if (!list.length) return null;
                  return (
                    <li key={st}>
                      <p className="flex h-[20px] items-center gap-1.5 pl-4 text-[11px]" style={{ color: STATUS_COLOR[st] }}>{st} <span className="text-[#7c8aa5]">{list.length}</span></p>
                      {list.map((r) => (
                        <button key={r.id} onClick={() => openReq(r)} title={r.feature} className={`flex h-[22px] w-full items-center gap-1.5 pl-5 pr-3 text-left ${reqId === r.id ? "bg-[#1d2b4a] text-white" : "hover:bg-[#16213a]"}`}>
                          <Dot status={r.status} /><span className="w-24 shrink-0 truncate font-mono text-[11px] text-[#7c8aa5]">{r.id}</span><span className="truncate">{r.feature}</span>
                        </button>
                      ))}
                    </li>
                  );
                })}
                {!shownReqs.length && <li className="px-5 py-1 text-[12px] text-[#7c8aa5]">고칠 요구사항이 없어요 ✓</li>}
                {doneN > 0 && <li><button onClick={() => setShowDone((v) => !v)} className="px-5 py-1 text-[12px] text-[#60a5fa] hover:underline">{showDone ? "구현 숨기기" : `구현 ${doneN}개 숨김 · 보기`}</button></li>}
              </ul>
            </Section>
            <Section title={`파일 · ${D.files.length}`} open={sec.files} onToggle={() => setSec((s) => ({ ...s, files: !s.files }))}>
              <FileTree files={D.files} active={active} fileSev={D.fileSev} onOpen={(f) => openFile(f)} />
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
                  <button aria-label="닫기" onClick={() => closeTab(f)} className={`flex h-5 w-5 items-center justify-center rounded hover:bg-white/10 ${on ? "" : "invisible group-hover:visible"}`}><X className="h-3.5 w-3.5" /></button>
                </div>
              );
            })}
          </div>
          <div className="flex h-[22px] shrink-0 items-center gap-1 overflow-hidden px-4 text-[12px] text-[#94a3b8]">
            {active && active.split("/").map((p, i, a) => <span key={i} className="flex items-center gap-1"><span className={i === a.length - 1 ? "text-[#cbd5e1]" : ""}>{p}</span>{i < a.length - 1 && <span className="text-[#475569]">›</span>}</span>)}
          </div>
          <div className="relative min-h-0 flex-1">
            <div ref={edDiv} className="absolute inset-0" />
            {!active && <div className="absolute inset-0 z-10 flex items-center justify-center bg-[#0b1120] text-[#7c8aa5]">왼쪽에서 요구사항이나 파일을 여세요</div>}
            {loadingFile && <div className="absolute right-4 top-2 z-20 rounded bg-[#0f172a] px-2 py-1 text-[12px] text-[#7c8aa5] ring-1 ring-white/10">불러오는 중… {base(loadingFile)}</div>}
            {toast && <div className="absolute bottom-3 right-3 z-30 w-96 rounded bg-[#0f172a] p-3 shadow-2xl ring-1 ring-[#1e293b]"><span className="text-[#60a5fa]">ⓘ</span> {toast}</div>}
          </div>
          {/* 아래 패널 */}
          <div className="relative flex shrink-0 flex-col border-t border-[#1e293b]" style={panelMax ? { height: "calc(100% - 57px)" } : { height: panelH }}>
            <div role="separator" aria-orientation="horizontal" aria-label="패널 높이 조절" title="끌어서 높이 조절 · 두 번 누르면 크게/원래대로"
              onPointerDown={startResize} onDoubleClick={() => setPanelMax((v) => !v)}
              className="absolute -top-[3px] left-0 right-0 z-20 h-[6px] cursor-row-resize transition-colors hover:bg-blue-500/70" />
            <div className="flex h-[35px] shrink-0 items-center gap-6 px-5 text-[11px]">
              {[["problems", <>문제 <span className="ml-1 rounded-full bg-[#1e293b] px-1.5 text-white">{D.problems.length}</span></>], ["detail", "판정 상세"]].map(([k, label]) => (
                <button key={k} onClick={() => setPanel(k)} className={`h-full border-b ${panel === k ? "border-white text-white" : "border-transparent text-[#7c8aa5] hover:text-[#cbd5e1]"}`}>{label}</button>
              ))}
              <button onClick={() => setPanelMax((v) => !v)} className="ml-auto rounded px-2 py-0.5 text-[12px] text-[#94a3b8] hover:bg-white/10 hover:text-white" title={panelMax ? "원래 크기로" : "패널을 크게"}>{panelMax ? "⤡ 원래대로" : "⤢ 크게 보기"}</button>
            </div>
            <div className="sp-scroll min-h-0 flex-1 overflow-auto px-2 pb-2">
              {panel === "detail" ? <ReqDetail req={req} onOpenFile={openFile} /> : probGroups.map(([file, ps]) => (
                <div key={file}>
                  <p className="flex items-center gap-1.5 px-2 py-0.5"><ChevronDown className="h-3.5 w-3.5" />{file ? <><FileIcon path={file} /><span className="text-white">{base(file)}</span><span className="text-[12px] text-[#7c8aa5]">{file.split("/").slice(-2, -1)}</span></> : <span className="text-white">근거 코드를 못 찾은 항목</span>}<span className="rounded-full bg-[#1e293b] px-1.5 text-[11px] text-white">{ps.length}</span></p>
                  {ps.map(([p, i]) => (
                    <button key={i} onClick={() => { if (p.file) openFile(p.file, p.start, p.end); setReqId(p.req.id); }} className="flex w-full items-baseline gap-2 py-0.5 pl-9 pr-2 text-left hover:bg-[#16213a]">
                      <SevIcon sev={p.sev} /><span className="truncate">{p.item.description}</span><span className="shrink-0 text-[#7c8aa5]">SpecPilot({p.req.id})</span>{p.file && <span className="shrink-0 text-[#7c8aa5]">[줄 {p.start}]</span>}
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
          {active && <span className="px-2">줄 {cursor.line}, 열 {cursor.col}</span>}
          {active && <span className="px-2">{`{ } ${LANG_LABEL[langOf(active)]}`}</span>}
        </span>
      </div>
    </div>
  );
}
