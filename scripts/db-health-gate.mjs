/* 2026-12-23(사용자: 계산·저장이 다시는 안 끊기게) - 무거운 단계를 시작하기 전에 저장소(Supabase)가 건강한지 확인하고, 아니면 회복될 때까지 기다림.
   건강 = 앱 API(boardCacheMeta)가 8초 안에 200으로 답함. 기다려도 안 되면 종료 코드 1(계산을 시작하지 않고 다시 시도 흐름으로 넘김). */
const SITE = process.env.SITE_URL || 'https://1234auction.vercel.app';
const WAIT_MIN = Number(process.env.GATE_WAIT_MIN || 20);
const t0 = Date.now();
for (let i = 1; ; i++) {
  const s = Date.now();
  let ok = false, info = '';
  try {
    const r = await fetch(`${SITE}/api/data-coverage?mode=boardCacheMeta&nocache=${Date.now()}`, { signal: AbortSignal.timeout(30000) });
    const ms = Date.now() - s; info = `${r.status} ${ms}ms`; ok = r.status === 200 && ms < 8000;
  } catch (e) { info = '응답 없음(' + (e.name || e.message) + ')'; }
  console.log(`🩺 저장소 확인 ${i}회: ${info}${ok ? ' - 정상' : ''}`);
  if (ok) process.exit(0);
  if (Date.now() - t0 > WAIT_MIN * 60 * 1000) { console.log(`::error::저장소가 ${WAIT_MIN}분 넘게 정상이 아니에요 - 이 단계를 시작하지 않아요`); process.exit(1); }
  await new Promise((r) => setTimeout(r, 60000));
}
