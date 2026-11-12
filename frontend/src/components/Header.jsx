import { useEffect, useState } from "react";
import { ArrowLeft, User } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { isLoggedIn } from "../api/session";

export function Logo({ size = "default", light = false }) {
  const dims =
    size === "small"
      ? "w-7 h-7 text-sm"
      : "w-8 h-8 text-base";

  return (
    <div className="flex items-center gap-2">
      <div
        className={`${dims} rounded-lg font-semibold flex items-center justify-center transition-colors duration-500 ${
          light ? "bg-white text-gray-900" : "bg-gray-900 text-white"
        }`}
      >
        S
      </div>

      <span
        className={`font-semibold text-lg transition-colors duration-500 ${
          light ? "text-white" : "text-gray-900"
        }`}
      >
        SpecPilot
      </span>
    </div>
  );
}

// overlay: 어두운 히어로 위에 투명하게 떠 있다가 스크롤하면 반투명 흰 배경으로 바뀌는 헤더
// wide: 첫 화면·프로젝트 목록·상세처럼 본문이 넓은 페이지에서 본문 폭(1320px)에 맞춘다
function Header({ showBack = false, onBack, overlay = false, wide = false }) {
  const navigate = useNavigate();
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    if (!overlay) return;
    const onScroll = () => setScrolled(window.scrollY > 80);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [overlay]);

  const light = overlay && !scrolled;
  const shell = overlay
    ? `fixed inset-x-0 top-0 z-50 border-b transition-all duration-500 ${
        scrolled
          ? "bg-white/95 backdrop-blur-xl border-gray-200/70 shadow-sm shadow-slate-900/[0.04]"
          : "bg-transparent border-white/10"
      }`
    : "w-full bg-white border-b border-gray-100";
  const iconTone = light
    ? "text-white/70 hover:text-white"
    : "text-gray-400 hover:text-gray-600";

  return (
    <header className={shell}>
      <div className={`${wide ? "max-w-[1320px]" : "max-w-6xl"} mx-auto px-6 py-4 flex items-center justify-between`}>
        <div className="flex items-center gap-4">
          {showBack && (
            <button
              aria-label="뒤로가기"
              onClick={onBack}
              className={`${iconTone} transition-colors`}
            >
              <ArrowLeft size={20} />
            </button>
          )}

          <button
            onClick={() => navigate("/")}
            className="cursor-pointer"
          >
            <Logo light={light} />
          </button>
        </div>

        <button
          aria-label="계정"
          onClick={() => navigate(isLoggedIn() ? "/mypage" : "/login")}
          className={`${iconTone} transition-colors`}
        >
          <User size={20} />
        </button>
      </div>
    </header>
  );
}

export default Header;
