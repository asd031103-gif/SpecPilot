import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  Code2,
  FileCode2,
  Layers,
  Loader2,
  Route,
  Search,
  Server,
  Sparkles,
} from "lucide-react";
import { Card } from "./ui";
import { getCodemap, getSource } from "../api/analysis";

const ROUTER_LABEL = {
  "react-router": "React Router",
  "next-pages": "Next.js (pages)",
  "next-app": "Next.js (app)",
  folder: "React (폴더 규칙)",
  "spring-mvc": "Spring MVC + Thymeleaf",
};

// codemap 노드 role (specpilot/codemap/indexer.py · spring_indexer.py)
const ROLE_LABEL = {
  page: "화면",
  component: "컴포넌트",
  guard: "가드",
  layout: "레이아웃",
  hook: "훅",
  api: "API 호출",
  store: "상태",
  util: "유틸",
  server_route: "서버 라우트",
  server_logic: "서버 로직",
  controller: "컨트롤러",
  service: "서비스",
  repository: "레포지토리",
  dto: "DTO",
  domain: "도메인",
  config: "설정",
  style: "CSS",
  header: "파일 상단",
};
const ROLE_ORDER = Object.keys(ROLE_LABEL);
const roleLabel = (role) => ROLE_LABEL[role] ?? role;
const roleRank = (role) => (ROLE_ORDER.includes(role) ? ROLE_ORDER.indexOf(role) : ROLE_ORDER.length);

// 의존 코드가 붙은 이유 (codemap/context.py 의 ContextItem.reason)
const REASON_LABEL = {
  dep: "의존",
  same_file: "같은 파일",
  provider: "Provider",
  server: "서버 연결",
  style: "CSS",
};
const SERVER_ROLES = new Set(["server_route", "server_logic", "controller", "service", "repository", "dto", "domain", "config"]);

function SourceView({ projectId, node }) {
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

function NodeRow({ projectId, node, item }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="rounded-xl border border-slate-100 bg-slate-50/70 transition-colors hover:border-slate-200">
      <button onClick={() => setOpen((v) => !v)} className="flex w-full items-start gap-3 px-3 py-2.5 text-left">
        <span className="mt-0.5 shrink-0 rounded-md bg-white px-2 py-0.5 text-[11px] font-medium text-slate-500 ring-1 ring-inset ring-slate-200">
          {roleLabel(node.role)}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium text-slate-800">{node.name}</span>
          <span className="block truncate font-mono text-[11px] text-slate-400">
            {node.file}:{node.start_line}-{node.end_line}
            {item && item.reason !== "style" && ` · ${REASON_LABEL[item.reason] ?? item.reason} · ${item.depth}단계`}
            {item && item.mode !== "full" && " · 일부만 보냄"}
          </span>
          {node.summary && <span className="mt-1 block text-xs text-slate-500">{node.summary}</span>}
          {node.http_calls.length > 0 && (
            <span className="mt-1 flex flex-wrap gap-1">
              {node.http_calls.map((call) => (
                <span key={call} className="rounded bg-blue-50 px-1.5 py-0.5 font-mono text-[10px] text-blue-700">
                  {call}
                </span>
              ))}
            </span>
          )}
        </span>
        <ChevronDown
          className={`mt-1 h-4 w-4 shrink-0 text-slate-400 transition-transform duration-200 ${open ? "rotate-180" : ""}`}
        />
      </button>
      {open && <SourceView projectId={projectId} node={node} />}
    </li>
  );
}

function NodeGroup({ icon: Icon, title, items, projectId }) {
  if (!items.length) return null;
  return (
    <div>
      <h4 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-500">
        <Icon className="h-3.5 w-3.5" />
        {title}
        <span className="font-normal text-slate-400">{items.length}</span>
      </h4>
      <ul className="space-y-2">
        {items.map(({ node, item }) => (
          <NodeRow key={node.id} projectId={projectId} node={node} item={item} />
        ))}
      </ul>
    </div>
  );
}

