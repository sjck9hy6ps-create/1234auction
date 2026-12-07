"""
🏘️ 수도권 빌라 낙찰가 예측 모델 시험 (2026-10-10, 사용자가 빌라 낙찰사례 약 8,700건 업로드)
각 낙찰사례의 '낙찰 30일 전까지의 실거래'로 예상매도가(백테스트한 빌라 방식)를 구하고, 낙찰가÷예상매도가를 최저가÷예상매도가·유찰·지역·평형·층 등으로 설명하는
가산 모델(아파트와 같은 방식)을 만들어 최근 사례(학습에 안 쓴 구간)로 오차를 확인. 결과 JSON → 앱의 빌라 낙찰 가능성·추천가 근거
"""
import os, json, re, importlib.util
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("bv", os.path.join(HERE, "backtest-villa.py"))
bv = importlib.util.module_from_spec(_s); _s.loader.exec_module(bv)
avm = bv.avm
SITE = os.environ.get("SITE_URL", "https://1234auction.vercel.app")
SIDO = {"서울특별시": "서울", "서울": "서울", "인천광역시": "인천", "인천": "인천", "경기도": "경기", "경기": "경기"}


def trade_region(addr):
    t = str(addr or "").split()
    if len(t) < 2: return None
    sd = SIDO.get(t[0])
    if not sd: return None
    city = t[1]
    if len(t) >= 3 and city.endswith("시") and t[2].endswith("구"):
        return f"{sd} {city[:-1]} {t[2]}"
    return f"{sd} {city}"


def fails_from_ratio(minb, appr):
    if not appr or not minb or appr <= 0: return None
    r = minb / appr
    for k, lim in enumerate((0.9, 0.72, 0.58, 0.47, 0.38, 0.31, 0.25)):
        if r >= lim: return k
    return 6


def fit_additive(X, y, factors, iters=6):
    base = float(np.median(y)); eff = {f: {} for f, _ in factors}; pred = np.full(len(y), base)
    for _ in range(iters):
        for f, k in factors:
            cur = X[f].map(eff[f]).fillna(0).values; r = y - (pred - cur)
            g = pd.DataFrame({"k": X[f].values, "r": r}).groupby("k")["r"].agg(["median", "count"])
            new = (g["median"] * g["count"] / (g["count"] + k)).to_dict(); eff[f] = new
            pred = pred - cur + X[f].map(new).fillna(0).values
    return base, eff


def predict(m, X, factors):
    base, eff = m; p = np.full(len(X), base)
    for f, _ in factors: p = p + X[f].map(eff[f]).fillna(0).values
    return p


