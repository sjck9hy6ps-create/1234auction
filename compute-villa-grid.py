"""🏘️ 빌라 생활권(반경 500m) 흐름 격자표 (2027-01-02, 사용자 결정: 빌라 동향은 생활권 500m 기준, 넓혀서 수치를 높이지 않음).
빌라는 같은 단지·평형 반복 거래가 없어 '그 물건 반경 500m 안 거래'로 흐름을 냄. 좌표 격자(위도 0.002°·경도 0.0025° ≈ 220m) 칸 중심에서 반경 500m:
 - 가격 흐름 hx = 최근 365일 거래의 log(㎡당가)를 시점·면적·연식·저층에 회귀해 얻은 '같은 조건 집의 3개월 가격 변화'(거래 10건 미만이면 None)
 - 거래량 vol = 최근 90일 거래 건수 ÷ 직전 90일 − 1(직전 6건 미만이면 None), 건수 n365·n90
기준일 = 빌라 실거래 마지막 날(기간 제외 없음). 앱은 물건 좌표의 칸을 찾아 그대로 보여 주기만 함. 검증 수준: 임장 후보 136건에서 같은 방향(상승 후보가 좋은 물건일 가능성 +5~9%p)이나 통계적으로 구분되지 않음 → 사실 지표로만 표기."""
import os, json, importlib.util
import numpy as np, pandas as pd
from scipy.spatial import cKDTree
HERE = os.path.dirname(os.path.abspath(__file__))
def load(name, fn):
    s = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn)); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
bv = load("bv", "backtest-villa.py"); avm = bv.avm
bv.START = 20250101
FLT = "&or=(region.like.서울*,region.like.경기*,region.like.인천*)"
STEP_LAT, STEP_LON, RAD = 0.002, 0.0025, 0.5
raw = avm.fetch_all_rows("villa_trades", cols="region,dong,danji,bunji,road_name,main_num,sub_num,price,size,floor,deal_date,dealing_type,build_year", extra_filter=f"&deal_date=gte.{bv.START}{FLT}")
df = bv.prep(raw)
cc = avm.fetch_all_rows("complex_coords", cols="cache_key,sigungu_cd,bjdong_cd,lat,lon", order_col="id", extra_filter="&or=(sigungu_cd.like.11*,sigungu_cd.like.28*,sigungu_cd.like.41*)")
cmap = {r.cache_key: (r.lat, r.lon) for r in cc.itertuples()}
mnum = pd.to_numeric(df["main_num"], errors="coerce"); snum = pd.to_numeric(df["sub_num"], errors="coerce")
base = df["dong"].fillna("").astype(str) + "|" + df["danji"].fillna("").astype(str) + "|" + df["bunji"].fillna("").astype(str) + "|" + df["road_name"].fillna("").astype(str) + "|"
k_new = (base + mnum.fillna(0).astype(int).astype(str) + "|" + snum.fillna(0).astype(int).astype(str).where(snum.fillna(0) > 0, "")).str.lower()
k_leg = (base + mnum.map(lambda v: "" if pd.isna(v) else str(int(v))) + "|" + snum.map(lambda v: "" if pd.isna(v) else str(int(v)))).str.lower()
k_leg0 = (base + mnum.map(lambda v: "" if pd.isna(v) else str(int(v))) + "|" + snum.map(lambda v: "0" if pd.isna(v) else str(int(v)))).str.lower()
c2 = k_new.map(cmap)
for alt in (k_leg, k_leg0): c2 = c2.where(~c2.isna(), alt.map(cmap))
df["lat"] = c2.map(lambda x: x[0] if isinstance(x, tuple) and x[0] else np.nan); df["lon"] = c2.map(lambda x: x[1] if isinstance(x, tuple) and x[1] else np.nan)
print(f"빌라 거래 {len(df):,}건, 좌표 {df['lat'].notna().mean() * 100:.1f}%", flush=True)
G = df[df["lat"].notna()].reset_index(drop=True)
D = int(G["day"].max()); asof = str((pd.Timestamp("2020-01-01") + pd.Timedelta(days=D)).date())
KM = 111.0 * np.cos(np.radians(37.5)); XY = np.c_[G["lat"].values * 111.0, G["lon"].values * KM]; tree = cKDTree(XY)
gday, gsz, gppm = G["day"].values, G["size"].values, G["ppm"].values
gby = pd.to_numeric(G["build_year"], errors="coerce").values.astype(float); gfl = pd.to_numeric(G["floor"], errors="coerce").values.astype(float)
def hedonic(idx, nmin=10):
    idx = idx[(gday[idx] <= D) & (gday[idx] > D - 365)]
    if len(idx) < nmin: return None
    by = gby[idx]; fill = np.nanmedian(by) if np.isfinite(by).any() else 2000.0; by = np.where(np.isfinite(by), by, fill)
    low = (np.nan_to_num(gfl[idx], nan=3) <= 2).astype(float)
    X = np.c_[np.ones(len(idx)), (gday[idx] - D) / 30.0, np.log(gsz[idx]), (by - 2000) / 10.0, low]; y = np.log(gppm[idx])
    try: beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    except Exception: return None
    return float(np.exp(3 * beta[1]) - 1)
# 거래가 있는 칸만: 칸 = 거래 좌표를 격자로 반올림, 칸 중심에서 반경 500m
ck = np.unique(np.c_[np.round(G["lat"].values / STEP_LAT).astype(int), np.round(G["lon"].values / STEP_LON).astype(int)], axis=0)
print("칸", len(ck), flush=True)
ctr = np.c_[ck[:, 0] * STEP_LAT * 111.0, ck[:, 1] * STEP_LON * KM]
balls = tree.query_ball_point(ctr, RAD)
out = {}
for (a, b), ix in zip(ck, balls):
    ix = np.asarray(ix, dtype=int)
    if len(ix) == 0: continue
    t = gday[ix]; n365 = int(((t <= D) & (t > D - 365)).sum()); n90 = int(((t <= D) & (t > D - 90)).sum()); npr = int(((t <= D - 90) & (t > D - 180)).sum())
    if n365 < 3: continue
    hx = hedonic(ix); vol = (n90 / npr - 1) if npr >= 6 else None
    out[f"{a}_{b}"] = [None if hx is None else round(hx * 100, 1), None if vol is None else round(vol * 100), n365, n90]
json.dump({"asOf": asof, "rad": 500, "step": [STEP_LAT, STEP_LON], "note": "c[칸]=[가격 흐름 %(최근 3개월, 면적·연식·층 통제 회귀), 거래량 %(최근 90일÷직전 90일), 최근 1년 거래 수, 최근 90일 거래 수]. 거래 10건 미만이면 가격 흐름 None.", "c": out}, open("market-trend-villa-grid.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print("완료", len(out), "칸", "기준일", asof)
