/* 관심물건(즐겨찾기) 주간 추적 - 2026-12-18 사용자 요청: "매주 관심물건 결과를 알림사항에 별도 페이지로, 1주일간 확인된 관심물건의 추적결과"
   매주 월요일 새벽 파이프라인(맨 끝)에서 한 번 계산해 Supabase(leader_follower_cache)에 저장 → 앱은 저장된 결과를 보여 줄 뿐(앱이 직접 계산하지 않음).
   내용: 지난 7일(어제까지)에 결과가 확인된 즐겨찾기 물건의 '입찰 전 앱 예측 vs 실제 낙찰', 같은 기간 앱 전체 성적, 누적, 결과 미확인·앞으로 입찰 물건.
   저장 위치: 'signal|__fav_weekly__'(최신) · 'signal|__fav_weekly__|YYYYMMDD'(그 주) · 'signal|__fav_weekly_hist__'(주별 요약 목록)
   사용: node scripts/favorites-weekly.mjs   (환경: SUPABASE_URL·SUPABASE_SERVICE_ROLE_KEY, SITE_URL, DRY=1이면 저장 안 하고 결과만 출력, TODAY=YYYY-MM-DD 시험용) */
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { collect, med } from './lib/favorites-core.mjs';

const SITE = process.env.SITE_URL || 'https://1234auction.vercel.app';
const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'public');
const DRY = process.env.DRY === '1';
const { today: realToday, rows, pop, popStat, first, netInfo } = await collect(SITE, ROOT);
const today = process.env.TODAY || realToday;
const addDays = (d, n) => new Date(Date.parse(d + 'T00:00:00Z') + n * 864e5).toISOString().slice(0, 10);
const from = addDays(today, -7), to = addDays(today, -1);
const inWin = (d) => { d = String(d || '').slice(0, 10); return d >= from && d <= to; };

const done = rows.filter((r) => r.o && r.o.final);
const stat = (list) => {
  const dn = list.filter((r) => r.errWin != null), rc = list.filter((r) => r.wouldWin != null), nets = list.map((r) => (netInfo[r.x.id] || {}).atFinal).filter((v) => v != null);
  const rnd = (v, k = 1000) => (v == null ? null : Math.round(v * k) / k);
  return {
    n: list.length, nPred: dn.length,
    bias: rnd(med(dn.map((r) => r.errWin))), mae: rnd(med(dn.map((r) => Math.abs(r.errWin)))), within10: dn.length ? rnd(dn.filter((r) => Math.abs(r.errWin) <= 0.1).length / dn.length) : null,
    recKnown: rc.length, recWon: rc.filter((r) => r.wouldWin).length, probAvg: rc.length ? rnd(rc.reduce((s, r) => s + (r.sn.prob || 0), 0) / rc.length) : null, vsRec: rnd(med(rc.map((r) => r.vsRec)), 100),
    netN: nets.length, netPos: nets.filter((v) => v > 0).length, netMed: nets.length ? Math.round(med(nets)) : null,
  };
};
const popS = (a) => { const s = popStat(a); const rnd = (v, k = 1000) => (v == null ? null : Math.round(v * k) / k); return { n: s.n, bias: rnd(s.bias), mae: rnd(s.mae), within10: rnd(s.w10), wonRate: rnd(s.won), probAvg: rnd(s.prob), vsRec: rnd(s.vsRec, 100) }; };

const wk = done.filter((r) => inWin(r.o.date));
const item = (r) => { const s = r.sn || {}, n = netInfo[r.x.id] || {}; return {
  id: r.x.id, caseNo: r.x.caseNo, name: r.name, type: r.type, bidDate: r.x.bidDate, saleDate: r.o.date, minBid: s.minBid || null, win: s.win || null, recBid: s.recBid || null, prob: s.prob != null ? s.prob : null, snapAt: s.at || null,
  final: Math.round(r.o.final), errWin: r.errWin != null ? Math.round(r.errWin * 1000) / 1000 : null, vsRec: r.vsRec != null ? Math.round(r.vsRec * 100) / 100 : null, wouldWin: r.wouldWin, net: n.atFinal != null ? Math.round(n.atFinal) : null, resale: r.o.resale ? { date: r.o.resale.date, amount: r.o.resale.amount } : null, mine: parseInt(r.x.myBid) > 0 ? parseInt(r.x.myBid) : null }; };
