"""⚠️ 빌라 '가격이 섞인 생활권' 경고 시험 (2026-12-13, 측정 전용 - 앱 값·DB를 바꾸지 않음)
compute-villa-stack.py를 FLOWTEST=1, WARN_TEST=1로 돌림. 최근 12개월의 모든 거래가 시험(학습은 그 전 거래만).
질문: 비교 거래(생활권)의 ㎡당 가격이 흩어져 있으면 종합 평가가 더 자주 높게 틀리는가? 흩어짐 = (상위25% − 하위25%) ÷ 중앙값, 거래 3건 이상."""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor


def disp_of(v):
    if len(v) < 3: return np.nan
    v = np.sort(v); q = lambda p: v[min(int(p * len(v)), len(v) - 1)]
    return (q(.75) - q(.25)) / q(.5)


def run(living, T3, D, Te, COLS, P, MONO, cutoff):
    pt = HistGradientBoostingRegressor(loss="absolute_error", **P, **MONO).fit(D[COLS], D["y"])
    err = np.exp(np.clip(pt.predict(Te[COLS]), -0.4, 0.4) - Te["y"].values) - 1
    S = T3.loc[Te.index]
    a_all = np.full(len(S), np.nan); a_nob = np.full(len(S), np.nan); cnt = np.zeros(len(S), int)
    for j, r in enumerate(S.itertuples()):
        p = living.pick(r, r.day - 30, 365, 8, living.by2, r.by2, 8)
        if p is None: continue
        ix = p[1]; cnt[j] = len(ix); a_all[j] = disp_of(living.ppm[ix]); a_nob[j] = disp_of(living.ppm[ix][~(living.fl[ix] <= 0)])
    E = pd.DataFrame({"err": err, "all": a_all, "nob": a_nob, "n": cnt, "dt": pd.to_datetime(S["deal_date"].astype(int).astype(str), format="%Y%m%d").values})
    today = pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None).normalize()
    print(f"\n시험 거래 {len(E):,}건 (학습 {cutoff} 이전 {len(D):,}건, 표본 추출 없음) · 흩어짐 계산 가능 {E['nob'].notna().mean() * 100:.1f}%")
    print("\n### 흩어짐별 종합 평가 정확도 (칸: 오차 중앙% / 10% 넘게 높게 본% / 20% 넘게 높게 본% / 30% 넘게 높게 본%)")
    print("| 기간 | 흩어짐 | 거래(지하 제외 기준) | 전체 거래 기준 | 지하 제외 기준 |\n|---|---|---|---|---|")
    def cell(x):
        return "-" if len(x) < 100 else f"{x.abs().median() * 100:.2f} / {(x > .1).mean() * 100:.1f} / {(x > .2).mean() * 100:.1f} / {(x > .3).mean() * 100:.1f} ({len(x):,})"
    for mon in (3, 6, 9, 12):
        W = E[E["dt"] >= today - pd.DateOffset(months=mon)]
        for nm, lo, hi in (("15% 미만", 0, .15), ("15~30%", .15, .30), ("30~50%", .30, .50), ("50% 이상", .50, 99)):
            m1 = (W["all"] >= lo) & (W["all"] < hi); m2 = (W["nob"] >= lo) & (W["nob"] < hi)
            print(f"| {mon}개월 | {nm} | {int(m2.sum()):,} | {cell(W[m1]['err'])} | {cell(W[m2]['err'])} |")
        print(f"| {mon}개월 | 거래 3건 미만 | {int(W['nob'].isna().sum()):,} | {cell(W[W['all'].isna()]['err'])} | {cell(W[W['nob'].isna()]['err'])} |")
    print("\n### 흩어짐 50% 이상 × 거래 수 (12개월, 지하 제외 기준)")
    W = E[E["dt"] >= today - pd.DateOffset(months=12)]
    for nm, m in (("비교 9건 이하", W["n"] <= 9), ("10~29건", W["n"].between(10, 29)), ("30건 이상", W["n"] >= 30)):
        print(f"| {nm} | 흩어짐 50%↑ {cell(W[m & (W['nob'] >= .5)]['err'])} | 30% 미만 {cell(W[m & (W['nob'] < .3)]['err'])} |")
