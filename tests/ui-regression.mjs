/* 화면 조작 자동 시험 (2026-11-22): 실제 클릭·입력으로 장부 입력 화면을 점검(저장은 하지 않음, 서버 요청은 모두 차단)
   점검: 장부 새로 만들기 화면 → 이름 입력 → 비용 카드 클릭→팝업에 금액 입력→확인 → 카드에 금액 표시 → 초안 자동 보관 →
         새로고침 후 같은 장부를 열면 입력이 복원 → 모바일 폭에서 설명 버튼이 삭제 버튼과 겹치지 않음 → 스크립트 오류 없음
   사용: node tests/ui-regression.mjs (CHROME_PATH로 크롬 경로 지정 가능) */
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'public');
let pw; try { pw = await import('playwright'); } catch (e) { pw = await import('playwright-core'); }
const { chromium } = pw.default && pw.default.chromium ? pw.default : pw;
const MIME = { '.html': 'text/html; charset=utf-8', '.json': 'application/json; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css' };
const server = http.createServer((req, res) => {
  const u = decodeURIComponent((req.url || '/').split('?')[0]); const f = path.join(ROOT, u === '/' ? 'index.html' : u);
  if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end('not found'); return; }
  res.writeHead(200, { 'Content-Type': MIME[path.extname(f)] || 'application/octet-stream' }); res.end(fs.readFileSync(f));
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {});
const ctx = await browser.newContext({ viewport: { width: 1200, height: 900 }, timezoneId: 'Asia/Seoul', locale: 'ko-KR' });
const page = await ctx.newPage();
const errors = [], R = [];
const ok = (name, pass, detail) => R.push({ name, pass: !!pass, detail: pass ? '' : String(detail || '').slice(0, 300) });
page.on('pageerror', (e) => errors.push(String(e).slice(0, 200)));
page.on('dialog', (d) => d.accept());
await page.route((u) => !String(u).startsWith(base), (r) => r.abort());
await page.route((u) => String(u).startsWith(base + '/api/'), (r) => r.fulfill({ status: 404, body: '{}' }));
const load = async () => { await page.goto(base + '/index.html', { waitUntil: 'domcontentloaded' }); await page.waitForFunction(() => typeof window.ledgerEdit === 'function' && typeof window.openMyAssetsPanel === 'function', null, { timeout: 60000 }); await page.waitForTimeout(1200); };
const openForm = () => page.evaluate(() => { ledger.loaded = true; myAssets.loaded = true; document.getElementById('my-assets-panel').style.display = 'block'; ledgerEdit('new'); });

