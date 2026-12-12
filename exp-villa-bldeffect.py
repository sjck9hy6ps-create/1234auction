"""
🏘️ [건물 고유 효과] 빌라 '동네 비교군' 시험 (2026-12-12, 측정 전용 — 앱·저장값 변경 없음)
사용자: 빌라는 아파트와 거래 빈도가 달라 같은 건물만 찾으면 오차를 줄일 수 없다. 동네 부동산처럼 '생활권·비교군'으로 팔릴 만한 가격을 찾아야 한다.
묻는 것:
 1) 법정동 단위(지금 앱 방식) 대신 '그 집 주변 가까운 거래'(좌표 거리 가중)를 비교군으로 쓰면 오차가 줄어드는가? 대역폭(300m·500m·1km)·기간(12·18개월)별로.
 2) 같은 건물 거래 가산, 승강기·연식·면적·층 환산(실측 계수)을 더하면?
 3) '팔릴 만한 가격(상단)': 비교군 환산가의 분위수(50~90%)가 실제 거래가를 몇 % 덮는지(보정도) - 호가 자료 없이 거래가 안에서 본 상단.
시험: 2025-07 이후 거래마다 그 거래 30일 전까지 거래만 비교군으로(미래 차단). 환산 계수는 2025-07 이전 거래로만 추정. DB 읽기 없음.
"""
import json, os
import numpy as np, pandas as pd
from scipy.spatial import cKDTree

