import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { FolderGit2, ChevronRight, LogOut, KeyRound, Check, X } from "lucide-react";
import Header from "../components/Header";
import Footer from "../components/Footer";
import { getUser, updateUser } from "../api/session";
import { logout } from "../api/auth";
import { updateProfile } from "../api/users";
import { listProjects } from "../api/projects";
import ChangePasswordModal from "./ChangePasswordModal";

const STATUS_STYLES = {
  "완료": "bg-green-50 text-green-600",
  "진행 중": "bg-indigo-50 text-indigo-600",
  "분석 필요": "bg-amber-50 text-amber-600",
};

const formatDate = (isoString) => (isoString ? isoString.slice(0, 10) : "-");

function ProjectCard({ project }) {
  return (
    <Link
      to={`/project/${project.id}`}
      className="flex items-center justify-between border border-gray-100 rounded-xl px-5 py-4 hover:border-gray-200 hover:bg-gray-50/50 transition-colors"
    >
      <div className="flex items-center gap-4 min-w-0">
        <div className="w-10 h-10 rounded-lg bg-indigo-50 text-indigo-500 flex items-center justify-center shrink-0">
          <FolderGit2 size={18} />
        </div>
        <div className="min-w-0">
          <p className="text-sm font-medium text-gray-900 truncate">{project.name}</p>
          <p className="text-xs text-gray-400 mt-0.5">
            최근 분석 {formatDate(project.createdAt)} · 요구사항 {project.requirements}개
          </p>
        </div>
      </div>

      <div className="flex items-center gap-4 shrink-0">
        <div className="hidden sm:flex items-center gap-2 w-32">
          <div className="flex-1 h-1.5 bg-gray-100 rounded-full overflow-hidden">
            <div
              className="h-full bg-indigo-500 rounded-full"
              style={{ width: `${project.rate}%` }}
            />
          </div>
          <span className="text-xs text-gray-400 w-8 text-right">{project.rate}%</span>
        </div>
        <span
          className={`text-xs font-medium px-2.5 py-1 rounded-full ${STATUS_STYLES[project.status] ?? STATUS_STYLES["분석 필요"]}`}
        >
          {project.status}
        </span>
        <ChevronRight size={16} className="text-gray-300" />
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
    <div className="min-h-screen bg-white flex flex-col">
      <Header />

      <main className="flex-1 w-full max-w-4xl mx-auto px-6 py-12">
        {/* 프로필 */}
        <section className="flex items-center gap-5 pb-8 border-b border-gray-100">
          <div className="w-16 h-16 rounded-full bg-gray-900 text-white flex items-center justify-center text-xl font-semibold shrink-0">
            {user?.name?.[0] ?? "?"}
          </div>

          {editingProfile ? (
            <form onSubmit={handleSaveProfile} className="flex-1 min-w-0 flex items-center gap-2">
              <div className="flex-1 min-w-0">
                <input
                  value={nameDraft}
                  onChange={(e) => setNameDraft(e.target.value)}
                  autoFocus
                  className="w-full border border-gray-200 rounded-lg px-3 py-1.5 text-sm text-gray-900 focus:outline-none focus:ring-2 focus:ring-indigo-200 focus:border-indigo-400"
                />
                {profileError && (
                  <p className="text-xs text-red-500 mt-1">{profileError}</p>
                )}
                <p className="text-sm text-gray-500 mt-1">{user?.email}</p>
              </div>
              <button
                type="submit"
                disabled={savingProfile}
                aria-label="저장"
                className="text-indigo-600 hover:text-indigo-700 shrink-0 disabled:opacity-60"
              >
                <Check size={18} />
              </button>
              <button
                type="button"
                onClick={() => setEditingProfile(false)}
                disabled={savingProfile}
                aria-label="취소"
                className="text-gray-400 hover:text-gray-600 shrink-0 disabled:opacity-60"
              >
                <X size={18} />
              </button>
            </form>
          ) : (
            <>
              <div className="min-w-0">
                <h1 className="text-lg font-semibold text-gray-900">{user?.name}</h1>
                <p className="text-sm text-gray-500 mt-0.5">{user?.email}</p>
              </div>
              <button
                onClick={startEditingProfile}
                className="ml-auto text-sm border border-gray-200 rounded-lg px-4 py-2 text-gray-600 hover:border-gray-300 hover:text-gray-900 transition-colors shrink-0"
              >
                프로필 수정
              </button>
            </>
          )}
        </section>

        {/* 내 프로젝트 */}
        <section className="mt-10">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-gray-900">내 프로젝트</h2>
            <Link
              to="/project"
              className="text-sm text-indigo-600 hover:text-indigo-700 font-medium"
            >
              + 새 프로젝트
            </Link>
          </div>

          <div className="space-y-3">
            {loading && (
              <p className="text-sm text-gray-400">불러오는 중...</p>
            )}

            {!loading && projects.length === 0 && (
              <p className="text-sm text-gray-400">아직 프로젝트가 없어요.</p>
            )}

            {projects.map((project) => (
              <ProjectCard key={project.id} project={project} />
            ))}
          </div>
        </section>

        {/* 계정 설정 */}
        <section className="mt-12">
          <h2 className="text-sm font-semibold text-gray-900 mb-4">계정 설정</h2>
          <div className="border border-gray-100 rounded-xl divide-y divide-gray-100">
            <button
              onClick={() => setShowPasswordModal(true)}
              className="w-full flex items-center gap-3 px-5 py-4 text-sm text-gray-700 hover:bg-gray-50/50 transition-colors text-left"
            >
              <KeyRound size={16} className="text-gray-400" />
              비밀번호 변경
              <ChevronRight size={15} className="text-gray-300 ml-auto" />
            </button>
            <button
              onClick={handleLogout}
              className="w-full flex items-center gap-3 px-5 py-4 text-sm text-red-500 hover:bg-red-50/40 transition-colors text-left"
            >
              <LogOut size={16} />
              로그아웃
            </button>
          </div>
        </section>
      </main>

      <Footer />

      {showPasswordModal && (
        <ChangePasswordModal onClose={() => setShowPasswordModal(false)} />
      )}
    </div>
  );
}
