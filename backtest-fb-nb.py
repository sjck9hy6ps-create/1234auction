"""거래 부족 보정표(회전율 구간별 bias)를 생활권 방식(v140)으로 다시 계산해 비교(2026-12-06, 측정 전용·저장 없음).
두 보정표(① 지금 식: 시군구 지수 추정으로 만든 표 ② 생활권 추정으로 만든 표)를 모두 12개월보다 이전 거래로 만들고,
최근 3·6·9·12개월의 '생활권 추정'(앱이 지금 쓰는 값)에 각각 적용해 비교."""
import os, re, importlib.util
from datetime import date
import numpy as np, pandas as pd
from scipy.spatial import cKDTree
HERE = os.path.dirname(os.path.abspath(__file__))
s = importlib.util.spec_from_file_location("ab", os.path.join(HERE, "analyze-bidcases.py")); ab = importlib.util.module_from_spec(s); s.loader.exec_module(ab); avm = ab.avm
rng = np.random.default_rng(11)
MAX_TEST = int(os.environ.get("MAX_TEST", "30000"))
tr = avm.fetch_all_rows("house_trades", cols="region,dong,danji,bunji,road_name,main_num,sub_num,price,size,deal_date,dealing_type,cdeal_type,build_year", extra_filter="&deal_date=gte.20220101")
if "cdeal_type" in tr.columns: tr = tr[tr["cdeal_type"].fillna("").astype(str).str.strip() == ""]
for c in ("price", "size", "deal_date", "build_year"): tr[c] = pd.to_numeric(tr[c], errors="coerce")
tr = tr.dropna(subset=["price", "size", "deal_date"]); tr = tr[(tr["price"] > 0) & (tr["size"] > 10) & (tr["dealing_type"] != "직거래")].copy()
tr["dk"] = tr["dong"].map(ab.dong_key); tr["rg"] = tr["region"].map(ab.region_norm); tr["bj"] = tr["bunji"].astype(str).str.strip()
tr["ts"] = pd.to_datetime(tr["deal_date"].astype(int).astype(str), format="%Y%m%d", errors="coerce"); tr = tr.dropna(subset=["ts", "rg"]).copy()
tr["t"] = (tr["ts"] - pd.Timestamp("2000-01-01")).dt.days.astype(float); tr["ym"] = (tr["ts"].dt.year * 12 + tr["ts"].dt.month).astype(int)
tr["ppm"] = tr["price"] / tr["size"]; tr["cell"] = (tr["size"] / 5).round().astype(int)
cls_of = lambda x: "서울" if str(x).startswith("서울") else ("경기·인천" if str(x)[:2] in ("경기", "인천") else "지방")
cc = avm.fetch_all_rows("complex_coords", cols="cache_key,lat,lon", order_col="id", extra_filter="&lat=not.is.null")
cmap = {r.cache_key: (r.lat, r.lon) for r in cc.itertuples() if r.lat and r.lon}
mnum = pd.to_numeric(tr["main_num"], errors="coerce"); snum = pd.to_numeric(tr["sub_num"], errors="coerce")
base = tr["dong"].fillna("").astype(str) + "|" + tr["danji"].fillna("").astype(str) + "|" + tr["bunji"].fillna("").astype(str) + "|" + tr["road_name"].fillna("").astype(str) + "|"
k1 = (base + mnum.fillna(0).astype(int).astype(str) + "|" + snum.fillna(0).astype(int).astype(str).where(snum.fillna(0) > 0, "")).str.lower()
k2 = (base + mnum.map(lambda v: "" if pd.isna(v) else str(int(v))) + "|" + snum.map(lambda v: "" if pd.isna(v) else str(int(v)))).str.lower()
co = k1.map(cmap).where(lambda x: x.notna(), k2.map(cmap))
tr["lat"] = co.map(lambda x: x[0] if isinstance(x, tuple) else np.nan); tr["lon"] = co.map(lambda x: x[1] if isinstance(x, tuple) else np.nan)
print(f"거래 {len(tr):,}", flush=True)
def nrm(x): return re.sub(r"[^0-9A-Za-z가-힣]", "", str(x or "")).replace("아파트", "")
hh = {}
for r in avm.fetch_all_rows("kapt_complex_info", cols="kapt_name,as3,households", order_col="kapt_code", extra_filter="&households=gt.0").itertuples():
    k = (ab.dong_key(str(r.as3).strip().split()[-1] if r.as3 else ""), nrm(r.kapt_name)); hh[k] = max(hh.get(k, 0), int(r.households))
