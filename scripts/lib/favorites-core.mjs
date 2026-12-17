/* 관심물건(즐겨찾기) 추적 - 공통 계산(2026-12-18). favorites-report.mjs(마크다운)와 favorites-weekly.mjs(주간 저장)가 같이 씀. 읽기 전용. */
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';

export const med = (a) => { a = a.filter((v) => v != null && isFinite(v)).sort((p, q) => p - q); return a.length ? (a.length % 2 ? a[(a.length - 1) / 2] : (a[a.length / 2 - 1] + a[a.length / 2]) / 2) : null; };
export const pct = (v, d = 1) => (v == null ? '-' : (v >= 0 ? '+' : '') + (v * 100).toFixed(d) + '%');
export const p0 = (v) => (v == null ? '-' : Math.round(v * 100) + '%');
export const man = (v) => (v == null || !isFinite(v) ? '-' : Math.round(v).toLocaleString() + '만');
export const nc = (c) => String(c || '').replace(/타경\s*/g, '-').replace(/\s+/g, '');

export async function collect(SITE, ROOT) {
const today = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10);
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
  pop[x.propType].push({ date: o.date, err: o.final / sn.win - 1, vsRec: sn.recBid ? o.final / sn.recBid : null, won: sn.recBid ? o.final <= sn.recBid : null, prob: sn.prob, fav: !!x.fav });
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


return { today, rows, pop, popStat, first, netInfo };
}
