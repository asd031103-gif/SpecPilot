import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { FolderGit2, ChevronRight, LogOut, KeyRound, Check, X } from "lucide-react";
import Header from "../components/Header";
import Footer from "../components/Footer";
import PageHero from "../components/PageHero";
import { Card, Skeleton, StatusBadge } from "../components/ui";
import { getUser, updateUser } from "../api/session";
import { logout } from "../api/auth";
import { updateProfile } from "../api/users";
import { listProjects } from "../api/analysis";
import { PROJECT_STATUS_LABEL, PROJECT_STATUS_TONE } from "../data/mockData";
import ChangePasswordModal from "./ChangePasswordModal";

const formatDate = (isoString) => (isoString ? isoString.slice(0, 10) : "-");

function ProjectCard({ project, index }) {
  return (
    <Link
      to={`/project/${project.id}`}
      style={{ animationDelay: `${Math.min(index, 8) * 60}ms` }}
      className="group flex animate-rise items-center justify-between rounded-xl px-4 py-3.5 transition-all duration-300 hover:bg-slate-50"
    >
      <div className="flex min-w-0 items-center gap-4">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600 transition-all duration-300 group-hover:bg-linear-to-br group-hover:from-blue-500 group-hover:to-indigo-600 group-hover:text-white group-hover:shadow-md group-hover:shadow-blue-600/30">
          <FolderGit2 size={18} />
        </div>
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-slate-900">{project.name}</p>
          <p className="mt-0.5 text-xs text-slate-400">
            생성일 {formatDate(project.created_at)}
          </p>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-3">
        <StatusBadge tone={PROJECT_STATUS_TONE[project.status] ?? "todo"}>
          {PROJECT_STATUS_LABEL[project.status] ?? project.status}
        </StatusBadge>
        <ChevronRight
          size={16}
          className="text-slate-300 transition-transform duration-300 group-hover:translate-x-0.5 group-hover:text-slate-500"
        />
      </div>
    </Link>
  );
}

