"""📰 주간 시장 동향 보고(2027-01-02, 사용자: 오늘 확인한 실거래가·거래량·전월세·매매 모든 자료로 매주 동향 보고).
보고 대상: 서울·경기·인천 각각의 아파트/빌라 + 그 외 지역(시도별·합계) 아파트. 읽기 전용 집계(자동수집 원자료 house_trades·house_rent·villa_trades·villa_rent).
원칙(CLAUDE.md 시장 흐름 분석 규칙): 마지막 날·주까지 모두 포함(기준일 = 그 표의 마지막 거래일, 건수는 하루 평균), 전월(4주)·전주 대비 우선, 원자료 직접 집계.
지표(그룹별, 기준일 D 기준 최근 28일 vs 그 전 28일, 마지막 7일 vs 그 전 7일):
 ① 하루 평균 거래 건수: 매매·전세·월세, 월세 비중  ② 같은 단지·평형 가격비율(직전 30~365일 같은 단지·평형 중앙 대비) 매매·전세·임차료환산(보증금+월세×12÷실측 전환율)
 ③ 거래 집중도: 최근 12개월 거래 단지 중 최근 90일에도 거래된 단지 비율, 거래 상위 20% 단지의 거래 점유율, 연 12건 이상 '잘 거래되는 단지' vs 나머지의 가격비율·건수 변화
신고 지연은 실측 전이라 어떤 기간도 제외하지 않고 '기준일'만 표시."""
import os, json, importlib.util
from datetime import datetime, timezone
import numpy as np, pandas as pd, requests
HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("cyc", os.path.join(HERE, "analyze-cycle.py"))
cyc = importlib.util.module_from_spec(_s); _s.loader.exec_module(cyc)
avm = cyc.avm
MAP = [("전남광주", "전남광주"), ("광주", "전남광주"), ("전라남", "전남광주"), ("전남", "전남광주"), ("서울", "서울"), ("경기", "경기"), ("인천", "인천"), ("부산", "부산"), ("대구", "대구"),
       ("대전", "대전"), ("울산", "울산"), ("세종", "세종"), ("강원", "강원"), ("충청북", "충북"), ("충북", "충북"), ("충청남", "충남"), ("충남", "충남"), ("전북", "전북"), ("전라북", "전북"),
       ("경상북", "경북"), ("경북", "경북"), ("경상남", "경남"), ("경남", "경남"), ("제주", "제주")]
CAP = ("서울", "경기", "인천")
START = "20250101"
CAPF = "&or=(region.like.서울*,region.like.경기*,region.like.인천*)"

def sido_of(r):
    t = str(r or "").strip()
    for k, v in MAP:
        if t.startswith(k): return v
    return None

def prep(df, kind, with_danji):
    df = df.copy(); df["sido"] = df["region"].map(sido_of); df = df.dropna(subset=["sido"])
    df["size"] = pd.to_numeric(df["size"], errors="coerce"); df["dd"] = pd.to_numeric(df["deal_date"], errors="coerce"); df = df.dropna(subset=["size", "dd"])
    df["dt"] = pd.to_datetime(df["dd"].astype("Int64").astype(str), format="%Y%m%d", errors="coerce"); df = df.dropna(subset=["dt"])
    name = df["danji"].fillna("").astype(str) if (with_danji and "danji" in df.columns) else df["bunji"].fillna("").astype(str)
    df["key2"] = df["region"].astype(str) + "|" + df["dong"].astype(str) + "|" + name
    df["key"] = df["key2"] + "|" + df["size"].round(0).astype("Int64").astype(str)
    return df