DF = os.environ.get("DF_FILE", "input/villa-df.pkl")
TEST_FROM = int(os.environ.get("TEST_FROM", "20250701"))
MAX_TEST = int(os.environ.get("MAX_TEST", "20000"))
KNN = int(os.environ.get("KNN", "600"))
df = pd.read_pickle(DF)
if "dealing_type" in df.columns: df = df[df["dealing_type"] != "직거래"]
df = df[df["region"].astype(str).str.startswith(("서울", "인천", "경기"))].copy()
by_src = "by2" if "by2" in df.columns else "build_year"
df["by"] = pd.to_numeric(df[by_src], errors="coerce"); df.loc[(df["by"] < 1960) | (df["by"] > 2026), "by"] = np.nan
df["yr"] = (df["deal_date"] // 10000).astype(int); df["age"] = (df["yr"] - df["by"]).clip(lower=0)
df["lp"] = np.log(df["ppm"])
df["q"] = (df["deal_date"] // 100 // 100) * 10 + ((df["deal_date"] // 100) % 100 - 1) // 3
for c in ("lat", "lon"): df[c] = pd.to_numeric(df[c], errors="coerce")
df["elvf"] = pd.to_numeric(df["elv"], errors="coerce") if "elv" in df.columns else np.nan
df["bk"] = df["dk"].astype(str) + "|" + df["bunji"].astype(str)
print(f"거래 {len(df):,}건, 좌표 {df['lat'].notna().mean()*100:.1f}%, 연식 {df['by'].notna().mean()*100:.1f}%, 승강기 정보 {df['elvf'].notna().mean()*100:.1f}%", flush=True)

def feats(d):
    a = d["age"].clip(0, 40); ls = np.log(d["size"]); fl = pd.to_numeric(d["floor"], errors="coerce")
    e = d["elvf"]
    return pd.DataFrame({"age": a, "age2": a ** 2 / 40.0, "ls": ls, "ls2": ls ** 2, "f_b": (fl <= 0).astype(float), "f_1": (fl == 1).astype(float), "f_5": (fl >= 5).astype(float),
                         "elv": e.fillna(0.0), "elv_na": e.isna().astype(float)}, index=d.index)
tr = df[df["deal_date"] < TEST_FROM].dropna(subset=["by"]).copy()
tr["g"] = tr["dk"].astype(str) + "|" + tr["q"].astype(str)
tr = tr[tr.groupby("g")["lp"].transform("size") >= 5].copy()
X = feats(tr); Xd = X - X.groupby(tr["g"]).transform("mean"); yd = tr["lp"] - tr.groupby("g")["lp"].transform("mean")
coef, *_ = np.linalg.lstsq(Xd.values, yd.values, rcond=None); C = dict(zip(X.columns, coef))
print("환산 계수:", {k: round(float(v), 4) for k, v in C.items()}, flush=True)
CV = np.array([C[c] for c in X.columns])
df["adj"] = feats(df).values @ CV                      # 그 거래 조건의 로그 가격 효과(연식·면적·층·승강기)
pool = df.dropna(subset=["lat", "lon", "by"]).copy()
KM = 111.0 * np.cos(np.radians(37.5))
tree = cKDTree(np.c_[pool["lat"].values * 111.0, pool["lon"].values * KM])
P = {c: pool[c].values.astype(float) for c in ("day", "size", "by", "lp", "adj", "age", "price")}

test = df[(df["deal_date"] >= TEST_FROM) & df["by"].notna() & df["lat"].notna()].copy()
if len(test) > MAX_TEST: test = test.sample(MAX_TEST, random_state=7)
test = test.reset_index(drop=True); N = len(test)
print(f"시험 거래 {N:,}건", flush=True)
T = {c: test[c].values.astype(float) for c in ("day", "size", "by", "adj", "age", "price")}
_cd = pd.factorize(pd.concat([pool["dk"].astype(str), test["dk"].astype(str)], ignore_index=True))[0]; pdk, tdk = _cd[:len(pool)], _cd[len(pool):]
_cb = pd.factorize(pd.concat([pool["bk"].astype(str), test["bk"].astype(str)], ignore_index=True))[0]; pbk, tbk = _cb[:len(pool)], _cb[len(pool):]
dist, idx = tree.query(np.c_[test["lat"].values * 111.0, test["lon"].values * KM], k=KNN, workers=-1)


def wq(vals, w, q=0.5):
    o = np.argsort(vals, axis=1); v = np.take_along_axis(vals, o, 1); ww = np.take_along_axis(w, o, 1)
    c = np.cumsum(ww, 1); tot = c[:, -1:]; j = (c >= q * tot).argmax(1); return v[np.arange(len(v)), j], tot[:, 0]
def est_log(lat, lon, day, size, by, adj, bk, mode, chunk=4000):
    """그 집 조건의 예상 로그 ㎡당 가격(주변 500m·18개월·연식 가중·환산). mode: 'x3' 같은 건물 3배 / 'excl' 같은 건물 제외"""
    out = np.full(len(day), np.nan)
    for s0 in range(0, len(day), chunk):
        e0 = min(len(day), s0 + chunk); sl = slice(s0, e0)
        D, I = tree.query(np.c_[lat[sl] * 111.0, lon[sl] * KM], k=KNN, workers=-1)
        d0 = day[sl, None]
        ok = (P["day"][I] <= d0 - 30) & (P["day"][I] >= d0 - 30 - 548) & (np.abs(P["size"][I] - size[sl, None]) <= 0.15 * size[sl, None])
        w = np.where(ok, 1.0, 0.0) * np.exp(-(D / 0.5) ** 2) * np.exp(-np.abs(P["by"][I] - by[sl, None]) / 2.0) * np.exp(-(d0 - 30 - P["day"][I]) / 365.0)
        same = (pbk[I] == bk[sl, None])
        w = w * np.where(same, 3.0 if mode == "x3" else 0.0, 1.0)
        v = P["lp"][I] + (adj[sl, None] - P["adj"][I])
        m, tot = wq(v, w); n_ok = (w > 1e-4).sum(1)
        out[sl] = np.where((n_ok >= 3) & (tot > 0), m, np.nan)
    return out
lat_t, lon_t = test["lat"].values, test["lon"].values
lt_x3 = est_log(lat_t, lon_t, T["day"], T["size"], T["by"], T["adj"], tbk, "x3")
lt_ex = est_log(lat_t, lon_t, T["day"], T["size"], T["by"], T["adj"], tbk, "excl")
print("시험 예상 계산 완료", flush=True)
# ─── 같은 건물의 과거 거래: 그 거래 당시 '건물 밖 주변 시세' 대비 얼마나 높/낮았나(잔차) ───
bset = set(np.unique(tbk).tolist())
past = pool[(pool["day"] >= 20220101)].copy()
_cbp = pd.factorize(pd.concat([pool["bk"].astype(str), test["bk"].astype(str)], ignore_index=True))[0][:len(pool)]
pool_bk = pd.Series(_cbp, index=pool.index)
past["bkc"] = pool_bk.loc[past.index].values
past = past[past["bkc"].isin(bset)].copy()
print(f"시험 건물의 과거 거래 {len(past):,}건 잔차 계산", flush=True)
past["lp_ex"] = est_log(past["lat"].values, past["lon"].values, past["day"].values.astype(float), past["size"].values.astype(float), past["by"].values.astype(float), past["adj"].values.astype(float), past["bkc"].values, "excl")
past["res"] = past["lp"] - past["lp_ex"]; past = past.dropna(subset=["res"])
print(f"잔차 있는 과거 거래 {len(past):,}건 · 잔차 표준편차 {past['res'].std():.3f} · 같은 건물 안 잔차 상관(앞뒤 거래 쌍) 계산", flush=True)
# 건물별로 (일자, 잔차) 정리
from collections import defaultdict
PB = defaultdict(list)
for b, d, r in zip(past["bkc"].values, past["day"].values.astype(float), past["res"].values): PB[int(b)].append((d, float(r)))
def days_between(d1, d0): return (pd.to_datetime(d0.astype(int).astype(str), format="%Y%m%d") - pd.to_datetime(d1.astype(int).astype(str), format="%Y%m%d")).days
# 앞뒤 거래 쌍의 잔차 상관(건물 효과가 실제로 있는지)
pairs = []
for b, lst in PB.items():
    lst.sort()
    for i in range(1, len(lst)):
        if lst[i][0] - lst[i - 1][0] >= 100: pairs.append((lst[i - 1][1], lst[i][1]))
pa = np.array(pairs); print(f"  같은 건물 앞·뒤 거래 잔차 쌍 {len(pa):,} · 상관 {np.corrcoef(pa[:,0], pa[:,1])[0,1]:.3f} (0이면 건물 고유 효과 없음)", flush=True)
# 시험: 건물 효과 = 과거 잔차의 축소 평균
D2 = pd.to_datetime(test["deal_date"].astype(int).astype(str), format="%Y%m%d")
tdays = D2.values
def bld_effect(lam, half_years):
    eff = np.zeros(N); nb = np.zeros(N)
    for j in range(N):
        lst = PB.get(int(tbk[j]));
        if not lst: continue
        t0 = pd.Timestamp(tdays[j]) - pd.Timedelta(days=30); sw = 0.0; sr = 0.0; n = 0
        for d, r in lst:
            dd = pd.Timestamp(str(int(d))) ; gap = (t0 - dd).days
            if gap < 0: continue
            w = 0.5 ** (gap / 365.0 / half_years); sw += w; sr += w * r; n += 1
        if n: eff[j] = sr / (sw + lam); nb[j] = n
    return eff, nb
def st(est, m):
    x = est[m] / T["price"][m] - 1
    return dict(n=int(m.sum()), med=round(float(np.median(np.abs(x))) * 100, 2), in10=round(float((np.abs(x) <= .1).mean()) * 100, 1), hi10=round(float((x > .1).mean()) * 100, 1), bias=round(float(np.median(x)) * 100, 2))
e_x3 = np.exp(lt_x3) * T["size"]; e_ex = np.exp(lt_ex) * T["size"]
OUT = {}
base_ok = ~np.isnan(e_x3) & ~np.isnan(e_ex)
mk_all = base_ok; has_b, _ = bld_effect(1.0, 2.0)
print(f"\n[결과] 공통 거래 {int(mk_all.sum()):,}건", flush=True)
print("  기준(같은 건물 가산 ×3):", st(e_x3, mk_all), flush=True); OUT["기준"] = st(e_x3, mk_all)
print("  건물 밖 시세만:", st(e_ex, mk_all), flush=True); OUT["건물밖"] = st(e_ex, mk_all)
for lam in (0.5, 1.0, 2.0):
    for hy in (1.0, 2.0, 4.0):
        eff, nb = bld_effect(lam, hy)
        est = e_ex * np.exp(eff); r = st(est, mk_all); OUT[f"건물효과 lam{lam} 반감{hy}년"] = r
        print(f"  건물 고유 효과 반영 λ={lam} 반감기 {hy}년: {r}", flush=True)
eff, nb = bld_effect(1.0, 2.0); est = e_ex * np.exp(eff)
for lab, mk in (("같은 건물 과거 거래 없음", nb == 0), ("1~2건", (nb >= 1) & (nb <= 2)), ("3건 이상", nb >= 3)):
    m = mk_all & mk; print(f"  [{lab}] {int(m.sum()):,}건: 기준 {st(e_x3, m)['med']}% · 건물밖 {st(e_ex, m)['med']}% · 건물효과 {st(est, m)['med']}% (10%넘게높음 {st(e_x3, m)['hi10']}→{st(est, m)['hi10']}%)", flush=True)
json.dump(OUT, open("villa-bldeffect.json", "w", encoding="utf-8"), ensure_ascii=False, default=str)
