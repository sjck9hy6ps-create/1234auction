"""📊 빌라 생활권 흐름 ↔ 실현 결과 시험용 신호(2027-01-02, 읽기 전용·저장 없음). 빌라는 단지·평형 반복 거래가 없어 '같은 단지 가격 흐름'을 못 낸다 → 다른 방법 여러 개를 같은 사례에 계산해 비교:
 A 생활권 반경(700m→1km→1.5km→2.5m, 최근 270일 거래 10건 이상 되는 첫 반경) ㎡당 가격: 최근 90일 중앙 ÷ 직전 90~270일 중앙, 면적(±15㎡) 맞춘 것, 같은 건물 반복 거래쌍(있을 때)
 B 생활권 거래량: 최근 90일 ÷ 직전 90일(일 단위 창이라 부분 달 문제 없음)
 C 법정동 기준 같은 두 지표, 시군구 기준 같은 두 지표
 D 전세(빌라 전월세, 법정동): 보증금 ㎡당 흐름·건수 흐름·월세 비중 변화(좌표 없음)
사례마다 기준일(낙찰일 37일 전)까지의 거래만 사용. 결과는 id → 신호(주소·사건번호 제외)."""
import os, json, importlib.util
import numpy as np, pandas as pd, requests
from scipy.spatial import cKDTree
HERE = os.path.dirname(os.path.abspath(__file__))
def load(name, fn):
    s = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn)); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
bv = load("bv", "backtest-villa.py"); avm = bv.avm
bv.START = 20240101
FLT = "&or=(region.like.서울*,region.like.경기*,region.like.인천*)"
SINCE = os.environ.get("SINCE", "2025-01-01")
EPOCH = pd.Timestamp("2020-01-01")
raw = avm.fetch_all_rows("villa_trades", cols="region,dong,danji,bunji,road_name,main_num,sub_num,price,size,floor,deal_date,dealing_type,build_year", extra_filter=f"&deal_date=gte.{bv.START}{FLT}")
df = bv.prep(raw)
cc = avm.fetch_all_rows("complex_coords", cols="cache_key,sigungu_cd,bjdong_cd,lat,lon", order_col="id", extra_filter="&or=(sigungu_cd.like.11*,sigungu_cd.like.28*,sigungu_cd.like.41*)")
cmap = {r.cache_key: (r.sigungu_cd, r.bjdong_cd, r.lat, r.lon) for r in cc.itertuples()}
mnum = pd.to_numeric(df["main_num"], errors="coerce"); snum = pd.to_numeric(df["sub_num"], errors="coerce")
base = df["dong"].fillna("").astype(str) + "|" + df["danji"].fillna("").astype(str) + "|" + df["bunji"].fillna("").astype(str) + "|" + df["road_name"].fillna("").astype(str) + "|"
k_new = (base + mnum.fillna(0).astype(int).astype(str) + "|" + snum.fillna(0).astype(int).astype(str).where(snum.fillna(0) > 0, "")).str.lower()
k_leg = (base + mnum.map(lambda v: "" if pd.isna(v) else str(int(v))) + "|" + snum.map(lambda v: "" if pd.isna(v) else str(int(v)))).str.lower()
k_leg0 = (base + mnum.map(lambda v: "" if pd.isna(v) else str(int(v))) + "|" + snum.map(lambda v: "0" if pd.isna(v) else str(int(v)))).str.lower()
c2 = k_new.map(cmap)
for alt in (k_leg, k_leg0): c2 = c2.where(~c2.isna(), alt.map(cmap))
df["sg"] = c2.map(lambda x: x[0] if isinstance(x, tuple) else None)
df["lat"] = c2.map(lambda x: x[2] if isinstance(x, tuple) and x[2] else np.nan); df["lon"] = c2.map(lambda x: x[3] if isinstance(x, tuple) and x[3] else np.nan)
print(f"빌라 거래 {len(df):,}건, 좌표 {df['lat'].notna().mean() * 100:.1f}%", flush=True)
df = df.reset_index(drop=True); G = df[df["lat"].notna()].copy()
KM = 111.0 * np.cos(np.radians(37.5)); XY = np.c_[G["lat"].values * 111.0, G["lon"].values * KM]; tree = cKDTree(XY)
gday, gsz, gppm, gbld = G["day"].values, G["size"].values, G["ppm"].values, G["bld"].values
gby = pd.to_numeric(G["build_year"], errors="coerce").values.astype(float); gfl = pd.to_numeric(G["floor"], errors="coerce").values.astype(float)
rent = avm.fetch_all_rows("villa_rent", cols="region,dong,bunji,size,deposit,monthly_rent,deal_date", extra_filter=f"&deal_date=gte.{bv.START}{FLT}")
rent["size"] = pd.to_numeric(rent["size"], errors="coerce"); rent["dd"] = pd.to_numeric(rent["deal_date"], errors="coerce"); rent["dep"] = pd.to_numeric(rent["deposit"], errors="coerce"); rent["mr"] = pd.to_numeric(rent["monthly_rent"], errors="coerce").fillna(0)
rent = rent.dropna(subset=["size", "dd", "dep"]); rent = rent[(rent["size"] >= 15) & (rent["size"] <= 150)]
rent["day"] = (pd.to_datetime(rent["dd"].astype(int).astype(str), format="%Y%m%d", errors="coerce") - EPOCH).dt.days; rent = rent.dropna(subset=["day"])
rent["dk"] = rent["region"].astype(str) + "|" + rent["dong"].astype(str); rent["dpm"] = rent["dep"] / rent["size"]
RG = {k: (g["day"].values.astype(int), g["dpm"].values, g["mr"].values, g["size"].values) for k, g in rent[rent["mr"] == 0].groupby("dk")}
RA = {k: (g["day"].values.astype(int), (g["mr"].values > 0)) for k, g in rent.groupby("dk")}
DG = {k: (g["day"].values, g["ppm"].values, g["size"].values) for k, g in df.groupby("dk")}