export default function MyPage() {
  const navigate = useNavigate();
  const [user, setUser] = useState(getUser());
  const [projects, setProjects] = useState([]);
  const [loading, setLoading] = useState(true);

  const [editingProfile, setEditingProfile] = useState(false);
  const [nameDraft, setNameDraft] = useState(user?.name ?? "");
  const [profileError, setProfileError] = useState("");
  const [savingProfile, setSavingProfile] = useState(false);

  const [showPasswordModal, setShowPasswordModal] = useState(false);

  useEffect(() => {
    listProjects()
      .then(setProjects)
      .catch(() => setProjects([]))
      .finally(() => setLoading(false));
  }, []);

  const handleLogout = async () => {
    await logout();
    navigate("/");
  };

  const startEditingProfile = () => {
    setNameDraft(user?.name ?? "");
    setProfileError("");
    setEditingProfile(true);
  };

  const handleSaveProfile = async (e) => {
    e.preventDefault();

    if (!nameDraft.trim()) {
      setProfileError("이름을 입력하세요");
      return;
    }

    setSavingProfile(true);
    setProfileError("");

    try {
      const updated = await updateProfile({ name: nameDraft.trim() });
      setUser(updateUser({ name: updated.name }));
      setEditingProfile(false);
    } catch (err) {
      setProfileError(err.message);
    } finally {
      setSavingProfile(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-slate-50">
      <Header overlay wide />

      <PageHero
        eyebrow="MY PAGE"
        title={`안녕하세요, ${user?.name ?? ""}님`}
        description="프로필과 프로젝트, 계정 설정을 한곳에서 관리하세요."
        wide
      />

      {/* 헤더·제목은 다른 화면과 같은 1320px, 카드는 읽기 좋은 폭으로 가운데에 둔다 */}
      <main className="relative mx-auto -mt-16 w-full max-w-[1320px] flex-1 space-y-6 px-6 pb-20 *:mx-auto *:max-w-4xl">
        {/* 프로필 */}
        <Card as="section" className="flex animate-rise items-center gap-5 p-6">
          <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded-2xl bg-linear-to-br from-blue-500 to-indigo-600 text-xl font-semibold text-white shadow-lg shadow-blue-600/30">
            {user?.name?.[0] ?? "?"}
          </div>

          {editingProfile ? (
            <form onSubmit={handleSaveProfile} className="flex min-w-0 flex-1 items-center gap-2">
              <div className="min-w-0 flex-1">
                <input
                  value={nameDraft}
                  onChange={(e) => setNameDraft(e.target.value)}
                  autoFocus
                  className="w-full rounded-xl border border-slate-200 bg-slate-50/60 px-3.5 py-2 text-sm text-slate-900 outline-none transition-all duration-200 focus:border-blue-500 focus:bg-white focus:ring-4 focus:ring-blue-500/10"
                />
                {profileError && (
                  <p className="mt-1 text-xs text-rose-500">{profileError}</p>
                )}
                <p className="mt-1 text-sm text-slate-500">{user?.email}</p>
              </div>
              <button
                type="submit"
                disabled={savingProfile}
                aria-label="저장"
                className="shrink-0 rounded-lg p-2 text-blue-600 transition-colors hover:bg-blue-50 disabled:opacity-60"
              >
                <Check size={18} />
              </button>
              <button
                type="button"
                onClick={() => setEditingProfile(false)}
                disabled={savingProfile}
                aria-label="취소"
                className="shrink-0 rounded-lg p-2 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-600 disabled:opacity-60"
              >
                <X size={18} />
              </button>
            </form>
          ) : (
            <>
              <div className="min-w-0">
                <h2 className="truncate text-lg font-bold text-slate-900">{user?.name}</h2>
                <p className="mt-0.5 truncate text-sm text-slate-500">{user?.email}</p>
              </div>
              <button
                onClick={startEditingProfile}
                className="ml-auto shrink-0 rounded-xl border border-slate-200 px-4 py-2 text-sm font-medium text-slate-600 transition-colors hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900"
              >
                프로필 수정
              </button>
            </>
          )}
        </Card>

        {/* 내 프로젝트 */}
        <Card as="section" className="animate-rise p-6 [animation-delay:80ms]">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-bold text-slate-900">내 프로젝트</h2>
            <Link
              to="/project"
              className="text-sm font-semibold text-blue-600 transition-colors hover:text-blue-500"
            >
              + 새 프로젝트
            </Link>
          </div>

          <div className="-mx-2 space-y-1">
            {loading &&
              [0, 1].map((i) => <Skeleton key={i} className="mx-2 h-16" />)}

            {!loading && projects.length === 0 && (
              <p className="px-2 py-8 text-center text-sm text-slate-400">아직 프로젝트가 없어요.</p>
            )}

            {projects.map((project, i) => (
              <ProjectCard key={project.id} project={project} index={i} />
            ))}
          </div>
        </Card>

        {/* 계정 설정 */}
        <Card as="section" className="animate-rise overflow-hidden [animation-delay:160ms]">
          <h2 className="px-6 pt-6 pb-3 font-bold text-slate-900">계정 설정</h2>
          <div className="divide-y divide-slate-100 border-t border-slate-100">
            <button
              onClick={() => setShowPasswordModal(true)}
              className="group flex w-full items-center gap-3 px-6 py-4 text-left text-sm text-slate-700 transition-colors hover:bg-slate-50"
            >
              <KeyRound size={16} className="text-slate-400" />
              비밀번호 변경
              <ChevronRight
                size={15}
                className="ml-auto text-slate-300 transition-transform duration-300 group-hover:translate-x-0.5"
              />
            </button>
            <button
              onClick={handleLogout}
              className="flex w-full items-center gap-3 px-6 py-4 text-left text-sm text-rose-500 transition-colors hover:bg-rose-50/60"
            >
              <LogOut size={16} />
              로그아웃
            </button>
          </div>
        </Card>
      </main>

      <Footer />

      {showPasswordModal && (
        <ChangePasswordModal onClose={() => setShowPasswordModal(false)} />
      )}
    </div>
  );
}
