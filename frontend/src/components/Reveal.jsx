import { useEffect, useRef, useState } from "react";

const OFFSETS = {
  up: "translate-y-12",
  left: "-translate-x-12",
  right: "translate-x-12",
};

// 화면에 들어오면 한 번 나타나는 래퍼. 자식은 group-[.is-shown]: 으로 등장 시점에 맞춰 애니메이션할 수 있어요.
export default function Reveal({ from = "up", delay = 0, className = "", children }) {
  const ref = useRef(null);
  const [shown, setShown] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setShown(true);
          observer.disconnect();
        }
      },
      { threshold: 0.2 }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  return (
    <div
      ref={ref}
      style={{ transitionDelay: `${delay}ms` }}
      className={`group transition-all duration-1000 ease-expo ${
        shown ? "is-shown translate-x-0 translate-y-0 opacity-100" : `opacity-0 ${OFFSETS[from]}`
      } ${className}`}
    >
      {children}
    </div>
  );
}
