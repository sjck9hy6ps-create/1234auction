"""📊 ① 전월세 전환율 실측 ② 임차료→매매 선행성 검증(2027-01-02, 사용자: 자료가 충분한데 왜 가정·미검증이냐). 읽기 전용.
서울·경기·인천 아파트 2018-01~. 키=시도|동|단지|전용㎡ 반올림.
① 전환율 r = 월세×12 ÷ (같은 키·같은 분기 전세 보증금 중앙값 − 그 월세 거래의 보증금), 2%~15%만. 시도·분기별 중앙값.
② 3개월 창 중앙값의 직전 3개월 창 대비 변화율(키별)을 시도·월별 중앙값으로: 매매(g_sale), 전세(보증금), 임차료 환산(보증금+월세×12÷그 분기 r, g_rent).
   상호상관 corr(g_rent(t), g_sale(t+k)) k=-6..+12개월, 변화율 자체·전년동월 기준 두 가지, 2019~2026-11.
③ 최근 16주 환산보증금 비율(측정 전환율 사용). 결과 market-flow4.json"""
import os, json, importlib.util
from datetime import datetime, timezone
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("cyc", os.path.join(HERE, "analyze-cycle.py"))
cyc = importlib.util.module_from_spec(_s); _s.loader.exec_module(cyc)
avm = cyc.avm
CAP = ("서울", "경기", "인천")
FLT = "&deal_date=gte.20180101&or=(region.like.서울*,region.like.경기*,region.like.인천*)"
tr = avm.fetch_all_rows("house_trades", cols="region,dong,danji,price,size,deal_date,dealing_type,cdeal_type", extra_filter=FLT)
print("매매", len(tr), flush=True)
rt = avm.fetch_all_rows("house_rent", cols="region,dong,danji,deposit,monthly_rent,size,deal_date", extra_filter=FLT)
print("전월세", len(rt), flush=True)
snap = datetime.now(timezone.utc).isoformat()
def base(d):
    d["sido"] = d["region"].astype(str).str[:2]; d = d[d["sido"].isin(CAP)].copy()
    d["size"] = pd.to_numeric(d["size"], errors="coerce"); d["dd"] = pd.to_numeric(d["deal_date"], errors="coerce")
    d = d.dropna(subset=["size", "dd"]).copy()
    d["dt"] = pd.to_datetime(d["dd"].astype("Int64").astype(str), format="%Y%m%d", errors="coerce"); d = d.dropna(subset=["dt"])
    d["mi"] = (d["dt"].dt.year - 2018) * 12 + d["dt"].dt.month - 1; d["q"] = d["mi"] // 3
    d["key"] = d["region"].astype(str) + "|" + d["dong"].astype(str) + "|" + d["danji"].astype(str) + "|" + d["size"].round(0).astype("Int64").astype(str)
    return d
tr = base(tr); tr = tr[tr["dealing_type"].fillna("") != "직거래"]
if "cdeal_type" in tr.columns: tr = tr[tr["cdeal_type"].fillna("").astype(str).str.strip() == ""]
tr["v"] = pd.to_numeric(tr["price"], errors="coerce")
rt = base(rt); rt["dep"] = pd.to_numeric(rt["deposit"], errors="coerce"); rt["mr"] = pd.to_numeric(rt["monthly_rent"], errors="coerce").fillna(0); rt = rt.dropna(subset=["dep"])
# ① 전환율
J = rt[rt["mr"] == 0].groupby(["key", "q"])["dep"].median().rename("J").reset_index()
Wm = rt[rt["mr"] > 0].merge(J, on=["key", "q"], how="inner"); Wm = Wm[(Wm["J"] - Wm["dep"]) > 0]
Wm["r"] = Wm["mr"] * 12 / (Wm["J"] - Wm["dep"]); Wm = Wm[(Wm["r"] > 0.02) & (Wm["r"] < 0.15)]
rate = Wm.groupby(["sido", "q"])["r"].agg(["median", "count"]).reset_index()
RATE = {(r.sido, int(r.q)): float(r["median"]) for _, r in rate.iterrows()}
out = {"snapshot": snap, "rate": {s: {str(int(r.q)): {"r": float(r["median"]), "n": int(r["count"])} for _, r in rate[rate["sido"] == s].iterrows()} for s in CAP}}
print("전환율 표본", len(Wm), flush=True)
last4 = {s: float(np.median([RATE[(s, q)] for q in sorted(k[1] for k in RATE if k[0] == s)[-4:]])) for s in CAP}; out["rate_last4q"] = last4
qmax = int(rt["q"].max())
def rq(s, q): return RATE.get((s, q), last4[s]) if (s, q) in RATE else last4[s]
rt["eq"] = rt["dep"] + rt["mr"] * 12 / pd.Series([rq(s, q) for s, q in zip(rt["sido"], rt["q"])], index=rt.index)
# ② 변화율
def g3(d, col):
    x = d[["key", "sido", "mi", col]].dropna(); x = x[x[col] > 0]
    parts = [x.assign(t=x["mi"] + o) for o in (0, 1, 2)]
    W = pd.concat(parts).groupby(["key", "sido", "t"])[col].median().rename("w").reset_index()
    P = W.copy(); P["t"] = P["t"] + 3; m = W.merge(P, on=["key", "sido", "t"], suffixes=("", "_p"))
    m["g"] = m["w"] / m["w_p"] - 1; m = m[(m["g"].abs() < 0.5)]
    # 전년동월 기준(12개월 전 창 대비)
    P12 = W.copy(); P12["t"] = P12["t"] + 12; y = W.merge(P12, on=["key", "sido", "t"], suffixes=("", "_p")); y["g"] = y["w"] / y["w_p"] - 1; y = y[(y["g"].abs() < 1.0)]
    return m.groupby(["sido", "t"])["g"].agg(["median", "count"]), y.groupby(["sido", "t"])["g"].agg(["median", "count"])
