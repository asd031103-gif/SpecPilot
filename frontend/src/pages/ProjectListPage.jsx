import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Plus,
  Search,
  ChevronDown,
  Folder,
  FolderOpen,
  ChevronRight,
  Trash2,
  Activity,
  CheckCircle2,
} from "lucide-react";
import Header from "../components/Header";
import PageHero from "../components/PageHero";
import { Button, Card, Skeleton, StatusBadge, StatCard } from "../components/ui";
import { PROJECT_STATUS_LABEL, PROJECT_STATUS_TONE } from "../data/mockData";
import { listProjects, deleteProject } from "../api/analysis";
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
  const [deletingId, setDeletingId] = useState(null);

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

  const handleDelete = async (p) => {
    if (!window.confirm(`"${p.name}" 프로젝트를 삭제할까요? 되돌릴 수 없어요.`)) return;
    setDeletingId(p.id);
    try {
      await deleteProject(p.id);
      setProjects((prev) => prev.filter((item) => item.id !== p.id));
    } catch (err) {
      setError(err.message);
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-slate-50">
      <Header overlay wide />

      <PageHero
        wide
        eyebrow="PROJECTS"
        title="프로젝트 관리"
        description="내 프로젝트를 관리하고 요구사항과 코드를 분석하세요."
        actions={
          <Button variant="light" size="lg" onClick={() => setShowModal(true)}>
            <Plus className="h-4 w-4" />새 프로젝트
          </Button>
        }
      />

      <main className="relative mx-auto -mt-16 w-full max-w-[1320px] flex-1 px-6 pb-20">
        <div className="grid gap-4 sm:grid-cols-3">
          <StatCard
            label="전체 프로젝트"
            value={String(projects.length)}
            sub="내 계정 기준"
            icon={FolderOpen}
          />
          <StatCard
            label="분석 진행 중"
            value={String(projects.filter((p) => p.status === "running").length)}
            sub="파이프라인 실행 중"
            icon={Activity}
            delay={80}
          />
          <StatCard
            label="완료"
            value={String(projects.filter((p) => p.status === "done").length)}
            sub="검증까지 끝난 프로젝트"
            valueClass="text-blue-600"
            icon={CheckCircle2}
            delay={160}
          />
        </div>

        {error && (
          <p className="mt-6 animate-fade-in rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-600">
            {error}
          </p>
        )}

        <div className="mt-12 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <h2 className="text-lg font-bold text-slate-900">
            내 프로젝트
            {!loading && (
              <span className="ml-2 font-display text-sm font-medium text-slate-400">
                {filtered.length}
              </span>
            )}
          </h2>
          <div className="flex items-center gap-2">
            <div className="relative flex-1 sm:flex-none">
              <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="프로젝트 검색"
                className="w-full rounded-xl border border-slate-200 bg-white py-2.5 pl-10 pr-3 text-sm outline-none transition-all duration-200 hover:border-slate-300 focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10 sm:w-64"
              />
            </div>
            <div className="relative">
              <button
                onClick={() => setSortMenuOpen((v) => !v)}
                className="flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-600 transition-colors hover:border-slate-300 hover:bg-slate-50"
              >
                {SORT_OPTIONS.find((o) => o.key === sortBy)?.label}
                <ChevronDown
                  className={`h-3.5 w-3.5 transition-transform duration-300 ${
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
                  <div className="absolute right-0 z-20 mt-2 w-40 animate-modal-in overflow-hidden rounded-xl bg-white p-1 shadow-xl shadow-slate-900/10 ring-1 ring-slate-900/5">
                    {SORT_OPTIONS.map((opt) => (
                      <button
                        key={opt.key}
                        onClick={() => {
                          setSortBy(opt.key);
                          setSortMenuOpen(false);
                        }}
                        className={`flex w-full items-center rounded-lg px-3 py-2 text-left text-sm transition-colors ${
                          sortBy === opt.key
                            ? "bg-blue-50 font-medium text-blue-700"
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

        <div className="mt-5 space-y-3">
          {loading &&
            [0, 1, 2].map((i) => <Skeleton key={i} className="h-[76px]" />)}

          {!loading &&
            filtered.map((p, i) => (
              <Card
                key={p.id}
                style={{ animationDelay: `${Math.min(i, 8) * 60}ms` }}
                className="group flex animate-rise flex-col gap-4 px-5 py-4 transition-all duration-300 hover:-translate-y-0.5 hover:shadow-lg hover:shadow-slate-900/[0.06] sm:flex-row sm:items-center sm:justify-between"
              >
                <button
                  onClick={() => navigate(`/project/${p.id}`)}
                  className="flex min-w-0 items-start gap-4 text-left"
                >
                  <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600 transition-all duration-300 group-hover:bg-linear-to-br group-hover:from-blue-500 group-hover:to-indigo-600 group-hover:text-white group-hover:shadow-md group-hover:shadow-blue-600/30">
                    <Folder className="h-5 w-5" />
                  </span>
                  <div className="min-w-0">
                    <span className="block truncate font-semibold text-slate-900">
                      {p.name}
                    </span>
                    <p className="mt-1 text-xs text-slate-400">
                      생성일 {formatDate(p.created_at)}
                      {p.status === "running" && p.progress?.message
                        ? ` · ${p.progress.message} (${p.progress.done}/${p.progress.total})`
                        : ""}
                    </p>
                  </div>
                </button>

                <div className="flex shrink-0 items-center gap-3 sm:gap-4">
                  <StatusBadge tone={PROJECT_STATUS_TONE[p.status] ?? "todo"}>
                    {PROJECT_STATUS_LABEL[p.status] ?? p.status}
                  </StatusBadge>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => navigate(`/project/${p.id}`)}
                    className="ml-auto sm:ml-0"
                  >
                    프로젝트 열기
                    <ChevronRight className="h-3.5 w-3.5 transition-transform duration-300 group-hover:translate-x-0.5" />
                  </Button>
                  <button
                    onClick={() => handleDelete(p)}
                    disabled={deletingId === p.id}
                    title="프로젝트 삭제"
                    className="flex h-9 w-9 items-center justify-center rounded-xl border border-slate-200 text-slate-400 transition-colors hover:border-rose-200 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </Card>
            ))}

          {!loading && filtered.length === 0 && (
            <div className="flex animate-rise flex-col items-center rounded-2xl border border-dashed border-slate-300 bg-white/60 py-16 text-center">
              <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-100 text-slate-400">
                {projects.length === 0 ? <FolderOpen className="h-6 w-6" /> : <Search className="h-6 w-6" />}
              </span>
              <p className="mt-4 text-sm font-semibold text-slate-700">
                {projects.length === 0 ? "아직 프로젝트가 없어요" : "검색 결과가 없어요"}
              </p>
              <p className="mt-1 text-xs text-slate-400">
                {projects.length === 0
                  ? "기획서와 코드를 올려 첫 검증을 시작해 보세요."
                  : "다른 이름으로 검색해 보세요."}
              </p>
              {projects.length === 0 && (
                <Button onClick={() => setShowModal(true)} className="mt-5">
                  <Plus className="h-4 w-4" />새 프로젝트
                </Button>
              )}
            </div>
          )}
        </div>

        {!loading && projects.length > 0 && (
          <p className="mt-5 text-right text-xs text-slate-400">
            누적 LLM 호출 비용{" "}
            <span className="font-display font-medium text-slate-500">${totalCost.toFixed(4)}</span>
          </p>
        )}
      </main>

      {showModal && (
        <NewProjectModal onClose={() => setShowModal(false)} onCreate={handleCreate} />
      )}
    </div>
  );
}
