"""🏘️ 빌라 종합 평가: 법정동 기준 vs 생활권 기준 (2026-12-13, 측정 전용 - 앱 값·DB를 바꾸지 않음)
compute-villa-stack.py를 FLOWTEST=1, LIVING_TEST=1로 돌림. 최근 12개월의 모든 거래가 시험(학습은 그 전 거래만, 지금 운영 계산과 같은 절차).
생활권 기준 = 법정동을 쓰던 세 곳(기준값·같은 동 입력·동별 오차 보정)을 그 거래 주변 반경 거래로 바꿈: 300m부터, 5건 미만이면 500·700·1000·1500m.
반경 안 거래가 없거나 좌표가 없으면 법정동 그대로."""
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from sklearn.ensemble import HistGradientBoostingRegressor

RADII = (300, 500, 700, 1000, 1500)


def xy_of(S):
    lat = pd.to_numeric(S["lat"], errors="coerce").values; lon = pd.to_numeric(S["lon"], errors="coerce").values
    return np.c_[lat * 111000.0, lon * 111000.0 * np.cos(np.radians(37.5))]


class Area:
    def __init__(self, df):
        d = df.sort_values("day", kind="mergesort")
        self.day, self.size, self.ppm = d["day"].values, d["size"].values, d["ppm"].values
        self.by = pd.to_numeric(d["build_year"], errors="coerce").values.astype(float); self.by2 = d["by2"].values.astype(float)
        self.elv = d["elv"].values.astype(float); self.fl = d["floor"].values.astype(float); self.ym = d["ym"].values
        XY = xy_of(d); self.ids = np.where(np.isfinite(XY).all(1))[0]; self.XY = XY; self.tree = cKDTree(XY[self.ids]); self.cache = {}

    def ball(self, r):
        c = self.cache.get(r.Index)
        if c is None:
            la, lo = getattr(r, "lat", np.nan), getattr(r, "lon", np.nan)
            if not (la is not None and lo is not None and np.isfinite(la) and np.isfinite(lo)): c = (None, None)
            else:
                p = np.array([la * 111000.0, lo * 111000.0 * np.cos(np.radians(37.5))])
                ix = self.ids[np.asarray(self.tree.query_ball_point(p, RADII[-1]), dtype=int)]; ix.sort()
                c = (ix.astype(np.int32), np.hypot(*(self.XY[ix] - p).T).astype(np.float32))
            self.cache[r.Index] = c
        return c

    def pick(self, r, dc, days, stol, byarr, byr, yb):
        """조건(기간·면적·연식)에 맞는 거래가 5건 이상인 첫 반경의 '그 반경 안 거래 전체' 번호(날짜순)"""
        ix, dist = self.ball(r)
        if ix is None: return None
        d = self.day[ix]
        ok = (d <= dc) & (d >= dc - days) & (np.abs(self.size[ix] - r.size) <= stol)
        if yb is not None and byr is not None and np.isfinite(byr): ok &= np.isnan(byarr[ix]) | (np.abs(byarr[ix] - byr) <= yb)
        for R in RADII:
            m = dist <= R
            if (ok & m).sum() >= 5 or R == RADII[-1]:
                return ix[m] if (ok & m).any() else None
        return None

    def base(self, r, dc, days, stol, by, yb):
        ix = self.pick(r, dc, days, stol, self.by, by, yb)
        if ix is None: return None
        return (self.day[ix], self.size[ix], self.ppm[ix], self.by[ix], self.ym[ix], self.fl[ix], np.zeros(len(ix)))

    def grp(self, r, dc, days, stol, yb):
        ix = self.pick(r, dc, days, stol, self.by2, r.by2, yb)
        if ix is None: return None
        f = self.fl[ix]; fc = np.where(np.isnan(f), 1, np.where(f <= 0, 0, np.where(f <= 1, 2, np.where(f >= 4, 3, 1))))
        return (self.day[ix], self.size[ix], self.ppm[ix], self.by2[ix], self.elv[ix], fc)


def pool_dres(T3, D3, F, K, radius=500, win=365):
    """동별 잔차 보정 대신 반경 500m 안 거래의 (실제÷기준값) 잔차 부분 공유 - 그 거래 30일 전까지만"""
    Y = T3.loc[D3.index]; XY = xy_of(Y); day = Y["day"].values; y = D3["y"].values
    ok = np.where(np.isfinite(XY).all(1))[0]; tree = cKDTree(XY[ok])
    q = xy_of(T3.loc[F.index]); td = T3.loc[F.index, "day"].values - 30
    m = np.full(len(F), np.nan); n = np.zeros(len(F))
    for j in range(len(F)):
        if not np.isfinite(q[j]).all(): continue
        ix = ok[np.asarray(tree.query_ball_point(q[j], radius), dtype=int)]
        ix = ix[(day[ix] <= td[j]) & (day[ix] >= td[j] - win)]
        if len(ix): n[j] = len(ix); m[j] = y[ix].sum() / (len(ix) + K)
    return m, n


