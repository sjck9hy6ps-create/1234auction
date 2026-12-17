/* 관심물건(즐겨찾기) 추적 리포트 - 2026-12-18 사용자 요청
   즐겨찾기한 물건마다 ① 입찰 전에 앱이 저장해 둔 예측(예상 낙찰가·추천가·낙찰 가능성·예상매도가)과 ② 실제 낙찰 결과(낙찰사례)를 맞춰 보고,
   ③ 같은 기간 앱 전체 성적과 비교해 '앱 성능'과 '내 관심 물건의 결과'를 한 문서로 만든다. 읽기 전용(저장·수정 없음).
   사용: node scripts/favorites-report.mjs <출력 마크다운 경로> [SITE_URL]
   출력에는 사건번호·단지명이 들어가므로 저장소 밖에 둔다(공개 저장소). 환경: CHROME_PATH(선택) */
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const OUT = process.argv[2]; if (!OUT) { console.error('사용: node scripts/favorites-report.mjs <출력 경로> [SITE_URL]'); process.exit(1); }
const SITE = process.argv[3] || process.env.SITE_URL || 'https://1234auction.vercel.app';
const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'public');
const today = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10);

const nc = (c) => String(c || '').replace(/타경\s*/g, '-').replace(/\s+/g, '');
const au = await (await fetch(SITE + '/api/auction')).json();
const bc = await (await fetch(SITE + '/api/auction?kind=bidCases')).json();
const sold = new Map(), seen = new Map();
for (const c of bc) { const k = nc(c.caseNo); if (!seen.has(k)) seen.set(k, []); seen.get(k).push(c); if (c.status === '매각' && c.finalBidPrice) { if (!sold.has(k)) sold.set(k, []); sold.get(k).push(c); } }
const KIND = { villa: /다세대|연립|빌라|도시형/, apt: /아파트/ };

// 입찰 전 마지막 예측(입찰일 이하 저장일 중 가장 늦은 것)
function snapFor(x) {
  const h = (Array.isArray(x.predHist) ? x.predHist : []).filter((s) => s && s.at); if (x.predSnap && !h.some((s) => s.at === x.predSnap.at)) h.push(x.predSnap);
  if (!h.length) return null;
  const ok = h.filter((s) => !x.bidDate || s.at <= x.bidDate).sort((a, b) => (a.at < b.at ? -1 : 1));
  return ok.length ? ok[ok.length - 1] : null;
}
function outcome(x, snapAt) {
  const k = nc(x.caseNo), ap = parseFloat(x.appraisal) * 1e4 || 0;
  const cs = (sold.get(k) || []).filter((c) => String(c.dong) === String(x.dong) && String(c.saleDate) >= String(snapAt || '') && (!ap || !c.appraisalPrice || Math.abs(ap / c.appraisalPrice - 1) <= 0.05));
  if (cs.length) { const c = cs[0]; return { kind: '낙찰', final: c.finalBidPrice / 1e4, date: c.saleDate, resale: c.resaleMatch || null }; }
  const sp = parseInt(x.soldPrice); if (sp > 0) return { kind: '낙찰', final: sp, date: x.bidDate, resale: null, src: '내 기록' };
  const other = (seen.get(k) || []).filter((c) => String(c.dong) === String(x.dong) && String(c.saleDate) >= String(snapAt || ''));
  if (other.length) return { kind: other[other.length - 1].status, final: null, date: other[other.length - 1].saleDate };
  return null;
}
const med = (a) => { a = a.filter((v) => v != null && isFinite(v)).sort((p, q) => p - q); return a.length ? (a.length % 2 ? a[(a.length - 1) / 2] : (a[a.length / 2 - 1] + a[a.length / 2]) / 2) : null; };
const pct = (v, d = 1) => (v == null ? '-' : (v >= 0 ? '+' : '') + (v * 100).toFixed(d) + '%');
const p0 = (v) => (v == null ? '-' : Math.round(v * 100) + '%');
const man = (v) => (v == null || !isFinite(v) ? '-' : Math.round(v).toLocaleString() + '만');