def load():
    T = {}
    a = avm.fetch_all_rows("house_trades", cols="region,dong,danji,price,size,deal_date,dealing_type", extra_filter=f"&deal_date=gte.{START}")
    a = prep(a, "sale", True); a = a[a["dealing_type"].fillna("") != "직거래"]
    if "cdeal_type" in a.columns: a = a[a["cdeal_type"].fillna("").astype(str).str.strip() == ""]
    a["v"] = pd.to_numeric(a["price"], errors="coerce"); T["apt_sale"] = a[a["v"] > 0]
    r = avm.fetch_all_rows("house_rent", cols="region,dong,danji,deposit,monthly_rent,size,deal_date", extra_filter=f"&deal_date=gte.{START}")
    r = prep(r, "rent", True); r["dep"] = pd.to_numeric(r["deposit"], errors="coerce"); r["mr"] = pd.to_numeric(r["monthly_rent"], errors="coerce").fillna(0); T["apt_rent"] = r.dropna(subset=["dep"])
    v = avm.fetch_all_rows("villa_trades", cols="region,dong,danji,bunji,price,size,deal_date,dealing_type", extra_filter=f"&deal_date=gte.{START}{CAPF}")
    v = prep(v, "sale", False); v = v[v["dealing_type"].fillna("") != "직거래"]
    if "cdeal_type" in v.columns: v = v[v["cdeal_type"].fillna("").astype(str).str.strip() == ""]
    v["v"] = pd.to_numeric(v["price"], errors="coerce"); T["villa_sale"] = v[v["v"] > 0]
    vr = avm.fetch_all_rows("villa_rent", cols="region,dong,bunji,size,deposit,monthly_rent,deal_date", extra_filter=f"&deal_date=gte.{START}{CAPF}")
    vr = prep(vr, "rent", False); vr["dep"] = pd.to_numeric(vr["deposit"], errors="coerce"); vr["mr"] = pd.to_numeric(vr["monthly_rent"], errors="coerce").fillna(0); T["villa_rent"] = vr.dropna(subset=["dep"])
    return T

