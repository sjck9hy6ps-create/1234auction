"""🏘️ 빌라 비교 거래의 기준: 법정동 vs 생활권(반경) (2026-12-13, 측정 전용 - 앱 값·DB를 바꾸지 않음)
사용자: 빌라 계산의 기준은 생활권. 법정동과 겹치면 생활권이 먼저. 거래 활발도를 확인해야 계산값의 중요도가 따라옴.
같은 시험 거래(최근 3·6·9·12개월 모든 거래, 표본 추출 없음, 그 거래 30일 전 자료만)를 앱 보조 계산식의 방식 그대로 채점하되 '같은 동' 단계만 바꿈.
 지금: 같은 건물 + 같은 시군구의 같은 법정동   생활권: 같은 건물 + 반경 300(또는 500)m → 5건 미만이면 500·700·1000·1500m로 넓힘
 조건 환산 계수는 시험 시작 전 3년으로 추정(승강기 반영, 지금 앱 방식)."""
import os, importlib.util
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

HERE = os.path.dirname(os.path.abspath(__file__))
def _load(n, f):
    s = importlib.util.spec_from_file_location(n, os.path.join(HERE, f)); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
fl = _load("fl", "exp-villa-floor.py"); root = _load("root", "exp-villa-adj-root.py")
RADII = (300, 500, 700, 1000, 1500)
NEW_YEARS = 4
METHODS = {"지금(법정동)": None, "생활권 300m부터": 300, "생활권 500m부터": 500}


def wmed(v, w):
    o = np.argsort(v); c = np.cumsum(w[o]); return v[o][min(np.searchsorted(c, c[-1] / 2), len(v) - 1)]