S3, S12 = g3(tr, "v"); R3, R12 = g3(rt, "eq"); J3, J12 = g3(rt[rt["mr"] == 0], "dep")
ser = {}
for s in CAP:
    ser[s] = {}
    for nm, A, B in (("sale", S3, S12), ("rent_eq", R3, R12), ("jeonse", J3, J12)):
        a = A.xs(s, level="sido") if s in A.index.get_level_values(0) else pd.DataFrame(); b = B.xs(s, level="sido") if s in B.index.get_level_values(0) else pd.DataFrame()
        ser[s][nm] = {"g3": {int(t): float(v["median"]) for t, v in a.iterrows() if v["count"] >= 30}, "g12": {int(t): float(v["median"]) for t, v in b.iterrows() if v["count"] >= 30}}
out["series"] = ser
# 상호상관
def xc(a, b, lo, hi, ks):
    ts = [t for t in range(lo, hi + 1) if t in a]; res = {}
    for k in ks:
        p = [(a[t], b[t + k]) for t in ts if (t + k) in b]
        if len(p) >= 36: res[k] = {"corr": float(np.corrcoef([x for x, _ in p], [y for _, y in p])[0, 1]), "n": len(p)}
    return res
lo, hi = 12 * 1 + 0, (2026 - 2018) * 12 + 11   # 2026-12 포함(자료 있는 달 전부)
out["xcorr"] = {s: {nm: {"rent_eq_to_sale": xc(ser[s]["rent_eq"][nm], ser[s]["sale"][nm], lo, hi, range(-6, 13)), "jeonse_to_sale": xc(ser[s]["jeonse"][nm], ser[s]["sale"][nm], lo, hi, range(-6, 13))} for nm in ("g3", "g12")} for s in CAP}
# 변화 방향 예측(둔화→둔화): 임차료 g3가 3개월 전보다 낮아진 달(t), 매매 g3가 k개월 뒤 3개월 전보다 낮아질 확률
def dirtest(s, k):
    r = ser[s]["rent_eq"]["g3"]; sa = ser[s]["sale"]["g3"]; n = h = 0; base_h = bn = 0
    for t in range(lo + 3, hi - k):
        if t in r and (t - 3) in r and (t + k) in sa and (t + k - 3) in sa:
            dec = r[t] < r[t - 3]; sd = sa[t + k] < sa[t + k - 3]
            bn += 1; base_h += sd
            if dec: n += 1; h += sd
    return {"rent_slows_n": n, "then_sale_slows": h, "base_n": bn, "base_slows": base_h}
out["dirtest"] = {s: {str(k): dirtest(s, k) for k in (3, 6, 9)} for s in CAP}
# ③ 최근 16주 환산보증금 비율(측정 전환율)
mx = rt["dt"].max(); start = mx - pd.Timedelta(days=16 * 7)
rt["wk"] = rt["dt"] + pd.to_timedelta(6 - rt["dt"].dt.weekday, unit="D")
rt["eq2"] = rt["dep"] + rt["mr"] * 12 / rt["sido"].map(last4)
wk = {}
for s in CAP:
    x = rt[rt["sido"] == s].sort_values("dt"); rows = []
    for k, g in x.groupby("key"):
        if len(g) < 2: continue
        t = g["dt"].values; v = g["eq2"].values
        for i in np.where(t >= np.datetime64(start))[0]:
            m = (t < t[i] - np.timedelta64(30, "D")) & (t >= t[i] - np.timedelta64(365, "D"))
            if m.sum() >= 1 and v[i] > 0: rows.append((g["wk"].values[i], v[i] / np.median(v[m])))
    r = pd.DataFrame(rows, columns=["wk", "r"]).groupby("wk")["r"].agg(["median", "count"])
    wk[s] = {str(pd.Timestamp(k).date()): {"ratio": float(v["median"]), "pairs": int(v["count"])} for k, v in r.iterrows()}
out["weekly_eq"] = wk; out["lastDeal"] = str(mx.date())
json.dump(out, open("market-flow4.json", "w", encoding="utf-8"), ensure_ascii=False); print("완료")
