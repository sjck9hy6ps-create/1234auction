"""🏘️ 빌라 비교 거래의 기준 = 생활권 (2026-12-13 사용자 결정: 법정동과 겹치면 생활권이 먼저)
법정동을 쓰던 자리를 그 물건 주변 반경 거래로 바꿈: 300m부터, 조건에 맞는 거래가 5건 미만이면 500·700·1000·1500m.
좌표가 없거나 반경 안 거래가 없으면 None → 부르는 쪽이 법정동 거래를 씀.
시험(수도권 빌라 최근 12개월 5.9만 건, 같은 거래): 종합 평가 오차 9.73→9.64%, 보조 계산식 11.88→11.41% (3·6·9개월도 같은 방향)."""
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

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
        self.price = d["price"].values; self.date = d["deal_date"].values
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
        """조건(기간·면적·연식)에 맞는 거래가 5건 이상인 첫 반경의 (그 반경 안 거래 전체, 그중 조건에 맞는 거래) 번호(날짜순)"""
        ix, dist = self.ball(r)
        if ix is None: return None
        d = self.day[ix]
        ok = (d <= dc) & (d >= dc - days) & (np.abs(self.size[ix] - r.size) <= stol)
        if yb is not None and byr is not None and np.isfinite(byr): ok &= np.isnan(byarr[ix]) | (np.abs(byarr[ix] - byr) <= yb)
        for R in RADII:
            m = dist <= R
            if (ok & m).sum() >= 5 or R == RADII[-1]:
                return (ix[m], ix[ok & m]) if (ok & m).any() else None
        return None

    def base(self, r, dc, days, stol, by, yb):
        """backtest-villa.estimate의 '같은 동' 자리"""
        p = self.pick(r, dc, days, stol, self.by, by, yb)
        if p is None: return None
        ix = p[0]
        return (self.day[ix], self.size[ix], self.ppm[ix], self.by[ix], self.ym[ix], self.fl[ix], np.zeros(len(ix)))

    def grp(self, r, dc, days, stol, yb):
        """compute-villa-stack의 '같은 동' 입력 자리"""
        p = self.pick(r, dc, days, stol, self.by2, r.by2, yb)
        if p is None: return None
        ix = p[0]; f = self.fl[ix]; fc = np.where(np.isnan(f), 1, np.where(f <= 0, 0, np.where(f <= 1, 2, np.where(f >= 4, 3, 1))))
        return (self.day[ix], self.size[ix], self.ppm[ix], self.by2[ix], self.elv[ix], fc)

    def warn(self, r):
        """화면 경고(표시 전용, 2026-12-13 사용자 승인) - 지하 거래를 뺀 생활권 비교 거래로: 3건 미만 '거래부족', ㎡당 가격 흩어짐((상위25%−하위25%)÷중앙) 50% 이상 '가격흩어짐'.
        시험(최근 12개월 5.9만 건): 10% 넘게 높게 봄 23%→31~34%, 30% 넘게 6%→13~15% (3·6·9개월도 같음). 좌표가 없으면 판정하지 않음."""
        if not (np.isfinite(getattr(r, "lat", np.nan)) and np.isfinite(getattr(r, "lon", np.nan))): return {}
        p = self.pick(r, r.day, 365, 8, self.by2, r.by2, 8)
        ix = p[1][~(self.fl[p[1]] <= 0)] if p is not None else []
        if len(ix) < 3: return {"w": "few", "wp": [int(len(ix))]}
        v = np.sort(self.ppm[ix]); q = lambda f: float(v[min(int(f * len(v)), len(v) - 1)])
        if (q(.75) - q(.25)) / q(.5) < 0.5: return {}
        return {"w": "mix", "wp": [int(len(v)), round(float(v[0])), round(q(.5)), round(float(v[-1]))]}

    def export(self, Lr):
        """앱 보조 계산식이 '같은 동' 자리에 쓸 비교 거래(최근 1년·면적 ±8㎡·준공 ±8년). {"t": [[가격, 면적, 층, 준공, 계약일, 승강기]], "m": {물건 id: [t 번호]}}"""
        seen, trades, m = {}, [], {}
        num = lambda v: None if not np.isfinite(v) else int(v)
        for r in Lr.itertuples():
            p = self.pick(r, r.day, 365, 8, self.by2, r.by2, 8)
            if p is None: continue
            lst = []
            for i in p[1]:
                i = int(i); k = seen.get(i)
                if k is None:
                    k = seen[i] = len(trades)
                    trades.append([int(self.price[i]), round(float(self.size[i]), 2), num(self.fl[i]), num(self.by2[i]), int(self.date[i]), num(self.elv[i])])
                lst.append(k)
            m[str(r.id)] = lst
        return {"t": trades, "m": m}


def pool_dres(S, y, T, K, radius=500, win=365):
    """동별 오차 보정 대신 반경 500m 안 거래의 (실제÷기준값 로그) 부분 공유 - T의 각 행 기준일 30일 전까지만.
    S: 거래(lat, lon, day), y: S 순서의 값, T: 대상(lat, lon, day)"""
    XY = xy_of(S); day = S["day"].values; y = np.asarray(y, dtype=float)
    ok = np.where(np.isfinite(XY).all(1))[0]; tree = cKDTree(XY[ok])
    q = xy_of(T); td = T["day"].values - 30
    m = np.full(len(T), np.nan); n = np.zeros(len(T))
    for j in np.where(np.isfinite(q).all(1))[0]:
        ix = ok[np.asarray(tree.query_ball_point(q[j], radius), dtype=int)]
        ix = ix[(day[ix] <= td[j]) & (day[ix] >= td[j] - win)]
        if len(ix): n[j] = len(ix); m[j] = y[ix].sum() / (len(ix) + K)
    return m, n
