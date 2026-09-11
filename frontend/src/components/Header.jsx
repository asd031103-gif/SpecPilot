import { Bell, User } from "lucide-react";
import { useNavigate } from "react-router-dom";

function Logo({ size = "default" }) {
  const dims =
    size === "small"
      ? "w-7 h-7 text-sm"
      : "w-8 h-8 text-base";

  return (
    <div className="flex items-center gap-2">
      <div
        className={`${dims} rounded-lg bg-gray-900 text-white font-semibold flex items-center justify-center`}
      >
        S
      </div>

      <span className="font-semibold text-gray-900 text-lg">
        SpecPilot
      </span>
    </div>
  );
}

function Header() {
  const navigate = useNavigate();

  return (
    <header className="w-full bg-white border-b border-gray-100">
      <div className="max-w-6xl mx-auto px-6 py-4 flex items-center justify-between">
        <button
          onClick={() => navigate("/")}
          className="cursor-pointer"
        >
          <Logo />
        </button>

        <div className="flex items-center gap-4">
        <button
            aria-label="마이페이지 테스트"
            onClick={() => navigate("/mypage")}
            className="text-gray-400 hover:text-gray-600 transition-colors"
            
          >
            <User size={20} />
          </button>
          <button
            aria-label="알림"
            onClick={() => navigate("/project")}
            className="text-gray-400 hover:text-gray-600 transition-colors"
          >
            <Bell size={20} />
          </button>

          <button
            aria-label="계정"
            onClick={() => navigate("/login")}
            className="text-gray-400 hover:text-gray-600 transition-colors"
          >
            <User size={20} />
          </button>
        </div>
      </div>
    </header>
  );
}

export default Header;