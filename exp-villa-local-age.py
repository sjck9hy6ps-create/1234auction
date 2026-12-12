"""
🏘️ 생활권별 연식 가격 효과 시험 (2026-12-12, 측정 전용 — 앱·저장값 변경 없음)
사용자 지적: 같은 법정동 안에서도 생활권에 따라 연식의 가격 차이 정도가 다르다. 빌라의 핵심은 생활권.
묻는 것:
 1) 생활권(가까운 거래 200건)마다 연식 효과의 크기가 실제로 다른가, 그 차이가 시간이 지나도 유지되는가(앞·뒤 기간 상관)
 2) 그 생활권 맞춤 효과로 비교 거래를 환산하면, 전국(수도권) 공통 효과로 환산할 때보다 오차가 줄어드는가 (시간 순서 시험)
방법: 학습(2025-07 이전) 거래로 공통 효과(exp-villa-comp-rules.py와 같은 동·분기 고정효과 회귀)를 구하고, 각 생활권에서는 '공통 연식 효과 곡선의 배율 k'만 따로 추정
 (거래 좌표 기준 가까운 학습 거래 N건, 거리 가중, k=1 쪽으로 당기는 능형 축소). k=1.3이면 그 동네는 연식에 따른 가격 하락이 공통보다 30% 가파르다는 뜻.
시험: 2025-07 이후 거래의 그 거래 30일 전 자료(같은 동 12개월·면적 ±15%)로 예상매도가를 만들되, 연식 환산 배율만 k=1(공통) vs 생활권 k로 바꿔 비교.
입력: villa-df.pkl(좌표 lat/lon 포함). DB 읽기 없음.
"""
import json, os
import numpy as np, pandas as pd
from scipy.spatial import cKDTree

