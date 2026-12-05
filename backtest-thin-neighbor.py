"""아파트 같은 평형 거래가 드문 경우: 지금 방식(시군구 지수) vs 단지·생활권 거래 방식 비교 (2026-12-06, 측정 전용·앱 불변).
사용자: 고가 물건은 같은 단지 거래도 흔치 않으니 빌라처럼 생활권 거래가 더 믿을 만할 수 있음.
대상 = 직전 6개월 같은 단지·같은 평형(±3㎡) 중개거래 3건 미만인 거래. 정답 = 그 거래가. 직전 30일 이전 자료만 사용.
 A 지금 방식(근사): 옛 같은 평형 거래 × 시군구 지수 + 다른 평형 환산 섞기
 B 단지 흐름: 지수 대신 같은 단지 다른 평형의 가격 변화 (없으면 C)
 C 생활권 흐름: 지수 대신 1km(부족하면 2km) 비슷한 아파트의 같은 단지·평형 가격 변화 (없으면 A)
 D 생활권 수준: 비슷한 아파트 최근 6개월 거래가 × 이 단지의 상대 가격 수준 (옛 같은 평형 거래 없이도 가능)
 E = A·C 평균, F = A·D 평균"""
import importlib.util, os
from datetime import date
import numpy as np, pandas as pd
from scipy.spatial import cKDTree
HERE = os.path.dirname(os.path.abspath(__file__))
s = importlib.util.spec_from_file_location("ab", os.path.join(HERE, "analyze-bidcases.py")); ab = importlib.util.module_from_spec(s); s.loader.exec_module(ab); avm = ab.avm
rng = np.random.default_rng(7)
TODAY = pd.Timestamp(date.today())
tr = avm.fetch_all_rows("house_trades", cols="region,dong,danji,bunji,road_name,main_num,sub_num,price,size,floor,deal_date,dealing_type,cdeal_type,build_year", extra_filter="&deal_date=gte.20210101")
if "cdeal_type" in tr.columns: tr = tr[tr["cdeal_type"].fillna("").astype(str).str.strip() == ""]
for c in ("price", "size", "deal_date", "build_year"): tr[c] = pd.to_numeric(tr[c], errors="coerce")
tr = tr.dropna(subset=["price", "size", "deal_date"]); tr = tr[(tr["price"] > 0) & (tr["size"] > 10) & (tr["dealing_type"] != "직거래")].copy()
tr["dk"] = tr["dong"].map(ab.dong_key); tr["rg"] = tr["region"].map(ab.region_norm); tr["bj"] = tr["bunji"].astype(str).str.strip()
tr["ts"] = pd.to_datetime(tr["deal_date"].astype(int).astype(str), format="%Y%m%d", errors="coerce"); tr = tr.dropna(subset=["ts", "rg"]).copy()
tr["t"] = (tr["ts"] - pd.Timestamp("2000-01-01")).dt.days.astype(float); tr["ym"] = tr["ts"].dt.year * 12 + tr["ts"].dt.month; tr["ppm"] = tr["price"] / tr["size"]
tr["cell"] = (tr["size"] / 5).round().astype(int)
# 좌표 (complex_coords cache_key 규칙)
cc = avm.fetch_all_rows("complex_coords", cols="cache_key,lat,lon", order_col="id", extra_filter="&lat=not.is.null")
cmap = {r.cache_key: (r.lat, r.lon) for r in cc.itertuples() if r.lat and r.lon}
mnum = pd.to_numeric(tr["main_num"], errors="coerce"); snum = pd.to_numeric(tr["sub_num"], errors="coerce")
base = tr["dong"].fillna("").astype(str) + "|" + tr["danji"].fillna("").astype(str) + "|" + tr["bunji"].fillna("").astype(str) + "|" + tr["road_name"].fillna("").astype(str) + "|"
k1 = (base + mnum.fillna(0).astype(int).astype(str) + "|" + snum.fillna(0).astype(int).astype(str).where(snum.fillna(0) > 0, "")).str.lower()
k2 = (base + mnum.map(lambda v: "" if pd.isna(v) else str(int(v))) + "|" + snum.map(lambda v: "" if pd.isna(v) else str(int(v)))).str.lower()
co = k1.map(cmap).where(lambda x: x.notna(), k2.map(cmap))
tr["lat"] = co.map(lambda x: x[0] if isinstance(x, tuple) else np.nan); tr["lon"] = co.map(lambda x: x[1] if isinstance(x, tuple) else np.nan)
print(f"거래 {len(tr):,}건, 좌표 {tr['lat'].notna().mean()*100:.1f}%", flush=True)

G = {}
for k, g in tr.groupby(["rg", "dk", "bj"]):
    g = g.sort_values("t")
    G[k] = dict(t=g["t"].values, size=g["size"].values, ppm=g["ppm"].values, price=g["price"].values, ym=g["ym"].values.astype(int), cell=g["cell"].values,
                lat=g["lat"].median(), lon=g["lon"].median(), by=g["build_year"].median(), danji=str(g["danji"].mode().iloc[0]) if g["danji"].notna().any() else "", region=str(g["region"].iloc[0]), dong=str(g["dong"].iloc[0]))
