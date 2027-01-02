"""📊 최근 주 포함 '같은 단지·같은 평형 기준' 주별 가격 흐름(2027-01-02, 사용자: 최근 2주가 시세 파악에 가장 중요, 제외 근거 없음).
구성 변화를 없애려고 단지·평형(㎡ 반올림)별 기준값 = 그 거래일 이전 365~30일 같은 단지·평형 거래 중앙값, 각 거래의 기준 대비 비율의 주별 중앙값.
매매(직거래·해제 제외)·전세(월세 0, 보증금)·월세(월세>0, 월세액, 같은 단지·평형·보증금 무관) 각각. 최근 16주, 서울·경기·인천 아파트. 주 기준=거래일이 속한 주(월~일) 끝일.
집계 시각(수집 스냅샷)도 기록해 나중에 같은 주 건수를 다시 세면 신고 지연분이 실측됨. 읽기 전용."""
import os, json, importlib.util
from datetime import datetime, timezone
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("cyc", os.path.join(HERE, "analyze-cycle.py"))
cyc = importlib.util.module_from_spec(_s); _s.loader.exec_module(cyc)
avm = cyc.avm
CAP = ("서울", "경기", "인천")
tr = avm.fetch_all_rows("house_trades", cols="region,dong,danji,price,size,deal_date,dealing_type,cdeal_type", extra_filter="&deal_date=gte.20250101")
rt = avm.fetch_all_rows("house_rent", cols="region,dong,danji,deposit,monthly_rent,size,deal_date", extra_filter="&deal_date=gte.20250101")
snap = datetime.now(timezone.utc).isoformat(); print("스냅샷", snap, len(tr), len(rt), flush=True)
def prep(d):
    d["sido"] = d["region"].astype(str).str[:2]; d = d[d["sido"].isin(CAP)].copy()
    d["size"] = pd.to_numeric(d["size"], errors="coerce"); d["dd"] = pd.to_numeric(d["deal_date"], errors="coerce")
    d["dt"] = pd.to_datetime(d["dd"].astype("Int64").astype(str), format="%Y%m%d", errors="coerce")
    d["key"] = d["region"].astype(str) + "|" + d["dong"].astype(str) + "|" + d["danji"].astype(str) + "|" + d["size"].round(0).astype("Int64").astype(str)
    d["wk"] = d["dt"] + pd.to_timedelta(6 - d["dt"].dt.weekday, unit="D")
    return d.dropna(subset=["dt", "size"])
tr = prep(tr); tr = tr[tr["dealing_type"].fillna("") != "직거래"]
if "cdeal_type" in tr.columns: tr = tr[tr["cdeal_type"].fillna("").astype(str).str.strip() == ""]
tr["v"] = pd.to_numeric(tr["price"], errors="coerce")
rt = prep(rt); rt["dep"] = pd.to_numeric(rt["deposit"], errors="coerce"); rt["mr"] = pd.to_numeric(rt["monthly_rent"], errors="coerce").fillna(0)
J = rt[rt["mr"] == 0].copy(); J["v"] = J["dep"]; Wm = rt[rt["mr"] > 0].copy(); Wm["v"] = Wm["mr"]
mx = max(tr["dt"].max(), rt["dt"].max()); start = mx - pd.Timedelta(days=16 * 7)
def ratios(d):
    d = d.dropna(subset=["v"]); d = d[d["v"] > 0].sort_values("dt")
    out = []
    for k, g in d.groupby("key"):
        if len(g) < 2: continue
        t = g["dt"].values; v = g["v"].values
        for i in np.where(g["dt"].values >= np.datetime64(start))[0]:
            m = (t < t[i] - np.timedelta64(30, "D")) & (t >= t[i] - np.timedelta64(365, "D"))
            if m.sum() >= 1: out.append((g["wk"].values[i], g["sido"].values[i], v[i] / np.median(v[m])))
    return pd.DataFrame(out, columns=["wk", "sido", "r"])
res = {"snapshot": snap, "lastDeal": str(mx.date())}
for nm, d in (("sale", tr), ("jeonse", J), ("wolse", Wm)):
    cnt = d[d["dt"] >= start].groupby(["sido", "wk"]).size()
    r = ratios(d); res[nm] = {}
    for s in CAP:
        x = r[r["sido"] == s].groupby("wk")["r"].agg(["median", "count"])
        res[nm][s] = {str(pd.Timestamp(k).date()): {"ratio": float(v["median"]), "pairs": int(v["count"]), "n": int(cnt.get((s, k), 0))} for k, v in x.iterrows()}
json.dump(res, open("market-flow2.json", "w", encoding="utf-8"), ensure_ascii=False); print("완료")
