import {
    MessageCircle,
    Mail,
    Phone,
  } from "lucide-react";
  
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
  
  function Footer() {
    const navigate = useNavigate();
  
    return (
      <footer className="w-full bg-white pt-14 pb-10">
        <div className="max-w-6xl mx-auto px-6 flex flex-col items-center text-center">
          <Logo size="small" />
  
          <p className="mt-5 text-sm text-gray-500 leading-relaxed">
            기획서에서 구현 요구사항을 추출하고
            <br />
            개발 코드와 직접 대조하여 검증
          </p>
  
          <p className="mt-8 text-sm text-gray-700 font-medium">
            문의하기
          </p>
  
          <div className="mt-3 flex items-center gap-3">
            <button className="flex items-center gap-2 text-sm text-gray-600 border border-gray-200 rounded-full px-4 py-2 hover:border-gray-300 hover:text-gray-900 transition-colors">
              <MessageCircle size={15} />
              채팅
            </button>
  
            <button className="flex items-center gap-2 text-sm text-gray-600 border border-gray-200 rounded-full px-4 py-2 hover:border-gray-300 hover:text-gray-900 transition-colors">
              <Mail size={15} />
              이메일
            </button>
  
            <button className="flex items-center gap-2 text-sm text-gray-600 border border-gray-200 rounded-full px-4 py-2 hover:border-gray-300 hover:text-gray-900 transition-colors">
              <Phone size={15} />
              전화
            </button>
          </div>
  
          <div className="w-full max-w-2xl border-t border-gray-100 mt-10 pt-6 flex items-center justify-center gap-6 text-xs text-gray-400">
            <button className="hover:text-gray-600 transition-colors">
              이용약관
            </button>
  
            <button className="hover:text-gray-600 transition-colors">
              개인정보처리방침
            </button>
  
            <button className="hover:text-gray-600 transition-colors">
              고객센터
            </button>
          </div>
        </div>
      </footer>
    );
  }
  
  export default Footer;