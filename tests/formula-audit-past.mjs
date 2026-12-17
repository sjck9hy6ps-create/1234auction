/* 계산식 전수조사(과거 사례 대량 실행) - 2026-12-18 사용자 지시
   목적: '값이 바뀌는지'가 아니라 '계산식 자체의 오류'를 찾는 것. 과거 경매 사례 전체(/api/auction)에 현재 계산식을 여러 매도가·입찰가로 돌려
   ① 예외·NaN·소수·음수 ② 입력값 변형(부작용) ③ 같은 입력 다른 결과(비결정) ④ 입찰가↑ 순이익↑ 같은 단조성 위반 ⑤ 같은 순이익을 내는 4벌 식끼리의 불일치
   ⑥ 입찰가 푸는 식과 그 가격의 순이익 불일치 ⑦ 대출·이자·현금 항등식 ⑧ 취득세 단조성·법정 한도 ⑨ 빈 catch가 삼킨 예외(횟수·위치)를 센다.
   결과는 집계 숫자와 위반 유형별 일련번호 예시만 출력(주소·사건번호는 출력하지 않음 - 공개 저장소).
   사용: node tests/formula-audit-past.mjs [사건 수 제한]   (앱 주소 AUDIT_SITE, 크롬 경로 CHROME_PATH)  결과 JSON: AUDIT_OUT */
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'public');
const LIMIT = parseInt(process.argv[2]) || 0;
const SITE = process.env.AUDIT_SITE || 'https://1234auction.vercel.app';
const OUT = process.env.AUDIT_OUT || '';
let pw; try { pw = await import('playwright'); } catch (e) { pw = await import('playwright-core'); }
const { chromium } = pw.default && pw.default.chromium ? pw.default : pw;

// 빈 catch에 횟수 세기를 넣은 앱(줄 번호 유지)
let html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8'), swN = 0;
{ let line = 1, last = 0; const src = html;
  html = src.replace(/catch\s*\((\w+)\)\s*\{\s*(?:\/\*[^*]*\*\/)?\s*\}/g, (m, v, off) => { swN++; line += (src.slice(last, off).match(/\n/g) || []).length; last = off; return `catch (${v}) { window.__sw && window.__sw(${line}, ${v}); }`; }); }
