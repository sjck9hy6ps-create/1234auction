"""📊 (7) 전세가율 계산상 결합 제거 + 단기(전월 대비) 기준 재검증. 전세가율 분모 매매가를 t-11~t-6개월 창으로 고정(t 이후 매매가가 분모에 들어가지 않음)해 동시점 결합을 없앰. 거래량은 전월 대비(계절성 제거)만 사용.
(6의 설명) 거래량·전세가율 선행성 검증(2027-01-02, 사용자: 실거래가 변화는 기억, 거래량·지표를 자동수집 자료로 평가). 읽기 전용.
서울·경기·인천 아파트 2018-01~2026-11(완전한 달만 통계, 12월은 참고). 월별 계열:
 매매건수(직거래·해제 제외)·전세건수·월세건수·월세비중, 전세가율(같은 단지·평형 직전 6개월 전세 보증금 중앙 ÷ 매매가 중앙, 시도 중앙값),
 매매가 변화(같은 단지·평형 월 중앙 로그변화의 시도 중앙).
변환: 건수는 전년동월 로그변화(yoy)와 전월 로그변화(계절성 제거), 전세가율은 전월 차이(계절성 제거).
검정: 후보 지표(전세건수yoy, 월세비중 변화, 전세가율 변화, 전세/매매 건수비 변화)가 매매가 변화·매매건수yoy를 k개월 앞서는지 상호상관(-6..+6), 그랜저 인과(양방향 p=2,4,6)."""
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
    d["mi"] = (d["dt"].dt.year - 2018) * 12 + d["dt"].dt.month - 1
    d["key"] = d["region"].astype(str) + "|" + d["dong"].astype(str) + "|" + d["danji"].astype(str) + "|" + d["size"].round(0).astype("Int64").astype(str)
    return d
tr = base(tr); tr = tr[tr["dealing_type"].fillna("") != "직거래"]
if "cdeal_type" in tr.columns: tr = tr[tr["cdeal_type"].fillna("").astype(str).str.strip() == ""]
tr["v"] = pd.to_numeric(tr["price"], errors="coerce"); tr = tr[tr["v"] > 0]
rt = base(rt); rt["dep"] = pd.to_numeric(rt["deposit"], errors="coerce"); rt["mr"] = pd.to_numeric(rt["monthly_rent"], errors="coerce").fillna(0); rt = rt.dropna(subset=["dep"])
MHI = (2026 - 2018) * 12 + 11   # 2026-12 포함
def cnt(d, s):   # 건수 ÷ 수집된 일수 = 하루 평균(마지막 달은 마지막 거래일까지의 일수), 자료는 하나도 빼지 않음
    last = d["dt"].max(); lm = int((last.year - 2018) * 12 + last.month - 1); c = d[d["sido"] == s].groupby("mi").size().to_dict(); o = {}
    for t, v in c.items():
        y, m = 2018 + t // 12, t % 12 + 1; dim = pd.Timestamp(year=y, month=m, day=1).days_in_month
        o[t] = v / (last.day if t == lm else dim)
    return o
S = {}
jeo = rt[rt["mr"] == 0]; wol = rt[rt["mr"] > 0]
# 매매가 월 변화(같은 키)
M = tr.groupby(["key", "sido", "mi"])["v"].median().rename("v").reset_index(); P = M.copy(); P["mi"] += 1
m = M.merge(P, on=["key", "sido", "mi"], suffixes=("", "_p")); m["g"] = np.log(m["v"] / m["v_p"]); m = m[m["g"].abs() < 0.3]
G = m.groupby(["sido", "mi"])["g"].agg(["median", "count"]).reset_index()
# 전세가율: 월별 키의 직전 6개월(포함) 전세 보증금 중앙 ÷ 매매가 중앙
def roll(d, col):
    parts = [d[["key", "sido", "mi", col]].assign(t=d["mi"] + o) for o in range(6)]
    return pd.concat(parts).groupby(["key", "sido", "t"])[col].median().rename(col + "_r").reset_index().rename(columns={"t": "mi"})
