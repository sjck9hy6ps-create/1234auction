// 2026-12-02 전월세 한 지역을 국토부에서 직접 받아 달별 건수를 DB와 비교(저장 안 함, 읽기만).
// 사용: CODES=12820,12810 MONTHS=202606,202607,... node scripts/check-rent-region.mjs
import { supabase, API_KEY, sleep, LAWD_CODES } from './shared-rent.mjs';
const CODES = (process.env.CODES || '12820').split(',').map(s => s.trim()).filter(Boolean);
const MONTHS = (process.env.MONTHS || '202606,202607,202608,202609,202610,202611').split(',').map(s => s.trim()).filter(Boolean);
async function raw(code, ym, endpoint) {
  const url = `https://apis.data.go.kr/1613000/${endpoint}?serviceKey=${encodeURIComponent(API_KEY)}&LAWD_CD=${code}&DEAL_YMD=${ym}&numOfRows=1000&pageNo=1`;
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(25000) });
    const t = await res.text();
    const rc = (t.match(/<resultCode>([^<]*)</) || [])[1], msg = (t.match(/<resultMsg>([^<]*)</) || [])[1], total = (t.match(/<totalCount>(\d+)</) || [])[1];
    return { http: res.status, rc, msg, total: total == null ? null : +total, items: (t.match(/<item>/g) || []).length };
  } catch (e) { return { err: String(e.message || e).slice(0, 80) }; }
}
for (const code of CODES) {
  console.log(`\n=== ${code}`);
  for (const ym of MONTHS) {
    const rent = await raw(code, ym, 'RTMSDataSvcAptRent/getRTMSDataSvcAptRent');
    await sleep(400);
    const sale = await raw(code, ym, 'RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev');
    await sleep(400);
    const nm = (LAWD_CODES.find(c => c.code === code) || {}).name || code;
    let dbN = null;
    try { const r = await supabase.from('house_rent').select('*', { count: 'exact', head: true }).eq('region', nm).gte('deal_date', +(ym + '01')).lte('deal_date', +(ym + '31')); dbN = r.error ? 'err:' + r.error.message.slice(0, 40) : r.count; } catch (e) { dbN = 'err'; }
    console.log(`${ym} | 국토부 전월세 ${JSON.stringify(rent)} | 국토부 매매 total=${sale.total ?? JSON.stringify(sale)} | DB 전월세 ${dbN}`);
  }
}

// SCAN=12 이면: 그 접두 코드 전체를 훑어 각 달에 '함평' 관련 법정동(NEEDLE) 거래가 어느 코드에 들어 있는지 출력
if (process.env.SCAN) {
  const needle = new RegExp(process.env.NEEDLE || '함평|학교면|엄다면|나산면|해보면|월야면|손불면|신광면');
  for (const ym of MONTHS) {
    const found = {};
    for (const c of LAWD_CODES.filter(c => c.code.startsWith(process.env.SCAN))) {
      const url = `https://apis.data.go.kr/1613000/RTMSDataSvcAptRent/getRTMSDataSvcAptRent?serviceKey=${encodeURIComponent(API_KEY)}&LAWD_CD=${c.code}&DEAL_YMD=${ym}&numOfRows=1000&pageNo=1`;
      try { const t = await (await fetch(url, { signal: AbortSignal.timeout(25000) })).text(); const um = [...t.matchAll(/<umdNm>([^<]*)</g)].map(m => m[1].trim()); const hit = um.filter(u => needle.test(u)).length; if (hit) found[`${c.code} ${c.name}`] = hit; }
      catch (e) {}
      await sleep(250);
    }
    console.log(`SCAN ${ym} → 함평 관련 법정동 거래가 들어 있는 코드: ${JSON.stringify(found)}`);
  }
}
