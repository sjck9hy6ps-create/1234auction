"""📊 전월세·매매 원자료로 시장 흐름 집계(2027-01-02, 사용자: 자동수집된 전월세·매매로 흐름을 평가).
읽기 전용·저장 없음. 서울·경기·인천 아파트, 2024-01부터 월별: 매매 건수·평당가 중앙값(전용 55~90㎡, 직거래·해제 제외),
전세(월세 0) 건수·㎡당 보증금 중앙값, 월세(월세>0) 건수·월세 중앙값·보증금 중앙값, 월세 비중, 전세가율(같은 평형대 중앙값 비), 최근 12주 주별 건수.
결과: market-flow.json(artifact)"""
import os, json, importlib.util
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("cyc", os.path.join(HERE, "analyze-cycle.py"))
cyc = importlib.util.module_from_spec(_s); _s.loader.exec_module(cyc)
avm = cyc.avm
CAP = ("서울", "경기", "인천")
tr = avm.fetch_all_rows("house_trades", cols="region,dong,danji,price,size,deal_date,dealing_type,cdeal_type", extra_filter="&deal_date=gte.20240101")
rt = avm.fetch_all_rows("house_rent", cols="region,dong,danji,deposit,monthly_rent,size,deal_date", extra_filter="&deal_date=gte.20240101")
print("매매", len(tr), "전월세", len(rt), flush=True)
for d in (tr, rt):
    d["sido"] = d["region"].astype(str).str[:2]
    d["size"] = pd.to_numeric(d["size"], errors="coerce"); d["dd"] = pd.to_numeric(d["deal_date"], errors="coerce")
    d["ym"] = (d["dd"] // 100).astype("Int64")
    d["dt"] = pd.to_datetime(d["dd"].astype("Int64").astype(str), format="%Y%m%d", errors="coerce")
tr = tr[tr["sido"].isin(CAP)]; rt = rt[rt["sido"].isin(CAP)]
tr = tr[tr["dealing_type"].fillna("") != "직거래"]
if "cdeal_type" in tr.columns: tr = tr[tr["cdeal_type"].fillna("").astype(str).str.strip() == ""]
tr["price"] = pd.to_numeric(tr["price"], errors="coerce")
rt["dep"] = pd.to_numeric(rt["deposit"], errors="coerce"); rt["mr"] = pd.to_numeric(rt["monthly_rent"], errors="coerce").fillna(0)
band = lambda d: d[(d["size"] >= 55) & (d["size"] <= 90)]
out = {}
for s in CAP:
    a = tr[tr["sido"] == s]; b = rt[rt["sido"] == s]
    ab = band(a); bb = band(b)
    rows = {}
    for ym in sorted(set(a["ym"].dropna().astype(int)) | set(b["ym"].dropna().astype(int))):
        x = ab[ab["ym"] == ym]; j = bb[(bb["ym"] == ym) & (bb["mr"] == 0)]; w = bb[(bb["ym"] == ym) & (bb["mr"] > 0)]
        pm = float((x["price"] / x["size"]).median()) if len(x) else None
        jm = float((j["dep"] / j["size"]).median()) if len(j) else None
        rows[str(ym)] = {"sale_n": int((a["ym"] == ym).sum()), "sale_ppm": pm, "jeonse_n": int(((b["ym"] == ym) & (b["mr"] == 0)).sum()), "jeonse_dpm": jm,
                         "wolse_n": int(((b["ym"] == ym) & (b["mr"] > 0)).sum()), "wolse_rent_med": float(w["mr"].median()) if len(w) else None, "wolse_dep_med": float(w["dep"].median()) if len(w) else None,
                         "wolse_share": float(((b["ym"] == ym) & (b["mr"] > 0)).sum() / max(1, (b["ym"] == ym).sum())), "jeonse_ratio": (jm / pm) if (pm and jm) else None}
    mx = a["dt"].max(); wk = {}
    for k in range(12):
        lo = mx - pd.Timedelta(days=7 * (k + 1)); hi = mx - pd.Timedelta(days=7 * k)
        wk[str(hi.date())] = {"sale": int(((a["dt"] > lo) & (a["dt"] <= hi)).sum()), "jeonse": int(((b["dt"] > lo) & (b["dt"] <= hi) & (b["mr"] == 0)).sum()), "wolse": int(((b["dt"] > lo) & (b["dt"] <= hi) & (b["mr"] > 0)).sum())}
    out[s] = {"monthly": rows, "weekly": wk, "lastSale": str(mx.date()), "lastRent": str(b["dt"].max().date())}
json.dump(out, open("market-flow.json", "w", encoding="utf-8"), ensure_ascii=False)
print("완료", {s: len(v["monthly"]) for s, v in out.items()})
