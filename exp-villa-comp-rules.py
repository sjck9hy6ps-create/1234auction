"""
🏘️ 빌라 비교 거래 규칙의 객관 근거 찾기 (2026-12-12, 측정 전용 — 앱·저장값 변경 없음)
배경: 비교 거래의 면적 ±6㎡/±8㎡/±10%, 연식 ±3/±5/±8년 같은 기준이 데이터로 정한 값이 아니라 임의 상수였음(사용자 지적 12-12).
이 시험이 답하려는 것:
 A) 같은 동·같은 분기 안에서 연식·면적·층이 ㎡당 가격을 얼마나 바꾸는가 (실측 효과, 수치표)
 B) 같은 동 최근 12개월 거래로 예상매도가를 만들 때 면적·연식 범위를 어떻게 잡아야 오차가 가장 작은가,
    그리고 범위로 거르는 대신 A에서 배운 효과로 비교 거래를 '이 집 조건으로 환산'하면 더 나은가
시간 순서: 효과(A)와 환산식은 시험 기간 이전 거래로만 학습, 시험은 그 이후 거래(그 거래 30일 전 자료만 사용).
입력: villa-df.pkl(backtest-villa-data-scale.py MODE=prepare가 만든 빌라 거래 전체; 직거래·해제 제외 반영). DB 읽기 없음.
"""
import json, os, sys
import numpy as np, pandas as pd

