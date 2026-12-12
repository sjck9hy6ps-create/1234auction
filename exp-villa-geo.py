"""
🏘️ [지리 특성판] 빌라 '동네 비교군' 시험 (2026-12-12, 측정 전용 — 앱·저장값 변경 없음)
사용자: 빌라는 아파트와 거래 빈도가 달라 같은 건물만 찾으면 오차를 줄일 수 없다. 동네 부동산처럼 '생활권·비교군'으로 팔릴 만한 가격을 찾아야 한다.
묻는 것:
 1) 법정동 단위(지금 앱 방식) 대신 '그 집 주변 가까운 거래'(좌표 거리 가중)를 비교군으로 쓰면 오차가 줄어드는가? 대역폭(300m·500m·1km)·기간(12·18개월)별로.
 2) 같은 건물 거래 가산, 승강기·연식·면적·층 환산(실측 계수)을 더하면?
 3) '팔릴 만한 가격(상단)': 비교군 환산가의 분위수(50~90%)가 실제 거래가를 몇 % 덮는지(보정도) - 호가 자료 없이 거래가 안에서 본 상단.
시험: 2025-07 이후 거래마다 그 거래 30일 전까지 거래만 비교군으로(미래 차단). 환산 계수는 2025-07 이전 거래로만 추정. DB 읽기 없음.
"""
import json, os
import time, requests
import numpy as np, pandas as pd
from scipy.spatial import cKDTree

DF = os.environ.get("DF_FILE", "input/villa-df.pkl")
TEST_FROM = int(os.environ.get("TEST_FROM", "20250701"))
MAX_TEST = int(os.environ.get("MAX_TEST", "30000"))
KNN = int(os.environ.get("KNN", "400"))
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


# ─── 지리 특성: 가까운 전철역 거리, 고도·주변 대비 고도(언덕) ───
KMc = 111.0 * np.cos(np.radians(37.5))
def overpass(q):
    for att in range(8):
        for url in ("https://overpass-api.de/api/interpreter", "https://lz4.overpass-api.de/api/interpreter", "https://z.overpass-api.de/api/interpreter"):
            try:
                r = requests.post(url, data={"data": q}, headers={"User-Agent": "villa-research/1.0"}, timeout=120)
                if r.status_code == 200 and r.text.lstrip().startswith("{"): return r.json()
                print("   overpass", url.split("/")[2], r.status_code, flush=True)
            except Exception as e: print("   overpass 오류", url.split("/")[2], str(e)[:60], flush=True)
        time.sleep(15 * (att + 1))
    return None
els = []
for (a, b, c, d) in [(36.8, 126.3, 37.3, 127.1), (36.8, 127.1, 37.3, 127.9), (37.3, 126.3, 37.8, 127.1), (37.3, 127.1, 37.8, 127.9), (37.8, 126.3, 38.3, 127.1), (37.8, 127.1, 38.3, 127.9)]:
    js = overpass(f'[out:json][timeout:90];(node["railway"="station"]({a},{b},{c},{d});node["railway"="halt"]({a},{b},{c},{d}););out;')
    if js: els += js.get("elements", [])
    time.sleep(3)
stn = pd.DataFrame([(e["lat"], e["lon"]) for e in els], columns=["lat", "lon"]).drop_duplicates()
print(f"전철·철도역 {len(stn):,}곳", flush=True)
coords = df.loc[df["lat"].notna(), ["lat", "lon"]].round(3).drop_duplicates().reset_index(drop=True)
if len(stn) > 50:
    ts = cKDTree(np.c_[stn["lat"].values * 111.0, stn["lon"].values * KMc]); dd, _ = ts.query(np.c_[coords["lat"].values * 111.0, coords["lon"].values * KMc]); coords["stn_km"] = dd
