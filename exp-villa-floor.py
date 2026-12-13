"""🪜 수도권 빌라 층·승강기·필로티 가격 차이 시험 (2026-12-13, 측정 전용 - 앱 값·DB를 바꾸지 않음)
사용자: "시장에서는 분명히 금액차이가 존재한다. 필로티 구조의 2층과 일반 2층, 승강기 유무, 승강기 있는/없는 건물의 4·5층을 꼼꼼히 비교하라."
건물 구분: 건축물대장 층별개요(1층에 주거가 있는지·주차장인지)와 표제부 승강기 대수. 호별 공시가격의 최저 층으로 교차 확인.
비교 방법 네 가지:
  A. 같은 건물 안 비교(3층 기준, 면적 ±5㎡·18개월 안)  - 위치·연식·건물 품질이 같아 층 차이만 남음
  B. 같은 동·비슷한 연식(±2년)·면적(±5㎡)·12개월 안 다른 건물 비교 - 승강기·필로티처럼 건물 단위 속성
  C. 회귀(동×연도 고정효과, 면적·연식·세대수 통제, 건물 단위 표준오차)
  D. 앱이 쓰는 종합 평가의 쏠림(실제가÷예상) - compute-villa-stack.py FLOWTEST 결과(villaflow-cur.json)를 최근 3·6·9·12개월로 나눠 봄
"""
import os, json, gzip, time, re, importlib.util
import numpy as np
import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, fn):
    s = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn)); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m


RES = re.compile("다세대|연립|주택|아파트|공동|도시형|주거")
PARK = re.compile("주차|필로티|피로티|파일로티")
SHOP = re.compile("근린|점포|소매|사무|제조|음식|의원|학원|창고")
RNG = np.random.default_rng(1)


def floor_no(x):
    m = re.search(r"\d+", str(x or ""))
    return int(m.group()) if m else None


def classify(floors):
    """층별개요 → (1층 유형, 주거 최저 지상층, 주거 최고 지상층)"""
    use1 = []; res = []
    for f in floors or []:
        gb = str(f.get("flrGbNm") or "")
        if "지하" in gb or "옥탑" in gb: continue
        no = floor_no(f.get("flrNo"))
        if no is None: continue
        u = f"{f.get('mainPurps') or ''} {f.get('etcPurps') or ''}"
        if "옥탑" in str(f.get("flrNo") or "") or "옥탑" in u: continue
        u2 = u.replace("주차장", "주차")
        is_res = bool(RES.search(u2.replace("주차", "")))
        if no == 1: use1.append((u2, is_res))
        if is_res: res.append(no)
    lo = min(res) if res else None; hi = max(res) if res else None
    if not res: return "판정불가", lo, hi
    if not use1: return ("1층기록없음" if lo >= 2 else "판정불가"), lo, hi
    r1 = any(r for _, r in use1); p1 = any(PARK.search(u) for u, _ in use1); s1 = any(SHOP.search(u) for u, _ in use1)
    if r1: return ("1층일부주거+주차" if p1 else "1층주거"), lo, hi
    if p1: return ("필로티(주차+상가)" if s1 else "필로티(주차)"), lo, hi
    if s1: return "1층상가", lo, hi
    return "판정불가", lo, hi