DF = os.environ.get("DF_FILE", "input/villa-df.pkl")
TEST_FROM = int(os.environ.get("TEST_FROM", "20250701"))
MAX_TEST = int(os.environ.get("MAX_TEST", "40000"))
NN = int(os.environ.get("NN", "200"))
LAM = float(os.environ.get("LAM", "40"))   # 축소 강도(유효 표본 수 단위: k=1 쪽으로 당기는 가상 관측 수)
df = pd.read_pickle(DF)
df = df[df["region"].astype(str).str.startswith(("서울", "인천", "경기"))].copy()
df["by"] = pd.to_numeric(df["build_year"], errors="coerce"); df.loc[(df["by"] < 1960) | (df["by"] > 2026), "by"] = np.nan
df["yr"] = (df["deal_date"] // 10000).astype(int); df["age"] = (df["yr"] - df["by"]).clip(lower=0)
df["lp"] = np.log(df["ppm"])
df["q"] = (df["deal_date"] // 100 // 100) * 10 + ((df["deal_date"] // 100) % 100 - 1) // 3
df["lat"] = pd.to_numeric(df["lat"], errors="coerce"); df["lon"] = pd.to_numeric(df["lon"], errors="coerce")
print(f"거래 {len(df):,}건, 좌표 {df['lat'].notna().mean()*100:.1f}%, 준공연도 {df['by'].notna().mean()*100:.1f}%", flush=True)

def feats(d):
    a = d["age"].clip(0, 40); ls = np.log(d["size"]); fl = pd.to_numeric(d["floor"], errors="coerce")
    return pd.DataFrame({"age": a, "age2": a ** 2 / 40.0, "ls": ls, "ls2": ls ** 2, "f_b": (fl <= 0).astype(float), "f_1": (fl == 1).astype(float), "f_5": (fl >= 5).astype(float)}, index=d.index)
AGEC, OTH = ["age", "age2"], ["ls", "ls2", "f_b", "f_1", "f_5"]

train = df[(df["deal_date"] < TEST_FROM)].dropna(subset=["by"]).copy()
train["g"] = train["dk"].astype(str) + "|" + train["q"].astype(str)
train = train[train.groupby("g")["lp"].transform("size") >= 5].copy()
X = feats(train); gm = train["g"]
Xd = X - X.groupby(gm).transform("mean"); yd = train["lp"] - train.groupby("g")["lp"].transform("mean")
coef, *_ = np.linalg.lstsq(Xd.values, yd.values, rcond=None); C = dict(zip(X.columns, coef))
print("공통 계수:", {k: round(float(v), 4) for k, v in C.items()}, flush=True)
fage = lambda a: C["age"] * np.clip(a, 0, 40) + C["age2"] * np.clip(a, 0, 40) ** 2 / 40.0     # 공통 연식 곡선(로그 가격)
foth = lambda d: feats(d)[OTH].values @ np.array([C[c] for c in OTH])
# 학습 거래별: 연식 외 효과를 뺀 잔차(동·분기 평균 제거)와 연식 곡선(동·분기 평균 제거)
train["fa"] = fage(train["age"].values); train["fo"] = foth(train)
train["xt"] = train["fa"] - train.groupby("g")["fa"].transform("mean")
train["yt"] = (train["lp"] - train["fo"]) - (train["lp"] - train["fo"]).groupby(train["g"]).transform("mean")
tp = train[train["lat"].notna()].copy()
KM = 111.0 * np.cos(np.radians(37.5))
P = np.c_[tp["lat"].values * 111.0, tp["lon"].values * KM]; tree = cKDTree(P)
xt, yt, dayt = tp["xt"].values, tp["yt"].values, tp["day"].values
lam = LAM * float(np.mean(xt ** 2))

def local_k(lat, lon, cut_day=None):
    q = np.c_[lat * 111.0, lon * KM]
    dist, idx = tree.query(q, k=NN)
    h = np.maximum(dist[:, -1:], 0.3)                     # 가장 먼 이웃 거리(최소 300m)를 대역폭으로
    w = np.exp(-(dist / h) ** 2)
    sxy = (w * xt[idx] * yt[idx]).sum(1); sxx = (w * xt[idx] ** 2).sum(1)
    raw = sxy / np.maximum(sxx, 1e-9)
    k = (sxy + lam) / (sxx + lam)
    return k, raw, dist[:, -1]

# ─── 1) 생활권별 k의 분포·안정성 ───
smp = tp.sample(min(60000, len(tp)), random_state=3)
k_all, raw_all, rad_all = local_k(smp["lat"].values, smp["lon"].values)
print(f"\n[1] 생활권 연식 배율 k(공통=1): 분위수 5/25/50/75/95% = {np.round(np.percentile(k_all,[5,25,50,75,95]),2).tolist()} · 이웃 {NN}건 반경 중앙 {np.median(rad_all)*1000:.0f}m", flush=True)
smp = smp.assign(k=k_all)
smp["sido"] = smp["region"].astype(str).str[:2]
print("   시도별 k 중앙:", smp.groupby("sido")["k"].median().round(2).to_dict(), flush=True)
# 같은 동 안에서도 다른가: 동별 k의 표준편차(동 안 격차)와 전체 표준편차 비교
wd = smp.groupby("dk")["k"].agg(["std", "count"]); wd = wd[wd["count"] >= 30]
print(f"   같은 법정동 안 k 표준편차 중앙 {wd['std'].median():.3f} (전체 {smp['k'].std():.3f}) · 동 {len(wd):,}곳", flush=True)
# 안정성: 앞(2023~2024-06) vs 뒤(2024-07~2025-06) 학습 거래로 따로 구한 k의 상관
half = 20240701
def k_from(sub, pts):
    t = cKDTree(np.c_[sub["lat"].values * 111.0, sub["lon"].values * KM]); x = sub["xt"].values; y = sub["yt"].values
    dist, idx = t.query(np.c_[pts["lat"].values * 111.0, pts["lon"].values * KM], k=NN)
    h = np.maximum(dist[:, -1:], 0.3); w = np.exp(-(dist / h) ** 2)
    sxy = (w * x[idx] * y[idx]).sum(1); sxx = (w * x[idx] ** 2).sum(1)
    return (sxy + lam) / (sxx + lam)
pts = tp.sample(min(20000, len(tp)), random_state=5)
A_ = tp[tp["deal_date"] < half]; B_ = tp[tp["deal_date"] >= half]
ka, kb = k_from(A_, pts), k_from(B_, pts)
cor = float(np.corrcoef(ka, kb)[0, 1]); print(f"   안정성: 같은 자리에서 앞기간 k와 뒤기간 k의 상관 {cor:.2f} (1에 가까울수록 생활권 고유 특성)", flush=True)
hi = (ka > 1.15); lo_ = (ka < 0.85)
print(f"   앞기간 k>1.15 자리({int(hi.sum())}곳)의 뒤기간 k 평균 {kb[hi].mean():.2f} · 앞기간 k<0.85 자리({int(lo_.sum())}곳)의 뒤기간 k 평균 {kb[lo_].mean():.2f}", flush=True)

# ─── 2) 시험: 공통 효과 vs 생활권 효과로 환산 ───
test = df[(df["deal_date"] >= TEST_FROM) & df["by"].notna() & df["lat"].notna()].copy()
print(f"\n[2] 시험 거래 {len(test):,}건(좌표·연식 있음)", flush=True)
if len(test) > MAX_TEST: test = test.sample(MAX_TEST, random_state=7)
kt, _, _ = local_k(test["lat"].values, test["lon"].values)
test["k"] = kt
dfa = df.copy(); dfa["fa"] = fage(dfa["age"].values); dfa["fo"] = foth(dfa)
G = {k: g.sort_values("day") for k, g in dfa.groupby("dk")}
GA = {k: (g["day"].values, g["size"].values, g["by"].values, g["lp"].values, g["fa"].values, g["fo"].values) for k, g in G.items()}
tdk, tday, tsz, tby, tprice, tk = (test[c].values for c in ("dk", "day", "size", "by", "price", "k"))
tfa = fage(test["age"].values); tfo = foth(test)
VAR = [("공통 효과(k=1)", lambda k: 1.0), ("생활권 효과(k)", lambda k: k), ("생활권 효과 절반 반영", lambda k: 0.5 + 0.5 * k)]
AGEF = [None, 3]
res = {(v[0], a): np.full(len(test), np.nan) for v in VAR for a in AGEF}
for j in range(len(test)):
    g = GA.get(tdk[j])
    if g is None: continue
    d, s, b, lp, fa, fo = g
    hi_ = np.searchsorted(d, tday[j] - 30, side="right"); lo = np.searchsorted(d, tday[j] - 30 - 365, side="left")
    if hi_ - lo < 3: continue
    m0 = (np.abs(s[lo:hi_] - tsz[j]) <= 0.15 * tsz[j]) & ~np.isnan(b[lo:hi_])
    for a in AGEF:
        m = m0 if a is None else m0 & (np.abs(b[lo:hi_] - tby[j]) <= a)
        if m.sum() < 3: continue
        for nm, fk in VAR:
            kk = fk(tk[j])
            v = lp[lo:hi_][m] + (tfa[j] - fa[lo:hi_][m]) * kk + (tfo[j] - fo[lo:hi_][m])
            res[(nm, a)][j] = np.exp(np.median(v)) * tsz[j]
common = np.ones(len(test), bool)
for kx in res: common &= ~np.isnan(res[kx])
def st(est, mask):
    ok = (~np.isnan(est)) & mask; e = est[ok] / tprice[ok] - 1
    return {"n": int(ok.sum()), "중앙오차%": round(float(np.median(np.abs(e))) * 100, 2), "±10%이내%": round(float((np.abs(e) <= .10).mean()) * 100, 1), "10%넘게높음%": round(float((e > .10).mean()) * 100, 1), "쏠림%": round(float(np.median(e)) * 100, 2)}
print(f"공통 거래 {int(common.sum()):,}건 기준 (같은 동 12개월·면적 ±15%)", flush=True)
OUT = {}
for (nm, a), est in res.items():
    r = st(est, common); OUT[f"{nm}|{'연식±'+str(a)+'년' if a else '연식 제한 없음'}"] = r
    print(f"  {nm:<14} · {'연식 ±'+str(a)+'년' if a else '연식 제한 없음':<10} → 중앙 {r['중앙오차%']}% · ±10%이내 {r['±10%이내%']}% · 높게10%+ {r['10%넘게높음%']}% · 쏠림 {r['쏠림%']}%", flush=True)
# k가 공통과 크게 다른 생활권에서 개선이 큰가
dev = np.abs(test["k"].values - 1) >= 0.15
for lab, mk in (("k가 공통과 15%↑ 다른 생활권", common & dev), ("k가 공통과 비슷한 생활권", common & ~dev)):
    a0, a1 = st(res[("공통 효과(k=1)", None)], mk), st(res[("생활권 효과(k)", None)], mk)
    print(f"  [{lab}] {a0['n']:,}건: 공통 {a0['중앙오차%']}% → 생활권 {a1['중앙오차%']}% (±10%이내 {a0['±10%이내%']}→{a1['±10%이내%']}%)", flush=True)
tb = pd.cut(test["age"].values, [-1, 9, 19, 29, 99], labels=["10년내", "10~19", "20~29", "30+"])
for b in ["10년내", "10~19", "20~29", "30+"]:
    mk = common & (tb == b); a0, a1 = st(res[("공통 효과(k=1)", None)], mk), st(res[("생활권 효과(k)", None)], mk)
    print(f"  [연식 {b}] {a0['n']:,}건: 공통 {a0['중앙오차%']}% → 생활권 {a1['중앙오차%']}%", flush=True)
json.dump({"coef": {k: float(v) for k, v in C.items()}, "k_pct": np.percentile(k_all, [5, 25, 50, 75, 95]).tolist(), "within_dong_std": float(wd["std"].median()), "stability_corr": cor, "result": OUT, "common_n": int(common.sum())},
          open("villa-local-age.json", "w", encoding="utf-8"), ensure_ascii=False, default=str)