def hedonic(idx, D, sz, win=365, nmin=15):
    """생활권 거래(최근 win일)로 log(㎡당가) ~ 시점 + 면적 + 연식 + 저층(1~2층) 회귀 → 시점 계수로 '같은 조건 집의 3개월 가격 변화'. 단지·평형 반복 없이도 구성 변화(큰 집·신축이 섞임)를 통제"""
    idx = idx[(gday[idx] <= D) & (gday[idx] > D - win)]
    if len(idx) < nmin: return None
    by = gby[idx]; fill = np.nanmedian(by) if np.isfinite(by).any() else 2000.0; by = np.where(np.isfinite(by), by, fill)
    low = (np.nan_to_num(gfl[idx], nan=3) <= 2).astype(float)
    X = np.c_[np.ones(len(idx)), (gday[idx] - D) / 30.0, np.log(gsz[idx]), (by - 2000) / 10.0, low]; y = np.log(gppm[idx])
    try: beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    except Exception: return None
    res = y - X @ beta; se = float(np.sqrt(res.var() / max(1, len(idx) - 5)) / max(np.std(X[:, 1]), 1e-6) / np.sqrt(len(idx)))
    return {"hx": float(np.exp(3 * beta[1]) - 1), "hn": int(len(idx)), "hse": float(3 * se)}

def med(x): return float(np.median(x)) if len(x) else None
def ratio(a, b, na=3, nb=3):
    return (float(np.median(a)) / float(np.median(b)) - 1) if len(a) >= na and len(b) >= nb else None
def flow(day, ppm, size, D, sz):
    """D=기준일(일수). 최근 90일 vs 직전 90~270일 가격, 면적 맞춘 것, 최근 90일 vs 직전 90일 건수"""
    r = (day <= D) & (day > D - 90); p = (day <= D - 90) & (day > D - 270); q = (day <= D - 90) & (day > D - 180)
    m = np.abs(size - sz) <= 15
    return {"px": ratio(ppm[r], ppm[p]), "pxm": ratio(ppm[r & m], ppm[p & m]), "n90": int(r.sum()), "vol": (float(r.sum()) / q.sum() - 1) if q.sum() >= 6 else None, "nprior": int(p.sum())}

