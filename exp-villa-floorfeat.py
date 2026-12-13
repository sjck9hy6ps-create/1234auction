"""🪜 빌라 종합 평가에 층 정보(꼭대기·승강기×층·1층 구조)를 넣는 시험 (2026-12-13, 측정 전용 - 앱 값·DB를 바꾸지 않음)
compute-villa-stack.py를 FLOOR_TEST=1, FLOWTEST=1로 돌리면: 최근 12개월 거래는 시험, 그 전 거래로만 학습(지금 운영 계산과 같은 절차).
같은 거래를 네 가지 입력으로 채점 → 최근 3·6·9·12개월, 층 유형별 오차·쏠림·하위값 적중, 지금 방식과의 짝지은 차이(건물 단위 재표본 95% 범위)."""
import os, importlib.util
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

HERE = os.path.dirname(os.path.abspath(__file__))
TOP_COLS = ["is_top", "noelv_floor", "noelv_top", "res_hi"]
F1_COLS = ["has1f", "park1f"]
VARIANTS = {"지금": [], "+꼭대기·승강기×층": TOP_COLS, "+1층 구조(필로티)": F1_COLS, "+둘 다": TOP_COLS + F1_COLS}
RNG = np.random.default_rng(3)


def _fl():
    s = importlib.util.spec_from_file_location("fl", os.path.join(HERE, "exp-villa-floor.py")); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m


def add_attrs(df, avm):
    """거래 표에 res_hi(주거 최고층)·has1f(1층에 호가 있는가: 호별 공시)·park1f(1층 주차·필로티 표기: 대장)를 붙임"""
    fl = _fl(); B = fl.fetch_buildings(avm); low = fl.official_low()
    key = ["sg", "bj", "bun", "ji"]
    bm = {tuple(r[:4]): (r[4], r[5]) for r in B[key + ["kind", "res_hi"]].itertuples(index=False)}
    got = [bm.get(k, ("대장없음", np.nan)) for k in zip(*(df[c] for c in key))]
    kind = pd.Series([g[0] for g in got], index=df.index)
    lw = fl.pnu_of(df).map(low).where(df["sg"].notna() & df["bun"].notna())
    df["res_hi"] = [g[1] for g in got]
    df["has1f"] = np.where(lw == 1, 1.0, np.where(lw >= 2, 0.0, np.nan))
    df["park1f"] = np.where(kind.isin(["필로티(주차)", "필로티(주차+상가)", "1층일부주거+주차"]), 1.0, np.where(kind.isin(["1층주거", "1층상가"]), 0.0, np.nan))
    print(f"층 정보: 주거 최고층 {df['res_hi'].notna().mean() * 100:.0f}%, 1층 호 유무 {df['has1f'].notna().mean() * 100:.0f}%, 1층 주차 표기 {df['park1f'].notna().mean() * 100:.0f}%", flush=True)


def feats(r):
    f = float(r.floor) if np.isfinite(r.floor) else np.nan
    hi = r.res_hi if np.isfinite(r.res_hi) else r.grnd
    top = float(f >= hi and f >= 3) if (np.isfinite(f) and np.isfinite(hi) and hi >= 3) else np.nan
    noelv = np.nan if not np.isfinite(r.elv) else (0.0 if r.elv else 1.0)
    return {"is_top": top, "noelv_floor": noelv * f, "noelv_top": noelv * top, "res_hi": hi, "has1f": r.has1f, "park1f": r.park1f}


def cells(T):
    f = T["floor"]; top = T["is_top"] == 1
    elv = np.where(T["elv"] == 1, "승강기O", np.where(T["elv"] == 0, "승강기X", "승강기?"))
    pos = np.select([f <= 0, f == 1, f == 2, f == 3, f == 4, f == 5], ["지하", "1층", "2층", "3층", "4층", "5층"], default="6층+")
    s = pd.Series(elv, index=T.index) + " " + pd.Series(pos, index=T.index) + np.where(top, "(꼭대기)", "")
    s = s.where(~((f == 2) & (T["has1f"] == 0) & (T["park1f"] == 1)), pd.Series(elv, index=T.index) + " 필로티 2층")
    return s


def compare(D, Te, base_cols, P, pb_edges, pb_labels, cutoff):
    pbf = lambda X: pd.cut(X["base"], pb_edges, labels=pb_labels).astype(str)
    k80 = int(len(D) * 0.8); FIT, CAL = D.iloc[:k80], D.iloc[k80:]
    stc = (CAL["lvl"].astype(str) + "|" + pbf(CAL)).values; stt = (Te["lvl"].astype(str) + "|" + pbf(Te)).values
    R = Te[["floor", "elv", "is_top", "has1f", "park1f"]].copy(); R["y"] = Te["y"]; R["dt"] = pd.to_datetime(Te["_dd"].astype(int).astype(str)); R["bld"] = Te["_bld"]
    R["cell"] = cells(Te); R["lowfloor"] = Te["floor"] <= 0
    for name, extra in VARIANTS.items():
        cols = base_cols + extra
        pt = HistGradientBoostingRegressor(loss="absolute_error", **P).fit(D[cols], D["y"])
        pred = np.clip(pt.predict(Te[cols]), -0.4, 0.4)
        R["e|" + name] = np.exp(pred - Te["y"].values) - 1      # 예상÷실제−1 (+면 높게 봄)
        for q, lev in ((0.25, 0.75), (0.1, 0.9)):
            m = HistGradientBoostingRegressor(loss="quantile", quantile=q, **P).fit(FIT[cols], FIT["y"])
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
        for c in ("승강기X 5층(꼭대기)", "승강기X 4층(꼭대기)", "승강기X 3층", "승강기X 2층", "승강기X 1층", "승강기X 지하", "승강기X 필로티 2층", "승강기O 필로티 2층",
                  "승강기O 4층(꼭대기)", "승강기O 5층(꼭대기)", "승강기O 2층", "승강기O 3층", "승강기O 4층"):
            groups.append((c, W[W["cell"] == c]))
        print(f"\n### 최근 {mon}개월\n| 유형 | 거래 | " + " | ".join(names) + " |\n|" + "---|" * (len(names) + 2))
        for gname, S in groups:
            if len(S) < 60: continue
            print(f"| {gname} | {len(S):,} | " + " | ".join(stat(S, n) for n in names) + " |")
        print("\n지금 대비 절대오차 변화 %p (95% 범위, 음수=좋아짐)\n| 유형 | " + " | ".join(names[1:]) + " |\n|" + "---|" * len(names))
        for gname, S in groups:
            if len(S) < 60: continue
            print(f"| {gname} | " + " | ".join(paired(S, n) for n in names[1:]) + " |")
        print("\n하위값 적중% (하위25% 목표 75 · 하위10% 목표 90): " + " / ".join(f"{n} {W['c25|' + n].mean() * 100:.1f}·{W['c10|' + n].mean() * 100:.1f}" for n in names))