const payload = {
  generatedAt: new Date().toISOString(), today, windowFrom: from, windowTo: to, favCount: rows.length,
  week: { stat: stat(wk), items: wk.sort((a, b) => String(a.o.date).localeCompare(String(b.o.date))).map(item) },
  appWeek: { apt: popS(pop.apt.filter((v) => inWin(v.date))), villa: popS(pop.villa.filter((v) => inWin(v.date))) },
  cumulative: { since: first, mine: stat(done), app: { apt: popS(pop.apt), villa: popS(pop.villa) } },
  pending: rows.filter((r) => r.past && !(r.o && r.o.final)).map((r) => ({ caseNo: r.x.caseNo, name: r.name, bidDate: r.x.bidDate, minBid: (r.sn || {}).minBid || null, recBid: (r.sn || {}).recBid || null, state: r.o ? r.o.kind : null })),
  upcoming: rows.filter((r) => !r.past).map((r) => { const s = r.sn || {}; return { caseNo: r.x.caseNo, name: r.name, bidDate: r.x.bidDate, minBid: s.minBid || null, win: s.win || null, recBid: s.recBid || null, prob: s.prob != null ? s.prob : null, net: s.net != null ? s.net : null, sale: s.sale || null }; }),
};
console.log(`관심물건 주간 추적 ${from}~${to}: 즐겨찾기 ${rows.length}건 · 이번 주 확인 ${wk.length}건 · 결과 미확인 ${payload.pending.length}건 · 입찰 예정 ${payload.upcoming.length}건`);
if (process.env.OUT_JSON) (await import('node:fs')).writeFileSync(process.env.OUT_JSON, JSON.stringify(payload));   // 시험용: 결과를 파일로
if (DRY) { console.log(JSON.stringify(payload).slice(0, 600)); process.exit(0); }

const { createClient } = await import('@supabase/supabase-js'); const ws = (await import('ws')).default;
const sb = createClient(process.env.SUPABASE_URL?.trim(), process.env.SUPABASE_SERVICE_ROLE_KEY?.trim(), { auth: { persistSession: false }, realtime: { transport: ws } });
const now = new Date().toISOString(), weekKey = to.replace(/-/g, '');
const save = async (id, pl) => { for (let a = 0; a < 4; a++) { const { error } = await sb.from('leader_follower_cache').upsert({ id, payload: pl, fetched_at: now }, { onConflict: 'id' }); if (!error) return; await new Promise((r) => setTimeout(r, 3000 * (a + 1))); } throw new Error('저장 실패 ' + id); };
await save('signal|__fav_weekly__', payload); await save('signal|__fav_weekly__|' + weekKey, payload);
const { data: h } = await sb.from('leader_follower_cache').select('payload').eq('id', 'signal|__fav_weekly_hist__').maybeSingle();
const items = ((h && h.payload && h.payload.items) || []).filter((x) => x.week !== weekKey);
const w = payload.week.stat; items.push({ week: weekKey, windowFrom: from, windowTo: to, n: w.n, bias: w.bias, mae: w.mae, within10: w.within10, recWon: w.recWon, recKnown: w.recKnown, netMed: w.netMed, netPos: w.netPos, netN: w.netN, generatedAt: payload.generatedAt });
items.sort((a, b) => (a.week < b.week ? 1 : -1)); await save('signal|__fav_weekly_hist__', { items: items.slice(0, 60) });
console.log('저장 완료:', weekKey);
