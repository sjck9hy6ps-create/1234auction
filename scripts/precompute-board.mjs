/* 입찰후보 계산 미리 해 두기 (2026-10-10, 사용자: "지역 자료 불러오는 중이 너무 길다 - 획기적으로 줄이고 싶다")
   앱이 입찰후보를 열 때 하는 계산(지역 실거래 179곳 받아 물건별 시세·추천가 계산, 처음엔 수 분)을 GitHub Actions의 가상 브라우저가 대신 해서
   결과(앱이 쓰는 저장 계산과 같은 모양)를 Supabase에 올려 둠 → 앱은 열 때 이걸 받아 쓰고 바뀐 물건만 다시 계산 → 수 초.
   저장 위치: leader_follower_cache 'board|cache|meta'(개수·시각)와 'board|cache|0..N'(150건씩) */
import { chromium } from 'playwright';
import { createClient } from '@supabase/supabase-js';
import ws from 'ws';
import fs from 'node:fs';

const FAILS = [];   // 일부 저장·계산 실패를 모아 실행을 실패로 끝냄(2026-12-06: 예전에는 기록만 하고 성공 처리)
process.on('exit', () => { if (FAILS.length) { console.log('::error::일부 실패: ' + [...new Set(FAILS)].join(' / ')); process.exitCode = 75; } });   // 75 = 워크플로가 처음부터 다시 실행하는 실패
const SITE = process.env.SITE_URL || 'https://1234auction.vercel.app';
const supabase = createClient(process.env.SUPABASE_URL?.trim(), process.env.SUPABASE_SERVICE_ROLE_KEY?.trim(), { auth: { persistSession: false }, realtime: { transport: ws } });

/* 2026-12-22(사용자: 계산·저장이 다시는 안 끊기게): 12-21·12-22 정기 계산이 '수리비 비교' 직후 같은 자리에서 'Execution context was destroyed'로 끊김 - 물건·실거래 자료가 해마다 늘어
   브라우저 탭이 메모리 한도에 닿아 죽었을 가능성이 높아(탭 죽음은 로그에 안 남았음) ① 탭 메모리 한도를 키우고 ② 단계마다 메모리를 기록하고 ③ 끊기면 원인을 남기고 '다시 시도할 수 있는 실패(코드 75)'로 끝냄(워크플로가 처음부터 다시 실행) */
const CHROME_ARGS = ['--js-flags=--max-old-space-size=6144', '--disable-dev-shm-usage'];
const browser = await chromium.launch(process.env.USE_SYSTEM_CHROME === '1' ? { channel: 'chrome', args: CHROME_ARGS } : { args: CHROME_ARGS });   // 2026-12-16: 한 사건 계산은 실행 환경에 깔린 크롬을 써서 브라우저 설치(45초)를 건너뜀
const page = await browser.newPage({ viewport: { width: 1400, height: 900 }, timezoneId: 'Asia/Seoul', locale: 'ko-KR' }); // 한국 시각 기준(입찰일 지남 여부·남은 일수가 사용자 화면과 같게, 2026-10-15)
// 빌라 월세 시세는 매주 새 신고로 다시 계산(2026-10-11) - 단, 서버에 저장된 빌라 계산이 5일 안이면 다시 계산하지 않음(2026-10-18: 월세 강제 재계산이 빌라 단계 15분 이상의 대부분이었고, 아파트 규칙만 바뀐 재실행에서도 매번 돌았음). RC_FORCE=1이면 항상 강제
const ONLY = String(process.env.ONLY || '').trim();   // ⚡ 이 사건만 지금 계산(2026-12-15): 한 사건의 값만 같은 빠른 계산 경로로 다시 계산하고 그 사건 한 줄만 저장본에 바꿔 끼움(나머지 저장본·순위·그래프는 그대로)
let QUICK = process.env.QUICK === '1' || !!ONLY;   // ⚡ 지금 계산: 바뀐 물건만(2026-12-13)
let rcForce = process.env.RC_FORCE === '1';
if (!rcForce && !QUICK) {
  try {
    const { data: vm } = await supabase.from('leader_follower_cache').select('payload').eq('id', 'board|villa|meta').maybeSingle();
    const at = vm && vm.payload && vm.payload.at;
    rcForce = !at || Date.now() - at >= 5 * 86400000;
    console.log(`빌라 월세 재계산 ${rcForce ? '실행(저장본이 오래됐거나 없음)' : '건너뜀(저장본이 5일 안)'}`);
  } catch (e) { rcForce = true; }
}
if (process.env.WRITE_KEY) await page.addInitScript((k) => { try { localStorage.setItem('writeKey', k); } catch (e) {} }, process.env.WRITE_KEY);   // 2026-11-22: 강제 단계에서도 내 자산·장부를 읽고 저장하도록
await page.addInitScript((f) => { window.__rcForce = f; window.__prefetchAhead = 10; window.__forceLiq = true; }, rcForce);
if (ONLY) await page.addInitScript((id) => { window.__onlyId = id; }, ONLY);
if (QUICK) await page.addInitScript(() => { window.__quickCalc = true; });   // 2026-12-02: 저장된 생활권(liq)에 좋은 집 점수(gd)가 없으면 사전 계산에선 새로 계산 // 지역 자료 미리 받기도 4곳 → 10곳(가상 브라우저는 화면이 없어 더 많이 받아도 됨)
{ // 🛡 2026-12-06: 내 자산을 못 읽으면(열쇠 없음·틀림) 주택 수·세금이 빠진 채로 계산해 저장하게 되므로 여기서 멈춤
  const ar = await fetch(`${SITE}/api/auction?kind=myAssets`, { headers: process.env.WRITE_KEY ? { 'x-write-key': process.env.WRITE_KEY } : {} });
  if (ar.status === 401) { console.log('❌ 내 자산을 읽을 수 없어요(저장 열쇠 없음/틀림) - 잘못된 값이 저장되지 않게 사전 계산을 멈춥니다'); process.exit(1); }
}
const useStub = !!ONLY;   // 2026-12-16(사용자): 개별 ⚡ 이 사건만 지금 계산은 가짜 카카오 SDK로(카카오 서버 연결 없이), 주 1회 전체 계산·전체 ⚡는 진짜 SDK
if (useStub) {
  const STUB = fs.readFileSync(new URL('./kakao-stub.js', import.meta.url), 'utf8');
  await page.route(/dapi\.kakao\.com\/v2\/maps\/sdk\.js/, (r) => r.fulfill({ status: 200, contentType: 'text/javascript', body: STUB }));
  await page.route(/dapi\.kakao\.com\/v2\/local/, (r) => r.fulfill({ status: 200, contentType: 'application/json', body: '{"documents":[]}' }));
  console.log('가짜 카카오 SDK 사용(한 사건 계산) - 카카오 서버에 연결하지 않음');
}
if (!useStub) { // 🛡 2026-12-16 카카오 연결 사전 점검: 지도 SDK(dapi.kakao.com)가 이 실행 환경에서 안 열리면 앱이 시작하지 못해 27분을 기다리다 실패한 적이 있음. 열릴 때까지 20초 간격으로 확인(한 사건 계산·빠른 계산은 3분, 주간 전체는 10분까지)
  const maxWait = (ONLY || QUICK || process.env.NEW_RUNNER_OK === '1' ? 3 : 10) * 60 * 1000, t0k = Date.now(); let okK = false, nk = 0;
  for (;;) {
    nk++;
    okK = await fetch('https://dapi.kakao.com/v2/maps/sdk.js', { signal: AbortSignal.timeout(10000) }).then((r) => r.status > 0).catch(() => false);   // 401도 '연결됨'(키 없이 부른 응답)
    if (okK) break;
    if (Date.now() - t0k > maxWait) break;
    console.log(`카카오 지도 서버에 연결이 안 돼요(${nk}번째) - 20초 뒤 다시 확인`);
    await new Promise((r) => setTimeout(r, 20000));
  }
  if (okK) console.log(`카카오 연결 확인(${nk}번째 시도)`);
  else if (ONLY || QUICK) { console.error('❌ 카카오 지도 서버에 연결되지 않아 계산을 시작하지 않음 - 몇 분 뒤 다시 눌러 주세요(저장된 값은 그대로)'); await browser.close(); process.exit(2); }
  else if (process.env.NEW_RUNNER_OK === '1') { console.log('❌ 이 실행 서버에서 카카오 지도 서버에 연결되지 않음 - 새 서버에서 다시 시작'); await browser.close(); process.exit(4); }   // 2026-12-28: 연결이 막힌 서버는 1시간 넘게 그대로였음
  else console.log('⚠️ 카카오 연결이 확인되지 않았지만 주간 전체 계산은 계속 시도합니다');
}
page.setDefaultTimeout(60000);
let tabCrashed = false;
page.on('crash', () => { tabCrashed = true; console.log('❌ 검사 브라우저 탭이 멈춤(crash)'); });
page.on('close', () => console.log('검사 브라우저 탭이 닫힘'));
browser.on('disconnected', () => console.log('❌ 검사 브라우저 프로그램이 종료됨(disconnected)'));
const memLog = async (label) => { try { const m = await page.evaluate(() => { const p = performance.memory || {}; return { used: Math.round((p.usedJSHeapSize || 0) / 1048576), limit: Math.round((p.jsHeapSizeLimit || 0) / 1048576) }; }); console.log(`🧠 메모리(${label}): 쓰는 중 ${m.used}MB / 한도 ${m.limit}MB`); } catch (e) { console.log(`🧠 메모리(${label}) 읽기 실패: ${String(e).slice(0, 80)} · 탭 멈춤 ${tabCrashed} · 닫힘 ${page.isClosed()}`); } };
const RETRYABLE = 75;   // 워크플로가 이 코드로 끝나면 처음부터 다시 실행(탭이 죽거나 화면이 끊긴 경우)
const guard = async (label, fn) => { try { return await fn(); } catch (e) { const msg = String(e); if (/Execution context was destroyed|Target (page, context or browser )?has been closed|Target crashed|Page crashed|browser has been closed/i.test(msg)) { console.error(`❌ 계산 중 브라우저 화면이 끊김(${label}) - 탭 멈춤 ${tabCrashed} · 닫힘 ${page.isClosed()} · ${msg.slice(0, 160)}`); process.exit(RETRYABLE); } throw e; } };
page.on('framenavigated', (f) => { if (f === page.mainFrame()) console.log('화면 이동:', f.url().slice(0, 120)); });
page.on('pageerror', (e) => console.log('페이지 오류:', String(e).slice(0, 200)));
console.log('앱 여는 중…');
page.on('console', (m) => { if (m.type() === 'error') console.log('화면 오류:', m.text().slice(0, 200)); });
let kakaoFail = false;   // 2026-12-16: 카카오 지도 SDK가 시간 초과로 안 받아지면 앱이 입찰후보를 시작하지 못함 → 5분 기다리지 않고 빨리 다시 시도/중단하려고 표시
page.on('requestfailed', (q) => { if (/dapi\.kakao\.com/.test(q.url())) kakaoFail = true; console.log('요청 실패:', q.url().split('?')[0].slice(0, 120), q.failure() && q.failure().errorText); });
if (process.env.LOCAL_HTML === '1' || process.env.SWALLOW === '1') {   // 시험 전용(DRY): ① LOCAL_HTML=배포 전 앱 코드(저장소 public/index.html)로 계산 ② SWALLOW=빈 catch가 삼킨 예외 횟수 세기(LOCAL 없으면 지금 배포된 코드 기준 = 비교 대조군)
  const localHtml = process.env.LOCAL_HTML === '1' ? fs.readFileSync(new URL('../public/index.html', import.meta.url), 'utf8') : null;
  if (process.env.SWALLOW === '1') await page.addInitScript(() => { window.__swc = {}; window.__sw = (l, e) => { const c = window.__swc[l] || (window.__swc[l] = { n: 0, m: '' }); c.n++; if (!c.m) c.m = String(e && e.message || e).slice(0, 80); }; });
  await page.route((u) => u.origin === new URL(SITE).origin && (u.pathname === '/' || u.pathname === '/index.html'), async (r) => {
    let html = localHtml !== null ? localHtml : await (await r.fetch()).text(), cnt = 0;
    if (process.env.SWALLOW === '1') {   // 줄 수는 그대로 두고 빈 catch에 횟수 세기만 넣음(시험용)
      let line = 1, last = 0; const src = html;
      html = src.replace(/catch\s*\((\w+)\)\s*\{\s*(?:\/\*[^*]*\*\/)?\s*\}/g, (m, v, off) => { cnt++; line += (src.slice(last, off).match(/\n/g) || []).length; last = off; return `catch (${v}) { window.__sw && window.__sw(${line}, ${v}); }`; });
    }
    console.log(`앱 코드: ${localHtml !== null ? '저장소 public/index.html' : '지금 배포된 코드'}${process.env.SWALLOW === '1' ? ` · 빈 catch ${cnt}곳에 횟수 세기 삽입` : ''}`);
    await r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: html });
  });
}
await page.goto(SITE, { waitUntil: 'load' });
if (ONLY) { await page.waitForFunction(() => typeof auctionList !== 'undefined' && auctionList.length > 1000 && typeof initMap === 'function' && !!window.map, null, { timeout: 60000 }).catch(() => {}); await page.waitForTimeout(2000); } else await page.waitForTimeout(10000);   // 한 사건 계산은 물건 목록이 도착하면 바로 시작(고정 10초 대신. 2026-12-16 속도)
{ const stubbed = await page.evaluate(() => !!window.__kakaoStub); console.log(`카카오 SDK: ${stubbed ? '가짜(한 사건 계산)' : '진짜'}`); if (stubbed !== useStub) { console.error('❌ 카카오 SDK 종류가 기대와 달라 중단(주간 전체 계산은 진짜 SDK만 써야 함)'); await browser.close(); process.exit(1); } }
/* 2026-12-16: 저장본이 지금과 다른 계산식·모델·내 자산으로 만들어졌으면 '바뀐 것만'으로는 반영할 수 없음 → 전체 계산으로 바꿈.
   (전에는 저장본을 그대로 불러와 판정 단계만 다시 했는데, 지역 자료 없이 다시 해 값이 달라지고 저장 직전에 덮여 하나도 저장되지 않았음) */
