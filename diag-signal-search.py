"""🔎 수집 자료로 만든 동(洞) 단위 지표 중 '이후 1~3개월 가격'을 맞히는 것 찾기(2027-01-02, 읽기 전용).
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


def nmed(X): return np.nanmedian(X, axis=1)
def nmax(X): return np.nanmax(X, axis=1)


SIG = ["px", "px1", "px12", "vol", "jr", "jr_chg", "jpx", "mw_chg", "rvol", "newhigh", "gap_chg"]
rows = []
for t in range(23, MAXM - 2):
    w0 = slice(t - 2, t + 1); w1 = slice(t - 8, t - 2)
    sn, so = nmed(Ms[:, w0]), nmed(Ms[:, w1]); jn, jo = nmed(Mj[:, w0]), nmed(Mj[:, w1]); base = nmed(Ms[:, t - 5:t + 1]); fut = nmed(Ms[:, t + 1:t + 4])
    y = fut / base - 1; px = sn / so - 1; jpx = jn / jo - 1; jrc = jn / sn; jrp = jo / so
    cur_m, pri_m = nmax(Ms[:, w0]), nmax(Ms[:, t - 23:t - 2]); nh = np.where(~np.isnan(cur_m) & ~np.isnan(pri_m), (cur_m > pri_m).astype(float), np.nan)
    px1 = nmed(Ms[:, t:t + 1]) / nmed(Ms[:, t - 3:t]) - 1; px12 = sn / nmed(Ms[:, t - 14:t - 11]) - 1
    gap_c = (sn - jn) / sn; gap_p = (so - jo) / so
    df = pd.DataFrame({"d": dong_id, "y": y, "px": px, "px1": px1, "px12": px12, "jpx": jpx, "jr": jrc, "jr_chg": jrc - jrp, "newhigh": nh, "gap_chg": gap_c - gap_p,
                       "vn": Ns[:, w0].sum(1), "vo": Ns[:, t - 5:t - 2].sum(1), "wn": Nw[:, w0].sum(1), "jn_": Nj[:, w0].sum(1), "wo": Nw[:, w1].sum(1), "jo_": Nj[:, w1].sum(1),
                       "rn": (Nw[:, w0] + Nj[:, w0]).sum(1), "ro": (Nw[:, t - 5:t - 2] + Nj[:, t - 5:t - 2]).sum(1)})
    med = df.groupby("d")[["y", "px", "px1", "px12", "jpx", "jr", "jr_chg", "newhigh", "gap_chg"]].median(); cntk = df.dropna(subset=["y", "px"]).groupby("d").size()
    sm = df.groupby("d")[["vn", "vo", "wn", "jn_", "wo", "jo_", "rn", "ro"]].sum()
    med["vol"] = sm["vn"] / sm["vo"].replace(0, np.nan) - 1; med["rvol"] = sm["rn"] / sm["ro"].replace(0, np.nan) - 1
    med["mw_chg"] = sm["wn"] / (sm["wn"] + sm["jn_"]).replace(0, np.nan) - sm["wo"] / (sm["wo"] + sm["jo_"]).replace(0, np.nan)
    med["n"] = cntk; med["t"] = t; med["cap"] = pd.Series(cap).groupby(dong_id).first()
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
for sig in SIG:
    out[sig] = {}
    for nm, sub in [("전체", P), ("수도권", P[P["cap"] == True]), ("지방", P[P["cap"] != True])] + [(p, P[P["per"] == p]) for p in ("2021~22", "2023~24", "2025~26")]:
        out[sig][nm] = {"rho": fm(sub, sig), "px뺀rho": fm(sub, sig, True) if sig != "px" else None, "상하위차%p": spread(sub, sig)}
    print(sig, json.dumps(out[sig], ensure_ascii=False), flush=True)
json.dump(out, open("signal-search.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
