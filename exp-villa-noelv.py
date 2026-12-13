"""🛗 승강기 없는 4층 이상 빌라의 가격 (2026-12-13, 측정 전용 - 앱 값·DB를 바꾸지 않음)
사용자(시장의 기본 개념): 승강기 없는 건물의 4층 이상은 ① 승강기 없는 건물의 2·3층보다, ② 승강기 있는 건물의 모든 층보다 싸다.
'꼭대기' 구분 없이 그대로 확인한다. 건축물대장이 있는 건물만(1층 구조로 거르지 않음)."""
import os, importlib.util
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
s = importlib.util.spec_from_file_location("fl", os.path.join(HERE, "exp-villa-floor.py")); fl = importlib.util.module_from_spec(s); s.loader.exec_module(fl)
pct, boot_ci, show = fl.pct, fl.boot_ci, fl.show
GROUPS = [("4층 이상 전체", lambda f: f >= 4), ("4층", lambda f: f == 4), ("5층 이상", lambda f: f >= 5)]


def within(D, elv, since):
    """같은 건물: 높은 층 ÷ 2·3층 (면적 ±5㎡, 18개월 안)"""
    D = D[(D["day"] >= since) & (D["elvAny"] == elv)]
    ref = D[D["floor"].isin([2, 3])][["bld", "day", "size", "y"]]
    rows = []
    for name, pick in GROUPS:
        a = D[pick(D["floor"])][["bld", "day", "size", "y"]]
        M = a.reset_index().merge(ref, on="bld", suffixes=("", "_r"))
        M = M[((M["size"] - M["size_r"]).abs() <= 5) & ((M["day"] - M["day_r"]).abs() <= 548)]
        if not len(M): continue
        M["d"] = M["y"] - M["y_r"]
        per = M.groupby(["bld", "index"])["d"].median().groupby("bld").median().values
        if len(per) < 30: continue
        lo, hi = boot_ci(per)
        rows.append({"승강기": "있음" if elv else "없음", "층": name, "건물 수": len(per), "2·3층 대비%": pct(np.median(per)), "95% 범위": f"{pct(lo)} ~ {pct(hi)}", "더 싼 건물 비율%": round(float((per < 0).mean()) * 100)})
    return rows


def matched(A, B, since):
    """A(승강기 없는 높은 층) 거래마다 같은 동·준공 ±2년·면적 ±5㎡·±12개월의 B 중앙값과 비교"""
    A = A[A["day"] >= since]; B = B[B["day"] >= since]
    bg = {k: (g["day"].values, g["size"].values, g["build_year"].values, g["y"].values, g["bld"].values) for k, g in B.groupby("dk")}
    out = []; blds = []
    for r in A.itertuples():
        g = bg.get(r.dk)
        if g is None: continue
        d, sz, by, y, b = g
        m = (np.abs(d - r.day) <= 365) & (np.abs(sz - r.size) <= 5) & (np.abs(by - r.build_year) <= 2) & (b != r.bld)
        if not m.any(): continue
        out.append(r.y - np.median(y[m])); blds.append(r.bld)
    if len(out) < 50: return None
    out = np.array(out); per = pd.Series(out).groupby(pd.Series(blds)).median().values
    lo, hi = boot_ci(per)
    return {"거래": len(out), "차이%": pct(np.median(per)), "95% 범위": f"{pct(lo)} ~ {pct(hi)}", "더 싸게 팔린 비율%": round(float((out < 0).mean()) * 100)}


def main():
    df = fl.build_df()
    print(f"거래 {len(df):,}건 · 대장 지상층수 없는 거래 {df['grnd'].isna().mean() * 100:.1f}%(제외)")
    D = df[df["elvAny"].notna() & df["grnd"].notna() & df["build_year"].notna() & (df["floor"] >= 1)].copy()
    today = (pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None).normalize() - pd.Timestamp("2020-01-01")).days
    sido = D["region"].astype(str).str.split().str[0]
    age = D["deal_date"] // 10000 - D["build_year"]
    parts = [("전체", D.index == D.index), ("서울", sido.str.startswith("서울").values), ("인천·경기", (~sido.str.startswith("서울")).values),
             ("준공 10년 이내", (age <= 10).values), ("11~20년", ((age > 10) & (age <= 20)).values), ("21년 이상", (age > 20).values)]
    for label, days in (("최근 1년", 366), ("최근 3년", 1096), ("2021년부터", 4000)):
        since = today - days
        print(f"\n\n==================== {label} ====================")
        show(f"① 같은 건물 안 2·3층 대비 [{label}]", within(D, 0, since) + within(D, 1, since), ["승강기", "층", "건물 수", "2·3층 대비%", "95% 범위", "더 싼 건물 비율%"])
        for pname, mask in parts:
            P = D[mask]; E0 = P["elvAny"] == 0; E1 = P["elvAny"] == 1; f = P["floor"]
            comps = [("승강기 없는 건물 2·3층", E0 & f.isin([2, 3])), ("승강기 없는 건물 1층", E0 & (f == 1)), ("승강기 있는 건물 전체 층", E1), ("승강기 있는 건물 1층", E1 & (f == 1)),
                     ("승강기 있는 건물 2층", E1 & (f == 2)), ("승강기 있는 건물 3층", E1 & (f == 3)), ("승강기 있는 건물 4층", E1 & (f == 4)), ("승강기 있는 건물 5층 이상", E1 & (f >= 5))]
            rows = []
            for gname, pick in GROUPS:
                for cname, cm in comps:
                    if pname != "전체" and not (cname in ("승강기 없는 건물 2·3층", "승강기 있는 건물 전체 층")): continue
                    x = matched(P[E0 & pick(f)], P[cm], since)
                    if x: rows.append(dict({"승강기 없는": gname, "비교 대상": cname}, **x))
            show(f"② {pname}: 승강기 없는 높은 층 vs 비교 대상 (같은 동·연식·면적) [{label}]", rows, ["승강기 없는", "비교 대상", "거래", "차이%", "95% 범위", "더 싸게 팔린 비율%"])


if __name__ == "__main__":
    main()
