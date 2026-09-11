import {
    Search,
    ArrowRight,
  } from "lucide-react";
  
  import { useNavigate } from "react-router-dom";
  
  import Header from "../components/Header";
  import Footer from "../components/Footer";
  
  function LandingPage() {
    const navigate = useNavigate();
  
    return (
      <div className="min-h-screen bg-white">
        <Header />
  
        <main>
          <div className="max-w-6xl mx-auto px-4 pt-6">
            <div
              className="rounded-2xl px-8 py-24 flex flex-col items-center text-center"
              style={{
                background:
                  "linear-gradient(135deg, #eef1fc 0%, #e4e9fb 45%, #dde5fa 100%)",
              }}
            >
              <p className="text-gray-500 text-base mb-2">
                코드 검증
              </p>
  
              <h1 className="text-3xl sm:text-4xl font-bold text-indigo-600 mb-6">
                요구사항 검증 및 테스트
              </h1>
  
              <p className="text-gray-500 text-sm sm:text-base leading-relaxed max-w-xl mb-10">
                기획서를 개발 가능한 요구사항으로 구조화하고,
                실제 코드 흐름에 따라 기획대로 구현되었는지
                검증한 뒤 테스트 사양서까지 자동 생성
              </p>
  
              <button
                onClick={() => navigate("/login")}
                className="flex items-center gap-2 bg-gray-900 text-white px-6 py-3 rounded-full text-sm font-medium hover:bg-gray-800 transition-colors"
              >
                <Search size={16} />
  
                코드 검사 시작하기
  
                <ArrowRight size={16} />
              </button>
            </div>
          </div>
        </main>
  
        <Footer />
      </div>
    );
  }
  
  export default LandingPage;