if (QUICK && !ONLY) {
  const st = await page.evaluate(async () => {
    const wait = () => new Promise((r) => setTimeout(r, 1000));
    await boardInputsReady(90000);   // 낙찰가 모델·거래 활발도·판정 규칙은 여기서 불러와야 함(입찰후보를 열기 전이라 아직 없음)
    const meta = await (await fetch('/api/data-coverage?mode=boardCacheMeta')).json();
    const ch = await (await fetch('/api/data-coverage?mode=boardCacheChunk&i=0&v=' + meta.at)).json();
    const sigs = Object.values(ch.items || {}).map((x) => x.row && x.row.finalSig).filter(Boolean);
    const old = () => sigs.filter((x) => x !== boardFinalSig()).length;
    for (let i = 0; i < 60 && old() > sigs.length * 0.05; i++) await wait();   // 세율 파일 등 늦게 읽히는 값을 기다림
    return { n: sigs.length, old: old() };
  });
  if (!st.n || st.old > st.n * 0.05) {
    console.log(`⚠️ 저장본 ${st.n}건 중 ${st.old}건이 지금과 다른 계산 기준 → 전체 계산으로 바꿈`);
    QUICK = false; rcForce = true;
    await page.addInitScript(() => { window.__quickCalc = false; window.__rcForce = true; });
    await page.evaluate(() => { window.__quickCalc = false; window.__rcForce = true; });
  }
}
await page.evaluate(() => { try { const rp = document.getElementById('remind-panel'); if (rp) rp.style.display = 'none'; } catch (e) {} try { document.getElementById('bid-board').style.display = 'flex'; } catch (e) {} (window.__quickCalc ? refreshBidBoard() : forceRefreshBidBoard()); });
const t0 = Date.now();
let last = '', tRetry = Date.now(), openTries = 0;
for (;;) {
  await page.waitForTimeout(ONLY ? 3000 : 15000);   // 한 사건 계산은 3초 간격으로 확인
  const st = await page.evaluate(() => ({ prog: (document.getElementById('bb-progress') || {}).innerText || '', running: !!window.bidBoardRunning, rows: bidBoardRows.length, pending: bidBoardRows.filter((r) => r.pending).length }));
  const line = `${Math.round((Date.now() - t0) / 1000)}s · ${st.prog || '(진행 표시 없음)'} · 행 ${st.rows} · 대기 ${st.pending} · 실행중 ${st.running}`;
  if (line !== last) console.log(line);
  last = line;
  if (Date.now() - (globalThis.__lastMem || 0) > 120000) { globalThis.__lastMem = Date.now(); await memLog('계산 중 ' + Math.round((Date.now() - t0) / 1000) + 's'); }
  if (!st.running && !st.prog && st.rows > 0 && st.pending === 0) break;
  /* 2026-11-22: 11/21 밤 정기 실행이 앱을 열었는데 물건 목록이 0건인 채(실행중 false·행 0)로 80분을 기다리다 실패함 → 5분 동안 시작도 안 하면 앱을 다시 열어 처음부터(최대 3번), 그래도 안 되면 바로 실패(원인 로그 남김) */
  if (!st.running && !st.prog && st.rows === 0 && Date.now() - tRetry > (kakaoFail ? 90 * 1000 : 5 * 60 * 1000)) {   // 카카오 SDK 실패가 보이면 90초만 기다리고 다시 엽니다
    openTries++; kakaoFail = false;
    if (openTries >= (ONLY || QUICK ? 3 : 5)) { console.log(`앱이 ${openTries}번 다시 열어도 입찰후보를 시작하지 못함(물건 목록 0건) - 중단`); process.exit(1); }
    console.log(`입찰후보가 제때 시작되지 않아 앱을 다시 엽니다(${openTries}/${ONLY || QUICK ? 3 : 5})`);
    try { const ping = await page.evaluate(async () => { try { const r = await fetch('/api/auction?kind=auctions&limit=1'); return r.status + ' ' + (await r.text()).length + '바이트'; } catch (e) { return String(e).slice(0, 80); } }); console.log('물건 목록 응답:', ping); } catch (e) {}
    await page.goto(SITE + (SITE.includes('?') ? '&' : '?') + 'r=' + Date.now(), { waitUntil: 'load' });
    await page.waitForTimeout(10000);
    await page.evaluate(() => { try { const rp = document.getElementById('remind-panel'); if (rp) rp.style.display = 'none'; } catch (e) {} try { document.getElementById('bid-board').style.display = 'flex'; } catch (e) {} (window.__quickCalc ? refreshBidBoard() : forceRefreshBidBoard()); });
    tRetry = Date.now();
  }
  if (Date.now() - t0 > 80 * 60 * 1000) { console.log('시간 초과'); break; }
}
// 연식·승강기·세대수 채우기(앱이 입찰후보 계산 직후 배경에서 하는 일)가 끝나길 기다린 뒤 저장 계산에 반영 - 안 그러면 사용자 앱의 물건 값(연식 등)과 서버 계산의 식별값이 달라 일부 물건을 다시 계산하게 됨(2026-10-11)
// 연식·세대수 채우기를 직접 시작해 끝까지 기다림(앱이 계산 직후 2초 뒤 배경에서 하는 일 - 서버 계산이 이걸 건너뛰면 사용자 앱이 열 때마다 같은 물건을 다시 조회함)
await page.evaluate(() => { try { document.getElementById('bid-board').style.display = 'flex'; } catch (e) {} fillHouseholdsInBackground(); });
await page.waitForTimeout(3000);
{
  const tf = Date.now();
  while (Date.now() - tf < 25 * 60 * 1000) {
    const busy = await page.evaluate(() => !!householdFillRunning);
    if (!busy) break;
    await page.waitForTimeout(10000);
  }
  console.log(`연식·세대수 채우기 대기 ${Math.round((Date.now() - tf) / 1000)}s`);
}
let repMap = {};
{ // 상세 창의 수리비 3단계 비교도 서버에서(2026-12-13) - 입찰일이 남은 아파트
  const rs = await guard('수리비 비교', () => page.evaluate(async () => {
    const start = performance.now(), map = {}; let n = 0, t = performance.now();
    for (const r of bidBoardRows) {
      if (r.type !== 'apt' || r.pending || r.skippedPast || !r.dday || r.dday.diffDays < 0) continue;
      if (window.__onlyId) { if (String(r.a.id) !== window.__onlyId) continue; }   // ⚡ 이 사건만: 다른 사건은 건드리지 않음
      else
      // ⚡ 지금 계산: 임장 후보·즐겨찾기만 다시 계산. 나머지는 값이 그대로면 저장본 유지, 바뀌었으면 옛 비교를 지움(카드와 다른 숫자가 보이지 않게 - 월요일 새벽에 채워짐)
      if (window.__quickCalc && !(r.visit && r.visit.go) && !r.a.fav) { try { if (r._repSc && r._repSc.sig !== repairSig(r)) { r._repSc = null; map[r.a.id] = null; } } catch (e) {} continue; }
      try { if (repairScenarios(r)) { n++; map[r.a.id] = r._repSc; } } catch (e) {}
      if (performance.now() - start > 15 * 60 * 1000) break;
      if (performance.now() - t > 200) { await new Promise((z) => setTimeout(z, 0)); t = performance.now(); }
    }
    return { n, map };
  }));
  repMap = rs.map;
  console.log(`수리비 3단계 비교 ${rs.n}건`);
  await memLog('수리비 비교 뒤');
}
/* 2026-12-16: 다시 계산한 행은 브라우저 저장소에 썼다가 읽지 않고 직접 담음 - 그 사이 앱의 자체 저장이 예전 값으로 덮어 저장본에 하나도 반영되지 않았음 */
const latest = await guard('다시 계산한 행 모으기', () => page.evaluate(() => {
  const rows = [];
  bidBoardRows.forEach(function (r) {
    if (r.a && !r.pending && !r.skippedPast && r.type && !(r.verdict === 'nodata' && !r.loaded && r.a.lat)) { const row = boardRowForCache(r); if (row) rows.push([r.id, { sig: boardBaseSig(r.a), at: Date.now(), row: row }]); }
  });
  window.__latestRows = rows;
  return { sig: boardFinalSig(), n: rows.length };
}));
await memLog('행 모은 뒤');
latest.rows = {};
for (let i = 0; i < latest.n; i += 300) {   // 1만 건이 넘어 한 번에 넘기면 브라우저가 끊김 → 나눠 받음(2026-12-22: 1000→300건씩)
  for (const [id, ent] of await guard('행 나눠 받기', () => page.evaluate((from) => window.__latestRows.slice(from, from + 300), i))) latest.rows[id] = ent;
}
await page.evaluate(() => { window.__latestRows = null; });
const cache = (await page.evaluate(async () => await listIdbOp('readonly', function (st) { return st.get(BOARD_CACHE_KEY); }))) || {};
{ let n = 0; for (const id of Object.keys(latest.rows)) if (cache[id]) { cache[id] = latest.rows[id]; n++; } console.log(`다시 계산한 값을 저장본에 담음 ${n}건`); }
{ // 수리비 비교는 브라우저 저장소를 거치지 않고 직접 담음(거치면 앱의 자체 저장에 덮여 0건이 올라갔음)
  let k = 0; for (const id of Object.keys(repMap)) if (cache && cache[id] && cache[id].row) { cache[id].row._repSc = repMap[id]; k++; }
  console.log(`수리비 비교 저장본에 담음 ${k}건`);
}
// ── 빌라 탭 미리 계산(2026-10-10, 사용자: 빌라 입찰후보 창이 매번 느림 → 실사용 전에 웜업) ──
let villa = null;
const onlyType = ONLY ? await page.evaluate((id) => { const a = (typeof auctionList !== 'undefined' ? auctionList : []).find((x) => String(x.id) === id); return a ? a.propType : null; }, ONLY) : null;
if (ONLY) { console.log(`한 사건만 계산: ${ONLY} (${onlyType || '목록에 없음'})`); if (!onlyType) { console.error('❌ 이 사건을 목록에서 찾지 못함 - 아무것도 저장하지 않음'); await browser.close(); process.exit(1); } }
if (ONLY && onlyType !== 'villa') { /* 아파트 사건은 빌라 계산을 건너뜀 */ } else
try {
  await page.evaluate(() => { setLiteVisit('villa'); setVillaVisit('all'); });
  // 2026-12-14(건축물대장 먼저): 판정 전에 내 건물 대장을 전부 읽고, 대장 덕에 연식·승강기가 새로 채워지는 물건은 저장된 계산을 버리고 다시 계산
  await page.waitForFunction(() => villaRestoreState === 2, null, { timeout: 5 * 60 * 1000 }).catch(() => {});
  const reg = await page.evaluate(async () => {
    const rows = villaMetroRows(true); hsFillDone = {}; await hsFillFromCache(rows);
    let has = 0, redo = 0;
    rows.forEach((r) => {
      const a = r.a; if (!regTitleOf(a)) return; has++;
      const noElv = (a.elevatorCnt == null || a.elevatorCnt === '') && subjElvCnt(a) != null, noBy = !a.buildYear && regYearOf(regTitleOf(a));
      if (noElv || noBy) { delete villaVeCache[r.id]; delete villaEvPend[r.id]; delete r._vev; redo++; }
    });
    renderBidBoard();
    return { rows: rows.length, has, redo };
  });
  console.log(`빌라 건축물대장 ${reg.has}/${reg.rows}건 · 대장 값으로 다시 계산 ${reg.redo}건`);
  const tv = Date.now();
  for (;;) {
    await page.waitForTimeout(15000);
    const st = await page.evaluate(() => ({ busy: !!villaLoadBusy, final: !!villaLiqFinal, rows: villaMetroRows(true).length, ve: villaMetroRows(true).filter((r) => villaVeCache[r.id]).length, rcf: villaMetroRows(true).filter((r) => villaRcFresh[r.id]).length, hsq: hsQueue.length, hsr: hsRunning }));
    console.log(`빌라 ${Math.round((Date.now() - tv) / 1000)}s · 행 ${st.rows} · 예상매도가 ${st.ve} · 생활권 ${st.final} · 월세 ${st.rcf} · 대장 대기 ${st.hsq}/${st.hsr}`);
    if (!st.busy && st.final && st.ve >= st.rows && (!rcForce || st.rcf >= st.rows) && st.hsq === 0 && st.hsr === 0) break; // 월세를 다시 계산하지 않는 날엔 월세 완료 수를 기다리지 않음
    if (!st.busy && st.final && st.ve >= st.rows && Date.now() - tv > 15 * 60 * 1000) break; // 대장 조회는 최대 15분만 기다림
    if (Date.now() - tv > 40 * 60 * 1000) { console.log('빌라 시간 초과'); break; }
  }
  // 대장 연식이 채워진 뒤 예상매도가가 새 연식으로 다시 계산돼야 하므로(식별값에 연식 포함) 다 맞을 때까지 기다림(최대 20분)
  const tw = Date.now();
  for (;;) {
    const ok = await page.evaluate(() => !villaLoadBusy && villaMetroRows(true).every((r) => villaVeOk(villaVeCache[r.id], r.a)));
    if (ok || Date.now() - tw > 20 * 60 * 1000) { console.log(`빌라 연식 반영 재계산 대기 ${Math.round((Date.now() - tw) / 1000)}s · ${ok ? '완료' : '시간 초과'}`); break; }
    await page.waitForTimeout(10000);
  }
  // 판정(ev)은 화면을 그릴 때 14ms씩 나눠 계산하므로 헤드리스에선 일부만 끝나 있음 → 저장 전에 전부 한 번에 계산(기준값을 올려 저장본이 무효가 된 날에도 완전하게)
  const evDone = await page.evaluate(() => { window.__villaEvDeadline = 0; let n = 0; villaMetroRows(true).forEach((r) => { try { const e = villaEval(r); if (e && !e.pending) n++; } catch (e) {} }); return n; });
  console.log(`빌라 판정 계산 ${evDone}건`);
  villa = await page.evaluate(() => villaCalcSnapshot());
} catch (e) { FAILS.push('빌라 미리 계산 실패:'); console.log('빌라 미리 계산 실패:', String(e).slice(0, 200)); }
if (ONLY) {   // ── 한 사건만 저장하고 끝(나머지 저장본은 그대로) ──
  await browser.close();
  if (process.env.DRY === '1' && onlyType === 'apt') {   // 저장본과 이 사건의 핵심 값 비교
    const pick = (r) => r ? { go: !!(r.visit && r.visit.go), sale: Math.round(r.sale || 0), win: r.winbid ? Math.round(r.winbid.price) : null, rec: r.pick && r.pick.ev ? Math.round(r.pick.ev.bid) : null, net: r.pick && r.pick.atPred ? Math.round(r.pick.atPred.net) : null } : null;
    const { data: sm } = await supabase.from('leader_follower_cache').select('payload').eq('id', 'board|cache|meta').maybeSingle(); let old = null;
    for (let i = 0; i < ((sm && sm.payload && sm.payload.n) || 0) && !old; i++) { const { data: c } = await supabase.from('leader_follower_cache').select('payload').eq('id', `board|cache|${i}`).maybeSingle(); old = c && c.payload && c.payload.items && c.payload.items[ONLY]; }
    console.log(`저장값 ${JSON.stringify(pick(old && old.row))} · 다시 계산 ${JSON.stringify(pick(cache && cache[ONLY] && cache[ONLY].row))}`);
  }
  if (process.env.DRY === '1') { const ok = onlyType === 'villa' ? !!(villa && villa.ve && villa.ve[ONLY]) : !!(cache && cache[ONLY] && cache[ONLY].row); console.log(`시험 실행(한 사건 ${onlyType}): 계산 결과 ${ok ? '있음' : '없음'} · 저장하지 않고 끝`); process.exit(ok ? 0 : 1); }
  const now1 = new Date().toISOString();
  const readRow = async (id) => { const { data, error } = await supabase.from('leader_follower_cache').select('payload').eq('id', id).maybeSingle(); if (error) throw new Error(error.message); return data && data.payload; };
  const writeRow = async (id, payload) => { for (let a = 0; a < 4; a++) { const { error } = await supabase.from('leader_follower_cache').upsert({ id, payload, fetched_at: now1 }, { onConflict: 'id' }); if (!error) return; await new Promise((res) => setTimeout(res, 3000 * (a + 1))); } throw new Error('저장 실패 ' + id); };
  try {
    if (onlyType === 'villa') {
      if (!(villa && villa.ve && villa.ve[ONLY])) { console.error('❌ 빌라 계산 결과(예상매도가)가 없어 저장하지 않음 - 직전 결과 유지'); process.exit(1); }
      if (!(villa.ev && villa.ev[ONLY])) { console.error('❌ 빌라 판정 결과가 없어 저장하지 않음 - 직전 결과 유지'); process.exit(1); }
      const meta = await readRow('board|villa|meta'); const n = meta && meta.n; if (!n) { console.error('❌ 빌라 저장본이 없어 저장하지 않음'); process.exit(1); }
      let at = -1, part = null;
      const vparts = []; for (let i0 = 0; i0 < n; i0 += 8) vparts.push(...await Promise.all(Array.from({ length: Math.min(8, n - i0) }, (_, k) => readRow(`board|villa|${i0 + k}`))));   // 2026-12-16: 묶음을 8개씩 동시에 읽음(한 개씩 읽던 것)
      for (let i = 0; i < n; i++) { const pl = vparts[i]; if (pl && pl.ve && pl.ve[ONLY] !== undefined) { at = i; part = pl; break; } if (i === n - 1) { at = i; part = pl || { ve: {}, liq: {}, hs: {}, ev: {}, rc: {} }; } }
      for (const k of ['ve', 'liq', 'hs', 'ev', 'rc']) { part[k] = part[k] || {}; if (villa[k] && villa[k][ONLY] !== undefined) part[k][ONLY] = villa[k][ONLY]; else delete part[k][ONLY]; }
      await writeRow(`board|villa|${at}`, part);
      await writeRow('board|villa|meta', { ...meta, at: Date.now(), count: (meta.count || 0) + (at === n - 1 && !(part.ve && part.ve[ONLY]) ? 1 : 0) });
      console.log(`✅ 빌라 한 사건 저장: 묶음 ${at} (예상매도가 ${Math.round(villa.ve[ONLY].ve ? villa.ve[ONLY].ve.est : (villa.ve[ONLY].est || 0))})`);
    } else {
      const ent = cache && cache[ONLY];
      if (!(ent && ent.row && !ent.row.pending && !ent.row.awaitingDawn)) { console.error('❌ 이 사건의 계산 결과가 없거나 덜 끝나 저장하지 않음 - 직전 결과 유지'); process.exit(1); }
      if (repMap[ONLY]) ent.row._repSc = repMap[ONLY];
      const meta = await readRow('board|cache|meta'); const n = meta && meta.n; if (!n) { console.error('❌ 아파트 저장본이 없어 저장하지 않음'); process.exit(1); }
      let at = -1, pl = null, isNew = false;
      const aparts = []; for (let i0 = 0; i0 < n; i0 += 8) aparts.push(...await Promise.all(Array.from({ length: Math.min(8, n - i0) }, (_, k) => readRow(`board|cache|${i0 + k}`))));   // 2026-12-16: 8개씩 동시에 읽음
      for (let i = 0; i < n; i++) { const x = aparts[i]; if (x && x.items && x.items[ONLY]) { at = i; pl = x; break; } if (i === n - 1) { at = i; pl = x || { items: {} }; isNew = true; } }
      const prevRow = pl.items[ONLY] && pl.items[ONLY].row;
      if (ent.row.verdict === 'nodata' && prevRow && prevRow.verdict !== 'nodata') { console.error('❌ 계산 결과가 "자료 없음"으로 나와(직전엔 값이 있었음) 저장하지 않음 - 직전 결과 유지'); process.exit(1); }
      pl.items[ONLY] = { ...ent, srv: true };
      await writeRow(`board|cache|${at}`, pl);
      await writeRow('board|cache|meta', { ...meta, at: Date.now(), count: (meta.count || 0) + (isNew ? 1 : 0) });
      console.log(`✅ 아파트 한 사건 저장: 묶음 ${at} (예상매도가 ${Math.round(ent.row.sale || 0)} · 추천가 ${ent.row.recBid || '-'})`);
    }
    // 서버 캐시 새로 데우기(앱이 쓰는 주소 v=저장 시각이 바뀌므로 첫 사용자가 느리지 않게) - 한 사건 계산은 건너뜀(앱은 정적 파일을 먼저 읽고, 서버 주소는 예비 경로라서. 2026-12-16 속도)
    if (false) try {
      const m2 = await readRow(onlyType === 'villa' ? 'board|villa|meta' : 'board|cache|meta'); let okN = 0;
      for (let i = 0; i < m2.n; i += 8) await Promise.all(Array.from({ length: Math.min(8, m2.n - i) }, (_, k) => fetch(`${SITE}/api/data-coverage?mode=boardCacheChunk${onlyType === 'villa' ? '&kind=villa' : ''}&i=${i + k}&v=${m2.at}`).then((r) => { if (r.ok) okN++; return r.arrayBuffer(); }).catch(() => {})));
      console.log(`캐시 데우기 ${okN}/${m2.n}`);
    } catch (e) { console.log('캐시 데우기 실패(무시):', String(e).slice(0, 100)); }
  } catch (e) { console.error('❌ 한 사건 저장 실패 - 직전 결과 유지:', String(e).slice(0, 200)); process.exit(1); }
  process.exit(0);
}
// ── 이번 주 변동 비교용 요약(2026-10-12, 사용자: 파이프라인 전후로 달라진 값 확인) - 물건별 핵심 값만 뽑아 두고, 아래에서 지난 기준 저장본과 비교 ──
let summary = null;
try {
  summary = await page.evaluate(() => {
    const out = {};
    (bidBoardRows || []).forEach((r) => {
      if (r.type !== 'apt' || r.pending || r.skippedPast || !r.a) return;
      const pe = r.pick && r.pick.ev;
      out[r.id] = ['a', r.a.caseNo || '', r.name || '', r.region || '', r.minBid || 0, r.a.bidDate || '', Math.round(r.sale || 0), pe ? Math.round(pe.bid) : 0, r.visit && r.visit.go ? 1 : 0, pe ? Math.round(pe.p * 100) : 0, pe ? Math.round(pe.net) : 0, (r.visit && r.visit.why) || ''];
    });
    villaMetroRows(true).forEach((r) => {
      const ev = villaEval(r); if (!ev || ev.pending) return;
      const pe = ev.pn && ev.pn.ev;
      out[r.id] = ['v', r.a.caseNo || '', (typeof villaNameFor === 'function' ? villaNameFor(r) : r.name) || '', r.region || '', r.minBid || 0, r.a.bidDate || '', ev.ve ? Math.round(ev.ve.est) : 0, pe ? Math.round(pe.bid) : 0, ev.visit && ev.visit.go ? 1 : 0, pe ? Math.round(pe.p * 100) : 0, pe ? Math.round(pe.net) : 0, (ev.visit && ev.visit.why) || ''];
    });
    return out;
  });
} catch (e) { FAILS.push('변동 요약 만들기 실패:'); console.log('변동 요약 만들기 실패:', String(e).slice(0, 200)); }
// ── 내 물건(낙찰·입찰대상) 추정치도 서버에서(2026-12-13) - 화면은 이 값을 보여 주기만 함
let mine = null;
try {
  let prevMine = {};   // ⚡ 지금 계산: 물건 값이 그대로인 것은 직전 값을 그대로 씀(지역 자료를 다시 받지 않음)
  { const { data: pt } = await supabase.from('leader_follower_cache').select('payload').eq('id', 'board|top10|0').maybeSingle(); prevMine = (pt && pt.payload && pt.payload.mine) || {}; }   // 2026-12-27: 빠른 계산 때만이 아니라 주간 계산에서도 직전 값을 읽음 - 낙찰 결과가 나온 사건은 처음 계산한 값을 그대로 둠(아래)
  try { await page.addScriptTag({ content: fs.readFileSync(new URL('./lib/won-asof.js', import.meta.url), 'utf8') }); } catch (e) { console.log('입찰일 기준 계산 도구를 못 붙임(이전 방식으로 계산):', String(e).slice(0, 120)); }
  mine = await page.evaluate(async ({ prev, quick }) => {
    const out = {}, byL = {}, start = performance.now();
    // 입찰후보에 예상매도가가 있는 물건은 화면이 그 값을 그대로 쓰므로 다시 계산하지 않음(2026-12-13: 전 물건 1.7만 건을 다시 계산해 빠른 계산이 20분 넘게 걸림)
    const inBoard = new Set(bidBoardRows.filter((r) => r.a && r.sale && !r.awaitingDawn).map((r) => String(r.a.id)));
    const needs = (a) => parseFloat(a.actualBid) > 0 || (a.isBidTarget && !inBoard.has(String(a.id)) && !(villaVeCache[a.id] && villaVeCache[a.id].ve) && (!quick || prev[a.id]));
    // 낙찰 결과가 있는 사건은 입력값(sig)이 같으면 처음 계산한 예상매도가·역산매도가·고가낙찰 표시를 매주 새로 만들지 않고 그대로 둠(2026-12-27)
    auctionList.filter((a) => !a.isBacktest && (a.propType === 'apt' || a.propType === 'villa') && a.lat && a.lon && needs(a))
      .forEach((a) => { if (prev[a.id] && prev[a.id].sig === auctionWonEstSignature(a) && (quick || (parseFloat(a.actualBid) > 0 && (parseInt(a.target) > 0 || prev[a.id].asOf || prev[a.id].fz)))) { out[a.id] = prev[a.id]; return; } const k = bidBoardLawdOf(a); if (k) (byL[k] = byL[k] || []).push(a); });
    for (const k of Object.keys(byL)) {
      if (performance.now() - start > 10 * 60 * 1000) break;
      const had = !!dataCache[k];
      try { if (!had) { const dd = await fetchHouseDataCached(k); if (dd && !dd.error && Array.isArray(dd.apt)) await ingestRegionHouseData(dd, '', k); } } catch (e) {}
      if (!dataCache[k]) continue;
      for (const a of byL[k]) {
        try {
          // 낙찰 결과가 나온 사건 중 저장된 목표매도가가 없는 것은 '지금'이 아니라 입찰일 기준으로 계산해 한 번만 저장(2026-12-27, 실패하면 이전 방식으로)
          const finishedNoTarget = parseFloat(a.actualBid) > 0 && !(parseInt(a.target) > 0) && a.bidDate && typeof window.__wonAsOf === 'function';
          let r = null; if (finishedNoTarget) { try { r = window.__wonAsOf(a, k); } catch (e) { r = null; } }
          if (!r || !r.predictedSale) { const r0 = getAuctionWonEstimates(a); if (r0 && (r0.predictedSale || !r)) r = finishedNoTarget ? Object.assign({}, r0, { fz: 1 }) : r0; }   // 입찰일 기준으로는 거래가 모자라 값이 없으면 지금 값을 한 번 계산해 고정(fz)
          if (r) out[a.id] = r;
        } catch (e) {}
      }
      if (!had) { delete dataCache[k]; delete rentCacheByLawd[k]; mergedLawdCds.delete(k); const i = lawdCdVisitOrder.indexOf(k); if (i !== -1) lawdCdVisitOrder.splice(i, 1); }
    }
    return out;
  }, { prev: prevMine, quick: QUICK });
  console.log(`내 물건 추정치 ${Object.keys(mine).length}건`);
} catch (e) { console.log('내 물건 추정치 계산 실패(직전 값 유지):', String(e).slice(0, 200)); }
// ── 추천 TOP 10 순위(2026-11-21, 사용자: 아파트·빌라 순위를 미리 계산해 목록에 바로 표시) - 필터 없는 기본 상태(낙찰 가능성 10% 이상)의 종합 점수 상위 10건을 아파트·빌라 따로 저장
let top10 = null;
try {
  top10 = await page.evaluate(() => {
    top10State.sort = 'score';
    const apt = top10Rows().slice(0, 10).map((x) => [String(x.r.id), Math.round(x.exp * 1000) / 10]);
    const villa = top10Sorted(top10VillaRows()).slice(0, 10).map((x) => [String(x.r.id), Math.round(x.exp * 1000) / 10]);
    return { apt: apt, villa: villa, minP: top10State.minP };
  });
  console.log(`TOP 10 계산: 아파트 ${top10.apt.length}건 · 빌라 ${top10.villa.length}건`);
} catch (e) { FAILS.push('TOP 10 계산 실패:'); console.log('TOP 10 계산 실패:', String(e).slice(0, 200)); }
// ── 가격 그래프·빌라 최근거래가·10년 그래프 미리 만들기(2026-11-15, 사용자: 가격차트 금액을 미리 계산하고, 변동 작은 값은 바로 불러오게)
//    보드 계산이 끝나면 앱이 임시 지역 자료를 내려 버리므로, 지역(법정동 코드)별로 실거래를 다시 받아 → 그 지역 물건들을 계산 → 자료를 내리는 순서로 진행.
//    ① 물건별 최근 3년 같은 평형(아파트)·같은 건물 비슷한 면적(빌라) 거래 [날짜, 가격(만), 층, 직거래]
//    ② 빌라 최근거래가 1건(앱과 같은 규칙 villaRecentPick, 비교 건물 승강기 정보 포함)
//    ③ 단지별 10년 그래프의 '최근 자료보다 오래된' 달 [년월, 거래 수, 중앙값]
const charts = {}, hist = {}, band = {}, bandWhy = {};   // band: 단지 안 잘 거래되는 평형 요약(2026-11-21) id → [0비활발·1보통·2활발, 이 평형 거래수, 순위, 평형 수, 비중%]
if (!QUICK) try {
  const lawds = await page.evaluate(() => {
    const set = {};
    (bidBoardRows || []).forEach((r) => { if (r.type === 'apt' && !r.pending && !r.skippedPast && r.a) { const l = r.lawd || bidBoardLawdOf(r.a); if (l) set[l] = (set[l] || 0) + 1; } });
    villaMetroRows(true).forEach((r) => { const l = r.lawd || bidBoardLawdOf(r.a); if (l) set[l] = (set[l] || 0) + 1; });
    return Object.keys(set);
  });
  console.log(`가격 그래프 계산 대상 지역 ${lawds.length}곳`);
  // 최근거래가의 도시형 비교에 낙찰사례 종별이 필요(2026-12-13)
  await page.evaluate(async () => { if (!bidCaseList.length) await fetchBidCases(); });
  const tStart = Date.now();
  let done = 0;
  for (const lawd of lawds) {
    if (Date.now() - tStart > 45 * 60 * 1000) { console.log('가격 그래프 계산 시간 초과 - 나머지 지역은 건너뜀'); break; }
    try {
      const res = await page.evaluate(async (lw) => {
        const out = { charts: {}, hist: {}, band: {}, why: {} };
        if (!dataCache[lw]) { const dd = await fetchHouseDataCached(lw); if (dd && !dd.error && Array.isArray(dd.apt)) await ingestRegionHouseData(dd, '', lw); }
        if (!dataCache[lw]) return out;
        const lawdOf = (r) => r.lawd || bidBoardLawdOf(r.a);
        const aptRows = (bidBoardRows || []).filter((r) => r.type === 'apt' && !r.pending && !r.skippedPast && r.a && lawdOf(r) === lw);
        const villaRows = villaMetroRows(true).filter((r) => lawdOf(r) === lw);
        const cut = Date.now() - 3 * 366 * 86400000;
        const add = (r) => {
          try {
            const a = [];
            drawerTrades(r).forEach((t) => { if (t.d && t.d.getTime() >= cut && t.p > 0) a.push([t.d.getFullYear() * 10000 + (t.d.getMonth() + 1) * 100 + t.d.getDate(), t.p, isNaN(t.f) ? null : t.f, t.direct ? 1 : 0]); });
            if (a.length) out.charts[r.id] = a.slice(0, 80);
          } catch (e) {}
        };
        aptRows.forEach(add); villaRows.forEach(add);
        // ② 빌라 최근거래가 (승강기 정보를 못 받은 물건은 저장하지 않음 - 앱이 실시간으로 계산)
        let idx = 0;
        const work = async () => {
          while (idx < villaRows.length) {
            const r = villaRows[idx++];
            try {
              const cc = villaNearComps(r, 0.15);
              if (!cc || !cc.rows) continue;
              const nearAll = cc.rows.filter((x) => !x.direct);
              if (nearAll.length) await villaCompElevatorLoad(r, nearAll, 0.15);
              const rp = villaRecentPick(r);
              if (rp.pend) continue;
              if (rp.near) out.charts[r.id + '#n'] = { p: rp.near.price || rp.near.p || rp.near.amount, ts: rp.near.ts, fl: rp.near.floor, ar: Math.round(rp.near.area * 10) / 10, by: rp.compBy(rp.near), di: rp.near.dist, nm: rp.near.name || '', tier: rp.tier, g: rp.kindLabel };
              else out.charts[r.id + '#n'] = { n: nearAll.length, g: rp.kindLabel };
            } catch (e) {}
          }
        };
        await Promise.all(Array.from({ length: 6 }, work));
        // ③ 10년 그래프
        currentPyung = 'all';
        const todo = {};
        aptRows.concat(villaRows).forEach((r) => {
          try {
            const a = r.a, ap = ownComplexEntries(a, r.bunjiFull || fullBunjiFromAddr(a.addr, a.dong, a.bunji), r.type)[0], l = ap && ap.latest;
            if (!l || !l.region || !l.dong || !l.bunji) return;
            const type = (ap.buildingType || l.buildingType) === 'villa' ? 'villa' : 'apt', key = [l.region, l.dong, l.bunji, type].join('|');
            if (!todo[key]) todo[key] = ap;
          } catch (e) {}
        });
        const keys = Object.keys(todo);
        for (let i = 0; i < keys.length; i += 8) {
          const batch = keys.slice(i, i + 8), res = {};
          batch.forEach((k) => { res[k] = pnHistoryFor(todo[k], todo[k].trades || []); });
          for (let w = 0; w < 60 && batch.some((k) => res[k] === 'loading'); w++) { await new Promise((rr) => setTimeout(rr, 200)); batch.forEach((k) => { if (res[k] === 'loading') res[k] = pnHistoryFor(todo[k], todo[k].trades || []); }); }
          batch.forEach((k) => {
            const h = res[k], ap = todo[k], recent = ap.trades || [];
            if (!h || h === 'loading' || !h.length) return;
            const py = pnChartPyung(recent); if (!py) return;
            let minYm = 999999; recent.forEach((t) => { const ym = t.year * 100 + t.month; if (ym > 0 && ym < minYm) minYm = ym; });
            const by = {};
            h.forEach((t) => { if (!(t.area > 0) || String(toPyung(t.area)) !== String(py)) return; const v = parseInt(t.amount); const ym = t.year * 100 + t.month; if (!(v > 0) || ym >= minYm) return; (by[ym] = by[ym] || []).push(v); });
            const m = Object.keys(by).map(Number).sort((x, y) => x - y).map((ym) => { const v = by[ym].sort((x, y) => x - y); return [ym, v.length, v[v.length >> 1]]; });
            out.hist[k] = { py: py, m: m };
          });
        }
        // 단지 안 잘 거래되는 평형(최근 5년 기준): 위 10년 그래프 단계에서 단지 과거 거래를 이미 받아 두었으므로 그 자료로 계산
        aptRows.forEach((r) => {
          let why = 'ok';
          try {
            const b = aptBandBrief(r, true);
            if (b) out.band[r.id] = b.v === 'single' ? [3, b.n, 0, 1, 100, b.n12 || 0, b.top || 0] : [{ bad: 0, mid: 1, good: 2 }[b.v], b.n, b.rank, b.nb, b.share, b.n12 || 0, b.top || 0];
            else {   // 왜 비었는지(2026-11-21 사용자: 서버가 단지 과거 거래를 못 받은 이유 확인)
              const ents = ownComplexEntries(r.a, r.bunjiFull || fullBunjiFromAddr(r.a.addr, r.a.dong, r.a.bunji), 'apt') || [];
              if (!ents.length) why = 'noEntry'; else {
                const l = ents[0].latest || {};
                if (!l.region || !l.dong || !l.bunji) why = 'noKey'; else {
                  const key = [l.region, l.dong, l.bunji, (ents[0].buildingType || l.buildingType) === 'villa' ? 'villa' : 'apt'].join('|'), c = pnHistoryCache[key];
                  if (c === 'loading') why = 'histLoadingTimeout'; else if (c === undefined) why = 'histNotFetched'; else if (!c.length) why = 'histEmpty';
                  else { const R = aptBandRows(pnHistoryFor(ents[0], ents.reduce((a, ap) => a.concat(ap.trades || []), []), null) || []); why = R.rows.length === 0 ? 'no5yTrades' : (R.total < 12 ? 'few5y' : 'noMyBand'); }
                }
              }
            }
          } catch (e) { why = 'error'; }
          out.why[why] = (out.why[why] || 0) + 1;
        });
        // 자료 내리기(메모리)
        delete dataCache[lw]; delete rentCacheByLawd[lw]; mergedLawdCds.delete(lw);
        return out;
      }, lawd);
      Object.assign(charts, res.charts); Object.assign(hist, res.hist); Object.assign(band, res.band || {}); Object.keys(res.why || {}).forEach((k) => { bandWhy[k] = (bandWhy[k] || 0) + res.why[k]; });
    } catch (e) { FAILS.push('가격 그래프 계산 실패'); console.log('가격 그래프 계산 실패', lawd, String(e).slice(0, 120)); }
    done++;
    if (done % 20 === 0) console.log(`가격 그래프 계산 ${done}/${lawds.length}곳 · 점 ${Object.keys(charts).length} · 10년 단지 ${Object.keys(hist).length} · ${Math.round((Date.now() - tStart) / 1000)}s`);
  }
  console.log(`가격 그래프 점 ${Object.keys(charts).length}건 (빌라 최근거래가 ${Object.keys(charts).filter((k) => k.endsWith('#n')).length}) · 10년 그래프 ${Object.keys(hist).length}개 단지`);
} catch (e) { FAILS.push('가격 그래프 미리 계산 실패:'); console.log('가격 그래프 미리 계산 실패:', String(e).slice(0, 200)); }
let ddMap = {}, pubCov = null, swReport = {};
try {
  const x = await page.evaluate(() => {
    const dd = {}; let apt = 0, known = 0;
    bidBoardRows.forEach((r) => { if (r.a) dd[r.id] = r.dday ? r.dday.diffDays : null; if (r.type === 'apt' && r.dday && r.dday.diffDays >= 0 && !r.pending && !r.skippedPast) { apt++; if (typeof pubWonOf === "function" && pubWonOf(r.a) > 0) known++; } });
    return { dd, apt, known, sw: window.__swc || {} };
  });
  ddMap = x.dd; pubCov = { apt: x.apt, known: x.known }; swReport = x.sw;
  if (process.env.SWALLOW === '1') { const pr = await page.evaluate(() => { const ok = typeof window.__sw === 'function'; if (ok) { window.__sw(-1, 'probe'); } const n = Object.keys(window.__swc || {}).length; delete (window.__swc || {})[-1]; return { ok, n }; }); console.log(`삼킨 예외 세기 작동 확인: 함수 ${pr.ok ? '있음' : '없음'}`); }
} catch (e) { console.log('시험 보조 값 읽기 실패:', String(e).slice(0, 100)); }
await browser.close();
// 2026-10-21(사용자: 입찰후보 저장 계산 불러오는 시간이 김) - 임장 후보를 앞쪽 묶음에 모아 앱이 후보부터 받고 화면을 먼저 채우게 함(나머지는 뒤에서)
const ids = Object.keys(cache || {}).sort((x, y) => {
  const gx = cache[x] && cache[x].row && cache[x].row.visit && cache[x].row.visit.go ? 0 : 1, gy = cache[y] && cache[y].row && cache[y].row.visit && cache[y].row.visit.go ? 0 : 1;
  return gx - gy;
});
const goN = ids.filter((id) => cache[id] && cache[id].row && cache[id].row.visit && cache[id].row.visit.go).length;
console.log(`저장 계산 ${ids.length}건 (임장 후보 ${goN}건)`);
if (ids.length < 50) { console.error('저장 계산이 너무 적어 올리지 않음'); process.exit(1); }
if (QUICK) {   // 반쪽 결과가 전체를 덮지 않도록: 직전 저장본의 90% 미만이면 올리지 않음
  const { data: pm } = await supabase.from('leader_follower_cache').select('payload').eq('id', 'board|cache|meta').maybeSingle();
  const prev = (pm && pm.payload && pm.payload.count) || 0;
  if (!prev || ids.length < 0.9 * prev) { console.error(`❌ 빠른 계산 결과 ${ids.length}건이 직전 ${prev}건의 90% 미만 - 올리지 않음(직전 결과 유지)`); process.exit(1); }
}
{ // 🛡 2026-12-16: 올리기 전 확인 - 저장본이 이번 계산 기준이 아니면 '성공'으로 끝내지 않고 멈춤(직전 결과 유지)
  const withSig = ids.filter((id) => cache[id].row && cache[id].row.finalSig), old = withSig.filter((id) => cache[id].row.finalSig !== latest.sig).length;
  console.log(`저장 전 확인: ${withSig.length}건 중 이번 계산 기준이 아닌 것 ${old}건`);
  if (old > withSig.length * 0.05) { console.error('❌ 다시 계산한 값이 저장본에 반영되지 않음 - 올리지 않음(직전 결과 유지)'); process.exit(1); }
}
if (process.env.DRY === '1') {   // 시험 실행: 저장본과 건별 비교만 출력(저장 안 함)
  const saved = {}, savedV = { ev: {} };
  const { data: sm } = await supabase.from('leader_follower_cache').select('payload').eq('id', 'board|cache|meta').maybeSingle();
  for (let i = 0; i < ((sm && sm.payload && sm.payload.n) || 0); i++) { const { data: c } = await supabase.from('leader_follower_cache').select('payload').eq('id', `board|cache|${i}`).maybeSingle(); Object.assign(saved, c && c.payload && c.payload.items); }
  const { data: vm } = await supabase.from('leader_follower_cache').select('payload').eq('id', 'board|villa|meta').maybeSingle();
  for (let i = 0; i < ((vm && vm.payload && vm.payload.n) || 0); i++) { const { data: c } = await supabase.from('leader_follower_cache').select('payload').eq('id', `board|villa|${i}`).maybeSingle(); Object.assign(savedV.ev, (c && c.payload && c.payload.ev) || {}); }
  const go = (r) => !!(r && r.visit && r.visit.go), wa = (r) => !!(r && r.visit && r.visit.watch);
  const q = (a, f) => { a = a.slice().sort((x, y) => x - y); return a.length ? Math.round(a[Math.floor(a.length * f)]) : null; };
  const stat = (label, d) => console.log(`  ${label}: ${d.length}건 · 변화 있음 ${d.filter((v) => v !== 0).length} · 하위10% ${q(d, 0.1)} · 중앙 ${q(d, 0.5)} · 상위10% ${q(d, 0.9)} · 최소 ${q(d, 0)} · 최대 ${q(d, 0.999999)}`);
  // 아파트(입찰 남음)
  const A = { sale: [], rec: [], net: [], pubOn: 0 }, add = [], rem = [], addW = [], remW = [], pastGo = { 이전: 0, 이후: 0 };
  let nA = 0;
  for (const id of ids) {
    const x = saved[id] && saved[id].row, y = cache[id] && cache[id].row; if (!x || !y || y.type !== 'apt') continue;
    const dd = ddMap[id];
    if (dd == null || dd < 0) { pastGo.이전 += go(x) ? 1 : 0; pastGo.이후 += go(y) ? 1 : 0; continue; }
    nA++;
    A.sale.push((y.sale || 0) - (x.sale || 0));
    const rx = x.pick && x.pick.ev ? x.pick.ev.bid : null, ry = y.pick && y.pick.ev ? y.pick.ev.bid : null;
    if (rx != null && ry != null) A.rec.push(ry - rx);
    const nx = x.pick && x.pick.atPred ? x.pick.atPred.net : null, ny = y.pick && y.pick.atPred ? y.pick.atPred.net : null;
    if (nx != null && ny != null) A.net.push(ny - nx);
    if (go(y) && !go(x)) add.push(id); if (go(x) && !go(y)) rem.push(id);
    if (wa(y) && !wa(x)) addW.push(id); if (wa(x) && !wa(y)) remW.push(id);
  }
  console.log(`【아파트 입찰 남음 ${nA}건】 공시가격 값 있는 물건 ${pubCov ? pubCov.known + '/' + pubCov.apt : '?'}`);
  stat('예상매도가 변화(만원)', A.sale); stat('추천가 변화(만원)', A.rec); stat('예상 낙찰가 순이익 변화(만원)', A.net);
  console.log(`  임장 후보: 추가 ${add.length} ${JSON.stringify(add)} · 제외 ${rem.length} ${JSON.stringify(rem)} / 양보 추가 ${addW.length} · 제외 ${remW.length}`);
  console.log(`  (입찰 지난 물건의 후보 수 ${pastGo.이전} → ${pastGo.이후}, 참고)`);
  // 빌라(입찰 남음)
  const V = { bid: [], net: [] }, vAdd = [], vRem = []; let nV = 0;
  if (villa && villa.ev) for (const id of Object.keys(villa.ev)) {
    const y = villa.ev[id], x = savedV.ev[id]; if (!x || !y || y.pending) continue; nV++;
    const bx = x.pn && x.pn.ev ? x.pn.ev : null, by = y.pn && y.pn.ev ? y.pn.ev : null;
    if (bx && by) { V.bid.push(by.bid - bx.bid); V.net.push(by.net - bx.net); }
    if (go(y) && !go(x)) vAdd.push(id); if (go(x) && !go(y)) vRem.push(id);
  }
  console.log(`【빌라 ${nV}건】`); stat('추천가 변화(만원)', V.bid); stat('추천가 순이익 변화(만원)', V.net);
  console.log(`  임장 후보: 추가 ${vAdd.length} ${JSON.stringify(vAdd)} · 제외 ${vRem.length} ${JSON.stringify(vRem)}`);
  const sw = Object.entries(swReport).sort((a, b) => b[1].n - a[1].n);
  if (sw.length) { console.log(`【삼킨 예외】 실제로 예외가 난 자리 ${sw.length}곳, 합계 ${sw.reduce((t, e) => t + e[1].n, 0)}번`); sw.slice(0, 40).forEach(([l, c]) => console.log(`  줄 ${l} · ${c.n}번 · ${c.m}`)); }
  console.log(`시험 실행: ${ids.length}건 · 아무것도 저장하지 않고 끝`); process.exit(0);
}
/* 2026-12-22(사용자: 저장이 안 되는 일이 다시는 없어야): 12-22 정기 계산이 Supabase 일시 오류(525)로 33번째 묶음에서 저장 실패 → 한 번 실패에 포기하지 않고 최대 약 11분(5·10·20·40·60초…) 기다리며 다시 시도 */
const sleepMs = (ms) => new Promise((r) => setTimeout(r, ms));
async function upsertPatient(row, label) {
  let wait = 5000;
  for (let a = 0; a < 14; a++) {
    const { error } = await supabase.from('leader_follower_cache').upsert(row, { onConflict: 'id' });
    if (!error) return true;
    console.log(`저장 재시도 ${label || row.id} (${a + 1}/14): ${String(error.message || error).slice(0, 80)}`);
    await sleepMs(wait); wait = Math.min(wait * 2, 60000);
  }
  return false;
}
const CH = 150, now = new Date().toISOString();
const rows = [];
for (let i = 0; i * CH < ids.length; i++) {
  const items = {};
  ids.slice(i * CH, (i + 1) * CH).forEach((id) => { items[id] = { ...cache[id], srv: true }; });
  rows.push({ id: `board|cache|${i}`, payload: { items }, fetched_at: now });
}
for (const r of rows) {
  if (!(await upsertPatient(r))) { console.error('❌ 저장 실패 - 반쪽 결과를 확정하지 않고 끝냄(직전 완성본 유지):', r.id); process.exit(RETRYABLE); }
}
try { // 2026-12-23: 저장 직전에 지난 저장과 비교 - 행 수가 30% 넘게 줄면 이상 신호로 알림(저장은 막지 않음: 지난 입찰이 빠져서 줄 수도 있음)
  const { data: pm } = await supabase.from('leader_follower_cache').select('payload').eq('id', 'board|cache|meta').maybeSingle();
  const pc = pm && pm.payload && pm.payload.count;
  if (pc > 0) { const chg = Math.round((ids.length / pc - 1) * 100); console.log(`📊 지난 저장 대비 행 수 ${pc} → ${ids.length}건(${chg >= 0 ? '+' : ''}${chg}%)`); if (ids.length < pc * 0.7) console.log(`::warning::저장 행 수가 지난 저장보다 ${-chg}% 줄었어요(${pc} → ${ids.length}) - 수집 누락인지 확인이 필요해요`); }
  if (ids.length < 500) console.log(`::warning::저장 행 수가 ${ids.length}건으로 너무 적어요 - 물건 목록을 못 받았을 수 있어요`);
} catch (e) { console.log('지난 저장 비교를 건너뜀: ' + (e.message || e)); }
if (!(await upsertPatient({ id: 'board|cache|meta', payload: { n: rows.length, count: ids.length, at: Date.now(), goN, goChunks: Math.max(1, Math.ceil(goN / CH)) }, fetched_at: now }))) { console.error('❌ 저장 확인용 meta 저장 실패 - 이번 결과를 확정하지 못함'); process.exit(RETRYABLE); }
console.log(`✅ 올림: ${rows.length}묶음 / ${ids.length}건`);
// 서버 캐시 미리 데우기(2026-10-21): 앱이 쓰는 주소(v=저장 시각)로 한 번씩 받아 두면 첫 사용자도 빠름
try {
  const { data: mt } = await supabase.from('leader_follower_cache').select('payload').eq('id', 'board|cache|meta').maybeSingle();
  const at = mt && mt.payload && mt.payload.at;
  if (at) {
    let okN = 0;
    for (let i = 0; i < rows.length; i += 8) {
      await Promise.all(Array.from({ length: Math.min(8, rows.length - i) }, (_, k) => fetch(`${SITE}/api/data-coverage?mode=boardCacheChunk&i=${i + k}&v=${at}`).then((r) => { if (r.ok) okN++; return r.arrayBuffer(); }).catch(() => {})));
    }
    console.log(`캐시 데우기 ${okN}/${rows.length}`);
  }
} catch (e) { console.log('캐시 데우기 실패(무시):', String(e).slice(0, 120)); }
/* 2026-12-02: 빌라 저장본이 반쪽(생활권 52건·판정 372건)으로 올라가 목록이 비던 사고 → 생활권(liq)·판정(ev)이 예상매도가(ve)의 90% 미만이면 올리지 않고 이전 저장본을 그대로 둠 */
const villaVeN = villa ? Object.keys(villa.ve || {}).length : 0, villaLiqN = villa ? Object.keys(villa.liq || {}).length : 0, villaEvN = villa && villa.ev ? Object.keys(villa.ev).length : 0;
const villaFull = villaVeN >= 50 && villaLiqN >= 0.9 * villaVeN && villaEvN >= 0.9 * villaVeN;
if (villaVeN >= 50 && !villaFull) console.log(`⚠️ 빌라 계산이 덜 끝나 올리지 않음(예상매도가 ${villaVeN} · 생활권 ${villaLiqN} · 판정 ${villaEvN}) - 이전 저장본 유지`);
if (villa && villaFull) {
  const vids = Object.keys(villa.ve), VC = 100, vrows = [];
  for (let i = 0; i * VC < vids.length; i++) {
    const part = { ve: {}, liq: {}, hs: {}, ev: {}, rc: {} };
    vids.slice(i * VC, (i + 1) * VC).forEach((id) => { part.ve[id] = villa.ve[id]; if (villa.liq[id]) part.liq[id] = villa.liq[id]; if (villa.hs[id]) part.hs[id] = villa.hs[id]; if (villa.ev && villa.ev[id]) part.ev[id] = villa.ev[id]; if (villa.rc && villa.rc[id]) part.rc[id] = villa.rc[id]; });
    vrows.push({ id: `board|villa|${i}`, payload: part, fetched_at: now });
  }
  for (const r of vrows) {
    if (!(await upsertPatient(r, '빌라 ' + r.id))) { console.error('❌ 빌라 저장 실패 - 반쪽 결과를 확정하지 않고 끝냄(직전 완성본 유지):', r.id); process.exit(RETRYABLE); }
  }
  if (!(await upsertPatient({ id: 'board|villa|meta', payload: { n: vrows.length, count: vids.length, at: Date.now() }, fetched_at: now }))) { console.error('❌ 빌라 meta 저장 실패'); process.exit(RETRYABLE); }
  console.log(`✅ 빌라 올림: ${vrows.length}묶음 / ${vids.length}건 (생활권 ${Object.keys(villa.liq).length}, 대장 ${Object.keys(villa.hs).length})`);
} else console.log('빌라 계산이 너무 적어 올리지 않음');

