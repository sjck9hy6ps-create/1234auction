/* 아파트 낙찰사례를 과거 시점으로 되돌려 앱 계산(종합 평가 보정 포함)을 다시 돌리는 도구(2026-11-07): window.__vc.
   사례마다 낙찰일 35일 전(주 단위로 묶음) 자료로 computeBidBoardRow를 돌려 보정 전/후 예상매도가와 예상 낙찰가용 시세(wbBase)를 돌려줌. 이 값으로 낙찰가 모델을 다시 학습·채점. */
(function () {
  const RD = Date;
  // 2026-11-27: 시도 표기 통일(경상북→경북 등) - 예전 사례 주소('경북 포항시')와 지금 물건 주소('경상북도 포항시')가 다른 묶음이 돼 지역코드를 못 찾던 문제(측정 도구만, 앱 계산 불변)
  const SIDO_N = { '경상북': '경북', '경상남': '경남', '충청북': '충북', '충청남': '충남', '전라북': '전북', '전라남': '전남' };
  const GJ_GU = /^(동구|서구|남구|북구|광산구)$/;
  const labelOf = (addr) => { const L = bidBoardRegionLabel(addr), i = L.indexOf(' '); let sd = i < 0 ? L : L.slice(0, i); const rest = i < 0 ? '' : L.slice(i + 1); sd = SIDO_N[sd] || sd; if (sd === '전남광주') sd = GJ_GU.test(rest) ? '광주' : '전남'; return sd + (rest ? ' ' + rest : ''); };
  window.__vc = {
    RD,
    // 사례 → 지역코드: 같은 시도·시군구 표기를 가진 경매물건 중 가장 가까운 것의 코드(사례에는 법정동코드가 없음)
    assign(cases) {
      const by = {};
      auctionList.forEach((a) => { if (a.propType === 'apt' && a.lat && a.lon && a.bCode) (by[labelOf(a.addr)] = by[labelOf(a.addr)] || []).push({ lat: a.lat, lon: a.lon, l: String(a.bCode).slice(0, 5) }); });
      // 좌표 없는 사례는 주소만으로 지역코드를 정함(2026-11-08): ①시군구 표기가 한 코드뿐이면 그 코드 ②아니면 시군구+구까지 쓴 표기 ③그래도 갈리면 법정동명
      const chain = (addr) => { const t = String(addr || '').trim().split(/\s+/); let k = labelOf(addr); for (let i = 2; i < t.length && /[시군구]$/.test(t[i]); i++) k += ' ' + t[i]; return k; };
      const mk = (fn) => { const m = {}; auctionList.forEach((a) => { if (a.propType === 'apt' && a.bCode) { const k = fn(a); (m[k] = m[k] || new Set()).add(String(a.bCode).slice(0, 5)); } }); return m; };
      const u1 = mk((a) => labelOf(a.addr)), u2 = mk((a) => chain(a.addr)), u3 = mk((a) => chain(a.addr) + '|' + (a.dong || ''));
      const pick = (m, k) => { const u = m[k]; return u && u.size === 1 ? [...u][0] : null; };
      // ④ 좌표 있는 사례가 같은 시군구+법정동에서 하나의 코드로만 연결되면 그 코드(경매물건이 없는 동 보완)
      const u4 = {};
      cases.forEach((c) => { if (c.lat && c.lon && c.dong) { const L = by[labelOf(c.addrJibun)]; if (!L) return; let best = null, bd = 1e9; for (const p of L) { const d = (p.lat - c.lat) ** 2 + (p.lon - c.lon) ** 2; if (d < bd) { bd = d; best = p.l; } } if (best) { const k = chain(c.addrJibun) + '|' + c.dong; (u4[k] = u4[k] || new Set()).add(best); } } });
      const out = {};
      cases.forEach((c) => {
        if (!c.lat || !c.lon) { const l = pick(u1, labelOf(c.addrJibun)) || pick(u2, chain(c.addrJibun)) || pick(u3, chain(c.addrJibun) + '|' + (c.dong || '')) || pick(u4, chain(c.addrJibun) + '|' + (c.dong || '')); if (l) (out[l] = out[l] || []).push(c.id); return; }
        const L = by[labelOf(c.addrJibun)]; if (!L) return;
        let best = null, bd = 1e9; for (const p of L) { const d = (p.lat - c.lat) ** 2 + (p.lon - c.lon) ** 2; if (d < bd) { bd = d; best = p.l; } }
        if (best) (out[best] = out[best] || []).push(c.id);
      });
      return out;
    },
    async processCases(lawd, cases, daysBefore, opts) {
      const wasLoaded = !!dataCache[lawd];
      if (!wasLoaded) {
        // 2026-11-16: opts.years가 있으면 서버의 백테스트용 긴 조회(매매 최대 6년, 전세 최대 4년)로 받음 - 앱 화면용 조회는 최근 2년치만 줘서 2024년 이전 낙찰사례는 그 당시 3년 거래가 없었음
        let d;
        if (opts && opts.years) {
          const r = await fetch('/api/get-house?lawdCd=' + lawd + '&years=' + opts.years + '&rent=1');
          d = await r.json();
          if (d && Array.isArray(d.apt)) { d.apt.forEach((x) => { if (x.region === undefined) x.region = ''; if (x.source === undefined) x.source = 'db'; }); }
        } else d = await fetchHouseDataCached(lawd);
        if (!d || d.error || !Array.isArray(d.apt)) throw new Error('지역 자료를 못 받음 ' + lawd);
        await ingestRegionHouseData(d, '', lawd);
      }
      const origList = allAptList, region = origList.filter((ap) => ap.lawdCd === lawd && (ap.buildingType || 'apt') === 'apt'), rentFull = rentCacheByLawd[lawd];
      region.forEach((ap) => { if (!ap.__ot) ap.__ot = ap.trades; });
      // 2026-11-29: 좌표 없는 최근 낙찰사례 → 같은 지번 주소의 경매물건(입찰 전 목록에 있던 그 물건) 좌표를 씀
      try { const nk = (s) => { const m = String(s || '').replace(/\(.*?\)/g, ' ').match(/^(.*?\d+(?:-\d+)?)(?:\s|,|$)/); return m ? m[1].replace(/\s+/g, '') : ''; }; const am = {}; auctionList.forEach((a) => { if (a.lat && a.lon) { const k = nk(a.addr); if (k) am[k] = a; } }); cases.forEach((c) => { if (!(c.lat && c.lon)) { const a = am[nk(c.addrJibun)]; if (a) { c.lat = a.lat; c.lon = a.lon; } } }); console.log('좌표 보충', lawd, cases.filter((c) => c.lat && c.lon).length + '/' + cases.length); } catch (e) {}
      // 2026-11-29: 최근 올린 낙찰사례(2026-09~)는 좌표가 비어 '주소 못 찾음'으로 빠졌음 → 같은 번지 단지 좌표를 DB에서 미리 받아 둠(아래 coordCache 대체가 쓰게)
      try { if (cases.some((c) => !(c.lat && c.lon)) && typeof prefetchCoordsFromDB === 'function') await prefetchCoordsFromDB(region); } catch (e) {}
      const wk = (sale) => { const t = new RD(sale + 'T00:00:00+09:00').getTime() - daysBefore * 864e5; const d = new RD(t); d.setUTCHours(0, 0, 0, 0); const dow = (d.getUTCDay() + 6) % 7; return d.getTime() - dow * 864e5; };
      const groups = {}; cases.forEach((c) => { const k = wk(c.saleDate); (groups[k] = groups[k] || []).push(c); });
      const rows = [];
      for (const k of Object.keys(groups).sort()) {
        const C = +k;
        class FD extends RD { constructor(...a) { if (a.length === 0) super(C); else super(...a); } static now() { return C; } }
        try {
          window.Date = FD;
          const list = [];
          region.forEach((ap) => { const tr = ap.__ot.filter((t) => new RD(t.year, t.month - 1, t.day).getTime() < C); if (tr.length) list.push(Object.assign({}, ap, { trades: tr, latest: tr[0] })); });
          allAptList = list; buildAptMatchIndex();
          if (rentFull) rentCacheByLawd[lawd] = rentFull.filter((r) => { const ds = String(r.deal_date || ''); return ds.length < 8 || new RD(+ds.slice(0, 4), +ds.slice(4, 6) - 1, +ds.slice(6, 8)).getTime() < C; });
          auctionWonEstCache = {}; regionPpmIdxCache = {}; try { calcPriceGrades(); } catch (e) {}
          groups[k].forEach((c) => {
            const ap = list.find((x) => x.dong === c.dong && String(x.bunji) === String(c.bunji)), l = (ap && ap.latest) || {};
            // 2026-11-16: 낙찰사례에 좌표가 없으면 같은 지번 단지의 저장된 좌표를 씀(거래 자료에 지번이 있으면 위치를 알 수 있음)
            const LL = { lat: c.lat, lon: c.lon };
            if (!(LL.lat && LL.lon) && ap && ap.latest) { try { const o0 = region.find((x) => x.dong === c.dong && String(x.bunji) === String(c.bunji)), l0 = (o0 && o0.latest) || ap.latest, cc = coordCache[[l0.dong, l0.name, l0.bunji, l0.road_name, l0.main_num, l0.sub_num].join('|').toLowerCase()]; if (cc && cc.lat && cc.lon) { LL.lat = cc.lat; LL.lon = cc.lon; } } catch (e) {} }
            const a2 = { id: 'asofc_' + c.id, propType: 'apt', addr: c.addrJibun, dong: c.dong, bunji: c.bunji, name: (ap && ap.name) || c.buildingName || '', pyung: c.areaM2 / 3.305785, floor: c.floor, lat: LL.lat, lon: LL.lon,
              bCode: lawd + '10100', bidDate: c.saleDate, minBid: String(Math.round((c.minBidPrice || 0) / 10000)), appraisal: String(Math.round((c.appraisalPrice || 0) / 10000)), buildYear: parseInt(l.build_year) || null };
            let row = null, err = null; try { row = computeBidBoardRow(a2); } catch (e) { err = String(e.message || e).slice(0, 80); }
            // 🎯 3개 가격 채점용(2026-11-08): 낙찰 뒤 6개월 같은 단지·평형(±3㎡) 시장 실거래 중위값(정답), 실제 낙찰가, 예상 낙찰가·추천가·낙찰 가능성
            let mkt = null, mktN = 0;
            try {
              const s0 = new RD(c.saleDate + 'T00:00:00+09:00').getTime(), s1 = s0 + 183 * 864e5;
              const ap0 = (region.find((x) => x.latest && x.latest.dong === c.dong && String(x.latest.bunji) === String(c.bunji))) || null;   // 단지 객체엔 동·번지가 latest 안에만 있음
              if (ap0) { const am = (ap0.__ot || []).filter((t) => Math.abs((+t.area || 0) - c.areaM2) <= 3 && !t.cancelled).map((t) => ({ ms: new RD(t.year, t.month - 1, t.day).getTime(), p: parseInt(String(t.amount).replace(/,/g, ''), 10) })).filter((t) => t.ms >= s0 && t.ms <= s1 && t.p > 0).map((t) => t.p).sort((x, y) => x - y); mktN = am.length; if (am.length) mkt = am.length % 2 ? am[(am.length - 1) / 2] : (am[am.length / 2 - 1] + am[am.length / 2]) / 2; }
            } catch (e) {}
            // 2026-12-05 측정 전용: 위 정답(mkt)에서 직거래를 뺀 값(mkt2) - 쏠림 보정 기준 점검용
            let mkt2 = null, mkt2N = 0;
            try {
              const t0 = new RD(c.saleDate + 'T00:00:00+09:00').getTime(), t1 = t0 + 183 * 864e5;
              const apx = (region.find((x) => x.latest && x.latest.dong === c.dong && String(x.latest.bunji) === String(c.bunji))) || null;
              if (apx) { const am = (apx.__ot || []).filter((t) => Math.abs((+t.area || 0) - c.areaM2) <= 3 && !t.cancelled && t.dealing_type !== '직거래').map((t) => ({ ms: new RD(t.year, t.month - 1, t.day).getTime(), p: parseInt(String(t.amount).replace(/,/g, ''), 10) })).filter((t) => t.ms >= t0 && t.ms <= t1 && t.p > 0).map((t) => t.p).sort((x, y) => x - y); mkt2N = am.length; if (am.length) mkt2 = am.length % 2 ? am[(am.length - 1) / 2] : (am[am.length / 2 - 1] + am[am.length / 2]) / 2; }
            } catch (e) {}
            // 🎯 쏠림 보정의 정답(2026-12-05 사용자 승인): 낙찰 뒤 6개월 같은 단지·평형 거래의 ㎡당 가격 중위값×사건 면적, 직거래·해제 제외 - 예상매도가와 같은 기준
            let mkt3 = null, mkt3N = 0;
            try {
              const u0 = new RD(c.saleDate + 'T00:00:00+09:00').getTime(), u1 = u0 + 183 * 864e5;
              const apy = (region.find((x) => x.latest && x.latest.dong === c.dong && String(x.latest.bunji) === String(c.bunji))) || null;
              if (apy) { const am = (apy.__ot || []).filter((t) => Math.abs((+t.area || 0) - c.areaM2) <= 3 && +t.area > 0 && !t.cancelled && t.dealing_type !== '직거래').map((t) => ({ ms: new RD(t.year, t.month - 1, t.day).getTime(), p: parseInt(String(t.amount).replace(/,/g, ''), 10) / +t.area })).filter((t) => t.ms >= u0 && t.ms <= u1 && t.p > 0).map((t) => t.p).sort((x, y) => x - y); mkt3N = am.length; if (am.length) mkt3 = Math.round((am.length % 2 ? am[(am.length - 1) / 2] : (am[am.length / 2 - 1] + am[am.length / 2]) / 2) * c.areaM2); }
            } catch (e) {}
            const vr = {}; try { if (row && typeof FLOW_VARIANT !== 'undefined') { ['old', 'cur+dn0', 'cur+dnh', 'cur+dn2'].forEach((v) => { FLOW_VARIANT = v; let r2 = null; try { r2 = computeBidBoardRow(a2); } catch (e) {} vr[v] = r2 ? { s: r2.sale, m: r2.margin, rec: r2.recBid, go: !!(r2.visit && r2.visit.go), vd: r2.verdict, fa: r2.saleFlow ? r2.saleFlow.adj : null } : null; }); FLOW_VARIANT = 'cur'; vr.cur = { s: row.sale, m: row.margin, rec: row.recBid, go: !!(row.visit && row.visit.go), vd: row.verdict, fa: row.saleFlow ? row.saleFlow.adj : null, lv: row.saleFlow ? row.saleFlow.level : null, rate: row.saleFlow ? row.saleFlow.rate : null, vol: row.saleFlow ? row.saleFlow.vol : null }; } } catch (e) { FLOW_VARIANT = 'cur'; }
            // 2026-12-05 보정 빼기 시험(측정 전용, ABLATE=1일 때만): 지역 쏠림 보정(saleCorr)·지역 가격 흐름(saleFlowFor)을 잠깐 끄고 같은 사건을 다시 계산한 뒤 바로 되돌림
            let abl = null;
            if (window.__ablate && row) {
              abl = {}; const f0 = window.saleFlowFor, c0 = winbidModel && winbidModel.saleCorr;
              // 2026-12-06 상향·하향 시험: down = 흐름 보정·3개월 예측이 올리는 방향이면 1로(내리는 것만 반영). 쏠림 보정은 시점별로 오프라인 계산하므로 nc=true 값이 '쏠림 빼기 전'
              const downF = function () { const r = f0.apply(this, arguments); if (!r) return r; const o = Object.assign({}, r, { adj: Math.min(1, r.adj) }); if (r.fc) o.fc = Object.assign({}, r.fc, { adj: Math.min(1, r.fc.adj) }); return o; };
              [['noCorr', true, false], ['noBoth', true, true], ['downBoth', true, 'down']].forEach(([k, nc, nf]) => {
                try {
                  if (nc && winbidModel) winbidModel.saleCorr = null;
                  if (nf === 'down') window.saleFlowFor = downF; else if (nf) window.saleFlowFor = () => null;
                  const r2 = computeBidBoardRow(a2), w2 = r2 && r2.winbid;
                  let net = null;
                  if (r2 && r2.recBid && r2.sale > 0) { const cl = bidCostLines(r2, { bid: r2.recBid, sale: r2.sale }); if (cl) { let sh = 0; try { const cc = winbidModel.riskTable['낙찰조건']; if (cc && cc.useShift) sh = condShiftFor(r2, r2.recBid / r2.sale) || 0; } catch (e) {} net = Math.round(cl.net + r2.sale * sh); } }
                  abl[k] = r2 ? { s: r2.sale, wbP: w2 ? w2.price : null, rec: r2.recBid, net, go: !!(r2.visit && r2.visit.go), fa: r2.saleFlow ? r2.saleFlow.adj : null, fca: r2.saleFlow && r2.saleFlow.fc ? r2.saleFlow.fc.adj : null, corr: r2.saleStack ? (r2.saleStack.corr || 0) : null } : null;
                } catch (e) { abl[k] = { err: String(e.message || e).slice(0, 60) }; }
                finally { window.saleFlowFor = f0; if (winbidModel) winbidModel.saleCorr = c0; }
              });
            }
            const w = row && row.winbid;
            // 2026-11-24 사건별 정확 순익: 입찰가 3곳(실제 낙찰가·예상 낙찰가·예상 +5%)과 추천가·최저가에서 앱의 비용·세금 계산(bidCostLines)을 그대로 돌림. 평균 비율로 환산하지 않음
            const ex = {};
            try {
                if (row && row.sale > 0 && row.minBid) {
                    const cc0 = winbidModel && winbidModel.riskTable && winbidModel.riskTable['낙찰조건'];
                    const MM = (b) => { const cl = bidCostLines(row, { bid: b, sale: row.sale }); if (!cl) return null; let sh = 0; try { if (cc0 && cc0.useShift) sh = condShiftFor(row, b / row.sale) || 0; } catch (e) {} return { b: Math.round(b), pre: Math.round(cl.pre), tax: Math.round(cl.tax), net: Math.round(cl.net), netAdj: Math.round(cl.net + row.sale * sh), sh: Math.round(sh * 10000) / 10000, cash: Math.round(cl.cash) }; };
                    ex.act = MM(Math.round((c.finalBidPrice || 0) / 1e4));
                    if (w && w.price) { ex.pred = MM(w.price); ex.pred5 = MM(w.price * 1.05); }
                    if (row.recBid) ex.rec = MM(row.recBid);
                    ex.min = MM(row.minBid);
                    ex.safe = !!(row.visit && row.visit.safe); ex.watch = !!(row.visit && row.visit.watch); ex.vpred = row.visit ? row.visit.pred : null;
                    if (w && w.price) { ex.grid = {}; [0.90, 0.95, 1.0, 1.03, 1.05, 1.08, 1.10, 1.15, 1.20].forEach(function (k) { const b = Math.max(w.price * k, row.minBid); const m = MM(b); if (m) { try { m.p = Math.round(probCalFor(row, winbidProbAt(w, b)) * 1000) / 1000; } catch (e) { m.p = null; } ex.grid[k] = m; } }); }
                    ex.sale = Math.round(row.sale);
                    // 2026-12-27 자본 대비 수익 채점용: 정답 매도가(낙찰 뒤 6개월 같은 단지·평형 거래 중위값, mkt3)로 매도했을 때의 순익·필요 현금 - 실제 낙찰가·추천가 각각
                    if (mkt3 > 0) { const MR = (b) => { const cl = bidCostLines(row, { bid: b, sale: mkt3 }); if (!cl) return null; return { b: Math.round(b), net: Math.round(cl.net), pre: Math.round(cl.pre), cash: Math.round(cl.cash), loan: Math.round(cl.loan || 0) }; }; ex.actR = MR(Math.round((c.finalBidPrice || 0) / 1e4)); if (row.recBid) ex.recR = MR(row.recBid); ex.s3 = Math.round(mkt3); }
                }
            } catch (e) { ex.err = String(e.message || e).slice(0, 80); }
            rows.push({ fbS: row && row.saleFb ? row.saleFb.sale : null, mkt3, mkt3N, mkt2, mkt2N, abl, ex, vr, id: c.id, saleDate: c.saleDate, act: Math.round((c.finalBidPrice || 0) / 1e4), minB: row ? row.minBid : null, fails: row ? row.fails : null, mkt, mktN, wbP: w ? w.price : null, wbPred: w ? w.pred : null, wbEst: w ? w.est : null, rec: row ? row.recBid : null, stkRaw: row && row.saleStack ? Math.round(row.sale / (1 + (row.saleStack.corr || 0))) : null, corr: row && row.saleStack ? (row.saleStack.corr || 0) : null, margin: row ? row.margin : null, marginRaw: row ? (row.pick && row.pick.ev && row.pick.ev.netRaw != null ? row.pick.ev.netRaw : row.margin) : null, shift: row && row.pick && row.pick.ev ? row.pick.ev.shift : null, recAggr: row ? row.recAggr : null, verdict: row ? row.verdict : null, nd: row && row.verdict === 'nodata' ? (row.reasons || []).slice(0, 2).join(' | ') : null, ndLoaded: row ? !!row.loaded : null, ndLat: !!(c.lat && c.lon), ndSale: row ? !!row.sale : null, ndMin: row ? !!row.minBid : null, probRec: w ? w.probRec : null, probRaw: w ? w.probRecRaw : null, saleFinal: row ? row.sale : null, om: row && row.ownStats ? { m12: row.ownStats.med12, p3: row.ownStats.p3med, l3: row.ownStats.last3, w2: row.ownStats.pw2, lp: row.ownStats.lastPS ? row.ownStats.lastPS.p : null, lpAge: row.ownStats.lastPS ? row.ownStats.lastPS.ageM : null, s6: row.ownStats.sim6med, n3: row.ownStats.n3, jm: row.ownStats.jmed6 } : null, saleTrade: row ? row.saleTrade : null, lawd, cutoff: new RD(C).toISOString().slice(0, 10), sale: row && (row.saleApp != null ? row.saleApp : row.sale), stk: row && row.saleStack ? row.sale : null, wb: row && row.wbBase ? row.wbBase.est : null, wbRule: row && row.wbBase ? row.wbBase.rule : null, by: row && (row.saleSimBy || ''), n6: row && row.ownStats ? row.ownStats.n6 : null, go: !!(row && row.visit && row.visit.go), vwhy: row && row.visit ? String(row.visit.why || '').slice(0, 120) : null, vmr: row && row.visit ? row.visit.mr : null, n12: row && row.ownStats ? row.ownStats.n12 : null, regCls: row ? row.regionCls : null, fb: !!(row && row.saleFb && row.saleFb.weak), bulk: !!(row && row.bulk), err });
          });
        } finally {
          window.Date = RD; allAptList = origList; buildAptMatchIndex();
          if (rentFull) rentCacheByLawd[lawd] = rentFull;
        }
      }
      if (!wasLoaded) {
        delete dataCache[lawd]; delete rentCacheByLawd[lawd]; try { mergedLawdCds.delete(lawd); } catch (e) {}
        try { const vi = lawdCdVisitOrder.indexOf(lawd); if (vi !== -1) lawdCdVisitOrder.splice(vi, 1); } catch (e) {}
        try { rebuildMergedLists(); } catch (e) { allAptList = origList.filter((ap) => ap.lawdCd !== lawd); buildAptMatchIndex(); }
      }
      return rows;
    }
  };
})();
