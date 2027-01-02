"""🔎 2차(2027-01-02, 사용자: 1 세대수 대비 거래 회전율·2 신고가 비율×동 가격 흐름·5 KOSIS 인구·세대수 변화 시험). 기준은 1차와 같음(같은 달 안 동끼리 순위상관, 동 가격 흐름 px를 뺀 뒤 잔존).
🔎 수집 자료로 만든 동(洞) 단위 지표 중 '이후 1~3개월 가격'을 맞히는 것 찾기(2027-01-02, 읽기 전용).
아파트 house_trades(직거래·해제 제외)·house_rent 2020-01~ 전국, 키=지역|동|단지|전용㎡ 반올림. 기준월 t마다 동별로 신호(t 시점까지만 사용)와 결과 y(동 안 단지·평형의 이후 t+1~3 월중앙 ÷ 최근 6개월 월중앙 -1의 중앙값)를 만든 뒤,
'같은 달 안에서 동끼리' 순위 상관(Spearman)을 구해 달별 평균(Fama-MacBeth)·양(+)인 달 비율을 기간(2021~22·2023~24·2025~26)·수도권/지방별로 낸다(시장 전체 오르내림 효과 제거).
'동 가격 흐름(px)을 빼고도' 남는 정보인지: 같은 달 안에서 px로 회귀한 잔차와 y의 순위 상관도 낸다."""
import os, json, importlib.util, warnings
import numpy as np, pandas as pd
from scipy.stats import spearmanr
warnings.simplefilter("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("cyc", os.path.join(HERE, "analyze-cycle.py")); cyc = importlib.util.module_from_spec(_s); _s.loader.exec_module(cyc); avm = cyc.avm


def prep(a):
    a["size"] = pd.to_numeric(a["size"], errors="coerce"); a["dd"] = pd.to_numeric(a["deal_date"], errors="coerce"); a = a.dropna(subset=["size", "dd"])
    a["mi"] = ((a["dd"] // 10000 - 2020) * 12 + (a["dd"] // 100 % 100) - 1).astype(int)
    a["key"] = a["region"].astype(str) + "|" + a["dong"].astype(str) + "|" + a["danji"].astype(str) + "|" + a["size"].round(0).astype("Int64").astype(str)
    return a


S = avm.fetch_all_rows("house_trades", cols="region,dong,danji,price,size,deal_date,dealing_type", extra_filter="&deal_date=gte.20200101")
S = S[S["dealing_type"].fillna("") != "직거래"]
if "cdeal_type" in S.columns: S = S[S["cdeal_type"].fillna("").astype(str).str.strip() == ""]
S = prep(S); S["v"] = pd.to_numeric(S["price"], errors="coerce"); S = S[S["v"] > 0]
R = avm.fetch_all_rows("house_rent", cols="region,dong,danji,deposit,monthly_rent,size,deal_date", extra_filter="&deal_date=gte.20200101")
R = prep(R); R["dep"] = pd.to_numeric(R["deposit"], errors="coerce"); R["mr"] = pd.to_numeric(R["monthly_rent"], errors="coerce").fillna(0); R = R[R["dep"] > 0]
print("매매", len(S), "전월세", len(R), flush=True)
NM = int(max(S["mi"].max(), R["mi"].max())) + 1; MAXM = NM - 1
keys = pd.Index(pd.concat([S["key"], R["key"]]).unique()); kmap = pd.Series(np.arange(len(keys)), index=keys)


def grid(df, col, agg):
    g = df.groupby([df["key"].map(kmap).values, df["mi"].values])[col].agg(agg).unstack().reindex(columns=range(NM)).reindex(range(len(keys)))
    return g.values


Ms = grid(S, "v", "median"); Ns = np.nan_to_num(grid(S, "v", "size"))
J = R[R["mr"] == 0]; W = R[R["mr"] > 0]
Mj = grid(J, "dep", "median"); Nj = np.nan_to_num(grid(J, "dep", "size")); Nw = np.nan_to_num(grid(W, "dep", "size")) if len(W) else np.zeros_like(Nj)
meta = pd.concat([S.drop_duplicates("key")[["key", "region", "dong"]], R.drop_duplicates("key")[["key", "region", "dong"]]]).drop_duplicates("key").set_index("key").loc[keys]
dongk = (meta["region"].astype(str) + "|" + meta["dong"].astype(str)).values; dong_id = pd.factorize(dongk)[0]
cap = meta["region"].astype(str).str[:2].isin(["서울", "경기", "인천"]).values


import re, time, requests
sys_path = HERE
from lawd_codes_py import LAWD_CODES
name2code = {n: c for c, n in LAWD_CODES}
meta["lawd"] = meta["region"].map(name2code); key_lawd = meta["lawd"].values
# ── 세대수(K-apt) 연결: 단지(지역|동|단지) 단위, backtest-liquidity-rolling2.py와 같은 이름 정리·연결
def nm(x): return re.sub(r"[^0-9A-Za-z가-힣]", "", avm.normalize_complex_name(x or "")).replace("아파트", "")
kp = avm.fetch_all_rows("kapt_complex_info", cols="kapt_code,kapt_name,as3,households", order_col="kapt_code", extra_filter="&households=gt.0")
hmap = {}
for r in kp.itertuples():
    k_ = (str(r.as3).strip().split()[-1] if r.as3 else "", nm(r.kapt_name)); hmap.setdefault(k_, set()).add(int(r.households))
ck = pd.Series(keys).str.rsplit("|", n=1).str[0].values   # 지역|동|단지
hh_c = {}
for c in pd.unique(ck):
    p = c.split("|"); v = hmap.get((p[1], nm(p[2])))
    if v and len(v) == 1: hh_c[c] = next(iter(v))
matched = np.array([c in hh_c for c in ck]); hh_first = np.zeros(len(keys)); seen = set()
for i, c in enumerate(ck):
    if c in hh_c and c not in seen: hh_first[i] = hh_c[c]; seen.add(c)
print("세대수 연결 단지", len(hh_c), "/", len(set(ck)), flush=True)
# ── KOSIS 시군구 월별 인구·세대수(앱 서버 경유, 공공API는 Actions 직접 호출 불가)
SITE = os.environ.get("SITE_URL", "https://1234auction.vercel.app").rstrip("/")
def kosis(tbl, itm, code):
    for att in range(4):
        try:
            d = requests.get(f"{SITE}/api/data-coverage", params={"mode": "kosisRaw", "tblId": tbl, "orgId": "101", "objL1": code, "itmId": itm, "prdSe": "M", "newEstPrdCnt": "80", "numOfRows": "200"}, timeout=40).json()
            it = d.get("items") or []
            if it: return {x["PRD_DE"]: float(x["DT"]) for x in it if x.get("DT") not in (None, "", "-")}
            if "요청제한" in str(d): time.sleep(1.5 * (att + 1)); continue
            return {}
        except Exception: time.sleep(1.5)
    return {}
codes_used = sorted(set(pd.Series(key_lawd).dropna().astype(str)))
POP, HHK = {}, {}
for n_, c in enumerate(codes_used):
    POP[c] = kosis("DT_1B040A3", "T20", c); HHK[c] = kosis("DT_1B040B3", "T1", c); time.sleep(0.2)
    if n_ % 50 == 0: print("KOSIS", n_, "/", len(codes_used), flush=True)
print("KOSIS 인구 받은 시군구", sum(1 for v in POP.values() if v), "세대수", sum(1 for v in HHK.values() if v), flush=True)
def ser(D, code, mi):   # mi(0=2020-01) 월 값
    y, m = 2020 + mi // 12, mi % 12 + 1; return D.get(code, {}).get(f"{y}{m:02d}")
def nmed(X): return np.nanmedian(X, axis=1)
def nmax(X): return np.nanmax(X, axis=1)


SIG = ["px", "turn3", "turn_chg", "pop3", "pop12", "hh12", "newhigh"]
rows = []
lawd_of_dong = pd.Series(key_lawd).groupby(dong_id).first()
for t in range(24, MAXM - 2):
    w0 = slice(t - 2, t + 1); w1 = slice(t - 8, t - 2)
    sn, so = nmed(Ms[:, w0]), nmed(Ms[:, w1]); base = nmed(Ms[:, t - 5:t + 1]); fut = nmed(Ms[:, t + 1:t + 4])
    y = fut / base - 1; px = sn / so - 1
    cur_m, pri_m = nmax(Ms[:, w0]), nmax(Ms[:, t - 23:t - 2]); nh = np.where(~np.isnan(cur_m) & ~np.isnan(pri_m), (cur_m > pri_m).astype(float), np.nan)
    df = pd.DataFrame({"d": dong_id, "y": y, "px": px, "newhigh": nh, "tn": Ns[:, w0].sum(1) * matched, "to": Ns[:, t - 5:t - 2].sum(1) * matched, "hh": hh_first})
    med = df.groupby("d")[["y", "px", "newhigh"]].median(); cntk = df.dropna(subset=["y", "px"]).groupby("d").size()
    sm = df.groupby("d")[["tn", "to", "hh"]].sum()
    hhs = sm["hh"].where(sm["hh"] >= 300)   # 세대수 300 미만이면 회전율 제외(분모 불안정)
    med["turn3"] = sm["tn"] / hhs; med["turn_chg"] = (sm["tn"] - sm["to"]) / hhs   # 3개월 회전율, 직전 3개월 대비 증감(세대수 대비)
    med["lawd"] = lawd_of_dong
    # KOSIS: t-1월(한 달 지연 가정)까지의 인구·세대수 변화
    def pc(D, lag):
        out = {}
        for c in med["lawd"].dropna().unique():
            c = str(c); a_, b_ = ser(D, c, t - 1), ser(D, c, t - 1 - lag); out[c] = a_ / b_ - 1 if a_ and b_ else np.nan
        return med["lawd"].astype(str).map(out)
    med["pop3"] = pc(POP, 3); med["pop12"] = pc(POP, 12); med["hh12"] = pc(HHK, 12)
    med["n"] = cntk; med["t"] = t; med["cap"] = pd.Series(cap).groupby(dong_id).first()
    med["pt"] = pd.qcut(med["px"].rank(method="first"), 3, labels=False, duplicates="drop") if med["px"].notna().sum() > 60 else np.nan   # 같은 달 안 동 가격 흐름 3분위
    rows.append(med[(med["n"] >= 5) & med["y"].notna() & (med["y"].abs() < 0.3)].reset_index())
P = pd.concat(rows, ignore_index=True); print("동-월 표본", len(P), flush=True)
P["per"] = np.select([P["t"] <= 35, P["t"] <= 59], ["2021~22", "2023~24"], "2025~26")


def fm(sub, sig, resid=False):
    cs = []
    for t, g in sub.groupby("t"):
        g = g.dropna(subset=[sig, "y"] + (["px"] if resid else []))
        if len(g) < 30 or g[sig].nunique() < 3: continue
        x = g[sig].rank().values
        if resid:
            p = g["px"].rank().values; b = np.polyfit(p, x, 1); x = x - np.polyval(b, p)
        c = spearmanr(x, g["y"].rank().values)[0]
        if np.isfinite(c): cs.append(c)
    return (round(float(np.mean(cs)), 3), round(float(np.mean(np.array(cs) > 0)) * 100), len(cs)) if len(cs) >= 6 else None


def spread(sub, sig):   # 같은 달 안에서 상위 1/3 - 하위 1/3 동의 이후 평균 y(%p)
    o = []
    for t, g in sub.groupby("t"):
        g = g.dropna(subset=[sig, "y"])
        if len(g) < 60: continue
        q = g[sig].rank(pct=True, method="first"); o.append(g.loc[q > 2 / 3, "y"].mean() - g.loc[q <= 1 / 3, "y"].mean())
    return round(float(np.nanmean(o)) * 100, 2) if len(o) >= 6 else None


out = {"N": len(P)}
subs = [("전체", P), ("수도권", P[P["cap"] == True]), ("지방", P[P["cap"] != True])] + [(p, P[P["per"] == p]) for p in ("2021~22", "2023~24", "2025~26")]
for sig in SIG:
    out[sig] = {}
    for nm_, sub in subs:
        out[sig][nm_] = {"rho": fm(sub, sig), "px뺀rho": fm(sub, sig, True) if sig != "px" else None, "상하위차%p": spread(sub, sig)}
    print(sig, json.dumps(out[sig], ensure_ascii=False), flush=True)
# 2번: 같은 동 가격 흐름 3분위 안에서 신고가 비율의 설명력(흐름이 같은 동들끼리 비교)
out["newhigh_in_px"] = {}
for k, lab in ((0, "흐름 하위"), (1, "흐름 중간"), (2, "흐름 상위")):
    out["newhigh_in_px"][lab] = {nm_: fm(sub[sub["pt"] == k], "newhigh") for nm_, sub in subs}
print("newhigh_in_px", json.dumps(out["newhigh_in_px"], ensure_ascii=False), flush=True)
out["coverage"] = {"KOSIS 인구 시군구": int(sum(1 for v in POP.values() if v)), "KOSIS 세대수 시군구": int(sum(1 for v in HHK.values() if v)), "회전율 동-월 표본": int(P["turn3"].notna().sum()), "인구 동-월 표본": int(P["pop12"].notna().sum())}
print(out["coverage"], flush=True)
json.dump(out, open("signal-search2.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
