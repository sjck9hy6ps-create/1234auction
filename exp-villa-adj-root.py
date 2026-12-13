"""🔎 앱 보조 계산식의 '5층 이상 +1.1%'는 왜 나왔나 (2026-12-13, 측정 전용 - 앱 값·DB를 바꾸지 않음)
사용자: 원칙과 반대되는 값은 빼 버리지 말고 근본 원인을 찾아 해결할 것.
가설: 12-12 회귀(exp-villa-comp-rules.py)에 승강기 항목이 없어, 5층 이상(대부분 승강기 건물)의 승강기 값이 '층' 효과로 들어갔다.
① 같은 방식(같은 동·분기 고정효과)으로 재현 ② 층별 승강기 건물 비율 ③ 승강기를 넣었을 때 계수 변화
④ 비교 거래 환산에 지금 계수 / 고친 계수를 썼을 때의 정확도(최근 3·6·9·12개월, 그 거래 30일 전 자료만)"""
import os, importlib.util
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
s = importlib.util.spec_from_file_location("fl", os.path.join(HERE, "exp-villa-floor.py")); fl = importlib.util.module_from_spec(s); s.loader.exec_module(fl)
show = fl.show
TEST_FROM = 20250701
APP = {"age": -0.0487, "age2": 0.038, "ls": -0.8805, "ls2": 0.0863, "f_b": -0.3663, "f_1": 0.001, "f_5": 0.0123}   # public/index.html VILLA_ADJ(지금 앱)
BASE = ["age", "age2", "ls", "ls2", "f_b", "f_1"]
SPECS = {"재현(승강기 없음·지금 방식)": BASE + ["f_5"], "승강기 항목만 추가": BASE + ["f_5", "elv"],
         "고친 식(승강기 + 승강기 유무별 높은 층)": BASE + ["elv", "noelv_4", "noelv_5", "elv_4", "elv_5"]}
NAMES = {"age": "연식", "age2": "연식²", "ls": "면적", "ls2": "면적²", "f_b": "지하", "f_1": "1층", "f_5": "5층 이상(승강기 구분 없음)", "elv": "승강기 있음",
         "noelv_4": "승강기 없는 4층", "noelv_5": "승강기 없는 5층 이상", "elv_4": "승강기 있는 4층", "elv_5": "승강기 있는 5층 이상"}


def feats(d):
    a = d["age"].clip(0, 40); ls = np.log(d["size"]); f = d["floor"]; e = d["elvAny"]
    return pd.DataFrame({"age": a, "age2": a ** 2 / 40.0, "ls": ls, "ls2": ls ** 2, "f_b": (f <= 0).astype(float), "f_1": (f == 1).astype(float), "f_5": (f >= 5).astype(float),
                         "elv": e, "noelv_4": ((e == 0) & (f == 4)).astype(float), "noelv_5": ((e == 0) & (f >= 5)).astype(float),
                         "elv_4": ((e == 1) & (f == 4)).astype(float), "elv_5": ((e == 1) & (f >= 5)).astype(float)}, index=d.index)


def fit(tr, cols):
    X = feats(tr)[cols]; g = tr["g"]
    Xd = X - X.groupby(g).transform("mean"); yd = tr["lp"] - tr.groupby("g")["lp"].transform("mean")
    b, *_ = np.linalg.lstsq(Xd.values, yd.values, rcond=None)
    return dict(zip(cols, b))