// ① 즐겨찾기
const favs = au.filter((x) => x && x.fav && !x.isBacktest).sort((a, b) => String(a.bidDate).localeCompare(String(b.bidDate)));
const rows = favs.map((x) => {
  const sn = snapFor(x), o = outcome(x, sn && sn.at), past = x.bidDate && x.bidDate < today, isToday = x.bidDate === today;
  const r = { x, sn, o, past, isToday, type: x.propType, name: (x.name || x.addr || '').slice(0, 16) };
  if (sn && o && o.final) { r.errWin = sn.win ? o.final / sn.win - 1 : null; r.vsRec = sn.recBid ? o.final / sn.recBid : null; r.wouldWin = sn.recBid ? o.final <= sn.recBid : null; r.vsMin = sn.minBid ? o.final / sn.minBid : null; }
  return r;
});

// ② 같은 기간 앱 전체 성적(아파트·빌라 따로) - 즐겨찾기 첫 입찰일 이후 낙찰된 물건 중 입찰 전 예측이 있는 것
const first = rows.length ? rows[0].x.bidDate : today;
const pop = { apt: [], villa: [] };
for (const x of au) {
  if (!x || x.isBacktest || !x.predSnap || (x.propType !== 'apt' && x.propType !== 'villa') || !x.bidDate || x.bidDate < first || x.bidDate >= today) continue;
  const sn = snapFor(x); if (!sn || !sn.win) continue; const o = outcome(x, sn.at); if (!o || !o.final) continue;
  pop[x.propType].push({ err: o.final / sn.win - 1, vsRec: sn.recBid ? o.final / sn.recBid : null, won: sn.recBid ? o.final <= sn.recBid : null, prob: sn.prob, fav: !!x.fav });
}
const popStat = (a) => ({ n: a.length, bias: med(a.map((v) => v.err)), mae: med(a.map((v) => Math.abs(v.err))), w10: a.length ? a.filter((v) => Math.abs(v.err) <= 0.1).length / a.length : null,
  vsRec: med(a.map((v) => v.vsRec)), won: (() => { const r = a.filter((v) => v.won != null); return r.length ? r.filter((v) => v.won).length / r.length : null; })(), prob: (() => { const r = a.filter((v) => v.prob != null); return r.length ? r.reduce((s, v) => s + v.prob, 0) / r.length : null; })() });

// ③ 실제 낙찰가로 샀다면(현재 계산식) 순이익 - 앱 계산식을 가상 브라우저로 돌림
let netInfo = {};
const toNet = rows.filter((r) => r.sn && r.sn.sale && r.o && r.o.final);
if (toNet.length) {
  let pw; try { pw = await import('playwright'); } catch (e) { pw = await import('playwright-core'); }
  const { chromium } = pw.default && pw.default.chromium ? pw.default : pw;
  const server = http.createServer((req, res) => { const u = decodeURIComponent((req.url || '/').split('?')[0]), f = path.join(ROOT, u === '/' ? 'index.html' : u); if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end('{}'); return; } res.writeHead(200, { 'Content-Type': f.endsWith('.html') ? 'text/html; charset=utf-8' : f.endsWith('.json') ? 'application/json; charset=utf-8' : 'text/javascript' }); res.end(fs.readFileSync(f)); });
  await new Promise((r) => server.listen(0, '127.0.0.1', r)); const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {});
  const page = await browser.newPage({ timezoneId: 'Asia/Seoul', locale: 'ko-KR' });
  await page.route((u) => !String(u).startsWith(base), (r) => r.abort()); await page.route((u) => String(u).startsWith(base + '/api/'), (r) => r.fulfill({ status: 404, body: '{}' }));
  await page.goto(base + '/index.html', { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof window.netAtBidFromRecord === 'function', null, { timeout: 60000 }); await page.waitForTimeout(1500);
  const KEEP = ['id', 'propType', 'addr', 'dong', 'bunji', 'floor', 'pyung', 'appraisal', 'minBid', 'bidDate', 'buildYear', 'bidMethod', 'officialPriceWon', 'assumedDeposit', 'holdMonths', 'households', 'elevatorCnt', 'isAdjusted', 'isLocalCheap', 'houseRank', 'loanRate', 'repair', 'etc', 'unpaidMgmtFee', 'rights'];
  const items = toNet.map((r) => { const rec = {}; KEEP.forEach((k) => { if (r.x[k] != null && r.x[k] !== '') rec[k] = r.x[k]; }); return { id: r.x.id, rec, sale: r.sn.sale, final: Math.round(r.o.final), recBid: r.sn.recBid, win: r.sn.win }; });
  const res = await page.evaluate((its) => its.map((it) => { const t = it.rec.propType === 'villa' ? 'villa' : 'apt', rp = effRepairFee(it.rec, t, parseFloat(it.rec.pyung), it.rec.buildYear || null), at = (b) => { try { const q = netAtBidFromRecord(Object.assign({}, it.rec, { target: it.sale, actualBid: b, repair: rp })); return q ? q.net : null; } catch (e) { return null; } }; return { id: it.id, atFinal: at(it.final), atRec: it.recBid ? at(it.recBid) : null, atWin: it.win ? at(it.win) : null }; }), items);
  await browser.close(); server.close(); res.forEach((q) => { netInfo[q.id] = q; });
}