else: coords["stn_km"] = np.nan
elev = np.full(len(coords), np.nan); okc = 0
# 고도는 무료 서버의 하루 한도(좌표 1만 점)에 걸려 3.6만 점을 못 받음(2026-12-13) → 이번 시험은 역 거리만
for s0 in (range(0, len(coords), 100) if os.environ.get('USE_ELEV') == '1' else []):
    ch = coords.iloc[s0:s0 + 100]
    for _ in range(3):
        try:
            r = requests.get("https://api.open-meteo.com/v1/elevation", params={"latitude": ",".join(f"{v:.3f}" for v in ch["lat"]), "longitude": ",".join(f"{v:.3f}" for v in ch["lon"])}, timeout=60)
            if r.status_code == 200: elev[s0:s0 + len(ch)] = r.json()["elevation"]; okc += len(ch); break
            if r.status_code == 429: print('   고도 429 - 대기', flush=True); time.sleep(30)
            else: print('   고도 응답', r.status_code, r.text[:80], flush=True)
        except Exception as e: time.sleep(3)
    time.sleep(0.6)
    if (s0 // 100) % 25 == 0: print(f"   고도 {s0:,}/{len(coords):,} (성공 {okc:,})", flush=True)
coords["elev"] = elev
kt_ = cKDTree(np.c_[coords["lat"].values * 111.0, coords["lon"].values * KMc]); _, nb = kt_.query(np.c_[coords["lat"].values * 111.0, coords["lon"].values * KMc], k=25)
coords["elev_rel"] = coords["elev"] - np.nanmedian(coords["elev"].values[nb], axis=1)   # 주변 25곳(약 300m) 중앙 고도 대비: +면 언덕 위, -면 아래
print(f"고도 확보 {coords['elev'].notna().mean()*100:.1f}% · 역 거리 확보 {coords['stn_km'].notna().mean()*100:.1f}%", flush=True)
df["_k"] = list(zip(df["lat"].round(3), df["lon"].round(3)))
coords["_k"] = list(zip(coords["lat"], coords["lon"]))
mp = coords.set_index("_k")[["stn_km", "elev", "elev_rel"]]
for c in ("stn_km", "elev", "elev_rel"): df[c] = df["_k"].map(mp[c])
df = df.drop(columns=["_k"])
print("지리 특성 요약:", df[["stn_km", "elev", "elev_rel"]].describe().round(2).to_dict(), flush=True)

def feats(d, geo=False):
    a = d["age"].clip(0, 40); ls = np.log(d["size"]); fl = pd.to_numeric(d["floor"], errors="coerce")
    e = d["elvf"]
    out = pd.DataFrame({"age": a, "age2": a ** 2 / 40.0, "ls": ls, "ls2": ls ** 2, "f_b": (fl <= 0).astype(float), "f_1": (fl == 1).astype(float), "f_5": (fl >= 5).astype(float),
                         "elv": e.fillna(0.0), "elv_na": e.isna().astype(float)}, index=d.index)
    if geo:
        sk = d["stn_km"]; er = d["elev_rel"]
        out["stn_ln"] = np.log(sk.clip(0.1, 5.0).fillna(1.0)); out["stn_na"] = sk.isna().astype(float)
        out["hill"] = (er.clip(-30, 30) / 10.0).fillna(0.0); out["hill_na"] = er.isna().astype(float)
        out["elev_100"] = (d["elev"].clip(0, 300) / 100.0).fillna(0.0)
    return out
tr = df[df["deal_date"] < TEST_FROM].dropna(subset=["by"]).copy()
tr["g"] = tr["dk"].astype(str) + "|" + tr["q"].astype(str)
tr = tr[tr.groupby("g")["lp"].transform("size") >= 5].copy()
def fit(geo):
    X = feats(tr, geo); Xd = X - X.groupby(tr["g"]).transform("mean"); yd = tr["lp"] - tr.groupby("g")["lp"].transform("mean")
    coef, *_ = np.linalg.lstsq(Xd.values, yd.values, rcond=None); res = yd.values - Xd.values @ coef
    print(("지리 포함" if geo else "기본"), "환산 계수:", {k: round(float(v), 4) for k, v in zip(X.columns, coef)}, f"· 동·분기 안 설명력 R² {1 - res.var() / yd.values.var():.4f}", flush=True)
    return dict(zip(X.columns, coef)), np.array(coef)
C, CV = fit(False); C2g, CV2 = fit(True)
df["adj"] = feats(df).values @ CV
df["adjg"] = feats(df, True).values @ CV2                      # 그 거래 조건의 로그 가격 효과(연식·면적·층·승강기)
pool = df.dropna(subset=["lat", "lon", "by"]).copy()
KM = 111.0 * np.cos(np.radians(37.5))
tree = cKDTree(np.c_[pool["lat"].values * 111.0, pool["lon"].values * KM])
P = {c: pool[c].values.astype(float) for c in ("day", "size", "by", "lp", "adj", "adjg", "age")}

test = df[(df["deal_date"] >= TEST_FROM) & df["by"].notna() & df["lat"].notna()].copy()
if len(test) > MAX_TEST: test = test.sample(MAX_TEST, random_state=7)
test = test.reset_index(drop=True); N = len(test)
print(f"시험 거래 {N:,}건", flush=True)
T = {c: test[c].values.astype(float) for c in ("day", "size", "by", "adj", "adjg", "age", "price")}
_cd = pd.factorize(pd.concat([pool["dk"].astype(str), test["dk"].astype(str)], ignore_index=True))[0]; pdk, tdk = _cd[:len(pool)], _cd[len(pool):]
_cb = pd.factorize(pd.concat([pool["bk"].astype(str), test["bk"].astype(str)], ignore_index=True))[0]; pbk, tbk = _cb[:len(pool)], _cb[len(pool):]
dist, idx = tree.query(np.c_[test["lat"].values * 111.0, test["lon"].values * KM], k=KNN, workers=-1)

def wq(vals, w, q):
    o = np.argsort(vals, axis=1); v = np.take_along_axis(vals, o, 1); ww = np.take_along_axis(w, o, 1)
    c = np.cumsum(ww, 1); tot = c[:, -1:]
    j = (c >= q * tot).argmax(1); return v[np.arange(len(v)), j], tot[:, 0]

def run(h, win_days, tau, bld=1.0, same_dong=False, size_tol=0.15, qs=(0.5,), ac='adj'):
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
        v = P["lp"][I] + (T[ac][s:e, None] - P[ac][I])
        n_ok = (w > 1e-4).sum(1); cnt[s:e] = n_ok
        for q in qs:
            m, tot = wq(v, w, q)
            m = np.where((n_ok >= 3) & (tot > 0), m, np.nan); out[q][s:e] = np.exp(m) * T["size"][s:e]
    return out, cnt

def st(est, mask):
    ok = (~np.isnan(est)) & mask; e = est[ok] / T["price"][ok] - 1
    return dict(n=int(ok.sum()), med=round(float(np.median(np.abs(e))) * 100, 2), in10=round(float((np.abs(e) <= .10).mean()) * 100, 1), hi10=round(float((e > .10).mean()) * 100, 1), lo10=round(float((e < -.10).mean()) * 100, 1), bias=round(float(np.median(e)) * 100, 2))
CONF = {
  "A0 동 12개월(앱 방식, 지리 없음)": dict(h=None, win_days=365, tau=2.0, same_dong=True),
  "A1 동 12개월 + 지리 환산": dict(h=None, win_days=365, tau=2.0, same_dong=True, ac='adjg'),
  "C2 500m 18개월+같은 건물×3(지리 없음)": dict(h=0.5, win_days=548, tau=2.0, bld=3.0),
  "C2g 500m 18개월+같은 건물×3 + 지리 환산": dict(h=0.5, win_days=548, tau=2.0, bld=3.0, ac='adjg'),
  "D1g 1km 18개월 + 지리 환산": dict(h=1.0, win_days=548, tau=2.0, bld=3.0, ac='adjg'),
  "D2g 2km 24개월 + 지리 환산": dict(h=2.0, win_days=730, tau=2.0, bld=3.0, ac='adjg'),
}
_UNUSED = {
  "A0 동 12개월(앱 방식, 지리 없음)": dict(h=None, win_days=365, tau=2.0, same_dong=True),
  "B1 주변 300m 12개월": dict(h=0.3, win_days=365, tau=2.0),
  "A1 동 12개월 + 지리 환산": dict(h=0.5, win_days=365, tau=2.0),
  "B3 주변 1km 12개월": dict(h=1.0, win_days=365, tau=2.0),
  "B4 주변 500m 18개월": dict(h=0.5, win_days=548, tau=2.0),
  "B5 주변 500m 24개월": dict(h=0.5, win_days=730, tau=2.0),
  "C2g 500m 18개월+같은 건물×3 + 지리 환산": dict(h=0.5, win_days=365, tau=2.0, bld=3.0),
  "C2 500m 18개월+같은 건물×3": dict(h=0.5, win_days=548, tau=2.0, bld=3.0),
  "C3 500m 12개월 연식τ=3": dict(h=0.5, win_days=365, tau=3.0),
  "C4 500m 12개월 연식τ=1.5": dict(h=0.5, win_days=365, tau=1.5),
}
R = {}; CNT = {}
for nm, kw in CONF.items():
    o, c = run(**kw); R[nm] = o[0.5]; CNT[nm] = c
common = np.ones(N, bool)
for nm in R: common &= ~np.isnan(R[nm])
print(f"\n[1~2] 공통 거래 {int(common.sum()):,}건 기준", flush=True)
OUT = {}
for nm in R:
    r = st(R[nm], common); OUT[nm] = r
    print(f"  {nm:<28} 중앙 {r['med']}% · ±10%이내 {r['in10']}% · 높게10%+ {r['hi10']}% · 낮게10%+ {r['lo10']}% · 쏠림 {r['bias']}%", flush=True)
print("\n  (참고) 각 방식으로 값이 나온 비율:", {nm: round(float((~np.isnan(R[nm])).mean()) * 100, 1) for nm in R}, flush=True)
# 비교군이 얇은 곳(동 12개월 비교 거래 5건 미만)에서의 차이
thin = CNT["A0 동 12개월(앱 방식, 지리 없음)"] < 5
for lab, mk in (("같은 동 비교 거래 5건 미만(얇은 곳)", common & thin), ("5건 이상", common & ~thin)):
    print(f"  [{lab}] {int(mk.sum()):,}건: " + " | ".join(f"{k[:2]} {st(R[k], mk)['med']}%" for k in ("A0 동 12개월(앱 방식, 지리 없음)", "A1 동 12개월 + 지리 환산", "C2g 500m 18개월+같은 건물×3 + 지리 환산")), flush=True)
for b, lo, hi in (("10년내", -1, 9), ("10~19년", 10, 19), ("20~29년", 20, 29), ("30년+", 30, 99)):
    mk = common & (T["age"] >= lo) & (T["age"] <= hi)
    print(f"  [연식 {b}] {int(mk.sum()):,}건: " + " | ".join(f"{k[:2]} {st(R[k], mk)['med']}%" for k in ("A0 동 12개월(앱 방식, 지리 없음)", "A1 동 12개월 + 지리 환산", "C2g 500m 18개월+같은 건물×3 + 지리 환산")), flush=True)
# A와 B의 평균(로그)
blend = np.sqrt(R["A0 동 12개월(앱 방식, 지리 없음)"] * R["C2g 500m 18개월+같은 건물×3 + 지리 환산"]); r = st(blend, common)
print(f"  [A·C1 평균] 중앙 {r['med']}% · ±10%이내 {r['in10']}% · 높게10%+ {r['hi10']}%", flush=True); OUT["A·C1 평균"] = r

# ─── 3) 팔릴 만한 가격(상단): 분위수별 보정도 ───
best = min(CONF, key=lambda k: OUT[k]["med"] if k != "A0 동 12개월(앱 방식, 지리 없음)" else 9e9)
print(f"\n[3] 상단 분위수 시험 - 방식: {best}", flush=True)
qs = (0.5, 0.6, 0.7, 0.8, 0.9)
oq, _ = run(**CONF[best], qs=qs); QO = {}
for q in qs:
    est = oq[q]; ok = ~np.isnan(est) & common; e = est[ok] / T["price"][ok]
    cover = float((T["price"][ok] <= est[ok]).mean()) * 100
    QO[str(q)] = {'n': int(ok.sum()), 'cover_pct': round(cover, 1), 'med_ratio': round(float(np.median(e)), 3), 'over10_pct': round(float((e > 1.10).mean()) * 100, 1)}
    print(f"  비교군 {int(q*100)}분위 가격: 실제 거래가가 이 값 이하였던 비율 {cover:.1f}% · 예상÷실제 중앙 {np.median(e):.3f} · 10% 넘게 높음 {QO[str(q)]['over10_pct']}%", flush=True)
json.dump({"coef": {k: float(v) for k, v in C.items()}, "n": N, "common": int(common.sum()), "result": OUT, "quantiles": QO, "best": best}, open("villa-local-geo.json", "w", encoding="utf-8"), ensure_ascii=False, default=str)