def fetch_buildings(avm):
    sel = "id,sigungu_cd,bjdong_cd,bun,ji,floor_json,elv:title_json->rideElvtCnt,emg:title_json->emgenElvtCnt,grnd:title_json->grndFlrCnt,hh:title_json->hhldCnt"
    flt = "&or=(sigungu_cd.like.11*,sigungu_cd.like.28*,sigungu_cd.like.41*)"
    rows = []; last = 0; n = 0
    while True:
        d = None
        for k in range(8):
            try:
                r = requests.get(f"{avm.SUPABASE_URL}/rest/v1/building_info?select={sel}{flt}&id=gt.{last}&order=id.asc&limit=500", headers=avm.HEADERS, timeout=120)
                if r.status_code == 200: d = r.json(); break
                print("  building_info 응답", r.status_code, r.text[:100], flush=True)
            except Exception as e:
                print("  building_info 요청 오류", repr(e), flush=True)
            time.sleep(min(3 * 2 ** k, 90))
        if d is None: raise RuntimeError("건축물대장 읽기 실패 - 일부만 쓰지 않도록 중단")
        if not d: break
        last = d[-1]["id"]; n += len(d)
        for x in d:
            kind, lo, hi = classify(x.get("floor_json")) if x.get("floor_json") else ("층별개요없음", None, None)
            rows.append((x["sigungu_cd"], x["bjdong_cd"], x["bun"], x["ji"], kind, lo, hi, x.get("elv"), x.get("emg"), x.get("grnd"), x.get("hh")))
        if n % 20000 < 500: print(f"  건축물대장 {n:,}행", flush=True)
        if len(d) < 500: break
    B = pd.DataFrame(rows, columns=["sg", "bj", "bun", "ji", "kind", "res_lo", "res_hi", "elv", "emg", "grnd", "hh"])
    for c in ("res_lo", "res_hi", "elv", "emg", "grnd", "hh"): B[c] = pd.to_numeric(B[c], errors="coerce")
    B["elvAny"] = ((B["elv"].fillna(0) + B["emg"].fillna(0)) > 0).astype(int)
    # 같은 필지에 여러 행(동·이름별): 층별개요가 있는 행을 우선, 유형이 서로 다르면 '혼합'
    B["has"] = (~B["kind"].isin(["층별개요없음", "판정불가"])).astype(int)
    out = []
    for key, G in B.groupby(["sg", "bj", "bun", "ji"], sort=False):
        H = G[G["has"] == 1]
        kinds = set(H["kind"])
        kind = kinds.pop() if len(kinds) == 1 else ("혼합" if kinds else ("층별개요없음" if (G["kind"] == "층별개요없음").all() else "판정불가"))
        S = H if len(H) else G
        out.append((*key, kind, S["res_hi"].max(), int(G["elvAny"].max()), G["grnd"].max(), G["hh"].max()))
    return pd.DataFrame(out, columns=["sg", "bj", "bun", "ji", "kind", "res_hi", "elvAny", "grnd", "hh"])


def build_df():
    bv = load("bv", "backtest-villa.py"); vf = load("vf", "analyze-villa-factors.py"); avm = bv.avm
    flt = "&or=(" + ",".join('region.like."' + n + '*"' for n in ("서울", "인천", "경기")) + ")"
    raw = avm.fetch_all_rows("villa_trades", cols="region,dong,danji,bunji,road_name,main_num,sub_num,price,size,floor,deal_date,dealing_type,build_year", extra_filter=f"&deal_date=gte.{bv.START}{flt}")
    df = bv.prep(raw)   # 직거래 제외(해제 거래는 읽을 때 이미 제외)
    cc = avm.fetch_all_rows("complex_coords", cols="cache_key,sigungu_cd,bjdong_cd,lat,lon", order_col="id", extra_filter="&or=(sigungu_cd.like.11*,sigungu_cd.like.28*,sigungu_cd.like.41*)")
    cmap = {r.cache_key: (r.sigungu_cd, r.bjdong_cd, r.lat, r.lon) for r in cc.itertuples()}
    mnum = pd.to_numeric(df["main_num"], errors="coerce"); snum = pd.to_numeric(df["sub_num"], errors="coerce")
    base = df["dong"].fillna("").astype(str) + "|" + df["danji"].fillna("").astype(str) + "|" + df["bunji"].fillna("").astype(str) + "|" + df["road_name"].fillna("").astype(str) + "|"
    k_new = (base + mnum.fillna(0).astype(int).astype(str) + "|" + snum.fillna(0).astype(int).astype(str).where(snum.fillna(0) > 0, "")).str.lower()
    k_leg = (base + mnum.map(lambda v: "" if pd.isna(v) else str(int(v))) + "|" + snum.map(lambda v: "" if pd.isna(v) else str(int(v)))).str.lower()
    k_leg0 = (base + mnum.map(lambda v: "" if pd.isna(v) else str(int(v))) + "|" + snum.map(lambda v: "0" if pd.isna(v) else str(int(v)))).str.lower()
    c2 = k_new.map(cmap)
    for alt in (k_leg, k_leg0): c2 = c2.where(~c2.isna(), alt.map(cmap))
    df["sg"] = c2.map(lambda x: x[0] if isinstance(x, tuple) else None); df["bj"] = c2.map(lambda x: x[1] if isinstance(x, tuple) else None)
    df["lat"] = c2.map(lambda x: x[2] if isinstance(x, tuple) and x[2] else np.nan); df["lon"] = c2.map(lambda x: x[3] if isinstance(x, tuple) and x[3] else np.nan)
    bb = df["bunji"].map(vf.bunji_to_bunji); df["bun"] = bb.map(lambda x: x[0] if x else None); df["ji"] = bb.map(lambda x: x[1] if x else None)
    B = fetch_buildings(avm)
    df = df.merge(B, how="left", on=["sg", "bj", "bun", "ji"]).reset_index(drop=True)
    df["kind"] = df["kind"].fillna("대장없음")
    # 시점 보정: 시군구 월별 ㎡당 중앙값(3개월 이동평균) → 로그가격에서 뺌
    mi = df.groupby(["region", "ym"])["ppm"].median().apply(np.log).unstack("ym").T.sort_index().rolling(3, min_periods=1).mean().T
    idx = mi.stack()
    df["y"] = np.log(df["ppm"]) - idx.reindex(pd.MultiIndex.from_frame(df[["region", "ym"]])).values
    df = df.dropna(subset=["y", "floor"]).reset_index(drop=True)
    return df


