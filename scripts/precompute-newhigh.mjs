// 신고가 동네 순위를 미리 계산해 저장(2026-12-06, 조회 1초 이내).
// 웹 서버를 거치면 60초 제한에 걸려(504) 조회가 실패했음 → DB 함수(rpc_new_high_dongs)를 직접 불러 계산. 구간·크기·합산은 api/data-coverage.js getNewHighDongsTrend와 같음
const U = process.env.SUPABASE_URL.replace(/\/$/, ''), K = process.env.SUPABASE_SERVICE_ROLE_KEY;
const H = { apikey: K, Authorization: 'Bearer ' + K, 'Content-Type': 'application/json' };
const SIDO = ['서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종', '경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주'];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const dayInt = (ago) => { const d = new Date(); d.setDate(d.getDate() - ago); return d.getFullYear() * 10000 + (d.getMonth() + 1) * 100 + d.getDate(); };
const buckets = (type) => { const n = type === 'villa' ? 60 : 40; return [0, 1, 2, 3, 4, 5].map((i) => ({ start: dayInt(n * (6 - i)), end: i === 5 ? dayInt(0) + 1 : dayInt(n * (5 - i)) })); };
async function rpc(type, sido, b, tries) {
  for (let i = 0; i < tries; i++) {
    try {
      const r = await fetch(U + '/rest/v1/rpc/rpc_new_high_dongs', { method: 'POST', headers: H, signal: AbortSignal.timeout(300000),
        body: JSON.stringify({ p_cutoff: b.start, p_end: b.end, p_sido: sido, p_type: type, p_min_size: 10, p_max_size: 300, p_limit: 2000 }) });
      if (r.ok) return await r.json();
      console.log('  재시도', type, sido || '전국', r.status, (await r.text()).slice(0, 160));
    } catch (e) { console.log('  재시도', type, sido || '전국', e.message); }
    await sleep(5000);
  }
  return null;
}
async function trend(type, sido) {
  const acc = {}, bs = buckets(type);
  for (let i = 0; i < 6; i++) {
    const rows = await rpc(type, sido, bs[i], sido ? 4 : 2);
    if (!rows) return null;
    rows.forEach((r) => { const k = r.region + '|' + r.dong; (acc[k] = acc[k] || { region: r.region, dong: r.dong, counts: [0, 0, 0, 0, 0, 0] }).counts[i] = Number(r.cnt); });
  }
  return Object.values(acc).map((x) => ({ ...x, total: x.counts.reduce((a, b) => a + b, 0) })).sort((a, b) => b.total - a.total);
}
async function save(type, sido, list) {
  const now = new Date().toISOString();
  const w = await fetch(U + '/rest/v1/leader_follower_cache?on_conflict=id', { method: 'POST', headers: { ...H, Prefer: 'resolution=merge-duplicates' },
    body: JSON.stringify([{ id: `signal|__newhigh__|${type}|${sido || 'all'}`, payload: { list: list.slice(0, 200), generatedAt: now }, fetched_at: now }]) });
  if (!w.ok) throw new Error('저장 실패 ' + w.status + ' ' + (await w.text()).slice(0, 160));
}
const failed = [];
for (const type of ['apt', 'villa']) {
  const parts = [];
  for (const sido of SIDO) {
    const t0 = Date.now(), list = await trend(type, sido);
    if (!list) { failed.push(type + ' ' + sido); continue; }
    parts.push(...list); await save(type, sido, list);
    console.log(type, sido, list.length + '곳', Math.round((Date.now() - t0) / 1000) + '초');
  }
  let all = await trend(type, null);
  if (!all && !failed.some((f) => f.startsWith(type))) { all = parts.sort((a, b) => b.total - a.total); console.log(type, '전국: 직접 계산이 시간 초과라 시·도 결과를 합침'); }
  if (all) { await save(type, null, all); console.log(type, '전국', all.length + '곳'); } else failed.push(type + ' 전국');
}
if (failed.length) { console.log('실패', failed.join(', ')); process.exit(1); }
