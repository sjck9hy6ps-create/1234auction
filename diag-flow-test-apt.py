"""📊 동(洞) 흐름 ↔ 실현 결과 시험용 신호 계산(아파트, 2027-01-02, 읽기 전용·저장 없음).
낙찰사례(bidCases, 공개 API)마다 '낙찰일 37일 전(앱이 사례를 재계산한 기준일과 같은 무렵)'까지의 실거래만으로 동·시군구 흐름(가격 3개월/직전 6개월, 거래량 3개월/직전 3개월, 전세)을 계산해
id → 신호로 내보낸다(주소·사건번호는 내보내지 않음). 실현 결과와의 대조는 로컬에서(앱 실제 판정 rows와 id로 연결).
한계: 기준일 이후에 늦게 신고된 거래가 지금 자료엔 들어 있어(미래 정보 약간) 기준일 직전 몇 주 건수는 당시보다 많을 수 있음."""
import os, json, importlib.util, re
from datetime import datetime, timedelta
import numpy as np, pandas as pd, requests
HERE = os.path.dirname(os.path.abspath(__file__))
def load(name, fn):
    s = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn)); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
cmt = load("cmt", "compute-market-trend.py"); avm = cmt.avm
from lawd_codes_py import LAWD_CODES
SD = {'서울특별시':'서울','부산광역시':'부산','대구광역시':'대구','인천광역시':'인천','광주광역시':'광주','대전광역시':'대전','울산광역시':'울산','세종특별자치시':'세종','경기도':'경기','강원도':'강원','강원특별자치도':'강원','충청북도':'충북','충청남도':'충남','전라북도':'전북','전북특별자치도':'전북','전라남도':'전남','경상북도':'경북','경상남도':'경남','제주특별자치도':'제주'}
def nz(x): return x[:-1] if len(x) > 2 and x.endswith('시') else x
IDX = {}
for c, n in LAWD_CODES:
    t = n.split(); sd = '전남광주' if t[0] in ('전남', '광주', '전남광주') else t[0]; IDX.setdefault(sd, []).append((c, [nz(x) for x in t[1:]]))
def lawd_of(addr):
    t = (addr or '').split()
    if len(t) < 2: return None
    sd = SD.get(t[0], t[0][:2]); sd = '전남광주' if sd in ('전남', '광주') else sd
    rest = set(nz(x) for x in t[1:4]); best = None
    for c, nm in IDX.get(sd, []):
        if nm and all(x in rest for x in nm) and (best is None or len(nm) > len(best[1])): best = (c, nm)
    return best[0] if best else None
name2code = {n: c for c, n in LAWD_CODES}
SINCE = os.environ.get("SINCE", "2025-01-01")
S0 = "20240101"
def dong_key(d):
    t = str(d or "").strip().split(); return t[-1] if t else ""

bc = requests.get("https://1234auction.vercel.app/api/auction?kind=bidCases", timeout=300).json()
cases = []
for c in bc:
    if "아파트" not in (c.get("propertyType") or "") or not c.get("finalBidPrice") or (c.get("saleDate") or "") < SINCE: continue
    l = lawd_of(c.get("addrJibun"));
    if not l: continue
    cases.append({"id": c["id"], "lawd": l, "dk": l + "|" + dong_key(c.get("dong")), "cut": pd.Timestamp(c["saleDate"]) - pd.Timedelta(days=37)})
print("대상 사례", len(cases), flush=True)

a = avm.fetch_all_rows("house_trades", cols="region,dong,danji,price,size,deal_date,dealing_type", extra_filter=f"&deal_date=gte.{S0}")
a = cmt.prep(a, "sale", True); a = a[a["dealing_type"].fillna("") != "직거래"]
if "cdeal_type" in a.columns: a = a[a["cdeal_type"].fillna("").astype(str).str.strip() == ""]
a["v"] = pd.to_numeric(a["price"], errors="coerce"); S = a[a["v"] > 0].copy()
r = avm.fetch_all_rows("house_rent", cols="region,dong,danji,deposit,monthly_rent,size,deal_date", extra_filter=f"&deal_date=gte.{S0}")
r = cmt.prep(r, "rent", True); r["dep"] = pd.to_numeric(r["deposit"], errors="coerce"); r["mr"] = pd.to_numeric(r["monthly_rent"], errors="coerce").fillna(0); R = r.dropna(subset=["dep"]); R = R[R["mr"] == 0].copy()
for df in (S, R):
    df["lawd"] = df["region"].map(name2code); df = df.dropna(subset=["lawd"])