// ── 가격 그래프 점 올리기: 물건 번호 해시로 40묶음(앱이 같은 식으로 묶음을 고름)
try {
  if (charts && Object.keys(charts).length >= 100) {
    const NCH = 40, hashOf = (id) => { let h = 0; for (const ch of String(id)) h = (h * 31 + ch.charCodeAt(0)) >>> 0; return h % NCH; };
    const parts = Array.from({ length: NCH }, () => ({ items: {} }));
    Object.keys(charts).forEach((id) => { parts[hashOf(id)].items[id] = charts[id]; });
    for (let i = 0; i < NCH; i++) {
      if (!(await upsertPatient({ id: `board|chart|${i}`, payload: parts[i], fetched_at: now }))) throw new Error('그래프 점 저장 실패 ' + i);
    }
    const cat = Date.now();
    if (!(await upsertPatient({ id: 'board|chart|meta', payload: { n: NCH, count: Object.keys(charts).length, at: cat }, fetched_at: now }))) throw new Error('그래프 점 meta 저장 실패');
    console.log(`✅ 가격 그래프 점 올림: ${NCH}묶음 / ${Object.keys(charts).length}건`);
    let okN = 0;   // 서버 캐시 미리 데우기
    for (let i = 0; i < NCH; i += 8) await Promise.all(Array.from({ length: Math.min(8, NCH - i) }, (_, k) => fetch(`${SITE}/api/data-coverage?mode=boardCacheChunk&kind=chart&i=${i + k}&v=${cat}`).then((r) => { if (r.ok) okN++; return r.arrayBuffer(); }).catch(() => {})));
    console.log(`그래프 점 캐시 데우기 ${okN}/${NCH}`);
  } else console.log('가격 그래프 점이 너무 적어 올리지 않음');
} catch (e) { FAILS.push('가격 그래프 점 올리기 실패:'); console.log('❌ 가격 그래프 점 올리기 실패:', String(e).slice(0, 200)); }

