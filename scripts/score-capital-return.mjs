/* 자본 대비 수익·손실 채점표(2026-12-27, 사용자 목표: 가장 적은 돈으로 가장 많은 수익 + 잃지 않는 투자).
   입력: apt-case-rows가 만든 rows.json들이 든 폴더(하위 폴더까지 찾음). 사용: node scripts/score-capital-return.mjs <폴더> [채점 시작 낙찰일, 기본 2025-10-30]
   방법: 같은 사건을 입찰 35일 전 자료로 앱이 계산한 값(추천가 rec·예상순익 ex.rec.net·후보 go)과, 낙찰 뒤 6개월 같은 단지·평형 실거래 중위값(정답 매도가)으로 매도했을 때의 순익·필요 현금(ex.recR)을 비교.
   추천가가 실제 낙찰가 이상이면 낙찰로 보고(입찰가를 그대로 내므로 추천가로 산 것), 낙찰 못 하면 돈이 안 묶이므로 제외. 측정 전용 - 앱 값·저장 데이터를 바꾸지 않음. */
import fs from 'fs'; import path from 'path';
const dir = process.argv[2] || 'aptrows', FROM = process.argv[3] || '2025-10-30';
const files = []; (function walk(d) { for (const f of fs.readdirSync(d, { withFileTypes: true })) { const q = path.join(d, f.name); if (f.isDirectory()) walk(q); else if (f.name === 'rows.json') files.push(q); } })(dir);
const rows = files.flatMap((f) => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { return []; } }).filter((r) => !r.err && r.saleDate >= FROM);
const seg = (l) => (String(l).startsWith('11') ? '서울' : (/^(41|28)/.test(String(l)) ? '경기·인천' : '지방'));
const med = (a) => { const b = a.slice().sort((x, y) => x - y), n = b.length; return n ? (n % 2 ? b[(n - 1) / 2] : (b[n / 2 - 1] + b[n / 2]) / 2) : null; };
const pct = (a, p) => { const b = a.slice().sort((x, y) => x - y); return b.length ? b[Math.min(b.length - 1, Math.floor(p * b.length))] : null; };
const f1 = (v) => (v == null ? '-' : (Math.round(v * 10) / 10));
console.log(`합친 사례 ${rows.length}건(낙찰일 ${FROM} 이후, 파일 ${files.length}개)`);

// 후보 사례 = 앱이 계산했고 추천가·정답 매도가·필요 현금이 모두 있는 것
const base = rows.filter((r) => r.rec > 0 && r.act > 0 && r.ex && r.ex.rec && r.ex.recR && r.ex.recR.cash > 0 && r.ex.rec.net != null);
const stat = (R) => {
  const won = R.filter((r) => r.rec >= r.act);
  const ret = won.map((r) => r.ex.recR.net / r.ex.recR.cash), net = won.map((r) => r.ex.recR.net), cash = won.map((r) => r.ex.recR.cash);
  const ann = won.map((r) => (r.ex.recR.net / r.ex.recR.cash) * 12 / (r.ex.hold || 3));
  const g = ret.filter((x) => x > -0.99).map((x) => Math.log(1 + x));
  const sum = (a) => a.reduce((s, x) => s + x, 0);
  return { 대상: R.length, 낙찰: won.length, 낙찰률: R.length ? Math.round(100 * won.length / R.length) : null,
    손해율: won.length ? +(100 * net.filter((x) => x < 0).length / won.length).toFixed(1) : null,
    평균수익률: won.length ? +(100 * sum(ret) / won.length).toFixed(1) : null, 중앙수익률: won.length ? +(100 * med(ret)).toFixed(1) : null,
    연환산중앙: won.length ? +(100 * med(ann)).toFixed(0) : null,
    총순익_총현금: won.length ? +(100 * sum(net) / sum(cash)).toFixed(1) : null,
    중앙현금: won.length ? Math.round(med(cash)) : null, 중앙순익: won.length ? Math.round(med(net)) : null,
    하위5퍼센트손익: won.length >= 20 ? Math.round(pct(net, 0.05)) : null, 최악손익: won.length ? Math.round(Math.min(...net)) : null,
    기하성장률_건당: g.length ? +(100 * sum(g) / g.length).toFixed(2) : null };
};
const out = {};
for (const g of ['전체', '서울', '경기·인천', '지방']) {
  const G = base.filter((r) => g === '전체' || seg(r.lawd) === g);
  out[g] = {};
  for (const [lab, f] of [['앱 후보(go)', (r) => r.go], ['후보 아닌 것', (r) => !r.go], ['전체', () => true]]) out[g][lab] = stat(G.filter(f));
  // 목표 순익 문턱(만원) 시험: 앱이 입찰 전에 예상한 순익(추천가 기준)이 문턱 이상인 사건만 입찰했다면
  out[g]['문턱별(예상순익 이상만)'] = [0, 500, 1000, 1500, 2000, 3000].map((m) => Object.assign({ 문턱만원: m }, stat(G.filter((r) => r.ex.rec.net >= m))));
  out[g]['문턱별+후보만'] = [0, 500, 1000, 1500, 2000, 3000].map((m) => Object.assign({ 문턱만원: m }, stat(G.filter((r) => r.go && r.ex.rec.net >= m))));
}
// 건당 손실 한도 읽는 표: 손해 난 사건의 손실액 분포(만원) - 사용자가 자기 자본에 맞는 칸을 고르도록
const lossOf = (R) => R.filter((r) => r.rec >= r.act).map((r) => r.ex.recR.net).filter((x) => x < 0).map((x) => -x);
out.손실액분포_후보 = { n: lossOf(base.filter((r) => r.go)).length, p50: Math.round(med(lossOf(base.filter((r) => r.go))) || 0), p90: Math.round(pct(lossOf(base.filter((r) => r.go)), 0.9) || 0), 최대: Math.round(Math.max(0, ...lossOf(base.filter((r) => r.go)))) };