G = {}
for k, g in tr.groupby(["rg", "dk", "bj"]):
    g = g.sort_values("t")
    G[k] = dict(t=g["t"].values, size=g["size"].values, ppm=g["ppm"].values, price=g["price"].values, ym=g["ym"].values.astype(int), cell=g["cell"].values,
                lat=g["lat"].median(), lon=g["lon"].median(), by=g["build_year"].median(), danji=str(g["danji"].mode().iloc[0]) if g["danji"].notna().any() else "", cls=cls_of(g["region"].iloc[0]))
trees = {}
for rg in {k[0] for k in G}:
    ks = [k for k in G if k[0] == rg and np.isfinite(G[k]["lat"])]
    if ks: trees[rg] = (ks, cKDTree(np.array([[G[k]["lat"] * 111.0, G[k]["lon"] * 111.0 * np.cos(np.radians(36.5))] for k in ks])))
mon = {(r, int(ym)): v["ppm"].values for (r, ym), v in tr.groupby(["rg", "ym"])}
IC = {}
def ridx(rg, ym):
    k = (rg, ym)
    if k not in IC:
        v = [mon[(rg, m)] for m in (ym - 2, ym - 1, ym) if (rg, m) in mon]
        IC[k] = float(np.median(np.concatenate(v))) if v and sum(map(len, v)) >= 8 else None
    return IC[k]
def similar(k, cut):   # 앱 aptNbFactor와 같은 규칙(같은 시군구, 1km→2km, 연식 ±7, 3년 ㎡당가 0.7~1.43)
    g = G[k]; rg = k[0]
    if not np.isfinite(g["lat"]) or rg not in trees: return []
    def level(h):
        m = (h["t"] < cut) & (h["t"] >= cut - 1095)
        return float(np.median(h["ppm"][m])) if m.sum() >= 3 else None
    own = level(g); ks, tree = trees[rg]; out = []
    for km in (1.0, 2.0):
        out = []
        for i in tree.query_ball_point([g["lat"] * 111.0, g["lon"] * 111.0 * np.cos(np.radians(36.5))], km):
            n = ks[i]; h = G[n]
            if n == k or (np.isfinite(g["by"]) and np.isfinite(h["by"]) and abs(g["by"] - h["by"]) > 7): continue
            lv = level(h)
            if lv and (own is None or 0.7 <= lv / own <= 1.43): out.append(n)
        if len(out) >= 3: break
    return out
def nb_factor(sim, then, cut):
    v = []
    for n in sim:
        h = G[n]; t = h["t"]; a = (np.abs(t - then) <= 90) & (t < cut); b = (t >= cut - 183) & (t < cut)
        for c in np.intersect1d(h["cell"][a], h["cell"][b]):
            v.append(np.median(h["ppm"][b & (h["cell"] == c)]) / np.median(h["ppm"][a & (h["cell"] == c)]))
    return float(np.median(v)) if len(v) >= 3 else None
