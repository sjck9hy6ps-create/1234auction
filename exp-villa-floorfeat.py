"""🪜 빌라 종합 평가에 층 정보(꼭대기·승강기×층·1층 구조)를 넣는 시험 (2026-12-13, 측정 전용 - 앱 값·DB를 바꾸지 않음)
compute-villa-stack.py를 FLOOR_TEST=1, FLOWTEST=1로 돌리면: 최근 12개월 거래는 시험, 그 전 거래로만 학습(지금 운영 계산과 같은 절차).
같은 거래를 네 가지 입력으로 채점 → 최근 3·6·9·12개월, 층 유형별 오차·쏠림·하위값 적중, 지금 방식과의 짝지은 차이(건물 단위 재표본 95% 범위)."""
import os, importlib.util
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

HERE = os.path.dirname(os.path.abspath(__file__))
HI_COLS = ["noelv_hi", "noelv_floor"]   # 2026-12-13 사용자: '꼭대기'가 아니라 승강기 없는 4층 이상이 핵심
VARIANTS = {"지금": ([], False), "+승강기 없는 4층 이상": (HI_COLS, False), "+같은 정보+시장 순서 고정": (HI_COLS, True)}
RNG = np.random.default_rng(3)


def add_attrs(df, avm):
    """필요한 것은 거래 표에 이미 있는 승강기 유무(elv)와 층(floor)뿐"""


def feats(r):
    f = float(r.floor) if np.isfinite(r.floor) else np.nan
    if not np.isfinite(r.elv) or not np.isfinite(f): return {"noelv_hi": np.nan, "noelv_floor": np.nan}
    no = 0.0 if r.elv else 1.0
    return {"noelv_hi": float(no == 1 and f >= 4), "noelv_floor": no * f}


def compare(D, Te, base_cols, P, pb_edges, pb_labels, cutoff):
    pbf = lambda X: pd.cut(X["base"], pb_edges, labels=pb_labels).astype(str)
    k80 = int(len(D) * 0.8); FIT, CAL = D.iloc[:k80], D.iloc[k80:]
    stc = (CAL["lvl"].astype(str) + "|" + pbf(CAL)).values; stt = (Te["lvl"].astype(str) + "|" + pbf(Te)).values
    R = Te[["floor", "elv"]].copy(); R["y"] = Te["y"]; R["dt"] = pd.to_datetime(Te["_dd"].astype(int).astype(str)); R["bld"] = Te["_bld"]
    R["lowfloor"] = Te["floor"] <= 0
    for name, (extra, mono) in VARIANTS.items():
        cols = base_cols + extra
        # 시장 순서 고정: 다른 조건이 같으면 승강기 없는 4층 이상은 더 싸게(−1), 승강기 있으면 더 비싸게(+1)만 학습하게 함. 값의 크기는 자료가 정함
        kw = dict(monotonic_cst=[-1 if c == "noelv_hi" else (1 if c == "elv" else 0) for c in cols]) if mono else {}
        pt = HistGradientBoostingRegressor(loss="absolute_error", **P, **kw).fit(D[cols], D["y"])
        pred = np.clip(pt.predict(Te[cols]), -0.4, 0.4)
        R["e|" + name] = np.exp(pred - Te["y"].values) - 1      # 예상÷실제−1 (+면 높게 봄)
        for q, lev in ((0.25, 0.75), (0.1, 0.9)):
            m = HistGradientBoostingRegressor(loss="quantile", quantile=q, **P, **kw).fit(FIT[cols], FIT["y"])
            sc = m.predict(CAL[cols]) - CAL["y"].values; call = float(np.quantile(sc, lev))
            cm = {k: float(np.quantile(sc[stc == k], lev)) for k in np.unique(stc) if (stc == k).sum() >= 150}
            v = m.predict(Te[cols]) - np.array([cm.get(k, call) for k in stt])
            R[f"c{int(q * 100)}|" + name] = (Te["y"].values >= v).astype(float)
        print("채점 완료:", name, flush=True)

    def stat(S, n):
        e = S["e|" + n]; a = e.abs()
        return f"{a.median() * 100:.2f} / {e.median() * 100:+.1f} / {(a <= .1).mean() * 100:.1f} / {(e > .1).mean() * 100:.1f}"

    def paired(S, n):
        """지금 대비 절대오차 평균의 변화(%p, 음수=좋아짐) - 건물 단위 재표본"""
        d = (S["e|" + n].abs().clip(upper=1) - S["e|지금"].abs().clip(upper=1))
        g = d.groupby(S["bld"]).agg(["sum", "size"]).values
        if len(g) < 20: return "-"
        ix = RNG.integers(0, len(g), (300, len(g))); b = g[ix, 0].sum(1) / g[ix, 1].sum(1)
        lo, hi = np.percentile(b, [2.5, 97.5])
        return f"{d.mean() * 100:+.3f} ({lo * 100:+.3f}~{hi * 100:+.3f})"

    today = pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None).normalize(); names = list(VARIANTS)
    print(f"\n시험 거래 {len(R):,}건 (학습은 {cutoff} 이전만). 칸: 오차 중앙% / 쏠림% / ±10% 안% / 10% 넘게 높게 본%")
    for mon in (3, 6, 9, 12):
        W = R[R["dt"] >= today - pd.DateOffset(months=mon)]
        groups = [("전체", W), ("지하 제외", W[~W["lowfloor"]])]
        f, e = W["floor"], W["elv"]
        for gname, m in (("승강기X 4층 이상", (e == 0) & (f >= 4)), ("승강기X 4층", (e == 0) & (f == 4)), ("승강기X 5층 이상", (e == 0) & (f >= 5)), ("승강기X 2·3층", (e == 0) & f.isin([2, 3])),
                         ("승강기X 1층", (e == 0) & (f == 1)), ("승강기X 지하", (e == 0) & (f <= 0)), ("승강기O 4층 이상", (e == 1) & (f >= 4)), ("승강기O 2·3층", (e == 1) & f.isin([2, 3])), ("승강기O 1층", (e == 1) & (f == 1))):
            groups.append((gname, W[m]))
        print(f"\n### 최근 {mon}개월\n| 유형 | 거래 | " + " | ".join(names) + " |\n|" + "---|" * (len(names) + 2))
        for gname, S in groups:
            if len(S) < 60: continue
            print(f"| {gname} | {len(S):,} | " + " | ".join(stat(S, n) for n in names) + " |")
        print("\n지금 대비 절대오차 변화 %p (95% 범위, 음수=좋아짐)\n| 유형 | " + " | ".join(names[1:]) + " |\n|" + "---|" * len(names))
        for gname, S in groups:
            if len(S) < 60: continue
            print(f"| {gname} | " + " | ".join(paired(S, n) for n in names[1:]) + " |")
        print("\n하위값 적중% (하위25% 목표 75 · 하위10% 목표 90): " + " / ".join(f"{n} {W['c25|' + n].mean() * 100:.1f}·{W['c10|' + n].mean() * 100:.1f}" for n in names))
