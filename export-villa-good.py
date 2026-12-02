"""빌라 '생활권에서 좋은 집' 상대 점수 시험(2026-12-02, 측정 전용·앱 불변).
사용자: 이 정도 매물은 좋은 집이라는 상대 평가 - 잘 거래되는 평형, 잘 거래되는 예상매도가, 생활권에서 좋은 연식.
경매 사건마다 낙찰 35일 전까지 생활권(반경 500m, 거래 30건 미만이면 1km)의 최근 24개월 거래로:
 A 평형 인기 = 그 평형(±7.5㎡) 거래 비중 ÷ 생활권에서 가장 많이 거래되는 평형의 비중 (0~1)
 B 가격 인기 = 예상매도가(±15%) 거래 비중 ÷ 가장 많이 거래되는 가격대 비중 (0~1)
 C 연식 = 생활권 거래 중 이 집보다 오래된 건물의 비율 (새것일수록 1)
 점수 = 세 값 평균 ×100. 지역마다 기준이 달라 한쪽 지역이 걸러지는 일이 없도록 전부 '그 생활권 안 순위'."""
import os, re, glob, json, importlib.util
import numpy as np, pandas as pd
from scipy.spatial import cKDTree
HERE = os.path.dirname(os.path.abspath(__file__))
def load(name, fn):
    s = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn)); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
bv = load("bv", "backtest-villa.py"); vf = load("vf", "analyze-villa-factors.py"); avm = bv.avm
FLT = "&or=(" + ",".join('region.like."' + n + '*"' for n in ("서울", "인천", "경기")) + ")"
raw = avm.fetch_all_rows("villa_trades", cols="region,dong,danji,bunji,road_name,main_num,sub_num,price,size,floor,deal_date,dealing_type,build_year", extra_filter="&deal_date=gte.20220101" + FLT)
df = bv.prep(raw)
cc = avm.fetch_all_rows("complex_coords", cols="cache_key,sigungu_cd,bjdong_cd,lat,lon", order_col="id", extra_filter="&or=(sigungu_cd.like.11*,sigungu_cd.like.28*,sigungu_cd.like.41*)")
cmap = {r.cache_key: (r.lat, r.lon) for r in cc.itertuples()}
mnum = pd.to_numeric(df["main_num"], errors="coerce"); snum = pd.to_numeric(df["sub_num"], errors="coerce")
base = df["dong"].fillna("").astype(str) + "|" + df["danji"].fillna("").astype(str) + "|" + df["bunji"].fillna("").astype(str) + "|" + df["road_name"].fillna("").astype(str) + "|"
k_new = (base + mnum.fillna(0).astype(int).astype(str) + "|" + snum.fillna(0).astype(int).astype(str).where(snum.fillna(0) > 0, "")).str.lower()
k_leg = (base + mnum.map(lambda v: "" if pd.isna(v) else str(int(v))) + "|" + snum.map(lambda v: "" if pd.isna(v) else str(int(v)))).str.lower()
c2 = k_new.map(cmap)
c2 = c2.where(~c2.isna(), k_leg.map(cmap))
df["lat"] = c2.map(lambda x: x[0] if isinstance(x, tuple) and x[0] else np.nan); df["lon"] = c2.map(lambda x: x[1] if isinstance(x, tuple) and x[1] else np.nan)
df["by2"] = df["build_year"].where(df["build_year"].between(1960, 2026))
G = df[df["lat"].notna()].reset_index(drop=True)
print("빌라 거래", len(df), "좌표 있는 거래", len(G), flush=True)
KM = 111.0 * np.cos(np.radians(37.5)); tree = cKDTree(np.c_[G["lat"].values * 111.0, G["lon"].values * KM])
Gsz = G["size"].values.astype(float); Gpr = G["price"].values.astype(float); Gby = G["by2"].values.astype(float); Gday = G["dt"].values
cases = {}
for f in glob.glob("vca-*/villa-cases-asof.json"):
    for x in json.load(open(f)):
        if x.get("est"): cases[x["id"]] = x