t_start = (pd.Timestamp("2025-01-01") - pd.Timestamp("2000-01-01")).days
rows = []
for cls in ("서울", "경기·인천", "지방"):
    test = [(k, i) for k, g in G.items() if g["cls"] == cls for i in np.where(g["t"] >= t_start)[0]]
    got = 0
    for j in rng.permutation(len(test)):
        if got >= MAX_TEST: break
        k, i = test[j]; g = G[k]; cut = g["t"][i]; size = g["size"][i]; rg = k[0]
        H = g["t"] < cut; same = H & (np.abs(g["size"] - size) <= 3); age = (cut - g["t"]) / 30.4
        n6 = int((same & (age <= 6)).sum())
        if n6 >= 3: continue
        d = pd.Timestamp("2000-01-01") + pd.Timedelta(days=float(cut)); i0 = ridx(rg, d.year * 12 + d.month - 1)
        use = np.where(same & (age <= 36))[0]
        if not i0 or not len(use): continue
        got += 1
        sim = similar(k, cut); memo = {}
        def freg(x):
            ii = ridx(rg, int(g["ym"][x])); return i0 / ii if ii else None
        def fnb(x):
            if g["t"][x] not in memo: memo[g["t"][x]] = nb_factor(sim, g["t"][x], cut)
            return memo[g["t"][x]] or freg(x)
        hl = 6.0 if n6 == 0 else 3.0   # 표를 만드는 지금 방식과 같음: 0건=T2w(반감 6), 1~2건=T2raw3(반감 3)
        rec = dict(cls=cls, n6=n6, t=float(cut), actual=float(g["price"][i]))
        for name, fn in (("reg", freg), ("nb", fnb)):
            v, w = [], []
            for x in use:
                f = 1.0 if age[x] <= 6 else fn(x)
                if f: v.append(g["ppm"][x] * f * size); w.append(0.5 ** (age[x] / hl))
            rec[name] = float(np.average(v, weights=w)) if v and sum(w) > 0 else np.nan
        n = hh.get((k[1], nrm(g["danji"]))); tr12 = int((H & (age <= 12)).sum())
        rec["turn"] = tr12 / n * 100 if n else np.nan
        rows.append(rec)
    print(cls, got, flush=True)
D = pd.DataFrame(rows).dropna(subset=["reg", "nb"])
today = (pd.Timestamp(date.today()) - pd.Timestamp("2000-01-01")).days
TR = D[(D.t < today - 366) & D.turn.notna()]; cuts = TR.turn.quantile([1 / 3, 2 / 3]).values
D["tb"] = np.where(D.turn.isna(), None, np.where(D.turn < cuts[0], "낮음", np.where(D.turn < cuts[1], "중간", "높음")))
TR = D[(D.t < today - 366) & D.tb.notna()]
def table(col):
    out = {}
    for key, g in TR.groupby(["cls", "n6", "tb"] if False else ["cls", TR.n6.eq(0), "tb"]):
        if len(g) >= 80: out[key] = float(np.median(g.actual / g[col]) - 1)
    return out
Treg, Tnb = table("reg"), table("nb")
DEF = {"서울": (0.0, 0.0), "경기·인천": (-0.035, -0.005), "지방": (-0.045, -0.01)}   # (0건, 1~2건) 앱 기본값
def apply(g, T):
    out = []
    for r in g.itertuples():
        zero = r.n6 == 0
        b = T.get((r.cls, zero, r.tb), DEF[r.cls][0 if zero else 1])
        f = min(max(1 + b, 0.90), 1.02)
        if r.cls == "지방" and not zero: f = 1.0   # 앱은 지방 1~2건은 원값 방식이라 보정 없음
        out.append(r.nb * f)
    return np.array(out)
print("회전율 경계", np.round(cuts, 2), "학습", len(TR))
print("보정값(%) 지금 식 → 생활권 식")
for key in sorted(set(Treg) | set(Tnb)):
    print(f"  {key[0]} {'6개월 0건' if key[1] else '1~2건'} 회전율 {key[2]}: {Treg.get(key, np.nan) * 100:+.1f} → {Tnb.get(key, np.nan) * 100:+.1f}")
for m in (3, 6, 9, 12):
    P = D[D.t >= today - m * 30.44]
    print(f"\n== 최근 {m}개월")
    for label, g in (("전체", P), ("서울", P[P.cls == "서울"]), ("경기·인천", P[P.cls == "경기·인천"]), ("지방", P[P.cls == "지방"]), ("6개월 0건", P[P.n6 == 0])):
        if len(g) < 100: continue
        line = []
        for nm, T in (("지금 표", Treg), ("새 표", Tnb)):
            q = g.actual.values / apply(g, T)
            line.append(f"{nm} 오차 {np.median(np.abs(q - 1)) * 100:.2f} 치우침 {(np.median(q) - 1) * 100:+.1f} 과대10 {(q < 1 / 1.1).mean() * 100:.1f} 20 {(q < 1 / 1.2).mean() * 100:.1f}")
        print(f"  {label} n{len(g):,} | " + " | ".join(line))