// ── 단지 안 잘 거래되는 평형 요약 올리기(2026-11-21): 입찰후보 목록 간단 표기용 - 한 줄(board|band|0)
try {
  if (Object.keys(band).length >= 100) {
    if (!(await upsertPatient({ id: 'board|band|0', payload: { items: band, at: Date.now() }, fetched_at: now }))) throw new Error('평형 활발도 저장 실패');
    console.log(`✅ 평형 활발도 올림: ${Object.keys(band).length}건`); console.log('평형 활발도 사유별 건수:', JSON.stringify(bandWhy));
  } else console.log('평형 활발도 계산이 너무 적어 올리지 않음');
} catch (e) { FAILS.push('평형 활발도 올리기 실패:'); console.log('❌ 평형 활발도 올리기 실패:', String(e).slice(0, 200)); }

// ── 추천 TOP 10 올리기: 한 줄(board|top10|0)
try {
  if (top10 && (top10.apt.length || top10.villa.length)) {
    if (!(await upsertPatient({ id: 'board|top10|0', payload: { ...top10, ...(mine ? { mine } : {}), at: Date.now() }, fetched_at: now }))) throw new Error('TOP 10 저장 실패');
    console.log(`✅ TOP 10 올림: 아파트 ${top10.apt.length} · 빌라 ${top10.villa.length}`);
  } else console.log('TOP 10 결과가 없어 올리지 않음');
} catch (e) { FAILS.push('TOP 10 올리기 실패:'); console.log('❌ TOP 10 올리기 실패:', String(e).slice(0, 200)); }

