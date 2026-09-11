import { useState } from "react";
import { Link } from "react-router-dom";
import { User, FolderGit2, ChevronRight, LogOut, KeyRound } from "lucide-react";
import Header from "../components/Header";
import Footer from "../components/Footer";

const STATUS_STYLES = {
  완료: "bg-green-50 text-green-600",
  진행중: "bg-indigo-50 text-indigo-600",
  미완료: "bg-amber-50 text-amber-600",
};

const MOCK_PROJECTS = [
  {
    id: 1,
    name: "게시판 서비스 (Spring Boot)",
    updatedAt: "2026-09-08",
    status: "진행중",
    progress: 68,
    total: 22,
    done: 15,
  },
  {
    id: 2,
    name: "SpecPilot 프론트엔드 (React)",
    updatedAt: "2026-09-05",
    status: "완료",
    progress: 100,
    total: 14,
    done: 14,
  },
  {
    id: 3,
    name: "결제 API (FastAPI)",
    updatedAt: "2026-08-29",
    status: "미완료",
    progress: 20,
    total: 10,
    done: 2,
  },
];

function ProjectCard({ project }) {
  return (
    <Link
      to={`/projects/${project.id}`}
      className="flex items-center justify-between border border-gray-100 rounded-xl px-5 py-4 hover:border-gray-200 hover:bg-gray-50/50 transition-colors"
    >
      <div className="flex items-center gap-4 min-w-0">
        <div className="w-10 h-10 rounded-lg bg-indigo-50 text-indigo-500 flex items-center justify-center shrink-0">
          <FolderGit2 size={18} />
        </div>
        <div className="min-w-0">
          <p className="text-sm font-medium text-gray-900 truncate">{project.name}</p>
          <p className="text-xs text-gray-400 mt-0.5">
            최근 분석 {project.updatedAt} · 요구사항 {project.done}/{project.total}
          </p>
        </div>
      </div>

      <div className="flex items-center gap-4 shrink-0">
        <div className="hidden sm:flex items-center gap-2 w-32">
          <div className="flex-1 h-1.5 bg-gray-100 rounded-full overflow-hidden">
            <div
              className="h-full bg-indigo-500 rounded-full"
              style={{ width: `${project.progress}%` }}
            />
          </div>
          <span className="text-xs text-gray-400 w-8 text-right">{project.progress}%</span>
        </div>
        <span
          className={`text-xs font-medium px-2.5 py-1 rounded-full ${STATUS_STYLES[project.status]}`}
        >
          {project.status}
        </span>
        <ChevronRight size={16} className="text-gray-300" />
      </div>
    </Link>
  );
}

export default function MyPage() {
  const [user] = useState({
    name: "홍길동",
    email: "hong@company.com",
    joinedAt: "2026-06-12",
  });

  return (
    <div className="min-h-screen bg-white flex flex-col">
      <Header />

      <main className="flex-1 w-full max-w-4xl mx-auto px-6 py-12">
        {/* 프로필 */}
        <section className="flex items-center gap-5 pb-8 border-b border-gray-100">
          <div className="w-16 h-16 rounded-full bg-gray-900 text-white flex items-center justify-center text-xl font-semibold shrink-0">
            {user.name[0]}
          </div>
          <div className="min-w-0">
            <h1 className="text-lg font-semibold text-gray-900">{user.name}</h1>
            <p className="text-sm text-gray-500 mt-0.5">{user.email}</p>
            <p className="text-xs text-gray-400 mt-1">{user.joinedAt} 가입</p>
          </div>
          <button className="ml-auto text-sm border border-gray-200 rounded-lg px-4 py-2 text-gray-600 hover:border-gray-300 hover:text-gray-900 transition-colors shrink-0">
            프로필 수정
          </button>
        </section>

        {/* 내 프로젝트 */}
        <section className="mt-10">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-gray-900">내 프로젝트</h2>
            <Link
              to="/projects/new"
              className="text-sm text-indigo-600 hover:text-indigo-700 font-medium"
            >
              + 새 프로젝트
            </Link>
          </div>

          <div className="space-y-3">
            {MOCK_PROJECTS.map((project) => (
              <ProjectCard key={project.id} project={project} />
            ))}
          </div>
        </section>

        {/* 계정 설정 */}
        <section className="mt-12">
          <h2 className="text-sm font-semibold text-gray-900 mb-4">계정 설정</h2>
          <div className="border border-gray-100 rounded-xl divide-y divide-gray-100">
            <button className="w-full flex items-center gap-3 px-5 py-4 text-sm text-gray-700 hover:bg-gray-50/50 transition-colors text-left">
              <KeyRound size={16} className="text-gray-400" />
              비밀번호 변경
              <ChevronRight size={15} className="text-gray-300 ml-auto" />
            </button>
            <button className="w-full flex items-center gap-3 px-5 py-4 text-sm text-gray-700 hover:bg-gray-50/50 transition-colors text-left">
              <User size={16} className="text-gray-400" />
              알림 설정
              <ChevronRight size={15} className="text-gray-300 ml-auto" />
            </button>
            <button className="w-full flex items-center gap-3 px-5 py-4 text-sm text-red-500 hover:bg-red-50/40 transition-colors text-left">
              <LogOut size={16} />
              로그아웃
            </button>
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
}