print("사건", len(cases), flush=True)
def share_ratio(vals, center, tol_abs=None, tol_rel=None, grid=None):
    n = len(vals)
    if n == 0: return np.nan, np.nan
    def sh(c): return float(np.mean(np.abs(vals - c) <= (tol_abs if tol_abs is not None else tol_rel * c)))
    own = sh(center); mx = max(sh(g) for g in grid) if len(grid) else np.nan
    return own, (own / mx if mx and mx > 0 else np.nan)
out = {}
for x in cases.values():
    if not x.get("lat") or not x.get("lon") or not x.get("area"): continue
    s = str(x["sale"]); cutd = pd.Timestamp(int(s[:4]), int(s[4:6]), int(s[6:])) - pd.Timedelta(days=35)
    lo = cutd - pd.Timedelta(days=730)
    nb = None
    for R in (0.5, 1.0):
        ids = np.array(tree.query_ball_point([x["lat"] * 111.0, x["lon"] * KM], R), int)
        if len(ids):
            m = (Gday[ids] >= np.datetime64(lo)) & (Gday[ids] < np.datetime64(cutd))
            ids = ids[m]
        if len(ids) >= 30: nb = ids; Rv = R; break
    if nb is None: continue
    # 2026-12-02 2판 시험: 반경 500m·1km 24개월 거래 수(30건 미만이어도 셈) - 생활권 거래의 절대 규모
    def _cnt(R_):
        ii = np.array(tree.query_ball_point([x["lat"] * 111.0, x["lon"] * KM], R_), int)
        if not len(ii): return 0
        mm = (Gday[ii] >= np.datetime64(lo)) & (Gday[ii] < np.datetime64(cutd)); return int(mm.sum())
    n500 = _cnt(0.5); n1000 = _cnt(1.0)
    sz = Gsz[nb]; pr = Gpr[nb]; by = Gby[nb]
    szg = np.quantile(sz, np.linspace(0.05, 0.95, 19)); prg = np.quantile(pr, np.linspace(0.05, 0.95, 19))
    shA, pA = share_ratio(sz, float(x["area"]), tol_abs=7.5, grid=szg)
    shB, pB = share_ratio(pr, float(x["est"]), tol_rel=0.15, grid=prg)
    age_ref = cutd.year
    pC = np.nan
    if x.get("by"):
        ages = age_ref - by[~np.isnan(by)]
        if len(ages) >= 10: pC = float(np.mean(ages >= (age_ref - x["by"])))   # 이 집보다 오래된(또는 같은) 거래 비율 - 새것일수록 큼
    # 검증용(점수에는 안 씀): 낙찰 35일 뒤부터 180일간 같은 생활권(같은 반경)에서 ① 전체 거래 수 ② 이 집과 비슷한(평형 ±7.5㎡·가격 ±15%) 거래 수 - 낙찰 뒤에도 이런 집이 거래되는가
    post = np.array(tree.query_ball_point([x["lat"] * 111.0, x["lon"] * KM], Rv), int)
    postAll = postSim = None
    if len(post):
        pm = (Gday[post] >= np.datetime64(cutd)) & (Gday[post] < np.datetime64(cutd + pd.Timedelta(days=180)))
        post = post[pm]; postAll = int(len(post))
        postSim = int(np.sum((np.abs(Gsz[post] - float(x["area"])) <= 7.5) & (np.abs(Gpr[post] - float(x["est"])) <= 0.15 * float(x["est"]))))
    cov = bool(len(G) and Gday.max() >= np.datetime64(cutd + pd.Timedelta(days=180)))
    comp = [v for v in (pA, pB, pC) if v == v]
    out[x["id"]] = {"n": int(len(nb)), "R": Rv, "shA": round(shA, 4), "pA": round(pA, 3) if pA == pA else None, "shB": round(shB, 4), "pB": round(pB, 3) if pB == pB else None,
                    "pC": round(pC, 3) if pC == pC else None, "score": round(100 * float(np.mean(comp)), 1) if len(comp) == 3 else None,
                    "score2": round(100 * float(np.mean(comp[:2])), 1) if len(comp) >= 2 else None, "postAll": postAll, "postSim": postSim, "cov": cov, "n500": n500, "n1000": n1000}
json.dump(out, open("villa-good.json", "w"), ensure_ascii=False)
print("점수 계산", len(out), "건, 점수 3요소 모두", sum(1 for v in out.values() if v["score"] is not None))