DF = os.environ.get("DF_FILE", "input/villa-df.pkl")
TEST_FROM = int(os.environ.get("TEST_FROM", "20250701"))
MAX_TEST = int(os.environ.get("MAX_TEST", "40000"))
df = pd.read_pickle(DF)
METRO = ("서울", "인천", "경기")
df = df[df["region"].astype(str).str.startswith(METRO)].copy()
df["by"] = pd.to_numeric(df["build_year"], errors="coerce")
df.loc[(df["by"] < 1960) | (df["by"] > 2026), "by"] = np.nan
df["yr"] = (df["deal_date"] // 10000).astype(int)
df["age"] = df["yr"] - df["by"]
df.loc[df["age"] < 0, "age"] = 0
df["lp"] = np.log(df["ppm"])
df["q"] = (df["deal_date"] // 100 // 100) * 10 + ((df["deal_date"] // 100) % 100 - 1) // 3  # 분기 번호
print(f"거래 {len(df):,}건(수도권), 준공연도 있음 {df['by'].notna().mean()*100:.1f}%, 기간 {df['deal_date'].min()}~{df['deal_date'].max()}", flush=True)

# ───────── A) 같은 동·같은 분기 대비 ㎡당 가격 차이 ─────────
def feats(d):
    a = d["age"].clip(0, 40).fillna(np.nan)
    ls = np.log(d["size"])
    fl = pd.to_numeric(d["floor"], errors="coerce")
    X = pd.DataFrame({
        "age": a, "age2": a ** 2 / 40.0, "ls": ls, "ls2": ls ** 2,
        "f_b": (fl <= 0).astype(float), "f_1": (fl == 1).astype(float), "f_5": (fl >= 5).astype(float)}, index=d.index)
    return X

train = df[df["deal_date"] < TEST_FROM].copy()
tr = train.dropna(subset=["age"]).copy()
tr["g"] = tr["dk"].astype(str) + "|" + tr["q"].astype(str)
cnt = tr.groupby("g")["lp"].transform("size")
tr = tr[cnt >= 5].copy()
X = feats(tr); y = tr["lp"]
gm = tr["g"]
Xd = X - X.groupby(gm).transform("mean"); yd = y - y.groupby(gm).transform("mean")
coef, *_ = np.linalg.lstsq(Xd.values, yd.values, rcond=None)
COEF = dict(zip(X.columns, coef))
resid = yd.values - Xd.values @ coef
print(f"\n[A] 학습 {len(tr):,}건(2023~{TEST_FROM}), 동·분기 고정효과 제거 후 회귀. 설명력 R2(동·분기 내) {1 - resid.var()/yd.var():.3f}", flush=True)
print("   계수:", {k: round(float(v), 4) for k, v in COEF.items()}, flush=True)

def eff_age(a0, a1):   # a0 대비 a1 연식의 ㎡당 가격 차이(%)
    f = lambda a: COEF["age"] * a + COEF["age2"] * a * a / 40.0
    return (np.exp(f(a1) - f(a0)) - 1) * 100
def eff_size(s0, s1):
    f = lambda s: COEF["ls"] * np.log(s) + COEF["ls2"] * np.log(s) ** 2
    return (np.exp(f(s1) - f(s0)) - 1) * 100
TAB = {}
print("\n   ▷ 연식 효과(같은 동·분기·면적·층, 신축 0년 대비 ㎡당 가격 %)", flush=True)
TAB["연식"] = {f"{a}년": round(float(eff_age(0, a)), 1) for a in (3, 5, 8, 10, 15, 20, 25, 30, 40)}
print("  ", TAB["연식"], flush=True)
print("   ▷ 연식 차이 구간별(기준 대비 ±): 같은 값 가까운 연식끼리 비교할 때 생기는 가격 차이", flush=True)
TAB["연식차_10년"] = {f"{a}년 vs {a+10}년": round(float(eff_age(a, a + 10)), 1) for a in (0, 5, 10, 15, 20, 25)}
TAB["연식차_3년"] = {f"{a}년 vs {a+3}년": round(float(eff_age(a, a + 3)), 1) for a in (0, 5, 10, 15, 20, 25)}
TAB["연식차_8년"] = {f"{a}년 vs {a+8}년": round(float(eff_age(a, a + 8)), 1) for a in (0, 5, 10, 15, 20, 25)}
for k in ("연식차_3년", "연식차_8년", "연식차_10년"): print("  ", k, TAB[k], flush=True)
print("   ▷ 면적 효과(60㎡ 대비 ㎡당 가격 %)", flush=True)
TAB["면적"] = {f"{s}㎡": round(float(eff_size(60, s)), 1) for s in (25, 33, 40, 50, 60, 70, 85, 100, 120)}
print("  ", TAB["면적"], flush=True)
TAB["면적차_±6㎡"] = {f"{s}㎡ vs {s+6}㎡": round(float(eff_size(s, s + 6)), 1) for s in (30, 40, 50, 60, 70, 85)}
TAB["면적차_±10%"] = {f"{s}㎡ vs {round(s*1.1)}㎡": round(float(eff_size(s, s * 1.1)), 1) for s in (30, 40, 50, 60, 70, 85)}
for k in ("면적차_±6㎡", "면적차_±10%"): print("  ", k, TAB[k], flush=True)
TAB["층(1층 대비, ㎡당 %)"] = {"지하": round((np.exp(COEF["f_b"] - COEF["f_1"]) - 1) * 100, 1), "1층": 0.0, "2~4층": round((np.exp(-COEF["f_1"]) - 1) * 100, 1), "5층+": round((np.exp(COEF["f_5"] - COEF["f_1"]) - 1) * 100, 1)}
print("   ▷ 층:", TAB["층(1층 대비, ㎡당 %)"], flush=True)

# 효과 구간별 단순 평균(회귀 형태 가정 없이): 같은 동·분기 평균 대비 잔차 평균
tr["res0"] = tr["lp"] - tr.groupby("g")["lp"].transform("mean")
bands = pd.cut(tr["age"], [-1, 4, 9, 14, 19, 24, 29, 39, 99], labels=["0-4", "5-9", "10-14", "15-19", "20-24", "25-29", "30-39", "40+"])
RAW_AGE = tr.groupby(bands, observed=True)["res0"].agg(lambda s: round((np.exp(s.mean()) - 1) * 100, 1)).to_dict()
RAW_AGE_N = tr.groupby(bands, observed=True).size().to_dict()
print("   ▷ (참고) 연식 구간별 단순 평균 차이(회귀 가정 없음, 같은 동·분기 평균 대비 %):", {k: (v, int(RAW_AGE_N[k])) for k, v in RAW_AGE.items()}, flush=True)
sb = pd.cut(tr["size"], [0, 30, 40, 50, 60, 70, 85, 100, 999], labels=["~30", "30-40", "40-50", "50-60", "60-70", "70-85", "85-100", "100+"])
RAW_SZ = tr.groupby(sb, observed=True)["res0"].agg(lambda s: round((np.exp(s.mean()) - 1) * 100, 1)).to_dict()
print("   ▷ (참고) 면적 구간별 단순 평균 차이:", RAW_SZ, flush=True)

# ───────── B) 비교 규칙 시험 ─────────
Xall = feats(df)
# 결측(연식 모름)은 환산값 NaN
adj_cols = np.array([COEF[c] for c in Xall.columns])
df["adjv"] = np.where(Xall.notna().all(axis=1), np.nan_to_num(Xall.fillna(0).values) @ adj_cols, np.nan)

test = df[(df["deal_date"] >= TEST_FROM) & df["by"].notna()].copy()
print(f"\n[B] 시험 거래 {len(test):,}건(연식 있음, {TEST_FROM}~)", flush=True)
if len(test) > MAX_TEST: test = test.sample(MAX_TEST, random_state=7)
G = {k: g.sort_values("day") for k, g in df.groupby("dk")}
GA = {k: (g["day"].values, g["size"].values, g["by"].values, g["lp"].values, g["adjv"].values, g["price"].values, g["bld"].values) for k, g in G.items()}

AREA = {"±3㎡": ("abs", 3), "±6㎡": ("abs", 6), "±8㎡": ("abs", 8), "±10%": ("pct", .10), "±15%": ("pct", .15), "±25%": ("pct", .25), "제한 없음": ("none", 0)}
AGE = {"±3년": 3, "±5년": 5, "±8년": 8, "±15년": 15, "제한 없음": None}
MONTHS = int(os.environ.get("WIN_DAYS", "365"))
variants = [(a, g, adj) for a in AREA for g in AGE for adj in (False, True)]
res = {v: np.full(len(test), np.nan) for v in variants}
tdk = test["dk"].values; tday = test["day"].values; tsz = test["size"].values; tby = test["by"].values; tprice = test["price"].values; tadj = test["adjv"].values
for j in range(len(test)):
    g = GA.get(tdk[j])
    if g is None: continue
    d, s, b, lp, ad, pr, bl = g
    hi = np.searchsorted(d, tday[j] - 30, side="right"); lo = np.searchsorted(d, tday[j] - 30 - MONTHS, side="left")
    if hi - lo < 3: continue
    ss = s[lo:hi]; bb = b[lo:hi]; ll = lp[lo:hi]; aa = ad[lo:hi]
    okb = ~np.isnan(bb)
    for an, (kind, t) in AREA.items():
        if kind == "abs": ma = np.abs(ss - tsz[j]) <= t
        elif kind == "pct": ma = np.abs(ss - tsz[j]) <= t * tsz[j]
        else: ma = np.ones(len(ss), bool)
        for gn, gt in AGE.items():
            m = ma & okb if gt is None else ma & okb & (np.abs(bb - tby[j]) <= gt)
            if m.sum() < 3: continue
            for adj in (False, True):
                if adj:
                    if np.isnan(tadj[j]): continue
                    v = ll[m] + (tadj[j] - aa[m]); v = v[~np.isnan(v)]
                    if len(v) < 3: continue
                else: v = ll[m]
                res[(an, gn, adj)][j] = np.exp(np.median(v)) * tsz[j]
    if j % 10000 == 0: print("  ...", j, flush=True)

def stats(est, mask=None):
    ok = ~np.isnan(est) if mask is None else (~np.isnan(est)) & mask
    if ok.sum() == 0: return None
    e = est[ok] / tprice[ok] - 1
    return {"n": int(ok.sum()), "중앙오차%": round(float(np.median(np.abs(e))) * 100, 2), "±10%이내%": round(float((np.abs(e) <= .10).mean()) * 100, 1),
            "10%넘게높음%": round(float((e > .10).mean()) * 100, 1), "쏠림%": round(float(np.median(e)) * 100, 2), "평균오차%": round(float(np.mean(np.abs(e))) * 100, 2)}
common = np.ones(len(test), bool)
for v in variants: common &= ~np.isnan(res[v])
print(f"\n모든 규칙에서 값이 나온 공통 거래 {int(common.sum()):,}건 (비교는 이 거래로 동일 조건 비교)", flush=True)
rows = []
for v in variants:
    sc = stats(res[v], common); sa = stats(res[v])
    rows.append({"면적": v[0], "연식": v[1], "환산": v[2], "공통": sc, "전체": sa})
rows_c = sorted([r for r in rows if r["공통"]], key=lambda r: r["공통"]["중앙오차%"])
print("\n=== 공통 거래 기준 오차 순위(낮을수록 좋음) 상위 15 / 하위 5 ===", flush=True)
def line(r): c = r["공통"]; a = r["전체"]; return f"면적 {r['면적']:>6} · 연식 {r['연식']:>6} · 환산 {'O' if r['환산'] else 'X'} → 중앙 {c['중앙오차%']}% · ±10%이내 {c['±10%이내%']}% · 높게10%+ {c['10%넘게높음%']}% · 쏠림 {c['쏠림%']}% (전체 {a['n']}건 중앙 {a['중앙오차%']}%)"
for r in rows_c[:15]: print(line(r), flush=True)
print("...", flush=True)
for r in rows_c[-5:]: print(line(r), flush=True)
# 가장 엄격한 규칙(±3㎡·±3년)은 거래가 드문 곳에서 값이 안 나와 공통 거래를 크게 줄이므로, 그 둘을 뺀 규칙끼리 따로 한 번 더 비교
common2 = np.ones(len(test), bool)
for v in variants:
    if v[0] != "±3㎡" and v[1] != "±3년": common2 &= ~np.isnan(res[v])
print(f"\n[보조] 엄격 규칙(±3㎡·±3년) 제외 공통 거래 {int(common2.sum()):,}건 기준 순위 상위 10", flush=True)
rows2 = []
for v in variants:
    if v[0] == "±3㎡" or v[1] == "±3년": continue
    sc = stats(res[v], common2)
    if sc: rows2.append({"면적": v[0], "연식": v[1], "환산": v[2], "공통": sc, "전체": stats(res[v])})
rows2.sort(key=lambda r: r["공통"]["중앙오차%"])
for r in rows2[:10]: print(line(r), flush=True)
print("   ...", flush=True)
for r in rows2:
    if r["면적"] == "±8㎡" and r["연식"] == "±5년": print("   (현재 앱 규칙)", line(r), flush=True)
    if r["면적"] == "제한 없음" and r["연식"] == "제한 없음": print("   (제한 없음)", line(r), flush=True)
cur = [r for r in rows if r["면적"] == "±8㎡" and r["연식"] == "±5년" and not r["환산"]]
print("\n지금 앱 같은 동 규칙(±8㎡·±5년·환산 없음):", line(cur[0]) if cur and cur[0]["공통"] else "-", flush=True)
# 면적·연식·환산별 평균(다른 축 평균)으로 축별 영향 보기
def marg(axis):
    out = {}
    for r in rows_c:
        out.setdefault(str(r[axis]), []).append(r["공통"]["중앙오차%"])
    return {k: round(float(np.mean(v)), 2) for k, v in out.items()}
print("\n면적 규칙별 평균 중앙오차:", marg("면적"), flush=True)
print("연식 규칙별 평균 중앙오차:", marg("연식"), flush=True)
print("환산 여부별 평균 중앙오차:", marg("환산"), flush=True)
# 연식별(시험 거래의 연식 구간)로 쪼갠 오차: 구축에서 특히 흔들리는지
tb = pd.cut(test["age"].values, [-1, 9, 19, 29, 99], labels=["10년내", "10~19", "20~29", "30+"])
best = rows_c[0]; bk = (best["면적"], best["연식"], best["환산"]); ck = ("±8㎡", "±5년", False)
SPL = {}
for nm, k in (("현재(±8㎡·±5년)", ck), ("1위", bk), ("제한없음·환산", ("제한 없음", "제한 없음", True))):
    SPL[nm] = {str(b): stats(res[k], common & (tb == b)) for b in ["10년내", "10~19", "20~29", "30+"]}
    print(nm, {b: (SPL[nm][b] or {}).get("중앙오차%") for b in SPL[nm]}, flush=True)
json.dump({"coef": {k: float(v) for k, v in COEF.items()}, "tables": TAB, "raw_age": RAW_AGE, "raw_size": RAW_SZ, "rows": rows, "common_n": int(common.sum()), "split": SPL, "rows2": rows2, "common2_n": int(common2.sum())},
          open("villa-comp-rules.json", "w", encoding="utf-8"), ensure_ascii=False, default=str)