def rate_of(rent, D):   # 실측 전환율: 같은 키·같은 분기 전세 보증금 중앙 대비 월세 거래(최근 1년), 시도별 중앙값
    x = rent[rent["dt"] >= D - pd.Timedelta(days=365)].copy(); x["q"] = (x["dt"].dt.year * 4 + (x["dt"].dt.month - 1) // 3)
    J = x[x["mr"] == 0].groupby(["key", "q"])["dep"].median().rename("J").reset_index()
    W = x[x["mr"] > 0].merge(J, on=["key", "q"]); W = W[(W["J"] - W["dep"]) > 0]; W["r"] = W["mr"] * 12 / (W["J"] - W["dep"]); W = W[(W["r"] > 0.02) & (W["r"] < 0.15)]
    return {s: float(g["r"].median()) for s, g in W.groupby("sido") if len(g) >= 30}, float(W["r"].median()) if len(W) >= 30 else 0.05

def ratios(x, val, start):   # 기준 기간(start 이후) 각 거래의 '같은 단지·평형 직전 30~365일 중앙 대비' 비율
    x = x[["key", "key2", "sido", "dt", val]].dropna(); ks = x.loc[x["dt"] >= start, "key"].unique(); x = x[x["key"].isin(set(ks))].sort_values("dt"); out = []
    for k, g in x.groupby("key"):
        if len(g) < 2: continue
        t = g["dt"].values.astype("datetime64[D]"); v = g[val].values; k2 = g["key2"].values; sd = g["sido"].values
        for i in np.where(t >= np.datetime64(start.date()))[0]:
            m = (t < t[i] - np.timedelta64(30, "D")) & (t >= t[i] - np.timedelta64(365, "D"))
            if m.any() and v[i] > 0: out.append((sd[i], k2[i], t[i], v[i] / np.median(v[m])))
    return pd.DataFrame(out, columns=["sido", "key2", "t", "r"])

def daily(df, D, a, b):   # (D-b+1 ~ D-a) 일 구간 하루 평균 건수
    lo, hi = D - pd.Timedelta(days=b - 1), D - pd.Timedelta(days=a); return float(((df["dt"] >= lo) & (df["dt"] <= hi)).sum()) / (b - a)

def chg(n, p): return None if not p else round((n / p - 1) * 100, 1)
def rmed(R, D, a, b, mask=None):
    lo, hi = D - pd.Timedelta(days=b - 1), D - pd.Timedelta(days=a); x = R[(R["t"] >= np.datetime64(lo.date())) & (R["t"] <= np.datetime64(hi.date()))]
    if mask is not None: x = x[x["key2"].isin(mask)]
    return (round((float(x["r"].median()) - 1) * 100, 1), int(len(x))) if len(x) >= 10 else (None, int(len(x)))

def group_row(sale, jeo, wol, Rs, Rj, Rw, D, members):
    row = {"asOf": str(D.date())}
    for nm, df in (("sale", sale), ("jeonse", jeo), ("wolse", wol)):
        n28, p28, n7, p7 = daily(df, D, 0, 28), daily(df, D, 28, 56), daily(df, D, 0, 7), daily(df, D, 7, 14)
        row[nm] = {"d28": round(n28, 1), "d28chg": chg(n28, p28), "d7": round(n7, 1), "d7chg": chg(n7, p7), "n28": int((df["dt"] > D - pd.Timedelta(days=28)).sum())}
    a28, a56 = row["wolse"]["n28"] / 28 , daily(wol, D, 28, 56); j28, j56 = daily(jeo, D, 0, 28), daily(jeo, D, 28, 56)
    row["wolseShare"] = {"now": round(a28 / (a28 + j28) * 100, 1) if a28 + j28 else None, "prev": round(a56 / (a56 + j56) * 100, 1) if a56 + j56 else None}
    for nm, R in (("salePx", Rs), ("jeonsePx", Rj), ("rentPx", Rw)):
        n28, c28 = rmed(R, D, 0, 28); p28, cp = rmed(R, D, 28, 56); n7, c7 = rmed(R, D, 0, 7); p7, _ = rmed(R, D, 7, 14)
        row[nm] = {"now28": n28, "prev28": p28, "now7": n7, "prev7": p7, "n": c28}
    # 거래 집중도(매매)
    s12 = sale[sale["dt"] > D - pd.Timedelta(days=365)]; c = s12.groupby("key2").size()
    if len(c) >= 20:
        recent = set(sale.loc[sale["dt"] > D - pd.Timedelta(days=90), "key2"]); top = c.sort_values(ascending=False); k = max(1, int(len(top) * 0.2))
        good = set(c[c >= 12].index); rest = set(c[c < 12].index)
        def cls(S, name):
            n28 = ((sale["dt"] > D - pd.Timedelta(days=28)) & sale["key2"].isin(S)).sum() / 28; p28 = ((sale["dt"] > D - pd.Timedelta(days=56)) & (sale["dt"] <= D - pd.Timedelta(days=28)) & sale["key2"].isin(S)).sum() / 28
            a, ca = rmed(Rs, D, 0, 56, S); return {"complexes": len(S), "share": round(float(c[list(S)].sum()) / float(c.sum()) * 100, 1) if S else None, "d28chg": chg(n28, p28), "px56": a, "n": ca}
        row["focus"] = {"complexes12m": int(len(c)), "activeShare90d": round(len(set(c.index) & recent) / len(c) * 100, 1), "top20Share": round(float(top.iloc[:k].sum()) / float(c.sum()) * 100, 1), "good": cls(good, "good"), "rest": cls(rest, "rest")}
    return row

def build(T):
    out = {}; meta = {}
    Ds = {k: v["dt"].max() for k, v in T.items()}; print("기준일", {k: str(v.date()) for k, v in Ds.items()}, flush=True)
    for typ, sk, rk, label in (("apt", "apt_sale", "apt_rent", "아파트"), ("villa", "villa_sale", "villa_rent", "빌라")):
        S, Rn = T[sk], T[rk]; Ds_, Dr = Ds[sk], Ds[rk]; D = min(Ds_, Dr) if False else Ds_
        rates, rdef = rate_of(Rn, Dr); Rn = Rn.copy(); Rn["eq"] = Rn["dep"] + Rn["mr"] * 12 / Rn["sido"].map(rates).fillna(rdef)
        start = D - pd.Timedelta(days=56)
        Rs = ratios(S, "v", start); Rj = ratios(Rn[Rn["mr"] == 0], "dep", Dr - pd.Timedelta(days=56)); Rw = ratios(Rn, "eq", Dr - pd.Timedelta(days=56))
        sidos = [s for s in CAP] + ([s for s in sorted(set(S["sido"]) - set(CAP))] if typ == "apt" else [])
        groups = [(s, {s}) for s in sidos]
        if typ == "apt": groups.append(("기타지역 전체", set(sidos) - set(CAP)))
        for gname, members in groups:
            ms = lambda df: df[df["sido"].isin(members)]; mr = lambda R: R[R["sido"].isin(members)]
            sale, rent = ms(S), ms(Rn)
            if len(sale) < 50: continue
            row = group_row(sale, rent[rent["mr"] == 0], rent[rent["mr"] > 0], mr(Rs), mr(Rj), mr(Rw), D, members); row["rentAsOf"] = str(Dr.date()); row["rate"] = round(float(np.median([rates.get(s, rdef) for s in members])) * 100, 2)
            out[f"{gname}|{label}"] = row
    return {"generatedAt": datetime.now(timezone.utc).isoformat(), "rows": out, "note": "기준일까지의 하루 평균(기간 제외 없음, 신고 지연은 실측 전). 가격비율=같은 단지·평형 직전 30~365일 중앙 대비 %, 임차료환산=보증금+월세×12÷실측 전환율."}

LOOKUP = os.path.join(HERE, "public", "market-trend-lookup.json")
def dong_key(d):
    t = str(d or "").strip().split(); return t[-1] if t else ""

def build_area(T):
    """카드용: 동(洞)·시군구별 최근 3개월 가격 흐름·거래량 흐름·전세 흐름 + (아파트만) 과거 실측 조회표(test=2025~26)에서 고른 '이후 1~3개월' 기록. 앱은 이 값을 그대로 보여 주기만 함.
    빌라는 같은 방식의 사실 지표만(거래가 드물어 전망 조회표 없음, 수도권만 수집)."""
    from lawd_codes_py import LAWD_CODES
    name2code = {n: c for c, n in LAWD_CODES}
    lk = json.load(open(LOOKUP, encoding="utf-8"))["test"]
    out = {}; asof = None
    for typ, sk, rk, fcon in (("apt", "apt_sale", "apt_rent", True), ("villa", "villa_sale", "villa_rent", False)):
        S, R = T[sk].copy(), T[rk].copy(); D = S["dt"].max(); asof = asof or str(D.date())
        t = D.year * 12 + D.month - 1; fac = D.days_in_month / D.day   # 마지막 달 건수는 수집된 일수로 환산(자료 제외 없음)
        for df in (S, R):
            df["lawd"] = df["region"].map(name2code); df["dk"] = df["lawd"].astype(str) + "|" + df["dong"].map(dong_key); df["mi"] = df["dt"].dt.year * 12 + df["dt"].dt.month - 1
        miss = S["lawd"].isna().mean(); S = S.dropna(subset=["lawd"]); R = R.dropna(subset=["lawd"]); print(typ, "lawd 매핑 실패 비율(매매)", round(float(miss) * 100, 2), "%", flush=True)
        def piv(df, col, agg):
            return df[df["mi"] > t - 12].groupby(["key", "mi"])[col].agg(agg).unstack().reindex(columns=range(t - 11, t + 1))
        def nmed(X):
            import warnings; warnings.simplefilter("ignore"); return np.nanmedian(X, axis=1)
        def levels(df, col):
            M = piv(df, col, "median"); N = piv(df, col, "size").fillna(0); N.iloc[:, -1] = N.iloc[:, -1] * fac
            Mv, Nv = M.values, N.values; cols = list(M.columns); i = {m: cols.index(m) for m in cols}
            s_px = nmed(Mv[:, i[t - 2]:i[t] + 1]) / nmed(Mv[:, i[t - 8]:i[t - 2]]) - 1
            s_px1 = nmed(Mv[:, i[t]:i[t] + 1]) / nmed(Mv[:, i[t - 3]:i[t]]) - 1   # 최근 1개월(마지막 달은 수집된 날까지) ÷ 직전 3개월
            meta = df.drop_duplicates("key").set_index("key").reindex(M.index)[["dk", "lawd"]]
            return pd.DataFrame({"px": s_px, "px1": s_px1, "vn": Nv[:, i[t - 2]:i[t] + 1].sum(1), "vo": Nv[:, i[t - 5]:i[t - 2]].sum(1), "dk": meta["dk"].values, "lawd": meta["lawd"].values}, index=M.index)
        A = levels(S, "v"); Jr = R[R["mr"] == 0]; B = levels(Jr, "dep")
        def day28(df):
            a = df[df["dt"] > D - pd.Timedelta(days=28)].groupby("dk").size(); b = df[(df["dt"] > D - pd.Timedelta(days=56)) & (df["dt"] <= D - pd.Timedelta(days=28))].groupby("dk").size(); return a, b
        # 전세가율(2027-01-02 사용자 지정: 전세 흐름은 전세가율로): 같은 단지·평형 최근 3개월 전세 중앙값 ÷ 같은 단지·평형 최근 3개월 매매 중앙값(둘 다 있는 단지·평형만), 동·시군구 안 중앙값. 변화=직전 6개월 대비 %p
        Ms, Mr = piv(S, "v", "median"), piv(Jr, "dep", "median"); cm = Ms.index.intersection(Mr.index); cols_ = list(Ms.columns); ic = {m: cols_.index(m) for m in cols_}
        sv, rv = Ms.loc[cm].values, Mr.loc[cm].values
        cur_ = nmed(rv[:, ic[t - 2]:ic[t] + 1]) / nmed(sv[:, ic[t - 2]:ic[t] + 1]); prv_ = nmed(rv[:, ic[t - 8]:ic[t - 2]]) / nmed(sv[:, ic[t - 8]:ic[t - 2]])
        RR = pd.DataFrame({"cur": cur_, "prv": prv_, "dk": A.reindex(cm)["dk"].values, "lawd": A.reindex(cm)["lawd"].values}, index=cm)
        RR = RR[(RR["cur"] > 0) & (RR["cur"] < 1.5)].dropna(subset=["cur"])
        # 세대수 대비 거래 회전율(2027-01-02 시험 통과: 같은 달 안 동끼리 순위상관 0.23, 동 가격 흐름을 빼도 0.15, 3기간 모두 양(+)): 최근 3개월 거래 건수(마지막 달은 수집 일수 환산) ÷ K-apt 세대수 연결 단지 세대수 합(300세대 미만 제외), 전국 동·시군구 안 백분위
        TV = {"D": {}, "L": {}}
        if typ == "apt":
            import re
            nmz = lambda x: re.sub(r"[^0-9A-Za-z가-힣]", "", avm.normalize_complex_name(x or "")).replace("아파트", "")
            kp = avm.fetch_all_rows("kapt_complex_info", cols="kapt_code,kapt_name,as3,households", order_col="kapt_code", extra_filter="&households=gt.0"); hmap = {}
            for r_ in kp.itertuples():
                hmap.setdefault((str(r_.as3).strip().split()[-1] if r_.as3 else "", nmz(r_.kapt_name)), set()).add(int(r_.households))
            cx = S.drop_duplicates("key2")[["key2", "dk", "lawd"]].copy()
            def hh_of(k2):
                p_ = k2.split("|"); v_ = hmap.get((p_[1], nmz(p_[2]))) if len(p_) >= 3 else None
                return next(iter(v_)) if v_ and len(v_) == 1 else np.nan
            cx["hh"] = cx["key2"].map(hh_of); cx = cx.dropna(subset=["hh"]); ok2 = set(cx["key2"])
            R3 = S[(S["mi"] > t - 3) & S["key2"].isin(ok2)].copy(); R3["w"] = np.where(R3["mi"] == t, fac, 1.0)
            for lev, col in (("D", "dk"), ("L", "lawd")):
                n3_ = R3.groupby(col)["w"].sum(); hh_ = cx.groupby(col)["hh"].sum(); tt = (n3_ / hh_.where(hh_ >= 300)).dropna(); pc_ = tt.rank(pct=True) * 100
                TV[lev] = {str(k_): (round(float(tt[k_]) * 100, 2), int(round(float(pc_[k_])))) for k_ in tt.index}
            print("회전율 계산 동", len(TV["D"]), "시군구", len(TV["L"]), flush=True)
        sa, sb = day28(S); ja, jb = day28(Jr)
        def fc(lawd, px, vol):
            if not fcon or px is None or vol is None: return None, None
            cls = "수도권" if str(lawd)[:2] in ("11", "28", "41") else "지방"; pb = "하락" if px < -0.01 else ("상승" if px > 0.01 else "보합"); vb = "하락" if vol < -0.3 else ("상승" if vol > 0.3 else "보합")
            g = lambda gd: (lambda c: [c["mean"], c["down2"], c["up2"], c["n"]] if c else None)(lk.get(f"{cls}|{gd}|{pb}|{vb}"))
            return g("활발"), g("보통")
        r = lambda v: None if v is None or pd.isna(v) else round(float(v) * 100, 1)
        for level, col in (("D", "dk"), ("L", "lawd")):
            jr_ = RR.groupby(col)["cur"].agg(["median", "count"]); jd_ = RR.dropna(subset=["prv"]).assign(d=lambda z: z["cur"] - z["prv"]).groupby(col)["d"].median()
            x1 = A.dropna(subset=["px1"]).groupby(col)["px1"].agg(["median", "count"]);
            x = A.dropna(subset=["px"]).groupby(col)["px"].agg(["median", "count"]); v = A.groupby(col)[["vn", "vo"]].sum(); jx = B.dropna(subset=["px"]).groupby(col)["px"].median()
            name = level if typ == "apt" else "V" + level; out[name] = {}
            for k in v.index:
                if k in ("nan", "None") or pd.isna(k): continue
                px = float(x.loc[k, "median"]) if k in x.index and x.loc[k, "count"] >= 3 else None
                vo = float(v.loc[k, "vo"]); vol = float(v.loc[k, "vn"]) / vo - 1 if vo >= 6 else None
                fa, fnn = fc(str(k).split("|")[0], px, vol); n3 = round(float(v.loc[k, "vn"]))
                if n3 < 3 and px is None: continue
                e = {"px": r(px), "vol": r(vol), "n3": n3, "jpx": r(jx.get(k)) if k in jx.index else None, "nk": int(x.loc[k, "count"]) if k in x.index else 0}
                if typ == "apt" and str(k) in TV[level]: e["tv"], e["tp"] = TV[level][str(k)]
                if k in x1.index and x1.loc[k, "count"] >= 3: e["px1"] = r(x1.loc[k, "median"])
                if k in jr_.index and jr_.loc[k, "count"] >= 3: e["jr"] = r(jr_.loc[k, "median"]); e["jrn"] = int(jr_.loc[k, "count"]); e["jrd"] = r(jd_.get(k)) if k in jd_.index else None
                if fcon: e["fa"], e["fn"] = fa, fnn
                if level == "D":
                    a28, b28 = float(sa.get(k, 0)), float(sb.get(k, 0)); e["v28"] = round((a28 / b28 - 1) * 100, 1) if b28 >= 3 else None
                    ja_, jb_ = float(ja.get(k, 0)), float(jb.get(k, 0)); e["jv28"] = round((ja_ / jb_ - 1) * 100, 1) if jb_ >= 3 else None
                out[name][str(k)] = e
    return {"asOf": asof, "ver": 2, "note": "px=최근 3개월 같은 단지·평형(빌라는 같은 번지·평형) 월중앙 ÷ 직전 6개월 월중앙(동 안 중앙값, %), vol=최근 3개월 거래 건수 ÷ 직전 3개월(마지막 달은 수집 일수로 환산), v28=최근 28일 ÷ 직전 28일 건수, jpx·jv28=전세 같은 기준, n3=최근 3개월 건수, nk=가격을 계산한 단지·평형 수, fa/fn=과거 2025~26 같은 조건(활발=연 12건+ 단지·평형/보통) 이후 1~3개월 [평균%, -2%이하 비율, +2%이상 비율, 표본수](아파트만). D·L=아파트 동·시군구, VD·VL=빌라(수도권)", **out}

def save_report(P):   # 주간 리포트(파이프라인 탭)가 읽는 시장 요약 기록에 '동향' 칸을 더함
    rr = requests.get(f"{cyc.SUPABASE_URL}/rest/v1/leader_follower_cache?select=payload&id=eq.signal%7C__market_snapshot__", headers=cyc.HEADERS, timeout=60)
    if not rr.ok: raise SystemExit("시장 요약 기록을 읽지 못해 저장하지 않음(기존 기록을 덮어쓰지 않기 위해)")
    base = (rr.json()[0].get("payload") if rr.json() else None) or {}
    base["trend"] = P; cyc.upsert_rows([{"id": "signal|__market_snapshot__", "payload": cyc.clean_json(base), "fetched_at": datetime.now(timezone.utc).isoformat()}])

if __name__ == "__main__":
    T = load(); P = build(T); A = build_area(T)
    json.dump(P, open("market-trend.json", "w", encoding="utf-8"), ensure_ascii=False); json.dump(A, open("market-trend-area.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("완료", len(P["rows"]), "동", len(A["D"]), "시군구", len(A["L"]))
    if os.environ.get("SAVE_REPORT") == "1": save_report(P); print("주간 리포트 기록에 저장")