def run(df, LIV, featurize, build_pool, augment, T3, D, Te, COLS, P, MONO, cutoff):
    pt = HistGradientBoostingRegressor(loss="absolute_error", **P, **MONO).fit(D[COLS], D["y"])
    E0 = pd.Series(np.exp(np.clip(pt.predict(Te[COLS]), -0.4, 0.4) - Te["y"].values) - 1, index=Te.index)
    print("지금 방식 채점 완료", flush=True)
    area = Area(df); LIV["fn"] = area
    A3 = featurize(T3); A3["y"] = np.log(T3.loc[A3.index, "price"] / A3["base"])
    pool = build_pool(T3.loc[A3.index, ["dk", "region", "day"]].assign(y=A3["y"].values))
    A3 = augment(A3, T3, pool)
    A3["dres"], A3["dres_n"] = pool_dres(T3, A3, A3, pool["K"]["dk"])
    A3["_dd"] = T3.loc[A3.index, "deal_date"].values
    lo = int(D["_dd"].min())
    DA = A3[(A3["_dd"] >= lo) & (A3["_dd"] < cutoff)].sort_values("_dd"); TA = A3[A3["_dd"] >= cutoff]
    ptA = HistGradientBoostingRegressor(loss="absolute_error", **P, **MONO).fit(DA[COLS], DA["y"])
    E1 = pd.Series(np.exp(np.clip(ptA.predict(TA[COLS]), -0.4, 0.4) - TA["y"].values) - 1, index=TA.index)
    print("생활권 방식 채점 완료", flush=True)
    base0 = pd.Series(np.exp(-Te["y"].values) - 1, index=Te.index); base1 = pd.Series(np.exp(-TA["y"].values) - 1, index=TA.index)

    E = pd.DataFrame({"법정동(지금)": E0, "생활권": E1, "기준값만 법정동": base0, "기준값만 생활권": base1}).dropna()
    print(f"\n시험 거래: 지금 {len(E0):,} · 생활권 {len(E1):,} · 둘 다 {len(E):,}건 (학습 {cutoff} 이전 {len(D):,}/{len(DA):,}건, 표본 추출 없음)")
    S = T3.loc[E.index]; XY = xy_of(T3); ok = np.where(np.isfinite(XY).all(1))[0]; tree = cKDTree(XY[ok]); day = T3["day"].values
    q = xy_of(S); act = np.full(len(E), -1); td = S["day"].values - 30   # 좌표 없는 거래는 -1(활발도 칸에서만 빠짐)
    for j in np.where(np.isfinite(q).all(1))[0]:
        d = day[ok[np.asarray(tree.query_ball_point(q[j], 500), dtype=int)]]; act[j] = int(((d <= td[j]) & (d >= td[j] - 365)).sum())
    E["act"] = act; E["dt"] = pd.to_datetime(S["deal_date"].astype(int).astype(str), format="%Y%m%d").values
    E["floor"] = S["floor"].values; E["elv"] = S["elv"].values
    today = pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None).normalize()
    names = ["법정동(지금)", "생활권", "기준값만 법정동", "기준값만 생활권"]
    def cell(x): a = x.abs(); return f"{a.median() * 100:.2f} / {x.median() * 100:+.1f} / {(a <= .1).mean() * 100:.1f} / {(x > .1).mean() * 100:.1f}"
    print("\n### 종합 평가: 법정동 vs 생활권 (칸: 오차 중앙% / 쏠림% / ±10% 안% / 10% 넘게 높게 본%)")
    print("| 기간 | 구분 | 거래 | " + " | ".join(names) + " |\n|" + "---|" * (len(names) + 3))
    for mon in (3, 6, 9, 12):
        W = E[E["dt"] >= today - pd.DateOffset(months=mon)]
        f, e, a = W["floor"], W["elv"], W["act"]
        for gn, m in (("전체", a >= -1), ("활발도 9건 이하", a.between(0, 9)), ("활발도 10~29건", a.between(10, 29)), ("활발도 30~99건", a.between(30, 99)), ("활발도 100건 이상", a >= 100),
                      ("서울", S.loc[W.index, "region"].astype(str).str.startswith("서울")), ("인천·경기", ~S.loc[W.index, "region"].astype(str).str.startswith("서울")),
                      ("승강기X 5층 이상", (e == 0) & (f >= 5))):
            G = W[m]
            if len(G) < 100: continue
            print(f"| {mon}개월 | {gn} | {len(G):,} | " + " | ".join(cell(G[n]) for n in names) + " |")