def pos_of(df):
    """층 위치: 지하 / 1층 / 2층 / 3층 / 4층 / 5층 / 6층+ , 꼭대기(주거 최고층, 3층 이상 건물)는 '탑' 표시"""
    f = df["floor"]; top = df["res_hi"].fillna(df["grnd"])
    base = np.select([f <= 0, f == 1, f == 2, f == 3, f == 4, f == 5], ["지하", "1층", "2층", "3층", "4층", "5층"], default="6층+")
    is_top = (top >= 3) & (f >= top) & (f >= 3)
    return pd.Series(np.where(is_top, base + "(꼭대기)", base), index=df.index)


def boot_ci(v, n=400):
    v = np.asarray(v)
    if len(v) < 10: return (np.nan, np.nan)
    m = np.median(v[RNG.integers(0, len(v), (n, len(v)))], axis=1)
    return tuple(np.percentile(m, [2.5, 97.5]))


def pct(x): return None if x is None or not np.isfinite(x) else round(float(np.exp(x) - 1) * 100, 1)


def show(title, rows, cols):
    print(f"\n### {title}")
    if not rows: print("(자료 없음)"); return
    print("| " + " | ".join(cols) + " |"); print("|" + "---|" * len(cols))
    for r in rows: print("| " + " | ".join("-" if r.get(c) is None else str(r.get(c)) for c in cols) + " |")


KINDS2 = {"1층주거": "1층 주거", "필로티(주차)": "필로티", "필로티(주차+상가)": "필로티", "1층집없음(기타)": "1층 집 없음(주차 표기 없음)"}


def within_building(D, since):
    """A. 같은 건물 3층(꼭대기 아님) 대비"""
    D = D[D["day"] >= since]
    ref = D[D["pos"] == "3층"][["bld", "day", "size", "y"]]
    oth = D[D["pos"] != "3층"][["bld", "day", "size", "y", "pos", "elvAny", "type"]]
    M = oth.reset_index().merge(ref, on="bld", suffixes=("", "_r"))
    M = M[((M["size"] - M["size_r"]).abs() <= 5) & ((M["day"] - M["day_r"]).abs() <= 548)]
    M["d"] = M["y"] - M["y_r"]
    per = M.groupby(["elvAny", "type", "pos", "bld"])["d"].median().reset_index()
    rows = []
    for (e, t, p), G in per.groupby(["elvAny", "type", "pos"]):
        if len(G) < 30: continue
        lo, hi = boot_ci(G["d"].values)
        rows.append({"승강기": "있음" if e else "없음", "1층 구조": t, "층": p, "건물 수": len(G), "3층 대비%": pct(G["d"].median()), "95% 범위": f"{pct(lo)} ~ {pct(hi)}"})
    return rows