function ScreenDetail({ projectId, data, screen }) {
  const { nodes } = data;
  const [showStyles, setShowStyles] = useState(false);

  // 의존 코드는 서버가 판정과 같은 규칙(codemap/context.py)으로 계산해 screen.context 로 보내 준다
  const groups = useMemo(() => {
    const components = screen.components.map((id) => nodes[id]).filter(Boolean);
    const guards = screen.guards.map((id) => nodes[id]).filter(Boolean);
    const byRole = {};
    for (const item of screen.context.items) {
      const node = nodes[item.id];
      if (node) (byRole[node.role] ??= []).push({ node, item });
    }
    return {
      guards: guards.map((node) => ({ node })),
      components: components.map((node) => ({ node })),
      roles: Object.keys(byRole)
        .sort((a, b) => roleRank(a) - roleRank(b))
        .map((role) => ({ role, items: byRole[role] })),
    };
  }, [nodes, screen]);

  const styleGroup = groups.roles.find((g) => g.role === "style");
  const depGroups = groups.roles.filter((g) => g.role !== "style");

  return (
    <div key={screen.id} className="animate-fade-in space-y-5">
      <div>
        <div className="flex flex-wrap gap-1.5">
          {screen.routes.map((route) => (
            <span key={route} className="rounded-md bg-slate-900 px-2 py-0.5 font-mono text-xs text-white">
              {route}
            </span>
          ))}
        </div>
        <h3 className="mt-2 text-lg font-bold text-slate-900">{screen.name}</h3>
        <p className="font-mono text-xs text-slate-400">{screen.file}</p>
        <p className="mt-2 text-xs text-slate-500">
          이 화면을 판정할 때 AI가 보는 코드: 약 <b className="text-slate-700">{screen.context.tokens.toLocaleString()}토큰</b>
          {" "}(화면 컴포넌트 + 의존 코드 + CSS)
        </p>
        {screen.summary && (
          <p className="mt-2 rounded-xl bg-blue-50/60 p-3 text-sm text-slate-600 ring-1 ring-inset ring-blue-600/10">
            {screen.summary}
          </p>
        )}
      </div>

      <NodeGroup icon={Layers} title="가드 · 레이아웃" items={groups.guards} projectId={projectId} />
      <NodeGroup icon={FileCode2} title="화면을 이루는 컴포넌트" items={groups.components} projectId={projectId} />
      {depGroups
        .filter((g) => !SERVER_ROLES.has(g.role))
        .map((g) => (
          <NodeGroup key={g.role} icon={Code2} title={`의존 코드 · ${roleLabel(g.role)}`} items={g.items} projectId={projectId} />
        ))}
      {depGroups
        .filter((g) => SERVER_ROLES.has(g.role))
        .map((g) => (
          <NodeGroup key={g.role} icon={Server} title={`서버 · ${roleLabel(g.role)}`} items={g.items} projectId={projectId} />
        ))}

      {styleGroup && (
        <div>
          <button
            onClick={() => setShowStyles((v) => !v)}
            className="flex items-center gap-1.5 text-xs font-semibold text-slate-500 transition-colors hover:text-slate-700"
          >
            <ChevronDown className={`h-3.5 w-3.5 transition-transform ${showStyles ? "" : "-rotate-90"}`} />
            이 화면이 쓰는 CSS 규칙 <span className="font-normal text-slate-400">{styleGroup.items.length}</span>
          </button>
          {showStyles && (
            <ul className="mt-2 space-y-2">
              {styleGroup.items.map(({ node, item }) => (
                <NodeRow key={node.id} projectId={projectId} node={node} item={item} />
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

export default function CodeMapView({ projectId }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState(null);

  useEffect(() => {
    getCodemap(projectId)
      .then((res) => {
        setData(res);
        if (res.supported && res.screens.length) setSelectedId(res.screens[0].id);
      })
      .catch((err) => setError(err.message));
  }, [projectId]);

  const screens = useMemo(() => {
    if (!data?.supported) return [];
    const q = query.trim().toLowerCase();
    return data.screens.filter(
      (s) => !q || [s.name, s.file, ...s.routes].some((text) => text.toLowerCase().includes(q))
    );
  }, [data, query]);

  if (error) {
    return <Card className="mt-6 p-6 text-sm text-rose-600">{error}</Card>;
  }
  if (!data) {
    return (
      <Card className="mt-6 flex items-center justify-center gap-2 py-16 text-sm text-slate-400">
        <Loader2 className="h-4 w-4 animate-spin text-blue-600" /> 코드 지도를 만드는 중...
      </Card>
    );
  }
  if (!data.supported) {
    return (
      <Card className="mt-6 p-8 text-center">
        <AlertTriangle className="mx-auto h-8 w-8 text-amber-500" />
        <h2 className="mt-3 text-base font-bold text-slate-900">이 코드는 아직 지원하지 않아요</h2>
        <p className="mx-auto mt-2 max-w-lg text-sm text-slate-500">{data.message}</p>
        <p className="mt-3 text-xs text-slate-400">
          이 상태로 분석을 시작하면 요구사항 추출은 되지만, 코드 비교 판정 단계에서 오류가 납니다.
        </p>
      </Card>
    );
  }

  const selected = data.screens.find((s) => s.id === selectedId);
  const roles = Object.entries(data.roles).sort(([a], [b]) => roleRank(a) - roleRank(b));

  return (
    <div className="mt-6 space-y-6">
      <Card className="p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-slate-900">코드 지도</h2>
            <p className="mt-1 text-sm text-slate-500">
              라우트 → 화면 → 컴포넌트 → 의존 코드 순으로 코드를 정리했어요. 판정은 이 지도에서 요구사항에 맞는 화면을 골라 진행돼요.
            </p>
          </div>
          <span className="rounded-full bg-slate-900 px-3 py-1 text-xs font-medium text-white">
            {ROUTER_LABEL[data.router] ?? data.router}
          </span>
        </div>

        <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            ["화면", data.counts.screens],
            ["라우트", data.counts.routes],
            ["코드 노드", data.counts.nodes],
            ["파일", data.counts.files],
          ].map(([label, value]) => (
            <div key={label} className="rounded-xl bg-slate-50 px-4 py-3 ring-1 ring-inset ring-slate-100">
              <p className="text-xs text-slate-500">{label}</p>
              <p className="font-display text-2xl font-semibold text-slate-900">{value}</p>
            </div>
          ))}
        </div>

        <div className="mt-4 flex flex-wrap gap-1.5">
          {roles.map(([role, count]) => (
            <span key={role} className="rounded-full bg-white px-2.5 py-1 text-xs text-slate-500 ring-1 ring-inset ring-slate-200">
              {roleLabel(role)} <span className="text-slate-400">{count}</span>
            </span>
          ))}
        </div>

        {!data.summarized && (
          <p className="mt-4 flex items-start gap-2 rounded-xl bg-blue-50/60 p-3 text-xs text-slate-600 ring-1 ring-inset ring-blue-600/10">
            <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-blue-600" />
            지금 보이는 구조는 AI 없이 코드만 읽어 만든 거예요 (비용 없음). 분석을 실행하면 AI가 만든 화면·컴포넌트 요약이 함께 표시돼요.
          </p>
        )}
        {data.warnings.length > 0 && (
          <details className="mt-3 text-xs text-amber-700">
            <summary className="cursor-pointer">코드 지도 경고 {data.warnings.length}건</summary>
            <ul className="mt-2 list-disc space-y-0.5 pl-5">
              {data.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          </details>
        )}
      </Card>

      <div className="grid gap-6 lg:grid-cols-[260px_1fr]">
        <Card className="h-fit p-3 lg:sticky lg:top-24">
          <div className="relative mb-2">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="경로, 화면 이름 검색"
              className="w-full rounded-lg border border-slate-200 bg-white py-1.5 pl-8 pr-2 text-xs outline-none transition-all focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10"
            />
          </div>
          <ul className="max-h-[60vh] space-y-1 overflow-y-auto">
            {screens.map((screen) => (
              <li key={screen.id}>
                <button
                  onClick={() => setSelectedId(screen.id)}
                  className={`w-full rounded-lg px-2.5 py-2 text-left transition-colors ${
                    screen.id === selectedId ? "bg-blue-50 text-blue-700" : "text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  <span className="flex items-center gap-1.5 font-mono text-[11px]">
                    <Route className="h-3 w-3 shrink-0" />
                    <span className="truncate">{screen.routes.join(", ") || "(경로 없음)"}</span>
                  </span>
                  <span className="mt-0.5 block truncate text-sm font-medium">{screen.name}</span>
                </button>
              </li>
            ))}
            {screens.length === 0 && <li className="px-2 py-6 text-center text-xs text-slate-400">검색 결과가 없어요.</li>}
          </ul>
        </Card>

        <Card className="min-h-[50vh] p-6">
          {selected ? (
            <ScreenDetail key={selected.id} projectId={projectId} data={data} screen={selected} />
          ) : (
            <p className="py-16 text-center text-sm text-slate-400">왼쪽에서 화면을 고르세요.</p>
          )}
        </Card>
      </div>
    </div>
  );
}
