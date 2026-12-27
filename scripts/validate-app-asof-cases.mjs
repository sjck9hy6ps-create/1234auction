/* 아파트 낙찰사례 종단 재계산(2026-11-07) - 사례마다 낙찰일 35일 전 자료로 앱 계산(종합 평가 보정 포함)을 돌려 rows.json로 저장. 낙찰가 모델을 종합 예상매도가 기준으로 다시 학습·채점하는 데 씀. */
import { chromium } from 'playwright';
import fs from 'fs';
const SITE = process.env.SITE_URL || 'https://1234auction.vercel.app';
const PREFIXES = (process.env.LAWD_PREFIX || '11').split(',');
const FROM = process.env.SALE_FROM || '2025-02-15';
const TO = process.env.SALE_TO || '9999-12-31';
const LONG_YEARS = process.env.LONG_YEARS ? parseInt(process.env.LONG_YEARS, 10) : 0;
const OUT = process.env.OUT_FILE || 'rows.json';
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1400, height: 900 }, timezoneId: 'Asia/Seoul', locale: 'ko-KR' });
page.on('pageerror', (e) => console.log('페이지 오류:', String(e).slice(0, 160)));
// 2026-12-28: 앱은 카카오 지도 SDK가 받아져야 시작함. 실행 서버에 따라 dapi.kakao.com 연결이 통째로 안 되는 경우가 있어(같은 서버에서 1시간 내내 실패), 3분 안에 연결이 안 되면 바로 끝내고 워크플로가 새 서버에서 다시 함
for (const t0k = Date.now(); ;) {
  if (await fetch('https://dapi.kakao.com/v2/maps/sdk.js', { signal: AbortSignal.timeout(10000) }).then(() => true).catch(() => false)) break;
  if (Date.now() - t0k > 3 * 60 * 1000) { console.log('❌ 이 실행 서버에서 카카오 지도 서버에 연결되지 않음 - 새 서버에서 다시 해야 함'); await browser.close(); process.exit(3); }
  await page.waitForTimeout(20000);
}
page.on('requestfailed', (q) => { if (/dapi\.kakao\.com/.test(q.url())) console.log('카카오 요청 실패:', q.failure() && q.failure().errorText); });
for (let t = 1; ; t++) {   // 화면이 늦게 열리면 다시 연다(2026-12-06: 한 번의 시간 초과로 지역 전체가 빠졌음)
  try {
    await page.goto(SITE, { waitUntil: 'load', timeout: 180000 });
    await page.waitForFunction(() => typeof auctionList !== 'undefined' && auctionList.length > 100 && typeof bidCaseList !== 'undefined' && bidCaseList.length > 1000, null, { timeout: 240000 });
    break;
  } catch (e) { console.log('화면 열기 실패', t, String(e.message).slice(0, 120)); if (t >= 5) throw e; await page.waitForTimeout(60000 * t); }
}
await page.waitForTimeout(5000);
await page.addScriptTag({ path: 'scripts/lib/asof-harness-cases.js' });
if (process.env.ABLATE === '1') await page.evaluate(() => { window.__ablate = true; });
await page.evaluate(() => { try { loadSaleRuleParams(); } catch (e) {} });
await page.evaluate(() => { try { loadWinbidModel(); } catch (e) {} });
// 정적 파일(/winbid-model.json)이 먼저 도착하면 위험 표·종합 시세 정보가 없는 옛 모델이라, 서버가 준 최신 모델(riskTable 포함)이 올 때까지 기다림(2026-11-08 수정)
try { await page.waitForFunction(() => typeof winbidModel !== 'undefined' && !!winbidModel && !!winbidModel.riskTable && !!winbidModel.estStack, null, { timeout: 150000 }); } catch (e) { console.log('최신 낙찰가 모델을 못 받음 - 채점이 옛 모델 기준일 수 있음'); }
console.log('낙찰가 모델:', await page.evaluate(() => winbidModel ? JSON.stringify({ gen: winbidModel.generatedAt, estStack: !!winbidModel.estStack, risk: !!winbidModel.riskTable, cond: !!(winbidModel.riskTable && winbidModel.riskTable['낙찰조건'] && winbidModel.riskTable['낙찰조건'].use) }) : '없음'));
await page.waitForTimeout(4000);
const plan = await page.evaluate(([from, pf, to]) => {
  const cs = bidCaseList.filter((c) => /아파트/.test(c.propertyType || '') && c.saleDate >= from && c.saleDate < to && c.finalBidPrice > 0 && c.minBidPrice > 0 && c.areaM2 > 0);
  const by = __vc.assign(cs), out = {};
  Object.keys(by).forEach((l) => { if (pf.some((p) => l.startsWith(p))) out[l] = by[l]; });
  return { total: cs.length, byLawd: out };
}, [FROM, PREFIXES, TO]);
console.log('대상 사례', plan.total, '지역', Object.keys(plan.byLawd).length);
const rows = [], failed = [];
let todo = Object.keys(plan.byLawd).sort();
for (let round = 1; round <= 3 && todo.length; round++) {   // 실패한 지역은 다시 계산
  if (round > 1) { console.log('실패 지역 다시 계산', todo.length); await page.waitForTimeout(60000); }
  const again = [];
  for (const l of todo) {
    try {
      const r = await page.evaluate(([lawd, ids, yrs]) => { const set = new Set(ids); return __vc.processCases(lawd, bidCaseList.filter((c) => set.has(c.id)), 35, yrs ? { years: yrs } : null); }, [l, plan.byLawd[l], LONG_YEARS]);
      r.forEach((x) => rows.push(x));
    } catch (e) { again.push(l); console.log('❌', l, String(e.message || e).slice(0, 140)); }
  }
  todo = again;
}
failed.push(...todo);
await browser.close().catch(() => {});
fs.writeFileSync(OUT, JSON.stringify(rows));
console.log('rows', rows.length, '오류 행', rows.filter((r) => r.err).length, '보정 적용', rows.filter((r) => r.stk).length, '실패 지역', failed.length);
if (failed.length) { console.log('끝내 실패한 지역', failed.join(',')); process.exit(1); }
if (!rows.length) process.exit(0);