def matched(D, mask_a, mask_b, since, by_tol=2):
    """B. a 거래마다 같은 동·준공 ±2년·면적 ±5㎡·±12개월의 b 거래 중앙값과 비교"""
    D = D[(D["day"] >= since) & D["build_year"].notna()]
    A = D[mask_a.reindex(D.index, fill_value=False)]; Bm = D[mask_b.reindex(D.index, fill_value=False)]
    bg = {k: (g["day"].values, g["size"].values, g["build_year"].values, g["y"].values) for k, g in Bm.groupby("dk")}
    out = []; blds = []
    for r in A.itertuples():
        g = bg.get(r.dk)
        if g is None: continue
        d, s, b, y = g
        m = (np.abs(d - r.day) <= 365) & (np.abs(s - r.size) <= 5) & (np.abs(b - r.build_year) <= by_tol)
        if m.sum() < 1: continue
        out.append(r.y - np.median(y[m])); blds.append(r.bld)
    if len(out) < 50: return None
    per = pd.Series(out).groupby(pd.Series(blds)).median().values
    lo, hi = boot_ci(per)
    return {"거래": len(out), "건물": len(per), "차이%": pct(np.median(per)), "95% 범위": f"{pct(lo)} ~ {pct(hi)}"}


def regression(D, since):
    """C. 동×연도 고정효과 회귀. 기준: 승강기 없음·1층 주거 건물의 3층"""
    D = D[(D["day"] >= since) & D["build_year"].notna() & D["type"].isin(["1층 주거", "필로티"]) & D["grnd"].between(3, 7)].copy()
    D["yr"] = D["deal_date"] // 10000
    D["cell"] = np.where(D["elvAny"] == 1, "승강기O", "승강기X") + "·" + D["type"] + "·" + D["pos"]
    cnt = D["cell"].value_counts(); D = D[D["cell"].isin(cnt[cnt >= 100].index)]
    ref = "승강기X·1층 주거·3층"
    cells = [c for c in sorted(D["cell"].unique()) if c != ref]
    age = (D["yr"] - D["build_year"]).clip(0, 40)
    X = pd.DataFrame(index=D.index)
    for c in cells: X[c] = (D["cell"] == c).astype(float)
    for a in list(range(1, 11)) + [13, 16, 20, 25, 30]: X[f"age>={a}"] = (age >= a).astype(float)
    ls = np.log(D["size"]); X["ls"] = ls; X["ls2"] = ls * ls
    hh = np.log(D["hh"].fillna(D["hh"].median()).clip(1, 300)); X["lhh"] = hh
    g = [D["dk"], D["yr"]]
    Xd = (X - X.groupby(g).transform("mean")).values; yd = (D["y"] - D["y"].groupby(g).transform("mean")).values
    XtX = np.linalg.pinv(Xd.T @ Xd); beta = XtX @ (Xd.T @ yd); e = yd - Xd @ beta
    Sc = pd.DataFrame(Xd * e[:, None]).groupby(D["bld"].values).sum().values
    V = XtX @ (Sc.T @ Sc) @ XtX
    names = list(X.columns)

    def contrast(a, b):
        w = np.zeros(len(names))
        if a != ref:
            if a not in names: return None
            w[names.index(a)] += 1
        if b != ref:
            if b not in names: return None
            w[names.index(b)] -= 1
        est = float(w @ beta); se = float(np.sqrt(max(w @ V @ w, 0)))
        return {"차이%": pct(est), "95% 범위": f"{pct(est - 1.96 * se)} ~ {pct(est + 1.96 * se)}", "표본(a/b)": f"{int((D['cell'] == a).sum()):,}/{int((D['cell'] == b).sum()):,}"}
    rows = [dict({"칸": c}, **contrast(c, ref)) for c in cells]
    print(f"\n회귀 표본 {len(D):,}건(지상 3~7층 건물), 건물 {D['bld'].nunique():,}곳")
    return rows, contrast


def official_low():
    """건물(PNU) → 호별 공시가격에 있는 가장 낮은 지상층(공동주택 공시는 사람이 사는 호에만 붙음)"""
    path = os.path.join(HERE, "official-price.jsonl.gz"); low = {}
    if not os.path.exists(path): raise RuntimeError("공시가격 파일 없음 - 필로티 판정을 할 수 없어 중단")
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for ln in fh:
            r = json.loads(ln)
            for u in r.get("units") or []:
                try: f = int(str(u[1]).strip())
                except Exception: continue
                if f >= 1: low[r["pnu"]] = min(f, low.get(r["pnu"], 99))
    return low


def pnu_of(D):
    return D["sg"].astype(str) + D["bj"].astype(str) + "1" + D["bun"].astype(str).str.zfill(4) + D["ji"].fillna("0").astype(str).str.zfill(4)