// ── 10년 그래프 미리 계산본 올리기(단지 키 해시로 40묶음)
try {
  if (hist && Object.keys(hist).length >= 100) {
    const NCH = 40, hashOf = (id) => { let h = 0; for (const ch of String(id)) h = (h * 31 + ch.charCodeAt(0)) >>> 0; return h % NCH; };
    const parts = Array.from({ length: NCH }, () => ({ items: {} }));
    Object.keys(hist).forEach((k) => { parts[hashOf(k)].items[k] = hist[k]; });
    for (let i = 0; i < NCH; i++) {
      if (!(await upsertPatient({ id: `board|hist|${i}`, payload: parts[i], fetched_at: now }))) throw new Error('10년 그래프 저장 실패 ' + i);
    }
    const hat = Date.now();
    if (!(await upsertPatient({ id: 'board|hist|meta', payload: { n: NCH, count: Object.keys(hist).length, at: hat }, fetched_at: now }))) throw new Error('10년 그래프 meta 저장 실패');
    console.log(`✅ 10년 그래프 올림: ${NCH}묶음 / ${Object.keys(hist).length}개 단지`);
    let okN = 0;
    for (let i = 0; i < NCH; i += 8) await Promise.all(Array.from({ length: Math.min(8, NCH - i) }, (_, k) => fetch(`${SITE}/api/data-coverage?mode=boardCacheChunk&kind=hist&i=${i + k}&v=${hat}`).then((r) => { if (r.ok) okN++; return r.arrayBuffer(); }).catch(() => {})));
    console.log(`10년 그래프 캐시 데우기 ${okN}/${NCH}`);
  } else console.log('10년 그래프 미리 계산이 너무 적어 올리지 않음');
} catch (e) { FAILS.push('10년 그래프 올리기 실패:'); console.log('❌ 10년 그래프 올리기 실패:', String(e).slice(0, 200)); }