S = S.dropna(subset=["lawd"]).copy(); R = R.dropna(subset=["lawd"]).copy()
for df in (S, R):
    df["dk"] = df["lawd"].astype(str) + "|" + df["dong"].map(dong_key); df["mi"] = df["dt"].dt.year * 12 + df["dt"].dt.month - 1
print("거래", len(S), "전세", len(R), flush=True)

def nmed(X):
    import warnings; warnings.simplefilter("ignore"); return np.nanmedian(X, axis=1)
def signals(S, R, D):
    S = S[S["dt"] <= D]; R = R[R["dt"] <= D]
    t = D.year * 12 + D.month - 1; fac = D.days_in_month / D.day
    def levels(df, col):
        g = df[df["mi"] > t - 12]
        M = g.groupby(["key", "mi"])[col].median().unstack().reindex(columns=range(t - 11, t + 1)); N = g.groupby(["key", "mi"])[col].size().unstack().reindex(columns=range(t - 11, t + 1)).fillna(0)
        N.iloc[:, -1] = N.iloc[:, -1] * fac; Mv, Nv = M.values, N.values
        px = nmed(Mv[:, 9:12]) / nmed(Mv[:, 3:9]) - 1   # 최근 3개월(t-2..t) vs 직전 6개월(t-8..t-3)
        meta = g.drop_duplicates("key").set_index("key").reindex(M.index)[["dk", "lawd"]]
        return pd.DataFrame({"px": px, "vn": Nv[:, 9:12].sum(1), "vo": Nv[:, 6:9].sum(1), "dk": meta["dk"].values, "lawd": meta["lawd"].values}, index=M.index)
    A = levels(S, "v"); B = levels(R, "dep"); out = {}
    for lev, col in (("D", "dk"), ("L", "lawd")):
        x = A.dropna(subset=["px"]).groupby(col)["px"].agg(["median", "count"]); v = A.groupby(col)[["vn", "vo"]].sum(); jx = B.dropna(subset=["px"]).groupby(col)["px"].median()
        jv = B.groupby(col)[["vn", "vo"]].sum(); d = {}
        for k in v.index:
            px = float(x.loc[k, "median"]) if k in x.index and x.loc[k, "count"] >= 3 else None
            vo = float(v.loc[k, "vo"]); vol = float(v.loc[k, "vn"]) / vo - 1 if vo >= 6 else None
            jvo = float(jv.loc[k, "vo"]) if k in jv.index else 0; jvol = float(jv.loc[k, "vn"]) / jvo - 1 if jvo >= 6 else None
            d[k] = {"px": px, "vol": vol, "n3": float(v.loc[k, "vn"]), "nk": int(x.loc[k, "count"]) if k in x.index else 0, "jpx": float(jx[k]) if k in jx.index else None, "jvol": jvol}
        out[lev] = d
    return out

res = {}; weeks = {}
for c in cases: weeks.setdefault((c["cut"] - pd.Timedelta(days=c["cut"].weekday())).normalize() + pd.Timedelta(days=6), []).append(c)   # 그 주 일요일까지의 자료
for i, (D, cs) in enumerate(sorted(weeks.items())):
    Dm = min(D, S["dt"].max()); sig = signals(S, R, Dm)
    for c in cs: res[c["id"]] = {"D": sig["D"].get(c["dk"]), "L": sig["L"].get(c["lawd"]), "asof": str(Dm.date())}
    if i % 10 == 0: print(f"  주 {i + 1}/{len(weeks)} {Dm.date()} 사례 {len(cs)}", flush=True)
json.dump(res, open("flow-test-apt.json", "w"), ensure_ascii=False, default=float); print("완료", len(res))
