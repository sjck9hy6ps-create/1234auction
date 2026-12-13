"""📏 승강기 없는 4층·5층 이상 - 하나의 기준으로 다시 재기 (2026-12-13, 측정 전용 - 앱 값·DB를 바꾸지 않음)
사용자: 시험마다 기준이 달라 신빙성이 떨어짐. 시장 상식: 승강기 없는 4층·5층 이상은 ① 같은 건물의 2·3층보다, ② 승강기 건물의 같은 층보다 싸다.
기준(모든 칸 공통): 같은 시험 거래(최근 12개월, 모델은 그 전 거래로만 학습) · 같은 비교 쌍 · 같은 통계(건물별 중앙값 → 건물 중앙값) · 면적 ±5㎡
 ① 같은 건물의 2·3층  ② 같은 동·준공 ±2년의 승강기 건물 같은 층. 대상 거래만 최근 3·6·9·12개월로 좁힘.
열: 실제 거래 / 종합 평가 지금·고침 / 보조 계산식 지금 계수·고친 계수(시험 시작 전 3년으로 다시 추정)"""
import os, importlib.util
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

HERE = os.path.dirname(os.path.abspath(__file__))
def _load(n, f):
    s = importlib.util.spec_from_file_location(n, os.path.join(HERE, f)); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
ff = _load("ff", "exp-villa-floorfeat.py"); root = _load("root", "exp-villa-adj-root.py")
HI_COLS, feats = ff.HI_COLS, ff.feats
RNG = np.random.default_rng(7)
DF = None


def add_attrs(df, avm):
    pass


