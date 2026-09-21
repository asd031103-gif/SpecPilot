import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Plus, Search, ChevronDown, Folder, ChevronRight } from "lucide-react";
import Header from "../components/Header";
import { StatusBadge, ProgressBar, StatCard } from "../components/ui";
import { STATUS_TONE } from "../data/mockData";
import { listProjects, createProject } from "../api/projects";
import NewProjectModal from "./NewProjectModal";

const barTone = (rate) => (rate >= 90 ? "green" : rate >= 40 ? "blue" : "amber");

const formatDate = (isoString) => (isoString ? isoString.slice(0, 10) : "-");

const SORT_OPTIONS = [
  { key: "recent", label: "최근 업데이트순" },
  { key: "name", label: "이름순" },
  { key: "rate", label: "검증률 높은순" },
];

function sortProjects(projects, sortBy) {
  const list = [...projects];
  if (sortBy === "name") return list.sort((a, b) => a.name.localeCompare(b.name));
  if (sortBy === "rate") return list.sort((a, b) => b.rate - a.rate);
  return list.sort((a, b) => new Date(b.createdAt) - new Date(a.createdAt));
}

export default function ProjectListPage() {
  const navigate = useNavigate();
  const [projects, setProjects] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [showModal, setShowModal] = useState(false);
  const [creating, setCreating] = useState(false);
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

  const handleCreate = async ({ name, desc, stack }) => {
    setCreating(true);
    setError("");

    try {
      const created = await createProject({ name, description: desc, stack });
      setProjects((prev) => [created, ...prev]);
      setShowModal(false);
      navigate(`/project/${created.id}`);
    } catch (err) {
      setError(err.message);
    } finally {
      setCreating(false);
    }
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

        <div className="mt-6 grid grid-cols-4 gap-4">
          <StatCard label="전체 프로젝트" value={String(projects.length)} sub="활성 프로젝트 기준" />
          <StatCard
            label="분석 진행 중"
            value={String(projects.filter((p) => p.status === "진행 중").length)}
            sub="Llama-3-8B 백그라운드 구동"
          />
          <StatCard
            label="검증 완료"
            value={String(projects.filter((p) => p.status === "완료").length)}
            sub="검증률 100% 도달"
          />
          <StatCard
            label="평균 검증률"
            value={
              projects.length
                ? `${Math.round(projects.reduce((sum, p) => sum + p.rate, 0) / projects.length)}%`
                : "0%"
            }
            sub="요구사항 충족도 대비"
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
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-slate-900">
                        {p.name}
                      </span>
                      <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs text-slate-500">
                        {p.stack}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-400">
                      최근 분석 {formatDate(p.createdAt)} · 요구사항 {p.requirements}개 ·
                      코드 파일 {p.files}개
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-6">
                  <div className="text-right">
                    <ProgressBar value={p.rate} tone={barTone(p.rate)} />
                    <p className="mt-1 text-xs text-slate-400">
                      검증률 {p.rate}%
                    </p>
                  </div>
                  <StatusBadge tone={STATUS_TONE[p.status] ?? "todo"}>{p.status}</StatusBadge>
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
      </main>

      {showModal && (
        <NewProjectModal
          onClose={() => setShowModal(false)}
          onCreate={handleCreate}
          submitting={creating}
        />
      )}
    </div>
  );
}
