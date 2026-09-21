import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Plus, Search, ChevronDown, Folder, ChevronRight } from "lucide-react";
import Header from "../components/Header";
import { StatusBadge, StatCard } from "../components/ui";
import { PROJECT_STATUS_LABEL, PROJECT_STATUS_TONE } from "../data/mockData";
import { listProjects } from "../api/analysis";
import NewProjectModal from "./NewProjectModal";

const formatDate = (isoString) => (isoString ? isoString.slice(0, 10) : "-");

const SORT_OPTIONS = [
  { key: "recent", label: "최근 생성순" },
  { key: "name", label: "이름순" },
];

function sortProjects(projects, sortBy) {
  const list = [...projects];
  if (sortBy === "name") return list.sort((a, b) => a.name.localeCompare(b.name));
  return list.sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
}

export default function ProjectListPage() {
  const navigate = useNavigate();
  const [projects, setProjects] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [showModal, setShowModal] = useState(false);
  const [sortBy, setSortBy] = useState("recent");
  const [sortMenuOpen, setSortMenuOpen] = useState(false);

  useEffect(() => {
    listProjects()
      .then(setProjects)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  const filtered = sortProjects(
    projects.filter((p) => p.name.toLowerCase().includes(query.toLowerCase())),
    sortBy
  );

  const totalCost = projects.reduce((sum, p) => sum + (p.usage?.total_cost_usd ?? 0), 0);

  const handleCreate = ({ name }) => {
    setShowModal(false);
    navigate("/project/new", { state: { name } });
  };

  return (
    <div className="flex min-h-screen flex-col bg-slate-50">
      <Header />

      <main className="mx-auto w-full max-w-6xl flex-1 px-6 py-10">
        <div className="flex items-start justify-between">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">
              프로젝트 관리
            </h1>
            <p className="mt-1 text-sm text-slate-500">
              내 프로젝트를 관리하고 요구사항과 코드를 분석하세요.
            </p>
          </div>
          <button
            onClick={() => setShowModal(true)}
            className="flex items-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-blue-700"
          >
            <Plus className="h-4 w-4" />새 프로젝트
          </button>
        </div>

        {error && (
          <p className="mt-4 text-sm text-red-500">{error}</p>
        )}

        <div className="mt-6 grid grid-cols-3 gap-4">
          <StatCard label="전체 프로젝트" value={String(projects.length)} sub="내 계정 기준" />
          <StatCard
            label="분석 진행 중"
            value={String(projects.filter((p) => p.status === "running").length)}
            sub="파이프라인 실행 중"
          />
          <StatCard
            label="완료"
            value={String(projects.filter((p) => p.status === "done").length)}
            sub="검증까지 끝난 프로젝트"
            valueClass="text-blue-600"
          />
        </div>

        <div className="mt-8 flex items-center justify-between">
          <h2 className="text-base font-semibold text-slate-900">
            내 프로젝트
          </h2>
          <div className="flex items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="프로젝트 검색"
                className="w-56 rounded-lg border border-slate-200 bg-white py-2 pl-9 pr-3 text-sm outline-none focus:border-blue-400"
              />
            </div>
            <div className="relative">
              <button
                onClick={() => setSortMenuOpen((v) => !v)}
                className="flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-600 hover:bg-slate-50"
              >
                {SORT_OPTIONS.find((o) => o.key === sortBy)?.label}
                <ChevronDown
                  className={`h-3.5 w-3.5 transition-transform ${
                    sortMenuOpen ? "rotate-180" : ""
                  }`}
                />
              </button>

              {sortMenuOpen && (
                <>
                  <button
                    aria-hidden="true"
                    tabIndex={-1}
                    onClick={() => setSortMenuOpen(false)}
                    className="fixed inset-0 z-10 cursor-default"
                  />
                  <div className="absolute right-0 z-20 mt-2 w-40 overflow-hidden rounded-lg border border-slate-200 bg-white py-1 shadow-lg">
                    {SORT_OPTIONS.map((opt) => (
                      <button
                        key={opt.key}
                        onClick={() => {
                          setSortBy(opt.key);
                          setSortMenuOpen(false);
                        }}
                        className={`flex w-full items-center px-3 py-2 text-left text-sm ${
                          sortBy === opt.key
                            ? "bg-blue-50 font-medium text-blue-600"
                            : "text-slate-600 hover:bg-slate-50"
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </>
              )}
            </div>
          </div>
        </div>

        <div className="mt-4 space-y-3">
          {loading && (
            <div className="rounded-xl border border-dashed border-slate-200 bg-white py-12 text-center text-sm text-slate-400">
              불러오는 중...
            </div>
          )}

          {!loading &&
            filtered.map((p) => (
              <div
                key={p.id}
                className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-5 py-4"
              >
                <div className="flex items-start gap-3">
                  <span className="mt-0.5 flex h-9 w-9 items-center justify-center rounded-lg bg-blue-50">
                    <Folder className="h-4 w-4 text-blue-500" />
                  </span>
                  <div>
                    <span className="font-medium text-slate-900">
                      {p.name}
                    </span>
                    <p className="mt-1 text-xs text-slate-400">
                      생성일 {formatDate(p.created_at)}
                      {p.status === "running" && p.progress?.message
                        ? ` · ${p.progress.message} (${p.progress.done}/${p.progress.total})`
                        : ""}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-6">
                  <StatusBadge tone={PROJECT_STATUS_TONE[p.status] ?? "todo"}>
                    {PROJECT_STATUS_LABEL[p.status] ?? p.status}
                  </StatusBadge>
                  <button
                    onClick={() => navigate(`/project/${p.id}`)}
                    className="flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                  >
                    프로젝트 열기
                    <ChevronRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}

          {!loading && filtered.length === 0 && (
            <div className="rounded-xl border border-dashed border-slate-200 bg-white py-12 text-center text-sm text-slate-400">
              검색 결과가 없어요.
            </div>
          )}
        </div>

        {!loading && projects.length > 0 && (
          <p className="mt-4 text-right text-xs text-slate-400">
            누적 LLM 호출 비용 ${totalCost.toFixed(4)}
          </p>
        )}
      </main>

      {showModal && (
        <NewProjectModal onClose={() => setShowModal(false)} onCreate={handleCreate} />
      )}
    </div>
  );
}