def compare(D, Te, base_cols, P, pb_edges, pb_labels, cutoff):
    cut = pd.to_datetime(str(cutoff))
    A = DF[["bld", "dk", "size", "floor", "elv", "build_year", "price", "deal_date"]].copy()
    A["floor"] = pd.to_numeric(A["floor"], errors="coerce"); A["build_year"] = pd.to_numeric(A["build_year"], errors="coerce")
    A.loc[(A["build_year"] < 1960) | (A["build_year"] > 2026), "build_year"] = np.nan
    A["dt"] = pd.to_datetime(A["deal_date"].astype(int).astype(str), format="%Y%m%d"); A["lp"] = np.log(A["price"] / A["size"])
    A["age"] = (A["deal_date"] // 10000 - A["build_year"]).clip(lower=0)

    # 보조 계산식 계수: 시험 시작 전 3년 거래로 다시 추정(같은 동·분기 안)
    H = A[(A["dt"] < cut) & (A["dt"] >= cut - pd.DateOffset(years=3)) & A["elv"].notna() & A["age"].notna() & A["floor"].notna()].copy()
    H["elvAny"] = H["elv"]; H["g"] = H["dk"].astype(str) + "|" + H["dt"].dt.year.astype(str) + "q" + H["dt"].dt.quarter.astype(str)
    H = H[H.groupby("g")["lp"].transform("size") >= 5]
    NEW = root.fit(H, root.SPECS["고친 식(승강기 + 승강기 유무별 높은 층)"])
    print(f"\n보조 계산식 새 계수(학습 {len(H):,}건, {H['dt'].min():%Y-%m-%d}~{H['dt'].max():%Y-%m-%d}):", {k: round(float(v), 4) for k, v in NEW.items()})
    def adj(c, S):
        X = root.feats(S.assign(elvAny=S["elv"]))
        return np.nan_to_num(X[list(c)].fillna(0).values) @ np.array([c[k] for k in c])
    A["adj_now"] = adj(root.APP, A); A["adj_new"] = adj(NEW, A)

    # 종합 평가 예측(시험 거래)
    T = A.loc[Te.index].copy()
    for name, col, mono in (("s_now", base_cols, False), ("s_new", base_cols + HI_COLS, True)):
        kw = dict(monotonic_cst=[-1 if c == "noelv_hi" else (1 if c == "elv" else 0) for c in col]) if mono else {}
        pt = HistGradientBoostingRegressor(loss="absolute_error", **P, **kw).fit(D[col], D["y"])
        err = np.clip(pt.predict(Te[col]), -0.4, 0.4) - Te["y"].values      # log(예상÷실제)
        T[name] = T["lp"] + err
        print("채점 완료:", name, flush=True)
    COLS = [("실제 거래", "lp"), ("종합 지금", "s_now"), ("종합 고침", "s_new"), ("보조 지금", "adj_now"), ("보조 고침", "adj_new")]
    today = pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None).normalize()
    pc = lambda x: (np.exp(x) - 1) * 100

    def pairs(S, cols):
        """S(한 기간의 모든 거래) 안에서만 대상과 비교 상대를 짝지음 - 표본 추출 없음"""
        S = S[S["elv"].notna() & S["floor"].notna()]
        low = S[S["floor"].isin([2, 3])]; bybld = {k: g for k, g in low.groupby("bld")}
        ev = S[S["elv"] == 1]; bydk = {k: g for k, g in ev.groupby("dk")}
        rows = []
        for r in S[(S["elv"] == 0) & (S["floor"] >= 4)].itertuples():
            fk = "4층" if r.floor == 4 else "5층 이상"
            g = bybld.get(r.bld)
            if g is not None:
                m = g[(g["size"] - r.size).abs() <= 5]
                if len(m): rows.append(dict({"cmp": "① 같은 건물 2·3층", "fk": fk, "bld": r.bld}, **{n: getattr(r, c) - float(m[c].median()) for n, c in cols}))
            g = bydk.get(r.dk)
            if g is not None and np.isfinite(r.build_year):
                m = g[((g["size"] - r.size).abs() <= 5) & ((g["build_year"] - r.build_year).abs() <= 2) & ((g["floor"] == 4) if r.floor == 4 else (g["floor"] >= 5)) & (g["bld"] != r.bld)]
                if len(m): rows.append(dict({"cmp": "② 승강기 건물 같은 층", "fk": fk, "bld": r.bld}, **{n: getattr(r, c) - float(m[c].median()) for n, c in cols}))
        return pd.DataFrame(rows, columns=["cmp", "fk", "bld"] + [n for n, _ in cols])

    def table(title, src, cols):
        print(f"\n### {title}")
        print("| 기간 | 비교 | 대상 층 | 짝지은 거래 | 건물 | " + " | ".join(n for n, _ in cols) + " | 실제로 더 싼 건물% |\n|" + "---|" * (len(cols) + 6))
        for mon in (3, 6, 9, 12):
            S0 = src[src["dt"] >= today - pd.DateOffset(months=mon)]
            R = pairs(S0, cols)
            for cmp_ in ("① 같은 건물 2·3층", "② 승강기 건물 같은 층"):
                for fk in ("4층", "5층 이상"):
                    S = R[(R["cmp"] == cmp_) & (R["fk"] == fk)]
                    if len(S) < 20: print(f"| {mon}개월 | {cmp_} | {fk} | {len(S)} | - |" + " - |" * (len(cols) + 1)); continue
                    G = S.groupby("bld")[[n for n, _ in cols]].median()
                    print(f"| {mon}개월 | {cmp_} | {fk} | {len(S):,} | {len(G):,} | " + " | ".join(f"{pc(np.median(G[n])):+.1f}" for n, _ in cols) + f" | {(G['실제 거래'] < 0).mean() * 100:.0f} |")

    print(f"\n시험 거래 {len(T):,}건 (모델 학습은 {cutoff} 이전만)")
    print("\n### 거래 수(표본 추출 없음: 기간의 모든 매매거래, 직거래·해제 제외)")
    print("| 기간 | 전체 거래 | 승강기·층을 아는 거래 | 모델이 값을 낸 거래 |\n|---|---|---|---|")
    for mon in (3, 6, 9, 12):
        S0 = A[A["dt"] >= today - pd.DateOffset(months=mon)]; k = S0["elv"].notna() & S0["floor"].notna()
        print(f"| {mon}개월 | {len(S0):,} | {int(k.sum()):,} | {int((k & S0.index.isin(T.index)).sum()):,} |")
    table("표 1. 실제 시장: 승강기 없는 높은 층이 몇 % 싼가(그 기간의 모든 거래, 음수=더 쌈)", A, [("실제 거래", "lp")])
    table("표 2. 앱 계산이 그 차이를 얼마나 반영하나(모델이 값을 낸 거래, 모든 칸 같은 짝)", T, COLS)

    # 정확도: 같은 시험 거래. 보조식은 같은 동 직전 12개월(30일 전까지) 거래를 이 집 조건으로 환산
    B = {k: g.sort_values("dt") for k, g in A.groupby("dk")}
    GA = {k: (g["dt"].values, g["size"].values, g["build_year"].values, g["lp"].values, g["adj_now"].values, g["adj_new"].values) for k, g in B.items()}
    e_now = np.full(len(T), np.nan); e_new = np.full(len(T), np.nan)
    for j, r in enumerate(T.itertuples()):
        d, sz, by, lp, an, aw = GA[r.dk]
        hi = np.searchsorted(d, np.datetime64(r.dt - pd.Timedelta(days=30)), side="right"); lo = np.searchsorted(d, np.datetime64(r.dt - pd.Timedelta(days=395)), side="left")
        if hi <= lo or not np.isfinite(r.build_year): continue
        m = (np.abs(sz[lo:hi] - r.size) <= 8) & (np.abs(by[lo:hi] - r.build_year) <= 8)
        if m.sum() < 3: continue
        age_d = (np.datetime64(r.dt) - d[lo:hi][m]) / np.timedelta64(1, "D")
        w = np.exp(-np.abs(by[lo:hi][m] - r.build_year) / 2) * np.exp(-age_d / 365) * np.exp(-np.abs(sz[lo:hi][m] - r.size) / 10)
        for arr, src, mine in ((e_now, an, r.adj_now), (e_new, aw, r.adj_new)):
            v = lp[lo:hi][m] + (mine - src[lo:hi][m]); o = np.argsort(v); c = np.cumsum(w[o]) / w.sum()
            arr[j] = np.exp(v[o][min(np.searchsorted(c, .5), len(v) - 1)] - r.lp) - 1
    E = T[["floor", "elv", "dt"]].copy()
    E["종합 지금"] = np.exp(T["s_now"] - T["lp"]) - 1; E["종합 고침"] = np.exp(T["s_new"] - T["lp"]) - 1; E["보조 지금"] = e_now; E["보조 고침"] = e_new
    E = E.dropna()
    names = ["종합 지금", "종합 고침", "보조 지금", "보조 고침"]
    print("\n### 정확도(같은 거래): 오차 중앙% / 쏠림%(+면 높게 봄)\n| 기간 | 유형 | 거래 | " + " | ".join(names) + " |\n|" + "---|" * (len(names) + 3))
    for mon in (3, 6, 9, 12):
        W = E[E["dt"] >= today - pd.DateOffset(months=mon)]
        for gn, m in (("전체", W["floor"] > -99), ("승강기X 4층", (W["elv"] == 0) & (W["floor"] == 4)), ("승강기X 5층 이상", (W["elv"] == 0) & (W["floor"] >= 5))):
            S = W[m]
            if len(S) < 30: continue
            print(f"| {mon}개월 | {gn} | {len(S):,} | " + " | ".join(f"{S[n].abs().median() * 100:.2f} / {S[n].median() * 100:+.1f}" for n in names) + " |")
