/* 낙찰 결과가 나온 사건의 예상매도가를 '입찰일' 기준으로 다시 계산하는 도구(2026-12-27, 사용자 요청: 결과가 나온 사건의 값이 시간이 지나 지금 시점으로 바뀌면 안 됨).
   방법은 과거 시점 시험 도구(asof-harness-cases.js)와 같음: ① 앱이 보는 '오늘'을 입찰일로 바꾸고 ② 그 지역 거래·전월세에서 입찰일 이후 것을 빼고 ③ 앱의 원래 계산(getAuctionWonEstimatesRaw)을 돌린 뒤 ④ 모두 원래대로 되돌림.
   사용: window.__wonAsOf(a, lawd) → 계산 결과(없으면 null). 지역 자료(dataCache·allAptList)가 이미 올라와 있어야 함. 값을 저장하지는 않음. */
(function () {
  window.__wonAsOf = function (a, lawd) {
    const RD = Date, C = new RD(String(a.bidDate).slice(0, 10) + 'T00:00:00+09:00').getTime();
    if (!isFinite(C)) return null;
    const origList = allAptList, rentFull = rentCacheByLawd[lawd], pinned = lawdPinned;
    try {
      origList.forEach((ap) => { if (ap.lawdCd === lawd && !ap.__ot) ap.__ot = ap.trades; });
      class FD extends RD { constructor(...x) { if (x.length === 0) super(C); else super(...x); } static now() { return C; } }
      window.Date = FD; lawdPinned = lawd;   // 지역만 보는 보기로 바꾸는 단계(withLawdOnly)를 건너뛰게 고정
      const list = [];
      origList.forEach((ap) => {
        if (ap.lawdCd !== lawd) return;
        const tr = (ap.__ot || ap.trades || []).filter((t) => new RD(t.year, t.month - 1, t.day).getTime() < C);
        if (tr.length) list.push(Object.assign({}, ap, { trades: tr, latest: tr[0] }));
      });
      allAptList = list; buildAptMatchIndex();
      if (rentFull) rentCacheByLawd[lawd] = rentFull.filter((r) => { const ds = String(r.deal_date || ''); return ds.length < 8 || new RD(+ds.slice(0, 4), +ds.slice(4, 6) - 1, +ds.slice(6, 8)).getTime() < C; });
      auctionWonEstCache = {}; regionPpmIdxCache = {}; try { calcPriceGrades(); } catch (e) {}
      const a2 = Object.assign({}, a, { id: 'asof_' + a.id });
      const r = getAuctionWonEstimates(a2);
      return r ? Object.assign({}, r, { sig: auctionWonEstSignature(a), asOf: String(a.bidDate).slice(0, 10) }) : null;
    } finally {
      window.Date = RD; lawdPinned = pinned; allAptList = origList; try { buildAptMatchIndex(); } catch (e) {}
      if (rentFull) rentCacheByLawd[lawd] = rentFull;
      auctionWonEstCache = {}; regionPpmIdxCache = {}; try { calcPriceGrades(); } catch (e) {}
    }
  };
})();