// ── 한 건에 자기 돈의 몇 %를 넣고(f), 한 건에서 최대 몇 %까지 잃을 수 있는가 (2026-12-27)
// 앱 후보(go)로 추천가에 샀을 때의 건별 수익률(순익÷필요 현금)을 그대로 되풀이 뽑아(부트스트랩 2,000번) 한 번에 자기 돈의 f를 넣는 경우를 비교.
// 기하성장률 = 건당 평균 log(1+f×수익률) → 이를 가장 크게 하는 f가 장기 성장 최대(켈리). 잃지 않기 지표 = 10건 연속 진행 중 자기 돈이 70% 아래로 내려간 적이 있는 비율, 10건 뒤 원금 미만 비율.
// 건당 최대 손실(자기 돈 대비) = f × 그 사건의 손실률. 사용자는 허용 가능한 칸을 고름 - 이 도구는 숫자를 추천하지 않음.
const rng = (() => { let x = 123456789; return () => { x ^= x << 13; x ^= x >>> 17; x ^= x << 5; return ((x >>> 0) % 1e9) / 1e9; }; })();
const fTable = (R) => {
  const rets = R.filter((r) => r.go && r.rec >= r.act).map((r) => r.ex.recR.net / r.ex.recR.cash).filter((x) => isFinite(x));
  if (rets.length < 30) return { 표본: rets.length, 비고: '표본 30건 미만이라 계산하지 않음' };
  const worst = Math.min(...rets), p5 = pct(rets, 0.05), lossN = rets.filter((x) => x < 0).length;
  const rows2 = [];
  for (const f of [0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.7, 1.0]) {
    const g = rets.reduce((s, x) => s + Math.log(Math.max(1e-6, 1 + f * x)), 0) / rets.length;
    let dd = 0, below = 0; const fin = [];
    for (let t = 0; t < 2000; t++) { let c = 1, min = 1; for (let i = 0; i < 10; i++) { c *= 1 + f * rets[Math.floor(rng() * rets.length)]; if (c < min) min = c; } if (min < 0.7) dd++; if (c < 1) below++; fin.push(c); }
    rows2.push({ 한건투입비율: f, 건당기하성장률: +(100 * g).toFixed(2), 최악건손실_자기돈대비: +(100 * f * worst).toFixed(1), 하위5퍼센트건손실_자기돈대비: +(100 * f * Math.min(0, p5)).toFixed(1), '10건중_70%아래_경험비율': +(100 * dd / 2000).toFixed(1), '10건뒤_원금미만비율': +(100 * below / 2000).toFixed(1), '10건뒤_중앙배수': +med(fin).toFixed(2) });
  }
  const best = rows2.reduce((b, x) => (x.건당기하성장률 > b.건당기하성장률 ? x : b), rows2[0]);
  return { 표본: rets.length, 손해건수: lossN, 최악손실률: +(100 * worst).toFixed(1), 성장최대_투입비율: best.한건투입비율, 표: rows2 };
};
out.투입비율표 = {}; for (const g of ['전체', '서울', '경기·인천', '지방']) out.투입비율표[g] = fTable(base.filter((r) => g === '전체' || seg(r.lawd) === g));
console.log(JSON.stringify(out, null, 1));
fs.writeFileSync('capital-return-score.json', JSON.stringify(out));