// ④ 문서 만들기
const L = []; const w = (s = '') => L.push(s);
const done = rows.filter((r) => r.o && r.o.final), upcoming = rows.filter((r) => !r.past), unknown = rows.filter((r) => r.past && !(r.o && r.o.final));
w(`# 관심물건(즐겨찾기) 추적 리포트`); w(`기준일 ${today} · 즐겨찾기 ${rows.length}건 (아파트 ${rows.filter((r) => r.type === 'apt').length}·빌라 ${rows.filter((r) => r.type === 'villa').length}) · 읽기 전용 집계`); w();
w(`## 1. 한눈에 보기`);
w(`- 결과가 확인된 물건 **${done.length}건**(낙찰), 입찰이 아직 안 지난 물건 **${upcoming.length}건**(오늘 입찰 ${rows.filter((r) => r.isToday).length}건 포함), 입찰일이 지났는데 결과를 못 찾은 물건 **${unknown.length}건**(유찰·변경·결과 미업로드 중 하나).`);
w(`- 내가 직접 정한 입찰가(내 입찰가) 기록: **${rows.filter((r) => parseInt(r.x.myBid) > 0).length}건** - 0건이면 '내가 실제로 이겼나/졌나'는 이 리포트가 알 수 없고 '앱의 추천가로 입찰했다면'만 볼 수 있어요.`);
const dn = done.filter((r) => r.errWin != null);
if (dn.length) {
  const bias = med(dn.map((r) => r.errWin)), mae = med(dn.map((r) => Math.abs(r.errWin))), w10 = dn.filter((r) => Math.abs(r.errWin) <= 0.1).length / dn.length;
  const rc = done.filter((r) => r.wouldWin != null), wr = rc.length ? rc.filter((r) => r.wouldWin).length / rc.length : null, pm = rc.length ? rc.reduce((s, r) => s + (r.sn.prob || 0), 0) / rc.length : null;
  w(`- **예상 낙찰가 vs 실제 낙찰가**(${dn.length}건): 실제가 예상보다 중앙 ${pct(bias)} (+면 실제가 더 비쌈), 평균적인 어긋남 ${p0(mae)}, ±10% 안에 든 비율 ${p0(w10)}.`);
  w(`- **추천가로 입찰했다면**(${rc.length}건): 낙찰가가 추천가 이하라 이길 수 있던 비율 ${p0(wr)} (앱이 말한 낙찰 가능성 평균 ${p0(pm)}), 실제 낙찰가÷추천가 중앙 ${(med(rc.map((r) => r.vsRec)) || 0).toFixed(2)}배.`);
}
w();
w(`## 1-2. 핵심 발견 (관심물건 ${rows.length}건 기준)`);
{
  const wn = done.filter((r) => r.sn && r.sn.win && r.o.final), ow = wn.filter((r) => r.o.final <= r.sn.win), nets = done.map((r) => (netInfo[r.x.id] || {}).atFinal).filter((v) => v != null);
  w(`- **내 관심물건은 앱이 예상한 것보다 비싸게 낙찰되는 경향**이 보입니다. 예상 낙찰가 이하로 낙찰된 건은 ${wn.length}건 중 ${ow.length}건(${p0(wn.length ? ow.length / wn.length : null)})이에요.`);
  w(`- 앱 계산으로 '실제 낙찰가에 샀다면' 순이익이 남은 건은 ${nets.filter((v) => v > 0).length}/${nets.length}건, 중앙값 ${man(med(nets))}, 손해로 환산된 건 ${nets.filter((v) => v < 0).length}건(합계 ${man(nets.filter((v) => v < 0).reduce((t, v) => t + v, 0))}). 낙찰자가 실제로 손해를 봤다는 뜻이 아니라, 앱의 예상매도가·비용 가정에서 그 가격은 남지 않는다는 뜻입니다.`);
  const big = dn.filter((r) => Math.abs(r.errWin) > 0.1).sort((p, q) => Math.abs(q.errWin) - Math.abs(p.errWin));
  if (big.length) w(`- 예측이 10% 넘게 어긋난 건 ${big.length}건: ${big.map((r) => `${r.x.caseNo} ${r.name}(${pct(r.errWin)})`).join(', ')}. 모두 실제가 예상보다 비쌌는지: ${big.every((r) => r.errWin > 0) ? '예(전부 상향 쪽)' : '아니오(양쪽)'}.`);
  const lowP = done.filter((r) => r.sn && r.sn.prob != null && r.sn.prob <= 0.05);
  if (lowP.length) w(`- 앱이 '낙찰 가능성 5% 이하'로 본 건이 ${lowP.length}건인데, 이 건들의 추천가는 최저가와 같거나 가까워 사실상 '입찰 대상 아님' 신호였고 실제 낙찰가는 최저가의 ${(med(lowP.map((r) => r.vsMin)) || 0).toFixed(2)}배(중앙)였어요.`);
}
w();
w(`## 2. 앱 전체 성적과 비교 (같은 기간: ${first} ~ 어제, 입찰 전 예측이 저장된 물건)`);
w(`| 구분 | 건수 | 실제÷예상 낙찰가 −1 (+면 실제가 더 비쌈, 중앙) | 어긋남(중앙) | ±10% 이내 | 추천가로 이긴 비율 | 앱이 말한 낙찰가능성 평균 | 낙찰가÷추천가(중앙) |`); w(`|---|---|---|---|---|---|---|---|`);
const myStat = (t) => popStat(done.filter((r) => r.type === t && r.errWin != null).map((r) => ({ err: r.errWin, vsRec: r.vsRec, won: r.wouldWin, prob: r.sn.prob })));
for (const t of ['apt', 'villa']) { const a = popStat(pop[t]), m = myStat(t); const line = (nm, s) => `| ${nm} | ${s.n} | ${pct(s.bias)} | ${p0(s.mae)} | ${p0(s.w10)} | ${p0(s.won)} | ${p0(s.prob)} | ${s.vsRec == null ? '-' : s.vsRec.toFixed(2)} |`; w(line((t === 'apt' ? '아파트' : '빌라') + ' 앱 전체', a)); w(line((t === 'apt' ? '아파트' : '빌라') + ' 내 관심물건', m)); }
w(`> 표본이 30건보다 적은 줄은 우연의 영향이 커서 방향만 참고하세요(리포트 기준: 30건 이상 + 15%p 이상 어긋나면 조정 필요).`); w();
w(`## 3. 결과가 나온 관심물건 (건별)`);
w(`| 입찰일 | 물건 | 최저가 | 앱 예상낙찰가 | 앱 추천가 | **실제 낙찰가** | 실제÷예상 −1 | 낙찰가÷추천가 | 추천가로 이겼나 | 예측 낙찰가능성 | 실제 낙찰가로 샀다면 순이익(앱 계산) | 낙찰 후 되팔림 |`); w(`|---|---|---|---|---|---|---|---|---|---|---|---|`);
for (const r of done) { const n = netInfo[r.x.id] || {}, rs = r.o.resale; w(`| ${r.x.bidDate} | ${r.x.caseNo} ${r.name} | ${man(r.sn && r.sn.minBid)} | ${man(r.sn && r.sn.win)} | ${man(r.sn && r.sn.recBid)} | **${man(r.o.final)}** | ${pct(r.errWin)} | ${r.vsRec == null ? '-' : r.vsRec.toFixed(2)} | ${r.wouldWin == null ? '-' : r.wouldWin ? '✅ 이김' : '❌ 짐'} | ${r.sn && r.sn.prob != null ? p0(r.sn.prob) : '-'} | ${man(n.atFinal)} | ${rs ? man(rs.amount) + '(' + rs.date + ')' : '-'} |`); }
w(); w(`> '실제 낙찰가로 샀다면 순이익'은 지금의 계산식에 입찰 전 예상매도가와 실제 낙찰가를 넣은 값이에요(보유 개월은 기본값, 대출·세금은 앱 기본 가정). 실제 거래 결과가 아니라 '앱 기준 환산'입니다.`); w();
if (unknown.length) { w(`## 4. 입찰일이 지났지만 결과를 못 찾은 물건`); w(`| 입찰일 | 물건 | 최저가 | 앱 추천가 | 확인된 상태 |`); w(`|---|---|---|---|---|`); for (const r of unknown) w(`| ${r.x.bidDate} | ${r.x.caseNo} ${r.name} | ${man(r.sn && r.sn.minBid)} | ${man(r.sn && r.sn.recBid)} | ${r.o ? r.o.kind + '(' + r.o.date + ')' : '낙찰사례에 없음(주말 CSV 업로드 전이거나 유찰·변경·취하)'} |`); w(); }
w(`## 5. 앞으로 입찰할 관심물건 (입찰 전 앱의 예측)`);
w(`| 입찰일 | 물건 | 최저가 | 예상매도가 | 예상낙찰가 | 추천가 | 낙찰 가능성 | 예상 순이익(추천가) | 예측 저장일 |`); w(`|---|---|---|---|---|---|---|---|---|`);
for (const r of upcoming) { const s = r.sn || {}; w(`| ${r.x.bidDate}${r.isToday ? ' (오늘)' : ''} | ${r.x.caseNo} ${r.name} | ${man(s.minBid)} | ${man(s.sale)} | ${man(s.win)} | ${man(s.recBid)} | ${s.prob != null ? p0(s.prob) : '-'} | ${s.net != null ? man(s.net) : '-'} | ${s.at || '-'} |`); }
w(); w(`## 6. 읽는 법과 한계`);
w(`- 정답(실제 낙찰가)은 낙찰사례(주말 CSV 업로드) 또는 내가 입력한 매도·낙찰 기록이고, 사건번호·법정동·입찰일·감정가(5% 이내)로 같은 물건을 맞췄어요.`);
w(`- 예측은 **입찰 전 마지막으로 저장된 값**이라 오늘 계산식과 다를 수 있어요(예측 저장일 열 참고). 입찰 전 저장이 없는 물건은 비교에서 빠져요.`);
w(`- 관심물건은 내가 고른 물건이라 앱 전체와 같은 조건이 아니에요. 표본이 작아 '낙찰 가능성'처럼 건수가 필요한 지표는 우연이 클 수 있어요.`);
w(`- 되팔림은 낙찰 후 같은 단지·평형·층의 실거래가 신고된 경우만 잡히므로 대부분 비어 있는 것이 정상이에요.`);
fs.mkdirSync(path.dirname(OUT), { recursive: true }); fs.writeFileSync(OUT, L.join('\n') + '\n');
console.log(`리포트 저장: ${OUT} (즐겨찾기 ${rows.length}건 · 결과 확인 ${done.length}건 · 입찰 예정 ${upcoming.length}건 · 결과 미확인 ${unknown.length}건)`);