def reclassify(df):
    """대장 층별개요만으로는 필로티 건물의 1층(계단실)이 '다세대주택'으로 적혀 주거로 잡힘 → 공시의 1층 호 유무를 기준으로 다시 판정"""
    low = official_low(); k = df["kind"]; lw = pnu_of(df).map(low).where(df["sg"].notna() & df["bun"].notna())
    park = k.isin(["필로티(주차)", "필로티(주차+상가)", "1층일부주거+주차"])
    new = np.select([lw == 1, (lw >= 2) & park, (lw >= 2) & (k == "1층상가"), lw >= 2, k.isin(["필로티(주차)", "필로티(주차+상가)"])],
                    ["1층주거", "필로티(주차)", "1층상가", "1층집없음(기타)", "필로티(주차)"], default="공시없음·불명")
    return pd.Series(new, index=df.index)


def official_check(df):
    """호별 공시가격의 최저 지상층으로 1층 구조 판정을 확인"""
    low = official_low()
    D = df.dropna(subset=["sg", "bj", "bun"]).drop_duplicates("bld")
    D = D.assign(low=pnu_of(D).map(low)).dropna(subset=["low"])
    show("대장 판정 × 호별 공시 최저층(1층 호가 있으면 1층에 주거가 있는 것)", [
        {"대장 판정": k, "건물 수": len(G), "공시에 1층 호 있음%": round(float((G["low"] == 1).mean()) * 100, 1)} for k, G in D.groupby("kind") if len(G) >= 30], ["대장 판정", "건물 수", "공시에 1층 호 있음%"])


def estimate_bias(df):
    """D. 종합 평가의 쏠림: 실제가 ÷ 예상(30일 전 자료, 학습은 시험 구간 이전 거래만)"""
    path = os.path.join(HERE, "villaflow-cur.json")
    if not os.path.exists(path): print("\n(종합 평가 시험 결과 없음 - D 생략)"); return
    R = pd.DataFrame(json.load(open(path, encoding="utf-8")))
    att = df.drop_duplicates("bld").set_index("bld")[["elvAny", "kind", "res_hi", "grnd"]]
    R["bld"] = R["region"].astype(str) + "|" + R["dong"].astype(str) + "|" + R["bunji"].astype(str)
    R = R.join(att, on="bld")
    R["type"] = R["kind"].map(KINDS2).fillna("기타·불명"); R["pos"] = pos_of(R)
    R["dt"] = pd.to_datetime(R["dd"].astype(int).astype(str))
    last = R["dt"].max(); print(f"\n종합 평가 시험 거래 {len(R):,}건, 최종 거래일 {last.date()}, 대장 연결 {R['elvAny'].notna().mean() * 100:.0f}%")
    today = pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None).normalize()
    for mon in (3, 6, 9, 12):
        S = R[(R["dt"] >= today - pd.DateOffset(months=mon)) & R["elvAny"].notna() & (R["r"] > 0)]
        rows = []
        for (e, t, p), G in S.groupby(["elvAny", "type", "pos"]):
            if len(G) < 40: continue
            q = 1 / G["r"].values - 1   # 예상이 실제보다 높은 정도
            rows.append({"승강기": "있음" if e else "없음", "1층 구조": t, "층": p, "거래": len(G), "예상 쏠림%(+면 높게 봄)": round(float(np.median(q)) * 100, 1),
                         "10%넘게 높게 본 비율%": round(float((q > .10).mean()) * 100, 1), "10%넘게 낮게 본 비율%": round(float((q < -.10).mean()) * 100, 1)})
        show(f"D. 최근 {mon}개월 (전체 쏠림 {np.median(1 / S['r'].values - 1) * 100:+.1f}%, {len(S):,}건)", rows, ["승강기", "1층 구조", "층", "거래", "예상 쏠림%(+면 높게 봄)", "10%넘게 높게 본 비율%", "10%넘게 낮게 본 비율%"])


