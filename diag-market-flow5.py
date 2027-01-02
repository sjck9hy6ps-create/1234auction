"""📊 선행성 재검증: 주별·월별 '평활 없는' 변화율로(2027-01-02, 사용자: 기간을 좁히면 선행이 보일 수 있다 - 앞선 검증은 3개월 창이라 ±1.5개월 이내 선행은 볼 수 없었음). 읽기 전용.
서울·경기·인천 아파트 2018-01~. 키=시도|동|단지|전용㎡. 기간 단위(월·주)별 키의 중앙값을 만들고, 직전 단위에도 거래가 있는 키끼리 로그 변화의 중앙값 = 그 단위 변화율(키 수 ≥ 기준).
계열: 매매(직거래·해제 제외), 전세 보증금, 임차료 환산(보증금+월세×12÷그 분기 실측 전환율). 월별은 월 계절성 제거(월별 평균 차감).
검정: ① 교차상관 corr(임차료(t), 매매(t+k)) k=-12..+12(월)/-26..+26(주) ② 그랜저 인과(양방향, 시차 수 여러 개) ③ 하위 기간(2019~2021·2022~2023·2024~2026-11)별 월별 교차상관."""
import os, json, importlib.util
from datetime import datetime, timezone
import numpy as np, pandas as pd
from scipy import stats
HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("cyc", os.path.join(HERE, "analyze-cycle.py"))
cyc = importlib.util.module_from_spec(_s); _s.loader.exec_module(cyc)
avm = cyc.avm
CAP = ("서울", "경기", "인천")
FLT = "&deal_date=gte.20180101&or=(region.like.서울*,region.like.경기*,region.like.인천*)"
tr = avm.fetch_all_rows("house_trades", cols="region,dong,danji,price,size,deal_date,dealing_type,cdeal_type", extra_filter=FLT)
rt = avm.fetch_all_rows("house_rent", cols="region,dong,danji,deposit,monthly_rent,size,deal_date", extra_filter=FLT)
print("매매", len(tr), "전월세", len(rt), flush=True)
def base(d):
    d["sido"] = d["region"].astype(str).str[:2]; d = d[d["sido"].isin(CAP)].copy()
    d["size"] = pd.to_numeric(d["size"], errors="coerce"); d["dd"] = pd.to_numeric(d["deal_date"], errors="coerce"); d = d.dropna(subset=["size", "dd"]).copy()
    d["dt"] = pd.to_datetime(d["dd"].astype("Int64").astype(str), format="%Y%m%d", errors="coerce"); d = d.dropna(subset=["dt"])
    d["mi"] = (d["dt"].dt.year - 2018) * 12 + d["dt"].dt.month - 1; d["q"] = d["mi"] // 3; d["wi"] = ((d["dt"] - pd.Timestamp("2018-01-01")).dt.days // 7)
    d["key"] = d["region"].astype(str) + "|" + d["dong"].astype(str) + "|" + d["danji"].astype(str) + "|" + d["size"].round(0).astype("Int64").astype(str)
    return d
tr = base(tr); tr = tr[tr["dealing_type"].fillna("") != "직거래"]
if "cdeal_type" in tr.columns: tr = tr[tr["cdeal_type"].fillna("").astype(str).str.strip() == ""]
tr["v"] = pd.to_numeric(tr["price"], errors="coerce")
rt = base(rt); rt["dep"] = pd.to_numeric(rt["deposit"], errors="coerce"); rt["mr"] = pd.to_numeric(rt["monthly_rent"], errors="coerce").fillna(0); rt = rt.dropna(subset=["dep"])
J = rt[rt["mr"] == 0].groupby(["key", "q"])["dep"].median().rename("J").reset_index()
Wm = rt[rt["mr"] > 0].merge(J, on=["key", "q"], how="inner"); Wm = Wm[(Wm["J"] - Wm["dep"]) > 0]
Wm["r"] = Wm["mr"] * 12 / (Wm["J"] - Wm["dep"]); Wm = Wm[(Wm["r"] > 0.02) & (Wm["r"] < 0.15)]
RATE = {(r.sido, int(r.q)): float(r["median"]) for _, r in Wm.groupby(["sido", "q"])["r"].agg(["median"]).reset_index().iterrows()}
last = {s: float(np.median([RATE[(s, q)] for q in sorted(k[1] for k in RATE if k[0] == s)[-4:]])) for s in CAP}
rt["eq"] = rt["dep"] + rt["mr"] * 12 / pd.Series([RATE.get((s, q), last[s]) for s, q in zip(rt["sido"], rt["q"])], index=rt.index)
def chg(d, col, unit, mincnt):
    x = d[["key", "sido", unit, col]].dropna(); x = x[x[col] > 0]
    M = x.groupby(["key", "sido", unit])[col].median().rename("v").reset_index()
    P = M.copy(); P[unit] = P[unit] + 1
    m = M.merge(P, on=["key", "sido", unit], suffixes=("", "_p")); m["g"] = np.log(m["v"] / m["v_p"]); m = m[m["g"].abs() < 0.3]
    a = m.groupby(["sido", unit])["g"].agg(["median", "count"]).reset_index()
    return {s: {int(r[unit]): float(r["median"]) for _, r in a[(a["sido"] == s) & (a["count"] >= mincnt)].iterrows()} for s in CAP}
