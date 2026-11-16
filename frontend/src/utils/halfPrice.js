// 반값 분석 (서버 llm/batching.py): LLM 호출을 모아 Message Batches API 로 보낸다. 비용 절반, 단계마다 보통 수 분~1시간.

export const usd = (x) => (x == null ? null : x < 0.01 ? "$0.01 미만" : `$${x.toFixed(2)}`);


const minutesSince = (epochSec) => Math.max(0, Math.round((Date.now() / 1000 - epochSec) / 60));

// 실행 중인 반값 분석의 상태 한 줄. 반값 분석이 아니면 null.
export function batchStatusText(progress) {
  if (!progress?.run?.batch) return null;
  const b = progress.batch;
  if (!b || !b.round) return "반값 분석 · 배치로 보낼 요청을 모으는 중이에요";
  const parts = [`반값 분석 · ${b.round}번째 배치`];
  if (b.waiting) parts.push(`${b.waiting}개 결과를 기다리는 중`);
  if (b.since) parts.push(`보낸 지 ${minutesSince(b.since)}분`);
  if (b.reused) parts.push(`예전 배치 결과 ${b.reused}개 다시 씀`);
  return parts.join(" · ") + " · 창을 닫아도 서버에서 계속 돌아요";
}