def main():
    flt = "&or=(" + ",".join('region.like."' + n + '*"' for n in ("서울", "인천", "경기")) + ")"
    raw = avm.fetch_all_rows("villa_trades", cols="region,dong,danji,bunji,price,size,floor,deal_date,dealing_type,build_year", extra_filter=f"&deal_date=gte.{bv.START}{flt}")
    df = bv.prep(raw)
    print(f"빌라 거래 {len(df):,}건")
    cases = pd.DataFrame(requests.get(f"{SITE}/api/auction?kind=bidCases", timeout=300).json())
    c = cases[cases["propertyType"].astype(str).str.contains("다세대|연립|도시형", na=False)].copy()
    c["actual"] = pd.to_numeric(c["finalBidPrice"], errors="coerce") / 10000.0
    c["minbid"] = pd.to_numeric(c["minBidPrice"], errors="coerce") / 10000.0
    c["appr"] = pd.to_numeric(c["appraisalPrice"], errors="coerce") / 10000.0
    c["area"] = pd.to_numeric(c["areaM2"], errors="coerce")
    c["fl"] = pd.to_numeric(c["floor"], errors="coerce")
    c["bidders"] = pd.to_numeric(c.get("bidders"), errors="coerce")
    c = c[(c["actual"] > 0) & (c["minbid"] > 0) & c["area"].between(15, 150) & c["saleDate"].astype(str).str.match(r"^\d{4}-\d\d-\d\d$", na=False)]
    c["region"] = c["addrJibun"].map(trade_region)
    c = c.dropna(subset=["region", "dong", "bunji"])
    c["dong"] = c["dong"].astype(str).str.strip().str.split().str[-1]
    c["bunji"] = c["bunji"].astype(str).str.strip()
    c["sale"] = c["saleDate"].str.replace("-", "").astype(int)
    c = c[c["sale"] >= 20220101]
    print(f"낙찰사례(수도권 빌라, 2022~) {len(c):,}건")
    regs = set(df["region"].unique()); c = c[c["region"].isin(regs)]
    print(f"거래 지역과 연결된 사례 {len(c):,}건")
    # 건물(번지) 단위 가장 흔한 준공연도
    byb = df.dropna(subset=["build_year"]).groupby(["region", "dong", "bunji"])["build_year"].agg(lambda s: s.mode().iloc[0]).to_dict()
    T = pd.DataFrame({"region": c["region"].values, "dong": c["dong"].values, "bunji": c["bunji"].values, "size": c["area"].values, "floor": c["fl"].values,
                      "price": c["actual"].values, "day": (pd.to_datetime(c["sale"].astype(str), format="%Y%m%d") - pd.Timestamp("2020-01-01")).dt.days.values})
    T["build_year"] = [byb.get((r, d, b), np.nan) for r, d, b in zip(T["region"], T["dong"], T["bunji"])]
    T["bld"] = T["region"] + "|" + T["dong"] + "|" + T["bunji"]; T["dk"] = T["region"] + "|" + T["dong"]
    T.index = c.index
    E = bv.estimate(df, T)
    E = E[(E["tadj"] == 0) & (E["q"] == 0.5)].set_index("i")
    D = c.join(E[["est", "lvl"]], how="inner")
    D["est"] = D["est"] / 1.0
    D = D[(D["est"] > 0)].copy()
    D["by"] = T["build_year"].reindex(D.index)
    D["ratio"] = D["actual"] / D["est"]
    D = D[D["ratio"].between(0.25, 1.8)]
    print(f"예상매도가 계산된 사례 {len(D):,}건  낙찰가÷예상매도가 중앙 {D['ratio'].median():.3f} (25% {D['ratio'].quantile(.25):.3f} ~ 75% {D['ratio'].quantile(.75):.3f})")
    D["fails"] = [fails_from_ratio(m, a) for m, a in zip(D["minbid"], D["appr"])]
    X = pd.DataFrame(index=D.index)
    X["lb"] = np.clip(np.floor(np.log(D["minbid"] / D["est"]) / 0.05), -24, 9).astype(int).astype(str)
    X["fails"] = D["fails"].map(lambda v: "?" if v is None or pd.isna(v) else str(min(int(v), 4)))
    X["region"] = D["region"].values
    X["dong"] = (D["region"] + "|" + D["dong"]).values
    X["size"] = D["area"].map(lambda a: "40↓" if a < 40 else ("40~60" if a < 60 else ("60~85" if a < 85 else "85↑"))).values
    X["floor"] = D["fl"].map(lambda f: "지하" if f <= 0 else ("1층" if f == 1 else ("2~3층" if f <= 3 else "4층+"))).values
    X["age"] = D["by"].map(lambda b: "?" if pd.isna(b) else ("~10년" if 2026 - b <= 10 else ("11~20" if 2026 - b <= 20 else ("21~30" if 2026 - b <= 30 else "31+")))).values
    X["lvl"] = D["lvl"].values
    X["season"] = D["sale"].map(lambda d: "겨울" if (d // 100) % 100 in (12, 1, 2) else ("봄" if (d // 100) % 100 <= 5 else ("여름" if (d // 100) % 100 <= 8 else "가을"))).values
    # 2026-11-04(사용자 원칙): 감정가는 쓰지 않음. 시세 대비 최저가(lb)는 입찰자 수를 정하는 큰 요소라 유지
    FAC = [("lb", 10), ("fails", 120), ("region", 120), ("size", 30), ("floor", 30), ("age", 60), ("lvl", 60), ("season", 300), ("dong", 40)]
    y = np.log(D["ratio"].values)
    if os.environ.get("VILLA_ADDF") == "1":   # 2026-12-06 정보 더하기 시험(저장 없음): 모델에 없는 '낙찰 전에 알 수 있는' 정보를 더하면 폭이 줄고 검증(범위 안 비율)이 유지되나
        _sp = importlib.util.spec_from_file_location("rt", os.path.join(HERE, "range_test.py")); rt = importlib.util.module_from_spec(_sp); _sp.loader.exec_module(rt)
        Dr = D.reset_index(drop=True); Xr = X.reset_index(drop=True); yr = np.log(Dr["ratio"].values); Tr = T.reindex(D.index).reset_index(drop=True)
        n = len(Dr); dayv = Tr["day"].values.astype(float); bld = Tr["bld"].values; dk = Tr["dk"].values; order = np.argsort(dayv, kind="stable")
        # (a) 같은 건물 앞선 낙찰의 오차(낙찰가÷예상매도가) 평균·건수 (3년, 낙찰 3일 전까지) (b) 같은 동 최근 180일 낙찰의 오차 평균·건수
        def prior(keys, win):
            m = np.full(n, np.nan); c = np.zeros(n); sdv = np.full(n, np.nan); idx = {}
            for i in order: idx.setdefault(keys[i], []).append(i)
            for k, ii in idx.items():
                ii = np.array(ii); dd = dayv[ii]
                for a_, i in enumerate(ii):
                    lo = np.searchsorted(dd, dayv[i] - win, "left"); hi = np.searchsorted(dd, dayv[i] - 3, "right")
                    if hi > lo:
                        sl = ii[lo:hi]; c[i] = len(sl); m[i] = float(np.mean(yr[sl]))
                        if len(sl) >= 3: sdv[i] = float(np.std(yr[sl]))
            return m, c, sdv
        bm, bc, bs = prior(bld, 1095); dm, dc, ds = prior(dk, 180)
        # (c) 같은 건물 거래가(㎡당) 흩어짐 - 낙찰 30일 전까지 2년
        sdc = np.full(n, np.nan); cnt = np.zeros(n)
        try:
            gb = {k: (G["day"].values, np.log(G["ppm"].values)) for k, G in df.groupby("bld")}
            for i in range(n):
                t = gb.get(bld[i])
                if t is None: continue
                d_, p_ = t; lo = np.searchsorted(d_, dayv[i] - 30 - 730, "left"); hi = np.searchsorted(d_, dayv[i] - 30, "right")
                if hi - lo >= 2: sdc[i] = float(np.std(p_[lo:hi])); cnt[i] = hi - lo
                else: cnt[i] = max(hi - lo, 0)
        except Exception as e: print("  거래 흩어짐 계산 건너뜀:", e)
        base_F = pd.DataFrame(index=Dr.index); base_F["lmin"] = np.log(Dr["minbid"] / Dr["est"]); base_F["fails"] = pd.to_numeric(Dr["fails"], errors="coerce").fillna(-1).astype(float); base_F["area"] = Dr["area"]; base_F["fl"] = Dr["fl"]
        base_F["age"] = 2026 - pd.to_numeric(Dr["by"], errors="coerce"); base_F["lest"] = np.log(Dr["est"]); base_F["month"] = (Dr["sale"] // 100) % 100
        base_F["reg"] = Dr["region"].astype("category").cat.codes.astype(float); base_F["dongc"] = (Dr["region"] + "|" + Dr["dong"]).astype("category").cat.codes.astype(float); base_F["lvl"] = Dr["lvl"].astype("category").cat.codes.astype(float)
        ext = base_F.copy(); ext["b_prev_mean"] = bm; ext["b_prev_n"] = bc; ext["b_prev_sd"] = bs; ext["d_prev_mean"] = dm; ext["d_prev_n"] = dc; ext["d_prev_sd"] = ds; ext["b_trade_sd"] = sdc; ext["b_trade_n"] = cnt
        f3 = Xr["fails"].map(lambda v: "0" if v == "0" else ("1" if v == "1" else ("2" if v == "2" else "3+"))).values
        groups = {"유찰": f3, "지역": Dr["region"].str.split().str[0].values, "근거단계": Dr["lvl"].astype(str).values, "연도": (Dr["sale"] // 10000).astype(str).values}
        print("  피처 채움률:", {k: round(float(np.isfinite(v).mean()) * 100, 1) for k, v in (("건물 앞선 낙찰", bm), ("동 최근 낙찰", dm), ("건물 거래 흩어짐", sdc))}, flush=True)
        # 중심값(가산 모델)에도 '동 최근 낙찰 오차' 구간 요인을 더해 본다
        Xr2 = Xr.copy(); Xr2["dprev"] = pd.cut(pd.Series(dm), [-9, -0.15, -0.05, 0.05, 0.15, 9], labels=["d1", "d2", "d3", "d4", "d5"]).astype(str).values
        Xr2["bprev"] = pd.cut(pd.Series(bm), [-9, -0.1, 0.1, 9], labels=["b1", "b2", "b3"]).astype(str).values
        FAC2 = FAC + [("dprev", 40), ("bprev", 40)]
        res = {}
        for nm, FF, XX, FC in (("기준(지금 요인)", base_F, Xr, FAC), ("+낙찰 이력·거래 흩어짐(폭용 요인 + 중심값 요인)", ext, Xr2, FAC2)):
            res[nm] = rt.run("빌라 " + nm, Dr, yr, FF, lambda idx, XX=XX, FC=FC: fit_additive(XX.iloc[idx], yr[idx], FC), lambda m, idx, XX=XX, FC=FC: predict(m, XX.iloc[idx], FC), groups, f3, min_tr=600, min_cal=80, min_te=20, start=20220701)
        return
    if os.environ.get("VILLA_ABLATE") == "1":   # 2026-12-06 정보 빼기 시험(저장 없음): 같은 사건·같은 시험 구간에서 요인 하나를 빼면 오차 폭·오차가 얼마나 늘어나나 (3개 시험 구간)
        Dr = D.reset_index(drop=True); Xr = X.reset_index(drop=True); yr = np.log(Dr["ratio"].values); out = {}
        age_unknown = (Xr["age"].values == "?")
        def meas(fac, cut):
            trm = (Dr["sale"] < cut).values; tem = ~trm
            m_ = fit_additive(Xr[trm], yr[trm], fac); res = yr[tem] - predict(m_, Xr[tem], fac)
            ae = np.abs(np.exp(res) - 1)
            r = {"n": int(tem.sum()), "오차중앙%": round(float(np.median(ae)) * 100, 2), "50%폭": round(float(np.quantile(res, .75) - np.quantile(res, .25)) * 100, 2), "90%폭": round(float(np.quantile(res, .95) - np.quantile(res, .05)) * 100, 2)}
            au = age_unknown[tem]
            if au.sum() >= 40: r["연식불명 90%폭"] = round(float(np.quantile(res[au], .95) - np.quantile(res[au], .05)) * 100, 2); r["연식불명 오차중앙%"] = round(float(np.median(ae[au])) * 100, 2)
            if (~au).sum() >= 40: r["연식확인 90%폭"] = round(float(np.quantile(res[~au], .95) - np.quantile(res[~au], .05)) * 100, 2)
            return r
        last = pd.to_datetime(str(int(Dr["sale"].max())), format="%Y%m%d"); cuts = {f"최근{mo}개월": int((last - pd.DateOffset(months=mo)).strftime("%Y%m%d")) for mo in (3, 6, 9)}
        names = [f for f, _ in FAC]
        for cn, cut in cuts.items():
            o = {"전체 요인": meas(FAC, cut), "요인 없음(상수)": meas([], cut)}
            for f in names: o["빼기: " + f] = meas([x for x in FAC if x[0] != f], cut)
            for f in names: o["하나만: " + f] = meas([x for x in FAC if x[0] == f], cut)
            out[cn] = o
            print(f"  [{cn}] 전체 {o['전체 요인']}")
            for f in names: print(f"    빼기 {f}: 90%폭 {o['빼기: ' + f]['90%폭']} (전체 {o['전체 요인']['90%폭']}) · 오차중앙 {o['빼기: ' + f]['오차중앙%']} (전체 {o['전체 요인']['오차중앙%']})", flush=True)
        print("📋 ABLATE_JSON " + json.dumps(out, ensure_ascii=False)); return
    if os.environ.get("VILLA_WIDTHDIAG") == "1":   # 2026-12-06 빌라 낙찰가 폭(오차)이 어디서 오는지 원인 분해(저장 없음) - 시간순: 2026-06 이전 학습, 이후 채점
        Dr = D.reset_index(drop=True); Xr = X.reset_index(drop=True); yr = np.log(Dr["ratio"].values)
        trm = (Dr["sale"] < 20260601).values; tem = ~trm
        m_ = fit_additive(Xr[trm], yr[trm], FAC); pr_ = predict(m_, Xr[tem], FAC); res_ = yr[tem] - pr_; T = Dr[tem].reset_index(drop=True)
        iqr = lambda v: round(float(np.quantile(v, .75) - np.quantile(v, .25)) * 100, 1); p90 = lambda v: round(float(np.quantile(v, .95) - np.quantile(v, .05)) * 100, 1)
        out = {"채점 사례": int(tem.sum()), "전체 오차 폭 [가운데50%, 90%]": [iqr(res_), p90(res_)]}
        def grp(name, lab):
            o = {}
            for k in sorted(set(lab)):
                mk = np.asarray(lab) == k
                if mk.sum() >= 40: o[str(k)] = [int(mk.sum()), iqr(res_[mk]), p90(res_[mk])]
            out[name] = o
        bd = pd.to_numeric(T.get("bidders"), errors="coerce").values
        grp("응찰자 수(낙찰 뒤에야 아는 값 - 원인 확인용)", np.where(np.isnan(bd), "?", np.where(bd <= 1, "1명", np.where(bd <= 2, "2명", np.where(bd <= 4, "3~4명", np.where(bd <= 9, "5~9명", "10명+"))))))
        grp("유찰", Xr["fails"].values[tem]); grp("예상매도가 근거 단계", T["lvl"].astype(str).values); grp("연식", Xr["age"].values[tem]); grp("층", Xr["floor"].values[tem]); grp("평형", Xr["size"].values[tem])
        lm = np.log(T["minbid"] / T["est"]).values; grp("최저가÷시세", np.where(lm < np.log(.5), "50%미만", np.where(lm < np.log(.7), "50~70%", np.where(lm < np.log(.9), "70~90%", "90%+"))))
        # 응찰자 수를 알고 있다면 폭이 얼마나 줄어드나(= 응찰자 수 예측이 얼마나 가치 있나): 응찰자 수 집단별 중앙값을 빼고 남은 폭
        ok = ~np.isnan(bd)
        if ok.sum() > 200:
            cat = np.where(bd[ok] <= 1, 0, np.where(bd[ok] <= 2, 1, np.where(bd[ok] <= 4, 2, np.where(bd[ok] <= 9, 3, 4))))
            r2 = res_[ok].copy()
            for k in range(5):
                if (cat == k).sum() >= 20: r2[cat == k] -= np.median(r2[cat == k])
            out["응찰자 수를 정확히 알 때 남는 폭 [가운데50%, 90%]"] = [iqr(r2), p90(r2)]
        # 같은 건물 앞선 낙찰 오차 흩어짐이 폭을 설명하나
        print("📋 WIDTHDIAG_JSON " + json.dumps(out, ensure_ascii=False)); return
    if os.environ.get("VILLA_RANGETEST") == "1":   # 2026-12-06 빌라 예상 낙찰가 상한·하한(물건별 범위) 방식 비교 - 전 기간 전수(저장 없음)
        _sp = importlib.util.spec_from_file_location("rt", os.path.join(HERE, "range_test.py")); rt = importlib.util.module_from_spec(_sp); _sp.loader.exec_module(rt)
        Dr = D.reset_index(drop=True); Xr = X.reset_index(drop=True); yr = np.log(Dr["ratio"].values)
        F = pd.DataFrame(index=Dr.index); F["lmin"] = np.log(Dr["minbid"] / Dr["est"]); F["fails"] = pd.to_numeric(Dr["fails"], errors="coerce").fillna(-1).astype(float); F["area"] = Dr["area"]; F["fl"] = Dr["fl"]
        F["age"] = 2026 - pd.to_numeric(Dr["by"], errors="coerce"); F["lest"] = np.log(Dr["est"]); F["month"] = (Dr["sale"] // 100) % 100
        F["reg"] = Dr["region"].astype("category").cat.codes.astype(float); F["dongc"] = (Dr["region"] + "|" + Dr["dong"]).astype("category").cat.codes.astype(float)
        F["lvl"] = Dr["lvl"].astype("category").cat.codes.astype(float)
        f3 = Xr["fails"].map(lambda v: "0" if v == "0" else ("1" if v == "1" else ("2" if v == "2" else "3+"))).values
        groups = {"유찰": f3, "지역": Dr["region"].str.split().str[0].values, "근거단계": Dr["lvl"].astype(str).values, "연식": Xr["age"].values,
                  "시세대": pd.qcut(Dr["est"], 3, labels=["저가", "중가", "고가"]).astype(str).values, "연도": (Dr["sale"] // 10000).astype(str).values}
        rt.run("빌라(수도권)", Dr, yr, F, lambda idx: fit_additive(Xr.iloc[idx], yr[idx], FAC), lambda m, idx: predict(m, Xr.iloc[idx], FAC), groups, f3, min_tr=600, min_cal=80, min_te=20, start=20220701)
        return
    if os.environ.get("VILLA_LBRANGE") == "1":   # 2026-12-06 물건별 범위(최저가비율 구간별 잔차) 시험 - 저장 없음
        _sp = importlib.util.spec_from_file_location("rt", os.path.join(HERE, "range_test.py")); rt = importlib.util.module_from_spec(_sp); _sp.loader.exec_module(rt)
        Dr = D.reset_index(drop=True); Xr = X.reset_index(drop=True); yr = np.log(Dr["ratio"].values)
        rt.lbrange_test("빌라", Dr, yr, np.log(Dr["minbid"] / Dr["est"]).values, lambda idx: fit_additive(Xr.iloc[idx], yr[idx], FAC), lambda m, idx: predict(m, Xr.iloc[idx], FAC), min_tr=600, start=20220701)
        return
    cut = 20260601
    tr = (D["sale"] < cut).values; te = ~tr
    print(f"학습 {tr.sum():,} / 시험(2026-06~) {te.sum():,}")
    res = {}
    for name, fac in (("기본(최저가만)", [("lb", 10)]), ("+유찰·지역·평형·층", [("lb", 10), ("fails", 120), ("region", 120), ("size", 30), ("floor", 30)]), ("전체", FAC), ("전체−동", [f for f in FAC if f[0] != "dong"])):
        m = fit_additive(X[tr], y[tr], fac); p = predict(m, X[te], fac)
        pr = np.exp(p) * D["est"].values[te]; act = D["actual"].values[te]
        e = pr / act - 1
        res[name] = {"n": int(te.sum()), "medAbsErrPct": round(float(np.median(np.abs(e))) * 100, 2), "within10Pct": round(float((np.abs(e) <= .10).mean()) * 100, 1), "biasPct": round(float(np.median(e)) * 100, 2)}
        print(name, res[name])
        if name == "전체":
            try:
                _sp0 = importlib.util.spec_from_file_location("led", os.path.join(HERE, "accuracy_ledger.py")); led = importlib.util.module_from_spec(_sp0); _sp0.loader.exec_module(led)
                _ab0 = importlib.util.spec_from_file_location("ab", os.path.join(HERE, "analyze-bidcases.py")); ab = importlib.util.module_from_spec(_ab0); _ab0.loader.exec_module(ab)
                led.record(ab.cyc, "winbid_villa", {"n": int(te.sum()), "err": res[name]["medAbsErrPct"], "bias": round(-float(np.median(e)) * 100, 2), "hi10": round(float((e > 0.10).mean()) * 100, 1), "hit10": res[name]["within10Pct"]}, "빌라 예상 낙찰가(학습 제외 최근)")
            except Exception as ex:
                print("  원장 기록 건너뜀(빌라 예상낙찰가):", ex)
    # 상수 비율 기준선
    base = np.exp(np.median(y[tr])) * D["est"].values[te]; e0 = base / D["actual"].values[te] - 1
    res["상수 비율(기준선)"] = {"medAbsErrPct": round(float(np.median(np.abs(e0))) * 100, 2), "within10Pct": round(float((np.abs(e0) <= .10).mean()) * 100, 1)}
    print("기준선:", res["상수 비율(기준선)"])
    # 단계별(예상매도가 근거)별 오차 - 전체 모델
    m = fit_additive(X[tr], y[tr], FAC); p = predict(m, X[te], FAC)
    pr = np.exp(p) * D["est"].values[te]; e = pr / D["actual"].values[te] - 1
    T2 = pd.DataFrame({"lvl": D["lvl"].values[te], "e": e, "age": X["age"].values[te], "fl": X["floor"].values[te]})
    bylvl = {k: {"n": int(len(G)), "medAbsErrPct": round(float(G["e"].abs().median()) * 100, 1), "within10Pct": round(float((G["e"].abs() <= .1).mean()) * 100, 1)} for k, G in T2.groupby("lvl") if len(G) >= 50}
    byage = {k: {"n": int(len(G)), "medAbsErrPct": round(float(G["e"].abs().median()) * 100, 1)} for k, G in T2.groupby("age") if len(G) >= 50}
    byfl = {k: {"n": int(len(G)), "medAbsErrPct": round(float(G["e"].abs().median()) * 100, 1)} for k, G in T2.groupby("fl") if len(G) >= 50}
    print("단계별:", json.dumps(bylvl, ensure_ascii=False)); print("연식별:", json.dumps(byage, ensure_ascii=False)); print("층별:", json.dumps(byfl, ensure_ascii=False))
    # 층별 낙찰가÷예상매도가 중앙값(원자료) - 층 효과가 낙찰가에서도 보이나
    flr = {k: {"n": int(len(G)), "ratioMed": round(float(G["ratio"].median()), 3)} for k, G in D.assign(fl2=X["floor"]).groupby("fl2") if len(G) >= 80}
    print("층별 낙찰가÷예상매도가:", json.dumps(flr, ensure_ascii=False))
    # 층별 낙찰 후 되팔림 흔적(2026-10-12, 앱 빌라 상세에 표시) - 낙찰 후 1년 이상 지난 사례 중 같은 동·층 되팔림이 6·12개월 안에 있었던 비율
    try:
        from datetime import datetime, timedelta
        cut = int((datetime.now() - timedelta(days=365)).strftime("%Y%m%d"))
        bk = lambda f: "지하" if f <= 0 else ("1층" if f == 1 else ("2층" if f == 2 else ("3층" if f == 3 else ("4층" if f == 4 else "5층+"))))
        acc = {}
        for r in c.itertuples():
            if not (r.sale <= cut) or r.fl != r.fl: continue
            m = r.resaleMatch if isinstance(r.resaleMatch, dict) else {}
            o = acc.setdefault(bk(r.fl), [0, 0, 0]); o[0] += 1
            if m.get("conf") in ("dong", "floor") and m.get("date"):  # 빌라 되판 기록은 같은 번지·같은 층 기준이라 conf가 floor로 저장됨
                try:
                    mo = (pd.to_datetime(str(m["date"]), format="%Y%m%d") - pd.to_datetime(str(r.sale), format="%Y%m%d")).days / 30.4
                except Exception: continue
                if mo <= 12: o[1] += 1
                if mo <= 6: o[2] += 1
        floor_resale = {k: {"n": v[0], "p12": round(v[1] / v[0] * 100, 1), "p6": round(v[2] / v[0] * 100, 1)} for k, v in acc.items() if v[0] >= 40}
        print("층별 되팔림 흔적:", json.dumps(floor_resale, ensure_ascii=False))
    except Exception as e:
        floor_resale = {}; print("층별 되팔림 계산 실패:", e)
    # 2026-10-25 빌라 추천가 정확도(사용자: 빌라 추천가도 포함) - ① 입찰 전 저장한 추천가(predSnap)와 실제 낙찰 비교(앱이 빌라도 저장하기 시작한 뒤부터 쌓임)
    #  ② 지금 바로 볼 수 있는 근사: 예상매도가에서 비용과 최소마진 2,000만을 뺀 가격으로 입찰했다면 낙찰됐을 비율·실제 낙찰가÷그 가격(최근 12개월)
    try:
        _ab1 = importlib.util.spec_from_file_location("ab", os.path.join(HERE, "analyze-bidcases.py")); ab1 = importlib.util.module_from_spec(_ab1); _ab1.loader.exec_module(ab1)
        _sl = importlib.util.spec_from_file_location("led", os.path.join(HERE, "accuracy_ledger.py")); led1 = importlib.util.module_from_spec(_sl); _sl.loader.exec_module(led1)
        TARGET_V = 2000
        last = pd.to_datetime(str(int(D["sale"].max())), format="%Y%m%d"); since = int((last - pd.DateOffset(months=12)).strftime("%Y%m%d"))
        Q = D[D["sale"] >= since]
        rec_sim = (Q["est"] - ab1.FIXED_COST - TARGET_V) / ab1.COST_RATIO
        ok = rec_sim > 0
        won = (rec_sim[ok] >= Q["actual"][ok])
        ratio = (Q["actual"][ok] / rec_sim[ok])
        rb = {"sim": {"n": int(ok.sum()), "recWonPct": round(float(won.mean()) * 100, 1), "actualOverRec": round(float(ratio.median()), 3), "targetManwon": TARGET_V}}
        rows = []
        try:
            au = requests.get(f"{SITE}/api/auction", timeout=180).json()
            amap = {(ab1.norm_case(x.get("caseNo")), ab1.region_norm(x.get("addr"))): x for x in au if isinstance(x, dict) and x.get("caseNo") and not x.get("isBacktest")}
            for r in D.itertuples():
                x = amap.get((ab1.norm_case(r.caseNo), ab1.region_norm(getattr(r, "addrJibun", None))))
                sn = ab1.pick_snap(x, r.sale) if x else None
                # 2026-12-08: 리포트 빌라 성적표와 같은 조건 - 저장 오류를 고친 뒤(vv=2) 값, 같은 물건(감정가), 같은 회차(최저가 2% 안)
                if not sn or sn.get("vv") != 2 or not sn.get("recBid") or not ab1.amt_ok(x, getattr(r, "appr", None)):
                    continue
                mb = getattr(r, "minbid", None)
                if sn.get("minBid") and mb and mb == mb and abs(float(sn["minBid"]) / float(mb) - 1) > 0.02:
                    continue
                rows.append((float(sn["recBid"]), float(r.actual), sn.get("win")))
        except Exception as ex:
            print("  빌라 저장본 비교 건너뜀:", ex)
        if rows:
            XS = pd.DataFrame(rows, columns=["rec", "actual", "win"]); XS["won"] = XS["actual"] <= XS["rec"]
            rb["saved"] = {"n": int(len(XS)), "recWonPct": round(float(XS["won"].mean()) * 100, 1), "actualOverRec": round(float((XS["actual"] / XS["rec"]).median()), 3)}
            W = XS[XS["win"].notna() & (XS["win"] > 0)]
            if len(W): rb["saved"]["winPredErr"] = round(float(((W["win"] - W["actual"]) / W["actual"]).abs().median()) * 100, 1)
        print("  빌라 추천가 정확도:", json.dumps(rb, ensure_ascii=False))
        use = rb.get("saved") if rb.get("saved") and rb["saved"]["n"] >= 20 else rb["sim"]
        led1.record(ab1.cyc, "recbid_villa", {"n": use["n"], "recWonPct": use["recWonPct"], "actualOverRec": use["actualOverRec"], "winPredErr": use.get("winPredErr"), "basis": "saved" if use is rb.get("saved") else "sim"}, "빌라 추천가(저장본 20건+이면 저장본, 아니면 근사)")
    except Exception as ex:
        print("  빌라 추천가 정확도 건너뜀:", ex)
    FIN = [f for f in FAC if f[0] != "dong"]   # 동 요인은 시험에서 개선이 없어 뺌
    mfin = fit_additive(X[tr], y[tr], FIN); pfin = predict(mfin, X[te], FIN)
    resid_q = [round(float(np.quantile(y[te] - pfin, q / 100)), 4) for q in range(1, 100)]
    full = fit_additive(X, y, FIN)
    FAC = FIN
    out = {"n": int(len(D)), "oos": res, "byLevel": bylvl, "byAge": byage, "byFloor": byfl, "floorRatio": flr, "floorResale": floor_resale, "ratioMed": round(float(D["ratio"].median()), 3), "resQ": resid_q,
           "factors": [f for f, _ in FIN], "base": full[0], "eff": {f: {str(k): round(float(v), 4) for k, v in d.items()} for f, d in full[1].items()}}
    # 2026-10-22 구간별 자동 보정 검증(빌라) - 아파트와 같은 방식(winbid_corr.py)
    try:
        _sp = importlib.util.spec_from_file_location("wbc", os.path.join(HERE, "winbid_corr.py")); wbc = importlib.util.module_from_spec(_sp); _sp.loader.exec_module(wbc)
        ys = pd.Series(y, index=D.index)
        C = D[["sale", "actual", "est", "region", "fails"]].copy()
        C["cls"] = C["region"].map(lambda r: str(r).split(" ")[0][:2])
        C["fb"] = C["fails"].map(lambda f: None if f is None or pd.isna(f) else ("신건" if f == 0 else ("1회 유찰" if f == 1 else "2회+ 유찰")))
        C = C[C["fb"].notna()]
        def _fit(tr): return fit_additive(X.loc[tr.index], ys.loc[tr.index].values, FIN)
        def _pred(m, te): return predict(m, X.loc[te.index], FIN)
        cc = wbc.walk_forward(C, _fit, _pred, min_train=1500)
        cc["segment"] = "빌라"; cc["generatedAt"] = datetime.now(timezone.utc).isoformat()
        print("낙찰가 자동 보정 검증(빌라):", {k: cc.get(k) for k in ("ok", "blocks", "best", "bestGainPct", "recommend")})
        try:
            _ab = importlib.util.spec_from_file_location("ab", os.path.join(HERE, "analyze-bidcases.py")); ab = importlib.util.module_from_spec(_ab); _ab.loader.exec_module(ab)
            ab.cyc.upsert_rows([{"id": "signal|__winbid_corr_villa__", "payload": ab.cyc.clean_json(cc), "fetched_at": cc["generatedAt"]}])
        except Exception as e:
            print("  빌라 보정 검증 저장 실패:", e)
    except Exception as e:
        print("낙찰가 자동 보정 검증(빌라) 건너뜀:", e)
    json.dump(out, open("villa-winbid.json", "w"), ensure_ascii=False)
    print("저장 villa-winbid.json")


if __name__ == "__main__":
    main()
