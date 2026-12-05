// 신고가 동네 순위를 미리 계산해 저장(2026-12-06, 조회 1초 이내). 계산은 API(live=1)가 하던 그대로, 모든 구간이 성공한 결과만 저장
const SITE = process.env.SITE_URL || 'https://1234auction.vercel.app';
const U = process.env.SUPABASE_URL.replace(/\/$/, ''), K = process.env.SUPABASE_SERVICE_ROLE_KEY;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function live(type, sido) {
  for (let i = 0; i < 4; i++) {
    try {
      const r = await fetch(`${SITE}/api/data-coverage?mode=newHighDongs&live=1&type=${type}${sido ? '&sido=' + encodeURIComponent(sido) : ''}&t=${Date.now()}`, { signal: AbortSignal.timeout(300000) });
      // 일부 구간이 실패한 응답은 서버가 no-store로 보냄 → 저장하지 않고 다시
      if (r.ok && !/no-store/.test(r.headers.get('cache-control') || '')) return await r.json();
      console.log('  재시도', type, sido || '전국', r.status);
    } catch (e) { console.log('  재시도', type, sido || '전국', e.message); }
    await sleep(15000);
  }
  return null;
}
const first = await live('villa', '서울');
if (!first) throw new Error('첫 계산 실패');
const failed = [];
for (const sido of ['', ...first.sidoList]) {
  for (const type of ['apt', 'villa']) {
    const t0 = Date.now(), d = await live(type, sido);
    if (!d || !Array.isArray(d[type])) { failed.push(type + ' ' + (sido || '전국')); continue; }
    const now = new Date().toISOString();
    const w = await fetch(`${U}/rest/v1/leader_follower_cache?on_conflict=id`, { method: 'POST', headers: { apikey: K, Authorization: 'Bearer ' + K, 'Content-Type': 'application/json', Prefer: 'resolution=merge-duplicates' },
      body: JSON.stringify([{ id: `signal|__newhigh__|${type}|${sido || 'all'}`, payload: { list: d[type], generatedAt: now }, fetched_at: now }]) });
    if (!w.ok) { failed.push(type + ' ' + (sido || '전국') + ' 저장 ' + w.status); continue; }
    console.log(type, sido || '전국', d[type].length + '곳', Math.round((Date.now() - t0) / 100) / 10 + '초');
  }
}
if (failed.length) { console.log('실패', failed.join(', ')); process.exit(1); }