Rj = roll(jeo, "dep"); Rs = roll(tr.rename(columns={"v": "pv"}), "pv"); Rs["mi"] = Rs["mi"] + 6   # 분모: 6개월 전에 끝나는 창(t-11~t-6)
R = Rj.merge(Rs, on=["key", "sido", "mi"]); R["ratio"] = R["dep_r"] / R["pv_r"]; R = R[(R["ratio"] > 0.2) & (R["ratio"] < 1.2)]
RR = R.groupby(["sido", "mi"])["ratio"].agg(["median", "count"]).reset_index()
out = {"series": {}}
for s in CAP:
    a = {"sale_n": cnt(tr, s), "jeonse_n": cnt(jeo, s), "wolse_n": cnt(wol, s)}
    a["sale_g"] = {int(r.mi): float(r["median"]) for _, r in G[(G["sido"] == s) & (G["count"] >= 50)].iterrows()}
    a["ratio"] = {int(r.mi): float(r["median"]) for _, r in RR[(RR["sido"] == s) & (RR["count"] >= 50)].iterrows()}
    out["series"][s] = {k: {str(t): v for t, v in d.items()} for k, d in a.items()}
def lg(d): return {t: np.log(v) for t, v in d.items() if v > 0}
def yoy(d): return {t: d[t] - d[t - 12] for t in d if (t - 12) in d}
def mom_ds(d):
    x = {t: d[t] - d[t - 1] for t in d if (t - 1) in d}; by = {}
    for t, v in x.items(): by.setdefault(t % 12, []).append(v)
    mu = {k: np.mean(v) for k, v in by.items()}; return {t: v - mu[t % 12] for t, v in x.items()}
def deseason(d):
    by = {}
    for t, v in d.items(): by.setdefault(t % 12, []).append(v)
    mu = {k: np.mean(v) for k, v in by.items()}; return {t: v - mu[t % 12] for t, v in d.items()}
def xcorr(a, b, lo, hi, ks):
    o = {}
    for k in ks:
        p = [(a[t], b[t + k]) for t in range(lo, hi + 1) if t in a and (t + k) in b]
        if len(p) >= 40: o[k] = {"corr": float(np.corrcoef([x for x, _ in p], [y for _, y in p])[0, 1]), "n": len(p)}
    return o
def granger(y, x, p, lo, hi):
    ts = [t for t in range(lo + p, hi + 1) if all(((t - i) in y and (t - i) in x) for i in range(0, p + 1))]
    if len(ts) < 40: return None
    Y = np.array([y[t] for t in ts]); L = lambda d: np.array([[d[t - i] for i in range(1, p + 1)] for t in ts])
    Xr = np.c_[np.ones(len(ts)), L(y)]; Xu = np.c_[Xr, L(x)]
    rss = lambda X: float(((Y - X @ np.linalg.lstsq(X, Y, rcond=None)[0]) ** 2).sum())
    r, u = rss(Xr), rss(Xu); dfd = len(ts) - Xu.shape[1]; F = ((r - u) / p) / (u / dfd)
    return {"p": p, "F": float(F), "pval": float(1 - stats.f.cdf(F, p, dfd)), "n": len(ts)}
LO = 14
res = {}
for s in CAP:
    a = out["series"][s]; ci = lambda k: {int(t): v for t, v in a[k].items() if int(t) <= MHI}
    sn, jn, wn = ci("sale_n"), ci("jeonse_n"), ci("wolse_n"); sg = deseason(ci("sale_g")); ratio = ci("ratio")
    ratio_d = {t: ratio[t] - ratio[t - 1] for t in ratio if (t - 1) in ratio}; ratio_d = deseason(ratio_d); ratio_l = deseason(ratio)
    lsn, ljn, lwn = lg(sn), lg(jn), lg(wn)
    share = {t: wn[t] / (wn[t] + jn[t]) for t in wn if t in jn}; share_d = deseason({t: share[t] - share[t - 1] for t in share if (t - 1) in share})
    cand = {"전세건수mom": mom_ds(ljn), "월세건수mom": mom_ds(lwn), "월세비중변화": share_d, "전세가율(분리)변화": ratio_d, "전세가율(분리)수준": ratio_l}
    tgt = {"매매가변화": sg, "매매건수mom": mom_ds(lsn)}
    r = {}
    for cn, c in cand.items():
        for tn, t in tgt.items():
            r[cn + "→" + tn] = {"xcorr": xcorr(c, t, LO, MHI, range(-6, 7)), "granger_fwd": [granger(t, c, p, LO, MHI) for p in (2, 3, 4)], "granger_rev": [granger(c, t, p, LO, MHI) for p in (2, 3, 4)]}
    res[s] = r
out["tests"] = res; out["lastMonthIncluded"] = "2026-12(거래량은 하루 평균)"; out["snapshot"] = datetime.now(timezone.utc).isoformat()
json.dump(out, open("market-flow7.json", "w", encoding="utf-8"), ensure_ascii=False); print("완료")
