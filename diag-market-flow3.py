"""📊 월세 비중·중앙값 주별 추이(최근 주 포함, 2027-01-02, 사용자 요청). 서울·경기·인천 아파트 전월세 원자료, 최근 16주 + 같은 주 작년(연 환절기 비교).
주별: 전월세 건수·월세 건수·월세 비중, 월세 중앙값·보증금 중앙값(월세 거래), 전세 ㎡당 보증금 중앙값,
같은 단지·평형 기준 '환산보증금'(보증금 + 월세×12÷0.05, 전환율 5% 가정) 비율(직전 365~30일 중앙값 대비)의 주별 중앙값 - 월세·전세를 같은 단위로 본 임차료 흐름. 읽기 전용."""
import os, json, importlib.util
from datetime import datetime, timezone
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("cyc", os.path.join(HERE, "analyze-cycle.py"))
cyc = importlib.util.module_from_spec(_s); _s.loader.exec_module(cyc)
avm = cyc.avm
CAP = ("서울", "경기", "인천")
rt = avm.fetch_all_rows("house_rent", cols="region,dong,danji,deposit,monthly_rent,size,deal_date", extra_filter="&deal_date=gte.20250101")
snap = datetime.now(timezone.utc).isoformat(); print("스냅샷", snap, len(rt), flush=True)
d = rt.copy(); d["sido"] = d["region"].astype(str).str[:2]; d = d[d["sido"].isin(CAP)].copy()
d["size"] = pd.to_numeric(d["size"], errors="coerce"); d["dd"] = pd.to_numeric(d["deal_date"], errors="coerce")
d["dt"] = pd.to_datetime(d["dd"].astype("Int64").astype(str), format="%Y%m%d", errors="coerce")
d["dep"] = pd.to_numeric(d["deposit"], errors="coerce"); d["mr"] = pd.to_numeric(d["monthly_rent"], errors="coerce").fillna(0)
d = d.dropna(subset=["dt", "size", "dep"]); d["wk"] = d["dt"] + pd.to_timedelta(6 - d["dt"].dt.weekday, unit="D")
d["key"] = d["region"].astype(str) + "|" + d["dong"].astype(str) + "|" + d["danji"].astype(str) + "|" + d["size"].round(0).astype("Int64").astype(str)
d["eq"] = d["dep"] + d["mr"] * 12 / 0.05
mx = d["dt"].max(); start = mx - pd.Timedelta(days=16 * 7); ystart = start - pd.Timedelta(days=364); yend = mx - pd.Timedelta(days=364)
def ratios(x, lo):
    x = x.sort_values("dt"); out = []
    for k, g in x.groupby("key"):
        if len(g) < 2: continue
        t = g["dt"].values; v = g["eq"].values
        for i in np.where(t >= np.datetime64(lo))[0]:
            m = (t < t[i] - np.timedelta64(30, "D")) & (t >= t[i] - np.timedelta64(365, "D"))
            if m.sum() >= 1 and v[i] > 0: out.append((g["wk"].values[i], v[i] / np.median(v[m])))
    return pd.DataFrame(out, columns=["wk", "r"])
res = {"snapshot": snap, "lastDeal": str(mx.date())}
for s in CAP:
    a = d[d["sido"] == s]; rows = {}
    for tag, lo, hi in (("now", start, mx), ("lastyear", ystart, yend)):
        b = a[(a["dt"] >= lo) & (a["dt"] <= hi)]; r = ratios(a[(a["dt"] <= hi)], lo) if len(b) else pd.DataFrame(columns=["wk", "r"])
        rr = r.groupby("wk")["r"].median() if len(r) else pd.Series(dtype=float)
        for wk, g in b.groupby("wk"):
            w = g[g["mr"] > 0]; j = g[g["mr"] == 0]
            rows[f"{tag}|{wk.date()}"] = {"n": int(len(g)), "wolse_n": int(len(w)), "share": float(len(w) / len(g)), "wolse_med": float(w["mr"].median()) if len(w) else None, "wolse_dep_med": float(w["dep"].median()) if len(w) else None,
                                         "jeonse_dpm": float((j["dep"] / j["size"]).median()) if len(j) else None, "eq_ratio": float(rr.get(wk)) if wk in rr.index else None}
    res[s] = rows
json.dump(res, open("market-flow3.json", "w", encoding="utf-8"), ensure_ascii=False); print("완료")
