import GridBackdrop from "./Backdrop";

// 앱 페이지 상단의 어두운 타이틀 밴드. 아래 본문은 -mt-16 으로 살짝 겹쳐 올리면 돼요.
// wide: 본문이 넓은 페이지(프로젝트 목록·상세)에서 본문 폭(1320px)에 맞춘다
export default function PageHero({ eyebrow, title, description, actions, wide = false }) {
  return (
    <section className="relative overflow-hidden bg-[#060a18] pt-28 pb-28 text-white">
      <GridBackdrop />
      <div className={`relative mx-auto flex ${wide ? "max-w-[1320px]" : "max-w-6xl"} animate-rise flex-col gap-6 px-6 sm:flex-row sm:items-end sm:justify-between`}>
        <div className="min-w-0">
          {eyebrow && (
            <p className="font-display text-xs font-medium tracking-[0.35em] text-blue-300/80">
              {eyebrow}
            </p>
          )}
          <h1 className="mt-3 truncate font-display text-3xl font-semibold tracking-tight sm:text-5xl">
            {title}
          </h1>
          {description && (
            <p className="mt-3 text-sm text-white/55 sm:text-base">{description}</p>
          )}
        </div>
        {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
      </div>
    </section>
  );
}