const MIME = { '.json': 'application/json; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css' };
const server = http.createServer((req, res) => {
  const u = decodeURIComponent((req.url || '/').split('?')[0]);
  if (u === '/' || u === '/index.html') { res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' }); res.end(html); return; }
  const f = path.join(ROOT, u);
  if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end('{}'); return; }
  res.writeHead(200, { 'Content-Type': MIME[path.extname(f)] || 'application/octet-stream' }); res.end(fs.readFileSync(f));
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const base = `http://127.0.0.1:${server.address().port}`;

const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {});
const page = await browser.newPage({ viewport: { width: 1200, height: 800 }, timezoneId: 'Asia/Seoul', locale: 'ko-KR' });
const pageErrors = []; page.on('pageerror', (e) => pageErrors.push(String(e).slice(0, 200)));
await page.addInitScript(() => { window.__swc = {}; window.__sw = (l, e) => { const c = window.__swc[l] || (window.__swc[l] = { n: 0, m: '' }); c.n++; if (!c.m) c.m = String(e && e.message || e).slice(0, 80); }; });
await page.route((url) => !String(url).startsWith(base), (route) => route.abort());
await page.route((url) => String(url).startsWith(base + '/api/'), (route) => route.fulfill({ status: 404, body: '{}' }));
await page.goto(base + '/index.html', { waitUntil: 'domcontentloaded' });
await page.waitForFunction(() => typeof window.netAtBidFromRecord === 'function' && typeof window.bidCostLines === 'function', null, { timeout: 60000 });
await page.waitForTimeout(1500);

// 과거 사례 내려받기(공개 읽기 API) → 계산에 필요한 칸만 남김
const raw = await (await fetch(SITE + '/api/auction')).json();
const KEEP = ['id', 'propType', 'addr', 'dong', 'bunji', 'floor', 'pyung', 'appraisal', 'minBid', 'bidDate', 'buildYear', 'bidMethod', 'officialPriceWon', 'assumedDeposit', 'holdMonths', 'households', 'elevatorCnt', 'siteRightsAreaM2', 'isAdjusted', 'isLocalCheap', 'houseRank', 'loanRate', 'repair', 'etc', 'moving', 'cleaning', 'evictionFee', 'unpaidMgmtFee', 'rights', 'assumedFixed', 'assumedPrior'];
let cases = raw.map((x, i) => { const o = { __i: i }; KEEP.forEach((k) => { if (x[k] != null && x[k] !== '') o[k] = x[k]; }); return o; }).filter((o) => parseInt(o.minBid) > 0 && parseFloat(o.pyung) > 0);
if (LIMIT) cases = cases.slice(0, LIMIT);
console.log(`과거 사례 ${raw.length}건 중 계산 가능 ${cases.length}건 · 빈 catch ${swN}곳에 횟수 세기 삽입`);

if (process.env.DBG2) {   // 푸는 식 vs 순이익 함수 차이 추적: 사례번호,매도가배율,목표마진
  const [ci, sk, m] = process.env.DBG2.split(',').map(Number);
  const out = await page.evaluate(([ci, sk, m, cs]) => {
    const c = cs.find((x) => x.__i === ci), type = c.propType === 'apt' ? 'apt' : 'villa', mb = parseInt(c.minBid), S = Math.round(mb * sk), rp = effRepairFee(c, type, parseFloat(c.pyung), c.buildYear || null);
    const s = solveAuctionBidFromRecord(Object.assign({}, c, { target: S, compTargetMargin: m, repair: rp }));
    const at = netAtBidFromRecord(Object.assign({}, c, { target: S, actualBid: s.bid, repair: rp }));
    const near = []; for (let b = s.bid - 8; b <= s.bid + 8; b += 2) { const r = netAtBidFromRecord(Object.assign({}, c, { target: S, actualBid: b, repair: rp })); const ll = calcRegionAwareLoan(c.bidMethod || 'dealer', c.addr || '', b, parseInt(c.appraisal) || 0, S); near.push([b, r.net, r.pre, r.loan, r.interest, calcRegistryFee(b), calcAcquisitionTaxDetailed(acqBaseRec(c, b), c.propType, parseFloat(c.pyung), myHouseRankFor(c), adjOf(c), effLocalCheap(c, S)), ll.category]); }
    return { S, mb, rp, bidMethod: c.bidMethod || null, solve: s, netAt: at, 설명: '[입찰가, 순이익, 세전, 대출, 이자, 등기비, 취득세, 대출분류]', near };
  }, [ci, sk, m, cases]);
  console.log(JSON.stringify(out, null, 1)); await browser.close(); server.close(); process.exit(0);
}
if (process.env.DBG) {   // 한 사례의 비용표 줄과 순이익 함수 결과를 나란히 출력(원인 추적용)
  const [ci, sk, bk] = process.env.DBG.split(',').map(Number);
  const out = await page.evaluate(([ci, sk, bk, cs]) => {
    const c = cs.find((x) => x.__i === ci), type = c.propType === 'apt' ? 'apt' : 'villa', mb = parseInt(c.minBid), S = Math.round(mb * sk), B = Math.round(mb * bk);
    const rp = effRepairFee(c, type, parseFloat(c.pyung), c.buildYear || null);
    const r1 = netAtBidFromRecord(Object.assign({}, c, { target: S, actualBid: B, repair: rp }));
    const cl = bidCostLines(Object.assign({ a: c, type, sale: S, minBid: mb, pyung: parseFloat(c.pyung), recBid: B }), { bid: B, sale: S });
    const m = c.bidMethod;
    return { S, B, mb, rp, type, bidMethod: m, houseRank: myHouseRankFor(c), r1, cl: cl && { net: cl.net, pre: cl.pre, tax: cl.tax, cash: cl.cash, loan: cl.loan, cost: cl.cost, lines: cl.lines.map((l) => l.slice(0, 2)) },
      loanDealer: calcRegionAwareLoan('dealer', c.addr || '', B, parseInt(c.appraisal) || 0, S), loanInd: calcRegionAwareLoan('individual', c.addr || '', B, parseInt(c.appraisal) || 0, S), loanM: calcRegionAwareLoan(m, c.addr || '', B, parseInt(c.appraisal) || 0, B) };
  }, [ci, sk, bk, cases]);
  console.log(JSON.stringify(out, null, 1).slice(0, 4000)); await browser.close(); server.close(); process.exit(0);
}
const agg = { cases: 0, calls: 0, v: {}, ex: {}, byType: {} };
const CH = 400;
for (let i = 0; i < cases.length; i += CH) {
  const r = await page.evaluate((chunk) => {
    const V = {}, EX = {}, T = {}; let calls = 0;
    const flag = (k, c, d) => { V[k] = (V[k] || 0) + 1; const a = EX[k] || (EX[k] = []); if (a.length < 4) a.push([c.__i, c.propType, d]); };
    const bad = (x) => typeof x !== 'number' || !isFinite(x);
    const j = (o) => JSON.stringify(o);
    for (const c of chunk) {
      const type = c.propType === 'apt' ? 'apt' : c.propType === 'villa' ? 'villa' : 'other'; T[type] = (T[type] || 0) + 1;
      const mb = parseInt(c.minBid);
      for (const sk of [1.15, 1.6, 2.4]) {
        const S = Math.round(mb * sk), bids = [mb, mb * 1.1, mb * 1.3, mb * 1.6].map(Math.round).filter((b) => b < S * 0.98);
        const nets = [];
        for (const B of bids) {
          const rec = Object.assign({}, c, { target: S, actualBid: B, repair: effRepairFee(c, type, parseFloat(c.pyung), c.buildYear || null) }), before = j(rec);   // 앱의 호출처와 같게 수리비를 채움
          let r1 = null, r2 = null;
          try { r1 = netAtBidFromRecord(rec); r2 = netAtBidFromRecord(rec); calls += 2; } catch (e) { flag('순이익 계산 예외', c, String(e && e.message || e).slice(0, 60)); continue; }
          if (j(rec) !== before) flag('입력 기록이 계산 중 바뀜', c, '');
          if (!r1) { flag('순이익 null(입력은 충분)', c, ''); nets.push(null); continue; }
          if (j(r1) !== j(r2)) flag('같은 입력 다른 결과', c, '');
          for (const k of ['net', 'pre', 'cash', 'loan', 'interest', 'assumed']) if (bad(r1[k]) || r1[k] !== Math.round(r1[k])) flag('값이 숫자·정수 아님: ' + k, c, String(r1[k]));
          if (r1.loan < 0 || r1.loan > B) flag('대출이 0~입찰가 밖', c, r1.loan + '/' + B);
          if (r1.loan > B * 0.8 + 1) flag('대출이 입찰가 80% 초과[' + (c.bidMethod || 'dealer') + ']', c, Math.round(r1.loan / B * 100) + '% ' + (calcRegionAwareLoan(c.bidMethod || 'dealer', c.addr || '', B, parseInt(c.appraisal) || 0, S).category || ''));
          if (r1.loan >= 100 && (r1.loan === 0) !== (r1.interest === 0)) flag('대출·이자 0 여부 불일치', c, r1.loan + '/' + r1.interest);
          if (r1.interest < 0) flag('이자 음수', c, r1.interest);
          if (r1.net > r1.pre) flag('세후가 세전보다 큼', c, r1.net + '>' + r1.pre);
          if (r1.net > S - B) flag('순이익이 매도가−입찰가보다 큼', c, r1.net + '>' + (S - B));
          if (r1.cash <= 0) flag('필요 현금 0 이하', c, r1.cash);
          nets.push(r1.net);
          // 같은 순이익을 내는 다른 식(비용표)과 비교
          try {
            const vr = (c.bidMethod || 'dealer') === 'dealer' ? calcAuctionVatFromRecord(Object.assign({}, c, { bidMethod: 'dealer' }), S) : null;   // 앱은 행에 부가세를 미리 실어 둠(추천가 계산 때)
            const row = { a: c, type, sale: S, minBid: mb, pyung: parseFloat(c.pyung), recBid: B, resaleVat: vr && vr.applicable && vr.computable ? vr.vat : 0 };
            const tag = (c.bidMethod && c.bidMethod !== 'dealer' ? '[개인]' : '') + (c.loanRate ? '[금리입력]' : '');
            const cl = bidCostLines(row, { bid: B, sale: S }); calls++;
            if (!cl) flag('비용표 null(순이익은 있음)', c, '');
            else {
              if (Math.abs(cl.net - r1.net) > 1) flag('비용표 순이익 ≠ 순이익 함수' + tag, c, cl.net + ' vs ' + r1.net);
              if (Math.abs(cl.cash - r1.cash) > 1) {
                const hold = (cl.lines.find((x) => /재산세/.test(x[0])) || [0, 0])[1], itr = (cl.lines.find((x) => /^대출이자/.test(x[0])) || [0, 0])[1];
                const rest = Math.round((cl.cash - r1.cash) - itr - hold);
                flag('비용표 현금 ≠ 순이익 함수 현금' + tag + (Math.abs(rest) <= 1 ? ' [차이=이자+보유세]' : ' [그 밖의 차이]'), c, cl.cash + ' vs ' + r1.cash + ' 남는차이 ' + rest);
              }
              if (Math.abs(cl.loan - r1.loan) > 1) flag('비용표 대출 ≠ 순이익 함수 대출' + tag, c, cl.loan + ' vs ' + r1.loan);
              const sum = cl.lines.reduce((t, x) => t + (x[1] || 0), 0);
              if (Math.abs(sum - cl.cost) > 1 && Math.abs(sum + B - cl.cost) > 1) flag('비용표 줄 합 ≠ 총비용', c, sum + ' vs ' + cl.cost);
            }
          } catch (e) { flag('비용표 예외', c, String(e && e.message || e).slice(0, 60)); }
        }
        for (let k = 1; k < nets.length; k++) if (nets[k] != null && nets[k - 1] != null && nets[k] > nets[k - 1] + 1) flag('입찰가↑ 순이익↑ (단조성 위반)', c, nets[k - 1] + '→' + nets[k]);
        // 푸는 식: 목표 마진 m이 되는 입찰가가 실제로 m을 만족하는지
        for (const m of [500, 2000]) {
          try {
            const rp = effRepairFee(c, type, parseFloat(c.pyung), c.buildYear || null), s = solveAuctionBidFromRecord(Object.assign({}, c, { target: S, compTargetMargin: m, repair: rp })); calls++;
            if (s && s.bid > 0) {
              const at = netAtBidFromRecord(Object.assign({}, c, { target: S, actualBid: s.bid, repair: rp })), hi = netAtBidFromRecord(Object.assign({}, c, { target: S, actualBid: s.bid + 20, repair: rp })); calls += 2;
              if (at && at.net < m - 2) flag('푸는 식 입찰가의 순이익이 목표보다 낮음', c, at.net + '<' + m);
              if (at && hi && hi.net >= m + 2 && s.bid + 20 < S) flag('푸는 식 입찰가가 더 올릴 여지를 남김(20만 위도 목표 충족)', c, hi.net + '≥' + m);
            }
          } catch (e) { flag('푸는 식 예외', c, String(e && e.message || e).slice(0, 60)); }
        }
      }
      // 취득세 단조성·한도(입찰가만 바꿔서)
      try {
        let prev = -1;
        for (const B of [1000, 5000, 20000, 40000, 59000, 61000, 80000, 89000, 91000, 150000, 300000]) {
          const t = calcAcquisitionTaxDetailed(B, c.propType || 'apt', parseFloat(c.pyung), 1, false, false); calls++;
          const tot = t && (typeof t === 'number' ? t : (t.total != null ? t.total : t.sum));
          if (tot == null || bad(tot)) { flag('취득세 값 이상', c, String(tot)); break; }
          if (tot < prev) flag('취득세가 입찰가↑에 감소', c, prev + '→' + tot);
          if (tot > B * 0.134) flag('취득세가 입찰가의 13.4% 초과(중과 최대)', c, Math.round(tot / B * 1000) / 10 + '%');
          prev = tot;
        }
      } catch (e) { flag('취득세 예외', c, String(e && e.message || e).slice(0, 60)); }
      // 입력 이상값에서의 견고함(가짜 입력 -> 예외 대신 null이어야 함)
      for (const odd of [{ actualBid: -5 }, { actualBid: 0 }, { target: 0 }, { pyung: 0 }, { bidDate: 'x' }, { bidDate: '' }, { holdMonths: 99 }]) {
        try { const r = netAtBidFromRecord(Object.assign({}, c, { target: Math.round(mb * 1.6), actualBid: mb }, odd)); calls++; if (r && ['net', 'cash'].some((k) => bad(r[k]))) flag('이상 입력에서 NaN: ' + Object.keys(odd)[0], c, ''); }
        catch (e) { flag('이상 입력에서 예외: ' + Object.keys(odd)[0], c, String(e && e.message || e).slice(0, 40)); }
      }
    }
    return { V, EX, T, calls };
  }, cases.slice(i, i + CH));
  agg.calls += r.calls; agg.cases += Math.min(CH, cases.length - i);
  for (const k of Object.keys(r.V)) { agg.v[k] = (agg.v[k] || 0) + r.V[k]; const e = agg.ex[k] || (agg.ex[k] = []); r.EX[k].forEach((x) => { if (e.length < 5) e.push(x); }); }
  for (const k of Object.keys(r.T)) agg.byType[k] = (agg.byType[k] || 0) + r.T[k];
  if ((i / CH) % 5 === 0) console.log(`  진행 ${agg.cases}/${cases.length}건 · 계산 ${agg.calls}회`);
}
// ② 빌라 판정 흐름(villaBidPlan)과 ③ 권리분석 인수금액(rightsWaterfall·assumedCostRec)
for (let i = 0; i < cases.length; i += CH) {
  const r = await page.evaluate((chunk) => {
    const V = {}, EX = {}, K = { 빌라계획null: 0, 빌라infeasible: 0, 빌라추천있음: 0, 권리분석사례: 0, 권리분석실행: 0 }; let calls = 0;
    const flag = (k, c, d) => { V[k] = (V[k] || 0) + 1; const a = EX[k] || (EX[k] = []); if (a.length < 4) a.push([c.__i, c.propType, d]); };
    const bad = (x) => typeof x !== 'number' || !isFinite(x);
    for (const c of chunk) {
      const mb = parseInt(c.minBid), pyung = parseFloat(c.pyung);
      if (c.propType === 'villa') {
        for (const sk of [1.4, 2.4]) {
          const S = Math.round(mb * sk), yr = c.buildYear ? parseInt(c.buildYear) : null, age = yr ? new Date().getFullYear() - yr : null;
          const rp = effRepairFee(c, 'villa', pyung, yr);
          for (const m of [1000, 3000]) for (const wk of [1.1, 1.6]) for (const liq of [null, { r500: { a6: 15, a12: 25 } }]) {
            try {
              const sv = solveAuctionBidFromRecord(Object.assign({}, c, { target: S, compTargetMargin: m, holdAuto: villaHoldMonths(c, liq), repair: rp })); calls++;
              if (!sv || !(sv.bid > 0)) continue;
              const row = { a: c, id: 'x', minBid: mb, pyung }, mp = { bid: sv.bid, margin: m, age }, wbp = Math.round(mb * wk), wb = { price: wbp, pred: Math.log(wbp / S), est: S };
              const pl = villaBidPlan(row, { est: S }, mp, wb, liq); calls++;
              if (!pl) { K.빌라계획null++; if (sv.bid >= mb) flag('빌라 계획이 null(입찰가 푸는 식은 값을 냄)', c, 'sv ' + sv.bid + ' / min ' + mb); continue; }
              if (pl.infeasible) { K.빌라infeasible++; if (sv.bid >= mb) flag('빌라 infeasible인데 상한이 최저가 이상', c, sv.bid + '/' + mb); continue; }
              if (pl.ev) {
                K.빌라추천있음++;
                if (pl.ev.bid < mb - 1 || pl.ev.bid > sv.bid + 1) flag('빌라 추천가가 [최저가, 상한] 밖', c, pl.ev.bid + ' not in ' + mb + '~' + sv.bid);
                if (!(pl.ev.net > 0)) flag('빌라 추천가 순이익이 0 이하', c, pl.ev.net);
                if (bad(pl.ev.p) || pl.ev.p < 0 || pl.ev.p > 1) flag('빌라 낙찰 확률이 0~1 밖', c, pl.ev.p);
                const ex = netAtBidFromRecord(Object.assign({}, c, { target: S, holdAuto: villaHoldMonths(c, liq), repair: rp, actualBid: pl.ev.bid })); calls++;
                if (ex && Math.abs(ex.net - pl.ev.net) > 1) flag('빌라 추천가 순이익 ≠ 그 입찰가 직접 계산', c, pl.ev.net + ' vs ' + ex.net);
              }
              if (pl.atPred && bad(pl.atPred.net)) flag('빌라 예상낙찰가 순이익이 숫자 아님', c, String(pl.atPred.net));
              if (pl.pMax != null && (bad(pl.pMax) || pl.pMax < 0 || pl.pMax > 1)) flag('빌라 상한 낙찰 확률이 0~1 밖', c, pl.pMax);
              if (pl.netAt) { let prev = Infinity; for (const f of [1, 1.05, 1.15, 1.3, 1.6]) { const n = pl.netAt(mb * f); if (n > prev + 1) { flag('빌라 계획 순이익 함수가 입찰가↑에 증가', c, prev + '→' + n); break; } prev = n; } }
              // 확률은 입찰가가 오를수록 줄지 않아야 함
              let pp = -1; for (const f of [1, 1.1, 1.3, 1.6, 2]) { const q = villaProbAt(wb, mb * f); calls++; if (q + 1e-9 < pp) { flag('빌라 낙찰 확률이 입찰가↑에 감소', c, pp + '→' + q); break; } pp = q; }
            } catch (e) { flag('빌라 계획 예외', c, String(e && e.message || e).slice(0, 70)); }
          }
        }
      }
      if (c.rights && ((c.rights.tenants && c.rights.tenants.length) || (c.rights.registry && c.rights.registry.length))) {
        K.권리분석사례++; const cc = Object.assign({}, c); let prev = Infinity;
        for (const f of [0.8, 1, 1.2, 1.6, 2.2, 3]) {
          const B = Math.round(mb * f), bidWon = B * 10000, before = JSON.stringify(c.rights);
          try {
            const w = rightsWaterfall(c.rights, bidWon, { addr: c.addr, extraPriorWon: 0 }); calls++; K.권리분석실행++;
            if (JSON.stringify(c.rights) !== before) flag('권리분석이 입력(rights)을 바꿈', c, '');
            if (!w || bad(w.assumedWon)) { flag('인수금액이 숫자 아님', c, String(w && w.assumedWon)); continue; }
            if (w.assumedWon < 0) flag('인수금액 음수', c, w.assumedWon);
            const paid = (w.steps || []).reduce((t, x) => t + (x.paid || 0), 0);
            if (paid > bidWon + 1) flag('배당 합계가 입찰대금보다 큼', c, Math.round(paid / 10000) + '>' + B);
            (w.steps || []).forEach((x) => { if (bad(x.paid) || x.paid < 0 || x.paid > x.claim + 1) flag('배당액이 청구액 밖', c, x.label + ' ' + x.paid + '/' + x.claim); });
            if (w.assumedWon > prev + 1) flag('입찰가↑에 인수금액 증가', c, Math.round(prev / 10000) + '→' + Math.round(w.assumedWon / 10000)); prev = w.assumedWon;
            const ac = assumedCostRec(Object.assign({}, c), B); calls++;
            if (bad(ac) || ac < 0) flag('assumedCostRec 값 이상', c, String(ac));
            else if (Math.abs(ac - Math.round(w.assumedWon / 10000)) > 1 && !(parseInt(c.assumedFixed) > 0 || parseInt(c.assumedDeposit) > 0)) flag('assumedCostRec ≠ rightsWaterfall 인수금액', c, ac + ' vs ' + Math.round(w.assumedWon / 10000));
          } catch (e) { flag('권리분석 예외', c, String(e && e.message || e).slice(0, 70)); }
        }
        try { const st = rightsStopFor(c); calls++; } catch (e) { flag('rightsStopFor 예외', c, String(e && e.message || e).slice(0, 70)); }
      }
    }
    return { V, EX, calls, K };
  }, cases.slice(i, i + CH));
  agg.calls += r.calls; agg.K = agg.K || {}; Object.keys(r.K).forEach((k) => { agg.K[k] = (agg.K[k] || 0) + r.K[k]; });
  for (const k of Object.keys(r.V)) { agg.v[k] = (agg.v[k] || 0) + r.V[k]; const e = agg.ex[k] || (agg.ex[k] = []); r.EX[k].forEach((x) => { if (e.length < 5) e.push(x); }); }
}
const sw = await page.evaluate(() => window.__swc || {});
const swList = Object.entries(sw).sort((a, b) => b[1].n - a[1].n).map(([l, c]) => ({ line: +l, n: c.n, msg: c.m }));
await browser.close(); server.close();
console.log(`\n===== 결과 =====\n사례 ${agg.cases}건(${JSON.stringify(agg.byType)}) · 계산 ${agg.calls}회 · 앱 스크립트 오류 ${pageErrors.length}건`);
console.log('【시험이 실제로 돈 범위】', JSON.stringify(agg.K));
const keys = Object.keys(agg.v).sort((a, b) => agg.v[b] - agg.v[a]);
console.log(keys.length ? '【계산식 위반 유형】' : '위반 없음');
keys.forEach((k) => console.log(`  ${agg.v[k]}회 · ${k} · 예시(일련번호,종류,값) ${JSON.stringify(agg.ex[k])}`));
console.log(`【삼킨 예외】 실제로 예외가 난 자리 ${swList.length}곳 / 합계 ${swList.reduce((t, e) => t + e.n, 0)}번`);
swList.slice(0, 40).forEach((e) => console.log(`  줄 ${e.line} · ${e.n}번 · ${e.msg}`));
// 위반이 있으면 실패(코드 규칙인 '대출 90%'는 제외) - CI에서 계산식끼리 어긋나는 일을 막음
const FAIL = Object.keys(agg.v).filter((k) => !/^대출이 입찰가 80% 초과/.test(k));
if (OUT) fs.writeFileSync(OUT, JSON.stringify({ at: new Date().toISOString(), cases: agg.cases, byType: agg.byType, calls: agg.calls, violations: agg.v, examples: agg.ex, swallowed: swList, pageErrors }, null, 1));
if (FAIL.length) { console.log('실패: 계산식 위반 ' + FAIL.length + '종류'); process.exit(1); }
console.log('통과: 계산식 위반 없음(대출 90%는 코드 규칙이라 제외)');