def main():
    df = fl.build_df()
    df["floor"] = pd.to_numeric(df["floor"], errors="coerce"); df["build_year"] = pd.to_numeric(df["build_year"], errors="coerce")
    df.loc[(df["build_year"] < 1960) | (df["build_year"] > 2026), "build_year"] = np.nan
    df["dt"] = pd.to_datetime(df["deal_date"].astype(int).astype(str), format="%Y%m%d"); df["day"] = (df["dt"] - pd.Timestamp("2020-01-01")).dt.days
    df["lp"] = np.log(df["price"] / df["size"]); df["age"] = (df["deal_date"] // 10000 - df["build_year"]).clip(lower=0)
    df = df.sort_values("day", kind="mergesort").reset_index(drop=True)
    today = pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None).normalize(); cut = today - pd.DateOffset(months=12)
    H = df[(df["dt"] < cut) & (df["dt"] >= cut - pd.DateOffset(years=3)) & df["elvAny"].notna() & df["age"].notna() & df["floor"].notna()].copy()
    H["g"] = H["dk"].astype(str) + "|" + H["dt"].dt.year.astype(str) + "q" + H["dt"].dt.quarter.astype(str); H = H[H.groupby("g")["lp"].transform("size") >= 5]
    C = root.fit(H, root.SPECS["고친 식(승강기 + 승강기 유무별 높은 층)"])
    print("조건 환산 계수:", {k: round(float(v), 4) for k, v in C.items()})
    X = root.feats(df); base = np.nan_to_num(X[list(C)].fillna(0).values) @ np.array([C[k] for k in C])
    fv = df["floor"].values.astype(float); ev = df["elvAny"].values.astype(float)
    # 승강기 항목은 비교하는 두 거래 모두 알 때만(앱과 같음): 공통 부분과 승강기 부분을 나눠 둠
    elv_cols = [c for c in C if c in ("elv", "noelv_4", "noelv_5", "elv_4", "elv_5")]
    elv_part = np.where(np.isfinite(ev), np.nan_to_num(X[elv_cols].fillna(0).values) @ np.array([C[k] for k in elv_cols]), 0.0); com = base - elv_part
    day = df["day"].values; size = df["size"].values; by = df["build_year"].values.astype(float); lp = df["lp"].values; age = df["age"].values.astype(float)
    XY = np.c_[df["lat"].values * 111000.0, df["lon"].values * 111000.0 * np.cos(np.radians(37.5))]
    okxy = np.isfinite(XY).all(1); ids = np.where(okxy)[0]; tree = cKDTree(XY[ids])
    by_bld = {k: np.sort(v) for k, v in df.groupby("bld").indices.items()}; by_dk = {k: np.sort(v) for k, v in df.groupby("dk").indices.items()}
    by_reg = {k: np.sort(v) for k, v in df.groupby("region").indices.items()}
    bld = df["bld"].values; dk = df["dk"].values; reg = df["region"].values
    print(f"거래 {len(df):,}건, 좌표 있음 {okxy.mean() * 100:.1f}%")

    def window(ix, t, days):
        """ix(날짜순) 중 t-30일 전까지 days일 안"""
        d = day[ix]; return ix[np.searchsorted(d, t - 30 - days, side="left"):np.searchsorted(d, t - 30, side="right")]

    def value(i, ix, size_tol, age_tol, no_new=False):
        if not len(ix): return None, 0
        m = np.abs(size[ix] - size[i]) <= size_tol
        if age_tol and np.isfinite(by[i]): m &= ~(np.abs(by[ix] - by[i]) > age_tol)
        if no_new: m &= ~(age[ix] <= NEW_YEARS)
        ix = ix[m]
        if not len(ix): return None, 0
        both = np.isfinite(ev[i]) & np.isfinite(ev[ix])
        adj = (com[i] - com[ix]) + np.where(both, elv_part[i] - elv_part[ix], 0.0)
        aw = np.where(np.isfinite(by[i]) & np.isfinite(by[ix]), np.exp(-np.abs(age[ix] - age[i]) / 2.0), 1.0)
        w = aw * np.exp(-(day[i] - day[ix]) / 365.0) * np.exp(-np.abs(size[ix] - size[i]) / 10.0)
        return float(wmed(lp[ix] + adj, w)), len(ix)

    T = np.where((df["dt"] >= cut).values & okxy & np.isfinite(fv))[0]
    print(f"시험 거래(최근 12개월 전체) {len(T):,}건")
    est = {n: np.full(len(T), np.nan) for n in METHODS}; act = np.zeros(len(T), int); rad_used = np.full(len(T), np.nan)
    near = tree.query_ball_point(XY[T], max(RADII))
    for j, i in enumerate(T):
        t = day[i]
        nb = ids[np.asarray(near[j], dtype=int)]; nb.sort()
        nbw = window(nb, t, 365); dist = np.hypot(*(XY[nbw] - XY[i]).T)
        act[j] = int((dist <= 500).sum())
        v1, n1 = value(i, window(by_bld[bld[i]], t, 730), 6, 0)
        v3 = None
        for name, start in METHODS.items():
            if start is None:
                v2, n2 = value(i, window(by_dk[dk[i]], t, 365), 8, 8)
            else:
                v2, n2 = None, 0
                for R in (r for r in RADII if r >= start):
                    v2, n2 = value(i, nbw[dist <= R], 8, 8)
                    if n2 >= 5: break
                if name == "생활권 300m부터": rad_used[j] = R
            if n1 < 3 and n2 < 5 and v3 is None: v3 = value(i, window(by_reg[reg[i]], t, 365), 8, 0, True)[0]
            u3 = v3 if (n1 < 3 and n2 < 5) else None
            if n1 >= 5: p = v1
            elif n1 >= 1 and v2 is not None: p = 0.5 * v1 + 0.5 * v2
            elif n1 >= 1: p = v1
            elif n2 >= 5: p = v2
            elif v2 is not None: p = 0.6 * v2 + 0.4 * (u3 if u3 is not None else v2)
            else: p = u3
            if p is not None: est[name][j] = np.exp(p - lp[i]) - 1
        if j % 10000 == 0: print("  ...", j, flush=True)

    E = pd.DataFrame(est); E["dt"] = df["dt"].values[T]; E["act"] = act
    print("\n값을 낸 비율:", {n: f"{E[n].notna().mean() * 100:.1f}%" for n in METHODS})
    E = E.dropna(subset=list(METHODS))
    print("반경 사용(300m부터):", pd.Series(rad_used).value_counts(normalize=True).sort_index().mul(100).round(1).to_dict())

    def cell(x): a = x.abs(); return f"{a.median() * 100:.2f} / {x.median() * 100:+.1f} / {(a <= .1).mean() * 100:.1f} / {(x > .1).mean() * 100:.1f}"
    def head(t): print(f"\n### {t}\n(칸: 오차 중앙% / 쏠림% / ±10% 안% / 10% 넘게 높게 본%)\n| 기간 | 반경 500m 1년 거래 | 시험 거래 | " + " | ".join(METHODS) + " |\n|" + "---|" * (len(METHODS) + 3))
    head("법정동 기준과 생활권 기준 비교(모든 거래가 세 방식 모두 값이 있는 같은 거래)")
    for mon in (3, 6, 9, 12):
        W = E[E["dt"] >= today - pd.DateOffset(months=mon)]
        for gn, m in (("전체", W["act"] >= 0), ("9건 이하", W["act"] <= 9), ("10~29건", W["act"].between(10, 29)), ("30~99건", W["act"].between(30, 99)), ("100건 이상", W["act"] >= 100)):
            S = W[m]
            if len(S) < 100: continue
            print(f"| {mon}개월 | {gn} | {len(S):,} | " + " | ".join(cell(S[n]) for n in METHODS) + " |")


if __name__ == "__main__":
    main()