def main():
    df = build_df()
    official_check(df)   # 대장만으로 판정한 결과와 공시 1층 호의 일치 정도(고치기 전)
    df["kind"] = reclassify(df)
    df["type"] = df["kind"].map(KINDS2).fillna("기타·불명"); df["pos"] = pos_of(df)
    print(f"\n거래 {len(df):,}건 ({df['deal_date'].min()}~{df['deal_date'].max()}, 직거래·해제 제외)")
    print("1층 구조 판정(거래 기준):", json.dumps(df["kind"].value_counts().to_dict(), ensure_ascii=False))
    link = df[df["elvAny"].notna()]
    print(f"승강기 확인 {len(link):,}건 · 6층 이상 건물인데 승강기 0대 {((link['grnd'] >= 6) & (link['elvAny'] == 0)).mean() * 100:.2f}% (대장 누락 점검)")
    print("필로티 판정 건물의 1층 거래 비율:", round(float((df[df["type"] == "필로티"]["floor"] == 1).mean()) * 100, 2), "% / 1층 주거 건물:", round(float((df[df["type"] == "1층 주거"]["floor"] == 1).mean()) * 100, 2), "%")
    print("다시 판정한 1층 구조(거래 기준):", json.dumps(df["kind"].value_counts().to_dict(), ensure_ascii=False))
    D = df[df["elvAny"].notna() & df["type"].isin(["1층 주거", "필로티"])].copy()
    today = (pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None).normalize() - pd.Timestamp("2020-01-01")).days
    for label, days in (("최근 3년", 1096), ("전체(2021~)", 4000)):
        since = today - days
        print(f"\n\n==================== {label} ====================")
        cols = ["승강기", "1층 구조", "층", "건물 수", "3층 대비%", "95% 범위"]
        show(f"A. 같은 건물 안 3층 대비 [{label}]", within_building(D, since), cols)
        E0, E1 = D["elvAny"] == 0, D["elvAny"] == 1; R1, P1 = D["type"] == "1층 주거", D["type"] == "필로티"; low = D["grnd"].between(3, 7)
        pairs = []
        for p in ("2층", "3층", "4층", "4층(꼭대기)", "5층", "5층(꼭대기)"):
            m = D["pos"] == p
            pairs.append((f"승강기 있음 vs 없음 · {p}", m & E1 & low, m & E0 & low))
        pairs.append(("필로티 2층 vs 일반(1층 주거) 2층 · 승강기 없음", (D["pos"] == "2층") & P1 & E0, (D["pos"] == "2층") & R1 & E0))
        pairs.append(("필로티 2층 vs 일반(1층 주거) 2층 · 승강기 있음", (D["pos"] == "2층") & P1 & E1, (D["pos"] == "2층") & R1 & E1))
        pairs.append(("필로티 2층 vs 일반(1층 주거) 1층 · 승강기 없음", (D["pos"] == "2층") & P1 & E0, (D["pos"] == "1층") & R1 & E0))
        rows = []
        for name, a, b in pairs:
            x = matched(D, a, b, since)
            if x: rows.append(dict({"비교": name}, **x))
        show(f"B. 같은 동·연식 ±2년·면적 ±5㎡ 비교 [{label}]", rows, ["비교", "거래", "건물", "차이%", "95% 범위"])
        reg, contrast = regression(D, since)
        show(f"C. 회귀 - 기준(승강기 없음·1층 주거·3층) 대비 [{label}]", reg, ["칸", "차이%", "95% 범위", "표본(a/b)"])
        want = []
        for t in ("1층 주거", "필로티"):
            for p in ("2층", "3층", "4층", "4층(꼭대기)", "5층", "5층(꼭대기)"):
                want.append((f"승강기 있음-없음 · {t} · {p}", f"승강기O·{t}·{p}", f"승강기X·{t}·{p}"))
        for e in ("X", "O"):
            want.append((f"필로티 2층-일반 2층 · 승강기{e}", f"승강기{e}·필로티·2층", f"승강기{e}·1층 주거·2층"))
            for t in ("1층 주거", "필로티"):
                for p in ("4층", "4층(꼭대기)", "5층(꼭대기)"):
                    want.append((f"{p}-3층 · 승강기{e} · {t}", f"승강기{e}·{t}·{p}", f"승강기{e}·{t}·3층"))
        rows = []
        for name, a, b in want:
            x = contrast(a, b)
            if x: rows.append(dict({"질문": name}, **x))
        show(f"C-2. 묻는 차이만 [{label}]", rows, ["질문", "차이%", "95% 범위", "표본(a/b)"])
    estimate_bias(df)


if __name__ == "__main__":
    main()