S = {"month": {}, "week": {}}
for unit, col, mc in (("mi", "month", 50), ("wi", "week", 15)):
    S[col] = {"sale": chg(tr, "v", unit, mc), "rent": chg(rt, "eq", unit, mc), "jeonse": chg(rt[rt["mr"] == 0], "dep", unit, mc)}
def series(dct, lo, hi):
    ts = [t for t in range(lo, hi + 1) if t in dct]; return ts, np.array([dct[t] for t in ts])
def deseason(dct, period):   # 월: 월별 평균 차감
    if period != 12: return dct
    byk = {}
    for t, v in dct.items(): byk.setdefault(t % 12, []).append(v)
    mu = {k: float(np.mean(v)) for k, v in byk.items()}; return {t: v - mu[t % 12] for t, v in dct.items()}
def xcorr(a, b, ks, lo, hi):
    out = {}
    for k in ks:
        p = [(a[t], b[t + k]) for t in range(lo, hi + 1) if t in a and (t + k) in b]
        if len(p) >= 40: out[k] = {"corr": float(np.corrcoef([x for x, _ in p], [y for _, y in p])[0, 1]), "n": len(p)}
    return out
def granger(y, x, p, lo, hi):   # x가 y를 그랜저 인과하는지(시차 p), F검정
    ts = [t for t in range(lo + p, hi + 1) if all(((t - i) in y and (t - i) in x) for i in range(0, p + 1))]
    if len(ts) < 40: return None
    Y = np.array([y[t] for t in ts]); L = lambda d: np.array([[d[t - i] for i in range(1, p + 1)] for t in ts])
    Xr = np.c_[np.ones(len(ts)), L(y)]; Xu = np.c_[Xr, L(x)]
    rss = lambda X: float(((Y - X @ np.linalg.lstsq(X, Y, rcond=None)[0]) ** 2).sum())
    r, u = rss(Xr), rss(Xu); dfd = len(ts) - Xu.shape[1]; F = ((r - u) / p) / (u / dfd)
    return {"p": p, "F": float(F), "pval": float(1 - stats.f.cdf(F, p, dfd)), "n": len(ts)}
out = {"rate_last4q": last}
MLO, MHI = 2, (2026 - 2018) * 12 + 11    # 월: 2018-03 ~ 2026-12(마지막 달 포함)
WHI = int((max(tr["dt"].max(), rt["dt"].max()) - pd.Timestamp("2018-01-01")).days // 7)   # 마지막 주 포함
for unit, per, ks, ps, lo, hi in (("month", 12, range(-12, 13), (2, 4, 6), MLO, MHI), ("week", 52, range(-26, 27), (4, 8, 13), 2, WHI)):
    out[unit] = {}
    for s in CAP:
        sale = deseason(S[unit]["sale"][s], per if unit == "month" else 0); rent = deseason(S[unit]["rent"][s], per if unit == "month" else 0); jeo = deseason(S[unit]["jeonse"][s], per if unit == "month" else 0)
        o = {"n_points": {"sale": len(sale), "rent": len(rent)}}
        for nm, src in (("rent", rent), ("jeonse", jeo)):
            o["xcorr_" + nm] = xcorr(src, sale, ks, lo, hi)
            o["granger_" + nm + "_to_sale"] = [granger(sale, src, p, lo, hi) for p in ps]
            o["granger_sale_to_" + nm] = [granger(src, sale, p, lo, hi) for p in ps]
        if unit == "month":
            o["sub"] = {}
            for lab, a, b in (("2019-2021", 12, 47), ("2022-2023", 48, 71), ("2024-2026", 72, MHI)):
                o["sub"][lab] = {"xcorr_rent": xcorr(rent, sale, range(-6, 7), a, b)}
        out[unit][s] = o
json.dump(out, open("market-flow5.json", "w", encoding="utf-8"), ensure_ascii=False); print("완료")
