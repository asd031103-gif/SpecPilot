// 어두운 섹션 뒤에 깔리는 격자 패턴 + 떠다니는 빛. 부모에 relative overflow-hidden이 필요해요.
export default function GridBackdrop() {
  return (
    <>
      <div className="pointer-events-none absolute inset-0 bg-[linear-gradient(rgba(255,255,255,0.05)_1px,transparent_1px),linear-gradient(90deg,rgba(255,255,255,0.05)_1px,transparent_1px)] bg-size-[64px_64px] mask-[radial-gradient(ellipse_at_center,black_30%,transparent_75%)]" />
      <div className="pointer-events-none absolute -top-40 -left-32 h-[520px] w-[520px] rounded-full bg-blue-600/30 blur-[120px] animate-float" />
      <div className="pointer-events-none absolute -bottom-40 -right-32 h-[560px] w-[560px] rounded-full bg-indigo-500/25 blur-[120px] animate-float-slow" />
    </>
  );
}