// 지난주 첫 계산(base)과 이번 주 첫 계산(week)을 관리. 주 = 한국 시간 월요일 날짜
function rollSnapshots(base, week, cur) {
  const mondayKst = (iso) => { const d = new Date(new Date(iso).getTime() + 21 * 3600000);   // 2026-12-22: 계산이 일요일 15시(KST)에 시작해 일요일 밤에 끝나므로 '일요일 낮 12시 이후'는 다음 주로 셈(+9h+12h)
    d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7)); return d.toISOString().slice(0, 10); };
  const now = mondayKst(cur.at);
  const prev = week || (base ? { week: mondayKst(base.at), at: base.at, items: base.items } : null); // 첫 전환: 예전 기준을 지난 저장본으로 봄
  if (prev && prev.week === now) return { base, week: prev, weekChanged: false };
  return { base: prev ? { at: prev.at, items: prev.items } : base, week: { week: now, at: cur.at, items: cur.items }, weekChanged: true };
}

// ── 이번 주 변동(2026-10-12): 지난 기준 저장본(board|snap|base)과 비교해 board|diff|latest에 저장.
//    2026-12-08: 기준 = 지난주 첫 계산(월요일 새벽). 이번 주 첫 계산은 board|snap|week에 두었다가 다음 주 첫 계산 때 기준으로 올림(주중에 다시 돌려도 지난 월요일과 비교) ──
try {
  if (!QUICK && summary && Object.keys(summary).length >= 100) {
    const nowIso = new Date().toISOString();
    const load = async (id) => { const { data, error } = await supabase.from('leader_follower_cache').select('payload').eq('id', id).maybeSingle(); if (error) throw error; return data && data.payload && data.payload.items ? data.payload : null; };
    const save = async (id, payload) => { const { error } = await supabase.from('leader_follower_cache').upsert({ id, payload, fetched_at: nowIso }, { onConflict: 'id' }); if (error) throw error; };
    const oldBase = await load('board|snap|base');
    const r = rollSnapshots(oldBase, await load('board|snap|week'), { at: nowIso, items: summary });
    if (r.base && r.base !== oldBase) await save('board|snap|base', r.base);
    if (r.weekChanged) { await save('board|snap|week', r.week); console.log(`이번 주(${r.week.week}) 첫 계산 저장: ${Object.keys(summary).length}건`); }
    const base = r.base;
    if (base) {
      const A = base.items, B = summary, today = new Date().toISOString().slice(0, 10).replace(/-/g, '');
      const rec = (x) => ({ id: null, t: x[0], caseNo: x[1], name: x[2], region: x[3], minBid: x[4], bidDate: x[5] });
      const goIn = [], goOut = [], recChg = [], estChg = [], added = [];
      let removed = 0, same = 0;
      Object.keys(B).forEach((id) => {
        const n = B[id], o = A[id];
        if (!o) { if (!n[5] || n[5].replace(/-/g, '') >= today) added.push({ ...rec(n), est: n[6], rec: n[7], go: n[8] }); return; }
        const base0 = rec(n); let moved = false;
        if (o[8] !== n[8]) { (n[8] ? goIn : goOut).push({ ...base0, rec: n[7], recOld: o[7], why: n[11], whyOld: o[11], p: n[9] }); moved = true; }
        if (o[7] && n[7] && Math.abs(n[7] - o[7]) / o[7] >= 0.03 && Math.abs(n[7] - o[7]) >= 100) { recChg.push({ ...base0, rec: n[7], recOld: o[7], go: n[8] }); moved = true; }
        if (o[6] && n[6] && Math.abs(n[6] - o[6]) / o[6] >= 0.03) { estChg.push({ ...base0, est: n[6], estOld: o[6], rec: n[7], recOld: o[7] }); moved = true; }
        if (!moved) same++;
      });
      Object.keys(A).forEach((id) => { if (!B[id]) removed++; });
      const byAbs = (k, ko) => (x, y) => Math.abs(y[k] - y[ko]) - Math.abs(x[k] - x[ko]);
      recChg.sort(byAbs('rec', 'recOld')); estChg.sort(byAbs('est', 'estOld'));
      const diff = { at: nowIso, baseAt: base.at, counts: { now: Object.keys(B).length, base: Object.keys(A).length, same, added: added.length, removed, goIn: goIn.length, goOut: goOut.length, recChg: recChg.length, estChg: estChg.length },
        goIn: goIn.slice(0, 100), goOut: goOut.slice(0, 100), recChg: recChg.slice(0, 120), estChg: estChg.slice(0, 80), added: added.slice(0, 80) };
      await supabase.from('leader_follower_cache').upsert({ id: 'board|diff|latest', payload: diff, fetched_at: nowIso }, { onConflict: 'id' });
      console.log(`✅ 변동 저장: 임장 후보 신규 ${goIn.length}·제외 ${goOut.length}, 추천가 변동 ${recChg.length}, 예상매도가 변동 ${estChg.length}, 새 물건 ${added.length}, 사라진 ${removed}`);
    } else console.log('변동 비교 기준이 아직 없어요 - 다음 주 첫 계산부터 비교');
  } else console.log('변동 요약이 너무 적어 비교 건너뜀');
} catch (e) { FAILS.push('변동 비교 실패:'); console.log('변동 비교 실패:', String(e).slice(0, 200)); }