keys = [k for k in G if np.isfinite(G[k]["lat"])]
XY = np.array([[G[k]["lat"] * 111.0, G[k]["lon"] * 111.0 * np.cos(np.radians(36.5))] for k in keys]); tree = cKDTree(XY)
mon = {(r, int(ym)): v["ppm"].values for (r, ym), v in tr.groupby(["rg", "ym"])}
IC = {}
def ridx(rg, ym, cut_t):
    k = (rg, ym)
    if k not in IC:
        v = [mon[(rg, m)] for m in (ym - 2, ym - 1, ym) if (rg, m) in mon]
        IC[k] = float(np.median(np.concatenate(v))) if v and sum(map(len, v)) >= 8 else None
    return IC[k]

def near(k, km):
    g = G[k]
    if not np.isfinite(g["lat"]): return []
    ids = tree.query_ball_point([g["lat"] * 111.0, g["lon"] * 111.0 * np.cos(np.radians(36.5))], km)
    out = []
    for i in ids:
        n = keys[i]
        if n == k: continue
        h = G[n]
        if np.isfinite(g["by"]) and np.isfinite(h["by"]) and abs(g["by"] - h["by"]) > 7: continue
        out.append(n)
    return out

def level(g, cut):   # 최근 3년 ㎡당 가격 중위
    m = (g["t"] < cut) & (g["t"] >= cut - 1095)
    return float(np.median(g["ppm"][m])) if m.sum() >= 3 else None

def similar(k, cut):
    own = level(G[k], cut)
    for km in (1.0, 2.0):
        out = []
        for n in near(k, km):
            lv = level(G[n], cut)
            if lv and (own is None or 0.7 <= lv / own <= 1.43): out.append(n)
        if len(out) >= 3: return out
    return out

def changes(g, then, cut, exclude_cell=None):   # 같은 평형 칸의 '그때(±90일) → 최근 6개월' 가격 변화
    t = g["t"]; a = (np.abs(t - then) <= 90) & (t < cut); b = (t >= cut - 183) & (t < cut)
    out = []
    for c in np.intersect1d(g["cell"][a], g["cell"][b]):
        if c == exclude_cell: continue
        out.append(np.median(g["ppm"][b & (g["cell"] == c)]) / np.median(g["ppm"][a & (g["cell"] == c)]))
    return out

def estimate(k, size, T):
    g = G[k]; cut = T - 30; rg = k[0]
    d = pd.Timestamp("2000-01-01") + pd.Timedelta(days=float(cut)); ym0 = d.year * 12 + d.month - 1
    i0 = ridx(rg, ym0, cut)
    if not i0: return None
    H = g["t"] < cut
    same = H & (np.abs(g["size"] - size) <= 3); age = (cut - g["t"]) / 30.4
    if (same & (age <= 6)).sum() >= 3: return None
    sim = similar(k, cut)
    def f_reg(i):
        ii = ridx(rg, int(g["ym"][i]), cut); return i0 / ii if ii else None
    def f_sim(i):
        v = []
        for n in sim: v += changes(G[n], g["t"][i], cut)
        return float(np.median(v)) if len(v) >= 3 else None
    cell = int(round(size / 5))
    def f_own(i):
        v = changes(g, g["t"][i], cut, cell)
        return float(np.median(v)) if len(v) >= 1 else None
    fA = lambda i: f_reg(i)
    fC = lambda i: f_sim(i) or f_reg(i)
    fB = lambda i: f_own(i) or fC(i)
    old = np.where(same & (age <= 36))[0]
    oth = np.where(H & (np.abs(g["size"] - size) > 3) & (age <= 12))[0]
    def comb(fn):
        t2 = None
        if len(old):
            vals, ws = [], []
            for i in old:
                f = 1.0 if age[i] <= 6 else fn(i)
                if f: vals.append(g["ppm"][i] * f * size); ws.append(0.5 ** (age[i] / 3.0))
            if vals and sum(ws) > 0: t2 = float(np.average(vals, weights=ws))
        t3 = None
        if len(oth) >= 2:
            v = []
            for i in oth:
                f = 1.0 if age[i] <= 6 else fn(i)
                if f: v.append(g["ppm"][i] * f)
            if len(v) >= 2: t3 = float(np.median(v)) * size * np.exp(-0.285 * np.log(size / np.median(g["size"][oth])))
        if t2 and t3:
            return 0.6 * t2 + 0.4 * t3 if not (same & (age <= 6)).any() and abs(t3 / t2 - 1) <= 0.2 else t2
        return t2 or t3
    out = dict(A=comb(fA), B=comb(fB), C=comb(fC))
    # D 생활권 수준
    mine = H & (age <= 36); D = []
    if mine.sum() >= 1:
        oi = np.where(mine)[0]
        for n in sim:
            h = G[n]; hh = h["t"] < cut
            rec = hh & (h["t"] >= cut - 183) & (np.abs(h["size"] / size - 1) <= 0.2)
            if not rec.any(): continue
            rel = []
            for i in oi[-12:]:
                m = hh & (np.abs(h["t"] - g["t"][i]) <= 120) & (np.abs(h["size"] / g["size"][i] - 1) <= 0.2)
                if m.any(): rel.append(g["ppm"][i] / np.median(h["ppm"][m]))
            if rel: D.append(float(np.median(h["ppm"][rec] * (size / h["size"][rec]) ** -0.285) * np.median(rel)) * size)
    out["D"] = float(np.median(D)) if len(D) >= 2 else None
    out["E"] = (out["A"] + out["C"]) / 2 if out["A"] and out["C"] else out["A"]
    out["F"] = (out["A"] + out["D"]) / 2 if out["A"] and out["D"] else out["A"]
    # 구분용: 기존 근거 수준(직전 정보만)
    base_price = float(np.median(g["price"][old][-3:])) if len(old) else (float(np.median(g["ppm"][oth])) * size if len(oth) else None)
    out.update(base=base_price, n6=int((same & (age <= 6)).sum()), nold=len(old), moved=bool(len(old) and not (same & (age <= 6)).any() and any((f_reg(i) or 1) > 1.1 for i in old)))
    return out