def main():
    df = fl.build_df()
    D = df[df["elvAny"].notna() & df["grnd"].notna() & df["build_year"].notna()].copy()
    D["age"] = (D["deal_date"] // 10000 - D["build_year"]).clip(lower=0); D["lp"] = np.log(D["ppm"])
    D["g"] = D["dk"] + "|" + (D["deal_date"] // 10000).astype(str) + "q" + (((D["deal_date"] // 100) % 100 - 1) // 3).astype(str)
    share = [{"층": n, "거래": int(m.sum()), "승강기 건물 비율%": round(float(D.loc[m, "elvAny"].mean()) * 100, 1)} for n, m in
             (("지하", D["floor"] <= 0), ("1층", D["floor"] == 1), ("2층", D["floor"] == 2), ("3층", D["floor"] == 3), ("4층", D["floor"] == 4), ("5층 이상", D["floor"] >= 5))]
    show("① 층별 거래 중 승강기 건물의 비율", share, ["층", "거래", "승강기 건물 비율%"])
    tr = D[D["deal_date"] < TEST_FROM]; tr = tr[tr.groupby("g")["lp"].transform("size") >= 5].copy()
    print(f"\n학습 {len(tr):,}건(~{TEST_FROM})")
    C = {n: fit(tr, c) for n, c in SPECS.items()}
    print("계수:", {n: {k: round(float(v), 4) for k, v in c.items()} for n, c in C.items()}, flush=True)
    keys = ["f_b", "f_1", "f_5", "elv", "noelv_4", "noelv_5", "elv_4", "elv_5"]
    show("② 층·승강기 효과(%, 같은 동·분기·면적·연식 안)", [dict({"항목": NAMES[k]}, **{n: (round((np.exp(c[k]) - 1) * 100, 1) if k in c else None) for n, c in C.items()}) for k in keys], ["항목"] + list(C))
    age = lambda c, y: round((np.exp(c["age"] * y + c["age2"] * y * y / 40) - 1) * 100, 1)
    show("③ 연식 효과(신축 대비 %) - 승강기를 빼면 연식에도 섞이는지", [dict({"연식": f"{y}년"}, **{n: age(c, y) for n, c in C.items()}) for y in (5, 10, 20, 30)], ["연식"] + list(C))
    # ④ 환산 정확도: 같은 동 12개월, 면적 ±8㎡·연식 ±8년, 최근·면적·연식 가중 중앙값
    V = {"지금 앱 계수": APP, "고친 식": C["고친 식(승강기 + 승강기 유무별 높은 층)"]}
    X = feats(D)
    for n, c in V.items(): D["adj|" + n] = X[list(c)].values @ np.array([c[k] for k in c])
    G = {k: g.sort_values("day") for k, g in D.groupby("dk")}
    GA = {k: (g["day"].values, g["size"].values, g["build_year"].values, g["lp"].values, {n: g["adj|" + n].values for n in V}) for k, g in G.items()}
    today = pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None).normalize()
    T = D[D["dt"] >= today - pd.DateOffset(months=12)]
    res = {n: np.full(len(T), np.nan) for n in V}
    for j, r in enumerate(T.itertuples()):
        d, sz, by, lp, ad = GA[r.dk]
        hi = np.searchsorted(d, r.day - 30, side="right"); lo = np.searchsorted(d, r.day - 395, side="left")
        if hi <= lo: continue
        m = (np.abs(sz[lo:hi] - r.size) <= 8) & (np.abs(by[lo:hi] - r.build_year) <= 8)
        if m.sum() < 3: continue
        w = np.exp(-np.abs(by[lo:hi][m] - r.build_year) / 2) * np.exp(-(r.day - d[lo:hi][m]) / 365) * np.exp(-np.abs(sz[lo:hi][m] - r.size) / 10)
        for n in V:
            v = lp[lo:hi][m] + (T["adj|" + n].values[j] - ad[n][lo:hi][m]); o = np.argsort(v); c = np.cumsum(w[o]) / w.sum()
            res[n][j] = np.exp(v[o][min(np.searchsorted(c, .5), len(v) - 1)]) * r.size / r.price - 1
        if j % 10000 == 0: print("  ...", j, flush=True)
    for n in V: T = T.assign(**{"e|" + n: res[n]})
    T = T.dropna(subset=["e|" + n for n in V])
    for mon in (3, 6, 9, 12):
        W = T[T["dt"] >= today - pd.DateOffset(months=mon)]; f = W["floor"]; e = W["elvAny"]
        rows = []
        for gname, m in (("전체", f > -99), ("승강기X 2·3층", (e == 0) & f.isin([2, 3])), ("승강기X 4층", (e == 0) & (f == 4)), ("승강기X 5층 이상", (e == 0) & (f >= 5)),
                         ("승강기O 2·3층", (e == 1) & f.isin([2, 3])), ("승강기O 4층", (e == 1) & (f == 4)), ("승강기O 5층 이상", (e == 1) & (f >= 5))):
            S = W[m]
            if len(S) < 60: continue
            row = {"유형": gname, "거래": len(S)}
            for n in V:
                x = S["e|" + n]; row[n + " 오차/쏠림%"] = f"{x.abs().median() * 100:.2f} / {x.median() * 100:+.1f}"
            rows.append(row)
        show(f"④ 최근 {mon}개월: 비교 거래 환산 정확도(+쏠림 = 높게 봄)", rows, ["유형", "거래"] + [n + " 오차/쏠림%" for n in V])


if __name__ == "__main__":
    main()