try {
  await load(); await openForm();
  await page.waitForSelector('#lg-form', { timeout: 10000 });
  ok('장부 새로 만들기 화면이 열림', true);
  await page.locator('#lg-form .lg-field:has(#lg-name)').click();
  await page.waitForSelector('#lg-fld-pop', { timeout: 5000 });
  await page.locator('#lg-fld-pop input').first().fill('시험 오피스텔');
  await page.locator('#lg-fld-pop button:has-text("확인")').click();
  await page.waitForTimeout(400);
  ok('기본 정보 카드를 눌러 팝업에서 이름 입력', (await page.locator('#lg-form').innerText()).includes('시험 오피스텔'));
  const cards = page.locator('#lg-form .lg-cost-card:not(.lg-cost-add)');
  const nCards = await cards.count();
  ok('필수 비용 카드가 미리 떠 있음', nCards >= 3, 'cards=' + nCards);
  if (nCards) {
    await cards.first().click();
    await page.waitForSelector('#lg-cost-pop', { timeout: 5000 });
    ok('비용 카드를 누르면 팝업이 뜸', true);
    const amt = page.locator('#lg-cost-pop input[type=number], #lg-cost-pop input.lg-won').first();
    await amt.fill('1234567');
    await page.locator('#lg-cost-pop button:has-text("확인")').click();
    await page.waitForTimeout(400);
    ok('확인 후 팝업이 닫힘', (await page.locator('#lg-cost-pop').count()) === 0);
    const txt = await page.locator('#lg-form').innerText();
    ok('입력한 금액이 카드에 표시됨', /123만|1,234,567|123\.4|123만 4/.test(txt), txt.slice(0, 120));
  }
  // 비용 항목 추가 버튼 → 새 카드가 늘어남
  const before = await page.locator('#lg-form .lg-cost-card').count();
  await page.evaluate(() => ledgerAddItem());
  await page.waitForTimeout(300);
  ok('비용 추가 시 카드/팝업이 반응함', (await page.locator('#lg-form .lg-cost-card').count()) > before || (await page.locator('#lg-cost-pop').count()) > 0, 'before=' + before);
  await page.evaluate(() => { try { ledgerCostClose(); } catch (e) {} });
  // 초안 자동 보관 → 새로고침 → 복원
  await page.evaluate(() => { ledgerSyncDraft(); lgDraftSave(); });
  const saved = await page.evaluate(() => localStorage.getItem('ledgerDraftV1'));
  ok('입력 내용이 초안으로 자동 보관됨', saved && saved.includes('시험 오피스텔'), saved && saved.slice(0, 80));
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => typeof window.ledgerEdit === 'function', null, { timeout: 60000 }); await page.waitForTimeout(1200);
  await page.evaluate(() => { ledger.loaded = true; myAssets.loaded = true; document.getElementById('my-assets-panel').style.display = 'block'; const r = lgDraftLoad(); ledgerEdit(r ? r.id : 'new'); });
  await page.waitForSelector('#lg-form', { timeout: 10000 });
  const nm = await page.evaluate(() => (document.getElementById('lg-name') || {}).value || '');
  ok('새로고침 뒤에도 입력한 이름이 복원됨', nm === '시험 오피스텔', nm);
  await page.evaluate(() => { try { lgDraftClear(); } catch (e) {} });
  // 모바일 폭: 설명 버튼이 삭제/저장 줄과 겹치지 않음
  await page.setViewportSize({ width: 390, height: 780 }); await page.waitForTimeout(400);
  const ov = await page.evaluate(() => {
    const a = document.getElementById('x-ex-global'), b = document.querySelector('#lg-form .lgp-actions, #lg-form [onclick*="ledgerCancel"], #lg-form [onclick*="ledgerSave"]');
    if (!a || !b) return { skip: true, a: !!a, b: !!b };
    const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect(); b.scrollIntoView({ block: 'end' });
    const rb2 = b.getBoundingClientRect(), ra2 = a.getBoundingClientRect();
    const hit = !(ra2.right < rb2.left || ra2.left > rb2.right || ra2.bottom < rb2.top || ra2.top > rb2.bottom);
    return { hit, skip: false };
  });
  ok('모바일에서 설명 버튼이 저장·취소 줄과 겹치지 않음', ov.skip || !ov.hit, JSON.stringify(ov));
} catch (e) { ok('화면 시험 진행 중 예외 없음', false, e.message); }
// 2026-12-13: 사용자 화면은 새벽 저장 결과를 보여 주기만 해야 함(근본 원인: 기기가 저장본을 판단해 다시 계산) - 누가 계산 분기를 되살리면 여기서 실패
try {
  const dc = await page.evaluate(() => {
    window.__viewerOnly = true; villaRestoreState = 2;
    const a = { id: 't-calc', addr: '경기 파주시 아동동 357-7', dong: '아동동', bunji: '357-7', pyung: 15, minBid: 10000, bidDate: '2099-01-01', propType: 'villa' };
    const r = { id: 't-calc', a, minBid: 10000 };
    const out = { calc: deviceCalcOn(), need: villaNeedCalc(r), wait: !!villaEval(r).dawnWait };
    const row = computeBidBoardRow(Object.assign({}, a, { id: 't-apt', propType: 'apt' }));
    out.apt = !!row.awaitingDawn;
    window.__srvBoardById = { 't-apt': { sig: 'v0|' + boardBaseSig(Object.assign({}, a, { id: 't-apt', propType: 'apt' })).split('|').slice(1).join('|'), at: 1, row: { id: 't-apt', type: 'apt', sale: 12345 } } };
    const a2 = Object.assign({}, a, { id: 't-apt', propType: 'apt' });
    out.saved = computeBidBoardRow(a2).sale; out.edited = !!computeBidBoardRow(Object.assign({}, a2, { minBid: 9000 })).awaitingDawn;
    delete window.__viewerOnly; delete window.__srvBoardById;
    return out;
  });
  ok('화면: 빌라를 기기에서 계산하지 않고 새벽 대기', dc.calc === false && dc.need === false && dc.wait, JSON.stringify(dc));
  ok('화면: 저장 결과가 없으면 새벽 대기, 있으면 계산 버전이 달라도 그대로', dc.apt && dc.saved === 12345, JSON.stringify(dc));
  ok('화면: 물건 입력값을 바꾸면 새벽 대기', dc.edited, JSON.stringify(dc));
} catch (e) { ok('보여 주기 전용 시험 진행 중 예외 없음', false, e.message); }
// 2026-12-20: 빌라 등록·수정 창의 '입찰 판단'은 아파트 방식 값(row.sale·recBid·verdict)이 아니라 목록·상세와 같은 빌라 판정 값을 보여 줘야 함(2026-12-15 전수조사 문제 1)
try {
  const vs = await page.evaluate(() => {
    const keep = { row: window.computeBidBoardRow, ev: window.villaEval, state: villaRestoreState }; window.__viewerOnly = true; villaRestoreState = 2;
    const a = { id: 't-vsum', addr: '서울특별시 강북구 수유동 1', dong: '수유동', bunji: '1', pyung: 18, minBid: '12000', appraisal: '30000', bidDate: '2099-01-01', propType: 'villa' };
    const row = { id: a.id, a, type: 'villa', metro: true, minBid: 12000, appraisal: 30000, pyung: 18, fails: 2, dday: null, notes: [], warns: ['아파트식 경고'], sale: 33333, recBid: 22222, margin: 2000, roomPct: 85, verdict: 'yes' };
    const ok1 = { sig: 'x', ve: { est: 25000, lvl: '동5+' }, mp: { margin: 2500, age: 10 }, wb: { price: 17000 }, pn: { ev: { bid: 15000, net: 3000, p: 0.42 } }, liq: { r500: { a6: 7, a12: 5, a24: 9 } }, visit: { go: false, watch: true, why: '빌라 판정 이유', warns: ['빌라 경고'] } };
    let ev = ok1; window.computeBidBoardRow = () => row; window.villaEval = () => ev;
    document.getElementById('auction-modal').style.display = 'block'; document.getElementById('auction-id').value = a.id;
    const draw = () => { renderAuctionSummaryCard(a); return document.getElementById('am-summary').innerText; }, out = {};
    out.ok = draw(); out.net = pnFmtEok(Math.round(shownPe(row, ok1.pn.ev).net)); out.v = [25000, 15000, 17000].map(pnFmtEok); out.apt = [33333, 22222].map(pnFmtEok); out.label = verdictText(false, true);
    ev = Object.assign({}, ok1, { pn: { infeasible: true, max: 9000, atPred: { bid: 17000, net: 100 } }, visit: { go: false, why: '마진 부족' } }); out.noRec = draw(); out.noRecVal = villaSummaryVals(row).rec;
    ev = { sig: 'dawnwait', dawnWait: true, visit: { go: false, why: DAWN_WAIT_TEXT } }; out.wait = draw(); out.waitText = DAWN_WAIT_TEXT;
    ev = { sig: 'pending', pending: true, visit: { go: false } }; out.load = draw();
    ev = ok1; out.reload = null; return new Promise((res) => setTimeout(() => { out.reload = document.getElementById('am-summary').innerText;
      row.metro = false; out.local = draw(); row.metro = true; a.courtResult = '매각'; a.soldPrice = '16000'; out.sold = draw();
      document.getElementById('auction-modal').style.display = 'none'; document.getElementById('auction-id').value = ''; window.computeBidBoardRow = keep.row; window.villaEval = keep.ev; villaRestoreState = keep.state; delete window.__viewerOnly; res(out); }, 900));
  });
  const noApt = (t) => vs.apt.every((x) => !t.includes(x)) && !t.includes('아파트식 경고') && !t.includes('추천 입찰가\n' + vs.apt[1]);
  ok('빌라 입찰 판단: 목록·상세와 같은 빌라 값(매도가·추천가·낙찰가·순이익·판정)', vs.v.every((x) => vs.ok.includes(x)) && vs.ok.includes('순이익 ' + vs.net) && vs.ok.includes('낙찰 42%') && vs.ok.includes(vs.label) && vs.ok.includes('빌라 경고') && vs.ok.includes('12건'), vs.ok);
  ok('빌라 입찰 판단: 아파트 방식 값이 나오지 않음', noApt(vs.ok) && noApt(vs.noRec) && noApt(vs.local), vs.ok);
  ok('빌라 입찰 판단: 추천가가 없으면 없다고 표시', vs.noRecVal === null && vs.noRec.includes('추천가 없음'), vs.noRec);
  ok('빌라 입찰 판단: 저장 계산이 없으면 새벽 대기, 받는 중이면 받은 뒤 다시 그림', vs.wait.includes(vs.waitText) && vs.load.includes('불러오는 중') && vs.reload.includes(vs.v[0]), JSON.stringify([vs.wait, vs.load, vs.reload]));
  ok('빌라 입찰 판단: 지방 빌라는 안내만, 낙찰된 사건은 결과만', vs.local.includes('지방 빌라') && vs.sold.includes('이미 낙찰된 사건') && !vs.sold.includes('순이익'), JSON.stringify([vs.local, vs.sold]));
} catch (e) { ok('빌라 입찰 판단 시험 진행 중 예외 없음', false, e.message); }
ok('화면 시험 중 스크립트 오류 없음', errors.length === 0, errors.slice(0, 3).join(' | '));
await browser.close(); server.close();
const failed = R.filter((r) => !r.pass);
console.log(`화면 조작 자동 시험: ${R.length - failed.length}/${R.length} 통과`);
failed.forEach((r) => console.log(`  ✗ ${r.name}${r.detail ? ' — ' + r.detail : ''}`));
process.exit(failed.length ? 1 : 0);