ALG = ["A", "B", "C", "D", "E", "F"]
def line(d, label):
    d = d.dropna(subset=ALG)
    if len(d) < 30: print(f"  {label}: 표본 {len(d)}건 (30건 미만 - 판단 안 함)"); return
    print(f"  {label} (n {len(d):,})")
    for a in ALG:
        r = d["actual"] / d[a]
        print(f"     {a}  중간오차 {np.median(np.abs(r-1))*100:5.1f}%  치우침 {(np.median(r)-1)*100:+5.1f}%  10%이상 높게 잡음 {(r < 1/1.1).mean()*100:5.1f}%  20%이상 {(r < 1/1.2).mean()*100:4.1f}%")

t_from = (TODAY - pd.Timedelta(days=366) - pd.Timestamp("2000-01-01")).days
cls = lambda s_: "서울" if s_.startswith("서울") else ("경기·인천" if s_[:2] in ("경기", "인천") else "지방")
cand = {"서울": [], "경기·인천": [], "지방": []}; big = []
for k, g in G.items():
    for i in np.where(g["t"] >= t_from)[0]:
        c = cls(g["region"]); cand[c].append((k, i))
        if g["price"][i] >= 150000 or g["size"][i] >= 100: big.append((k, i))
rows = []; seen = set()
def run(lst, limit):
    got = 0
    for j in rng.permutation(len(lst)):
        if got >= limit: break
        k, i = lst[j]
        g = G[k]
        r = estimate(k, g["size"][i], g["t"][i])
        if r is None or r["A"] is None: continue
        got += 1
        if (k, i) in seen: continue
        seen.add((k, i))
        r.update(actual=float(g["price"][i]), cls=cls(g["region"]), size=float(g["size"][i]), t=float(g["t"][i]), rand=limit != BIGN)
        rows.append(r)
BIGN = int(os.environ.get("BIGN", "6000")); N = int(os.environ.get("N", "3000"))
for c in cand: run(cand[c], N); print(c, "완료", len(rows), flush=True)
run(big, BIGN); print("고가·대형 완료", len(rows), flush=True)
D = pd.DataFrame(rows); today_t = (TODAY - pd.Timestamp("2000-01-01")).days
for a in ALG + ["base"]: D[a] = pd.to_numeric(D[a], errors="coerce")
for m in (3, 6, 9, 12):
    P = D[D.t >= today_t - m * 30.44]
    print(f"\n########## 최근 {m}개월")
    for c in ("서울", "경기·인천", "지방"):
        line(P[(P.cls == c) & P.rand], f"{c} 거래 드문 아파트 전체")
        line(P[(P.cls == c) & (P.base >= 150000)], f"{c} 15억 이상")
    line(P[(P.base >= 300000)], "전국 30억 이상")
    line(P[(P["size"] >= 100)], "100㎡ 이상")
    line(P[(P.n6 == 0) & P.moved], "6개월 거래 0건 + 지수가 10% 넘게 올려 놓은 경우")
    line(P[(P.n6 == 0) & (P.nold <= 1)], "6개월 0건 + 옛 같은 평형 1건 이하")

print("\n########## 문제 사건 지금 시점 추정(억)")
for name, size in (("삼성동센트럴아이파크", 123.0), ("대원칸타빌", 130.0)):
    for k, g in G.items():
        if name in g["danji"].replace(" ", "") and (np.abs(g["size"] - size) <= 2).any():
            r = estimate(k, size, today_t + 30)
            if r: print(f"  {g['region']} {g['dong']} {g['danji']} {size:.0f}㎡: " + "  ".join(f"{a} {r[a]/10000:.2f}" if r[a] else f"{a} -" for a in ALG))