bc = requests.get("https://1234auction.vercel.app/api/auction?kind=bidCases", timeout=300).json()
res = {}; cnt = 0
for c in bc:
    pt = c.get("propertyType") or ""
    if not any(k in pt for k in ("다세대", "연립", "도시형")) or not c.get("finalBidPrice") or (c.get("saleDate") or "") < SINCE: continue
    try: la, lo = float(c["lat"]), float(c["lon"])
    except Exception: continue
    addr = c.get("addrJibun") or ""
    if not any(addr.startswith(s) for s in ("서울", "경기", "인천")): continue
    try: sz = float(c.get("areaM2"))
    except Exception: continue
    D = (pd.Timestamp(c["saleDate"]) - pd.Timedelta(days=37) - EPOCH).days
    ix = np.array(tree.query_ball_point(np.array([la * 111.0, lo * KM]), 2.5), dtype=int)
    o = {"asof": D}
    if len(ix):
        dist = np.hypot(*(XY[ix] - np.array([la * 111.0, lo * KM])).T); ok = gday[ix] <= D
        ix, dist = ix[ok], dist[ok]
        used = None
        for R in (0.7, 1.0, 1.5, 2.5):
            s = ix[dist <= R]
            if ((gday[s] > D - 270)).sum() >= 10: used = R; break
        if used is None: used = 2.5; s = ix[dist <= 2.5]
        f = flow(gday[s], gppm[s], gsz[s], D, sz); f["rad"] = used; o["A"] = f
        o["E"] = hedonic(s, D, sz); o["E15"] = hedonic(ix[dist <= 1.5], D, sz); o["E25"] = hedonic(ix, D, sz)
        for tag, rr_ in (("03", 0.3), ("05", 0.5), ("07", 0.7), ("10", 1.0)):
            q = ix[dist <= rr_]; o["E" + tag] = hedonic(q, D, sz, nmin=10); o["N" + tag] = int(((gday[q] <= D) & (gday[q] > D - 365)).sum())
            o["A" + tag] = flow(gday[q], gppm[q], gsz[q], D, sz)
        # 같은 건물 반복 거래쌍(생활권 안): 최근 180일 거래의 ㎡당가 ÷ 같은 건물 180~720일 전 거래 ㎡당가 중앙(시간 보정 전)
        b = gbld[s]; rr = []; 
        import collections
        byb = collections.defaultdict(list)
        for j in s: byb[gbld[j]].append(j)
        for k, js in byb.items():
            a = [j for j in js if D - 180 < gday[j] <= D]; z = [j for j in js if D - 720 < gday[j] <= D - 180]
            if a and z: rr.append(np.median(gppm[a]) / np.median(gppm[z]) - 1)
        o["A"]["rs"] = float(np.median(rr)) if len(rr) >= 3 else None; o["A"]["rsn"] = len(rr)
    reg = c.get("dong") and None
    # 법정동·시군구(주소의 동이 거래 dk와 같은 표기일 때)
    key = None
    for sido_l, sido_s in (("서울", "서울"), ("경기", "경기"), ("인천", "인천")):
        if addr.startswith(sido_l): key = sido_s
    dn = c.get("dong") or ""
    cand = [k for k in DG if k.startswith(key) and k.endswith("|" + dn)] if key else []
    if len(cand) >= 1:
        # 같은 동 이름이 여러 시군구에 있으면 좌표가 가장 가까운 거래의 dk
        if len(cand) > 1 and len(ix):
            near = df.loc[G.index[ix[np.argsort(dist)[:5]]], "dk"].value_counts()
            cand = [k for k in near.index if k in cand][:1] or cand[:1]
        dk = cand[0]; d, p_, s_ = DG[dk]; o["C"] = flow(d, p_, s_, D, sz); o["dk"] = dk
        if dk in RG:
            d2, dpm, mr, s2 = RG[dk]; m2 = np.abs(s2 - sz) <= 20
            rr_ = (d2 <= D) & (d2 > D - 90); pp_ = (d2 <= D - 90) & (d2 > D - 270); qq_ = (d2 <= D - 90) & (d2 > D - 180)
            o["D"] = {"jpx": ratio(dpm[rr_], dpm[pp_]), "jpxm": ratio(dpm[rr_ & m2], dpm[pp_ & m2]), "jvol": (float(rr_.sum()) / qq_.sum() - 1) if qq_.sum() >= 6 else None, "jn": int(rr_.sum())}
        if dk in RA:
            d3, isw = RA[dk]; r3 = (d3 <= D) & (d3 > D - 90); p3 = (d3 <= D - 90) & (d3 > D - 180)
            o.setdefault("D", {})["wshare"] = (float(isw[r3].mean()) - float(isw[p3].mean())) if r3.sum() >= 10 and p3.sum() >= 10 else None
    res[c["id"]] = o; cnt += 1
    if cnt % 500 == 0: print("  사례", cnt, flush=True)
json.dump(res, open("flow-test-villa.json", "w"), ensure_ascii=False, default=float); print("완료", len(res))
