"""
🏘️ [좋은 집 필터 신뢰도] 빌라 '동네 비교군' 시험 (2026-12-12, 측정 전용 — 앱·저장값 변경 없음)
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
KNN = int(os.environ.get("KNN", "1000"))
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

def wq(vals, w, q):
    o = np.argsort(vals, axis=1); v = np.take_along_axis(vals, o, 1); ww = np.take_along_axis(w, o, 1)
    c = np.cumsum(ww, 1); tot = c[:, -1:]
    j = (c >= q * tot).argmax(1); return v[np.arange(len(v)), j], tot[:, 0]

def run(h, win_days, tau, bld=1.0, same_dong=False, size_tol=0.15, qs=(0.5,)):
    out = {q: np.full(N, np.nan) for q in qs}; cnt = np.zeros(N)
    for s in range(0, N, 3000):
        e = min(N, s + 3000); I = idx[s:e]; D = dist[s:e]
        day = P["day"][I]; ts = T["day"][s:e, None]
        ok = (day <= ts - 30) & (day >= ts - 30 - win_days) & (np.abs(P["size"][I] - T["size"][s:e, None]) <= size_tol * T["size"][s:e, None])
        if same_dong: ok &= (pdk[I] == tdk[s:e, None])
        w = np.where(ok, 1.0, 0.0)
        if h: w = w * np.exp(-(D / h) ** 2)
        # 연식 차이는 '그 시점 준공연도 차이'로(환산은 별도)
        w = w * np.exp(-np.abs(P["by"][I] - T["by"][s:e, None]) / tau) * np.exp(-(ts - 30 - day) / 365.0)
        if bld != 1.0: w = w * np.where(pbk[I] == tbk[s:e, None], bld, 1.0)
        v = P["lp"][I] + (T["adj"][s:e, None] - P["adj"][I])
        n_ok = (w > 1e-4).sum(1); cnt[s:e] = n_ok
        for q in qs:
            m, tot = wq(v, w, q)
            m = np.where((n_ok >= 3) & (tot > 0), m, np.nan); out[q][s:e] = np.exp(m) * T["size"][s:e]
    return out, cnt

def st(est, mask):
    ok = (~np.isnan(est)) & mask; e = est[ok] / T["price"][ok] - 1
    return dict(n=int(ok.sum()), med=round(float(np.median(np.abs(e))) * 100, 2), in10=round(float((np.abs(e) <= .10).mean()) * 100, 1), hi10=round(float((e > .10).mean()) * 100, 1), lo10=round(float((e < -.10).mean()) * 100, 1), bias=round(float(np.median(e)) * 100, 2))

# ─── 예상매도가(동네 비교군 500m 18개월 + 같은 건물×3 + 환산) ───
est, cnt = run(h=0.5, win_days=548, tau=2.0, bld=3.0); est = est[0.5]
ok = ~np.isnan(est); print(f"예상값이 나온 거래 {int(ok.sum()):,}/{N:,}", flush=True)
err = est / T["price"] - 1

# ─── 좋은 집 점수(앱 villaGoodScore 2판과 같은 정의, 그 거래 30일 전·24개월·반경 500m(30건 미만이면 1km)) ───
N500 = np.array([0, 16, 23, 32, 40, 47, 58, 68, 82, 94, 104, 116, 126, 141, 155, 168, 189, 226, 296, 413, 1068], float)
def volpct(n):
    if n <= N500[0]: return 0.0
    if n >= N500[-1]: return 1.0
    i = int(np.searchsorted(N500, n)); i = max(i, 1)
    return ((i - 1) + ((n - N500[i - 1]) / (N500[i] - N500[i - 1]) if N500[i] > N500[i - 1] else 1.0)) / (len(N500) - 1)
def ratio(v, c, tol, rel):
    if len(v) == 0 or not (c > 0): return np.nan
    g = np.quantile(v, np.arange(1, 20) * 0.05, method="nearest")
    tolv = lambda cc: (tol * cc) if rel else tol
    own = (np.abs(v - c) <= tolv(c)).mean(); mx = max(((np.abs(v - gg) <= tolv(gg)).mean() for gg in g), default=0)
    return own / mx if mx > 0 else np.nan
SC = np.full(N, np.nan); PA = np.full(N, np.nan); PB = np.full(N, np.nan); PV = np.full(N, np.nan); PC = np.full(N, np.nan); N5 = np.zeros(N)
for j in range(N):
    I = idx[j]; D = dist[j]; ts = T["day"][j]
    inwin = (P["day"][I] <= ts - 30) & (P["day"][I] >= ts - 30 - 730)
    m5 = inwin & (D <= 0.5); n5 = int(m5.sum()); N5[j] = n5
    if n5 >= 30: m = m5
    else:
        m = inwin & (D <= 1.0)
        if m.sum() < 30: continue
    sz = P["size"][I][m]; pr = P["price"][I][m]; byv = P["by"][I][m]
    yr_c = (P["day"][I][m] // 10000) if False else None
    a_ = ratio(sz, T["size"][j], 7.5, False)
    b_ = ratio(pr, est[j], 0.15, True) if ok[j] else np.nan
    my_age = 2026 - T["by"][j]; c_ = float(((2026 - byv) >= my_age).mean()) if len(byv) >= 10 else np.nan
    v_ = volpct(n5)
    comp = [(a_, .30), (b_, .25), (v_, .30), (c_, .15)]; comp = [(x, w) for x, w in comp if not np.isnan(x)]
    if len(comp) < 3: continue
    SC[j] = 100 * sum(x * w for x, w in comp) / sum(w for _, w in comp); PA[j], PB[j], PV[j], PC[j] = a_, b_, v_, c_
print(f"점수가 나온 거래 {int((~np.isnan(SC)).sum()):,}/{N:,}", flush=True)
use = ok & ~np.isnan(SC); e = err[use]; sc = SC[use]
def stats(m):
    x = err[m]
    return dict(n=int(m.sum()), med=round(float(np.median(np.abs(x))) * 100, 2), in10=round(float((np.abs(x) <= .1).mean()) * 100, 1), hi10=round(float((x > .1).mean()) * 100, 1), lo10=round(float((x < -.1).mean()) * 100, 1), bias=round(float(np.median(x)) * 100, 2), p90=round(float(np.quantile(x, 0.9)) * 100, 1))
CUTS = [76.8, 68.2, 59.9, 48.6]; LAB = ["좋은 집(76.8↑)", "양호(68.2~)", "보통(59.9~)", "인기 낮음(48.6~)", "비인기(48.6 미만)"]
grade = np.full(N, -1)
for i in range(N):
    if np.isnan(SC[i]): continue
    grade[i] = 0 if SC[i] >= CUTS[0] else 1 if SC[i] >= CUTS[1] else 2 if SC[i] >= CUTS[2] else 3 if SC[i] >= CUTS[3] else 4
print(f"\n[1] 점수 등급별 예상매도가 신뢰도 (시험 {int(use.sum()):,}건, 2025-07 이후 실거래, 그 거래 30일 전 자료)", flush=True)
OUT = {"all": stats(use)}; print(f"  전체: {OUT['all']}", flush=True)
for g in range(5):
    r = stats(use & (grade == g)); OUT[LAB[g]] = r
    print(f"  {LAB[g]:<16} n={r['n']:,} · 중앙 오차 {r['med']}% · ±10%이내 {r['in10']}% · 10%넘게 높음 {r['hi10']}% · 10%넘게 낮음 {r['lo10']}% · 쏠림 {r['bias']}% · 상위10% 과대 {r['p90']}%", flush=True)
for nm, arr in (("평형 인기", PA), ("가격 인기", PB), ("생활권 규모", PV), ("연식", PC)):
    mk = use & ~np.isnan(arr); q = np.quantile(arr[mk], [0.2, 0.4, 0.6, 0.8]); b = np.digitize(arr, q)
    print(f"  [{nm}] 5분위(낮음→높음) 중앙 오차 / 10%넘게 높음: " + " | ".join(f"{stats(mk & (b == k))['med']}% / {stats(mk & (b == k))['hi10']}%" for k in range(5)), flush=True)

# ─── 2) 필터로 걸렀을 때 ───
print("\n[2] 필터 적용 시(점수 높은 쪽만 남김)", flush=True)
for nm, mk in (("전체", use), ("보통 이상(59.9↑)", use & (grade >= 0) & (grade <= 2)), ("양호 이상(68.2↑)", use & (grade >= 0) & (grade <= 1)), ("좋은 집만(76.8↑)", use & (grade == 0))):
    r = stats(mk); OUT["필터 " + nm] = r
    print(f"  {nm:<18} 남는 비율 {r['n']/int(use.sum())*100:.0f}% · 중앙 오차 {r['med']}% · ±10%이내 {r['in10']}% · 10%넘게 높음 {r['hi10']}% · 상위10% 과대 {r['p90']}%", flush=True)

# ─── 3) 점수 구간별 보정(앞 절반 거래로 구간별 쏠림을 구해 뒤 절반에 적용 - 시간 순서) ───
print("\n[3] 점수 구간별 하향 보정 시험(앞 절반 학습 → 뒤 절반 시험)", flush=True)
d_ = T["day"]; cut = np.quantile(d_[use], 0.5); fit_m = use & (d_ <= cut) & (grade >= 0); tst = use & (d_ > cut) & (grade >= 0)
adjf = np.ones(5)
for g in range(5):
    mm = fit_m & (grade == g)
    if mm.sum() >= 100: adjf[g] = 1.0 / (1.0 + float(np.median(err[mm])))   # 구간별 쏠림(중앙)을 없애는 배율
print("  구간별 보정 배율:", {LAB[g]: round(float(adjf[g]), 3) for g in range(5)}, flush=True)
est2 = est * adjf[np.clip(grade, 0, 4)]; err_b = err.copy(); err2 = est2 / T["price"] - 1
def st2(m, x):
    y = x[m]; return dict(n=int(m.sum()), med=round(float(np.median(np.abs(y))) * 100, 2), in10=round(float((np.abs(y) <= .1).mean()) * 100, 1), hi10=round(float((y > .1).mean()) * 100, 1), lo10=round(float((y < -.1).mean()) * 100, 1), bias=round(float(np.median(y)) * 100, 2))
b0, b1 = st2(tst, err_b), st2(tst, err2); OUT["보정 전"] = b0; OUT["보정 후"] = b1
print(f"  보정 전: {b0}\n  보정 후: {b1}", flush=True)
for g in range(5):
    m = tst & (grade == g); print(f"    {LAB[g]:<16} 보정 전 중앙 {st2(m, err_b)['med']}%·높음10%+ {st2(m, err_b)['hi10']}% → 후 {st2(m, err2)['med']}%·{st2(m, err2)['hi10']}%", flush=True)
json.dump(OUT, open("villa-goodfilter.json", "w", encoding="utf-8"), ensure_ascii=False, default=str)
