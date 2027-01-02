"""📊 단기(2~3개월) 동향 신호 검증(2027-01-02, 사용자: 단지별·생활권별 실거래가·거래량 비교로 현재와 2~3개월 뒤를 예상할 수 있다). 읽기 전용 백테스트.
아파트(house_trades, 직거래·해제 제외) 2020-01~ 전국. 키=지역|동|단지|전용㎡ 반올림. 월 중앙가격 M[키,월], 월 건수 N[키,월].
기준월 t에서 알 수 있는 신호(미래 정보 없음):
  s_px   단지 가격 추세 = 중앙(t-2~t 월중앙) ÷ 중앙(t-8~t-3) - 1   (각 창에 거래월 1개 이상)
  s_vol  단지 거래량 변화 = 건수(t-2~t) ÷ 건수(t-5~t-3) - 1
  d_px·d_vol 동(洞) 수준(그 동 키들의 s_px 중앙, 건수합 변화), g_px·g_vol 시군구 수준
결과 y = 중앙(t+1~t+3 월중앙) ÷ 중앙(t-5~t 월중앙) - 1   (기준 = 최근 6개월 단지 수준, t+1~t+3에 거래 1개월 이상인 키만)
구간은 미리 정한 고정 경계(가격 ±1%, 거래량 ±30%)로 나눠 평균·중앙 y와 y<-2%, y>+2% 비율을 기간(2021~22·2023~24·2025~26)별·지역(수도권/지방)별·단지 활발도(연 12건+ vs 나머지)별로 냄."""
import os, json, importlib.util
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("cyc", os.path.join(HERE, "analyze-cycle.py"))
cyc = importlib.util.module_from_spec(_s); _s.loader.exec_module(cyc)
avm = cyc.avm
a = avm.fetch_all_rows("house_trades", cols="region,dong,danji,price,size,deal_date,dealing_type", extra_filter="&deal_date=gte.20200101")
a = a[a["dealing_type"].fillna("") != "직거래"]
if "cdeal_type" in a.columns: a = a[a["cdeal_type"].fillna("").astype(str).str.strip() == ""]
a["size"] = pd.to_numeric(a["size"], errors="coerce"); a["v"] = pd.to_numeric(a["price"], errors="coerce"); a["dd"] = pd.to_numeric(a["deal_date"], errors="coerce")
a = a.dropna(subset=["size", "v", "dd"]); a = a[a["v"] > 0]
a["mi"] = ((a["dd"] // 10000 - 2020) * 12 + (a["dd"] // 100 % 100) - 1).astype(int)
a["key"] = a["region"].astype(str) + "|" + a["dong"].astype(str) + "|" + a["danji"].astype(str) + "|" + a["size"].round(0).astype("Int64").astype(str)
a["dongk"] = a["region"].astype(str) + "|" + a["dong"].astype(str); a["sgk"] = a["region"].astype(str)
print("거래", len(a), "키", a["key"].nunique(), flush=True)
MAXM = int(a["mi"].max()); NM = MAXM + 1
keys = pd.Index(a["key"].unique()); kid = a["key"].map(pd.Series(np.arange(len(keys)), index=keys)).values
M = a.groupby([kid, a["mi"].values])["v"].median().unstack().reindex(columns=range(NM)).reindex(range(len(keys)))
N = a.groupby([kid, a["mi"].values]).size().unstack().reindex(columns=range(NM)).reindex(range(len(keys))).fillna(0)
Mv, Nv = M.values, N.values
meta = a.drop_duplicates("key").set_index("key").loc[keys, ["dongk", "sgk", "region"]]
cap = meta["region"].astype(str).str[:2].isin(["서울", "경기", "인천"]).values
dong_id = pd.factorize(meta["dongk"])[0]; sg_id = pd.factorize(meta["sgk"])[0]
n12 = np.array([0] * len(keys))
def nmed(X): 
    with np.errstate(all="ignore"): import warnings; warnings.simplefilter("ignore"); return np.nanmedian(X, axis=1)
def cnt(X): return np.nansum(X, axis=1)
rows = []
for t in range(11, MAXM - 2):
    px_now, px_old = nmed(Mv[:, t - 2:t + 1]), nmed(Mv[:, t - 8:t - 2]); base = nmed(Mv[:, t - 5:t + 1]); fut = nmed(Mv[:, t + 1:t + 4])
    s_px = px_now / px_old - 1; vn, vo = cnt(Nv[:, t - 2:t + 1]), cnt(Nv[:, t - 5:t - 2]); s_vol = np.where(vo > 0, vn / vo - 1, np.nan)
    y = fut / base - 1; n12k = cnt(Nv[:, max(0, t - 11):t + 1])
    ok = ~np.isnan(s_px) & ~np.isnan(y) & ~np.isnan(base)
    df = pd.DataFrame({"s_px": s_px, "s_vol": s_vol, "y": y, "dong": dong_id, "sg": sg_id, "cap": cap, "good": n12k >= 12, "t": t, "vn": vn, "vo": vo})
    dgrp = df.assign(ok=~np.isnan(s_px)).loc[lambda d: d["ok"]]
    for lev, col in (("d", "dong"), ("g", "sg")):
        df[lev + "_px"] = df[col].map(dgrp.groupby(col)["s_px"].median()); agg = df.groupby(col)[["vn", "vo"]].sum(); df[lev + "_vol"] = df[col].map((agg["vn"] / agg["vo"].replace(0, np.nan) - 1))
    rows.append(df[ok & (np.abs(df["y"].values) < 0.5)])
D = pd.concat(rows, ignore_index=True); print("표본", len(D), flush=True)
D["per"] = np.select([D["t"] <= 35, D["t"] <= 59], ["2021~22", "2023~24"], "2025~26")
def binf(s, lo, hi): return np.where(s.isna(), "없음", np.where(s < lo, "하락", np.where(s > hi, "상승", "보합")))
for c, (lo, hi) in {"s_px": (-0.01, 0.01), "d_px": (-0.01, 0.01), "g_px": (-0.01, 0.01), "s_vol": (-0.3, 0.3), "d_vol": (-0.3, 0.3), "g_vol": (-0.3, 0.3)}.items(): D[c + "_b"] = binf(D[c], lo, hi)
def summ(x): return {"n": int(len(x)), "mean": round(float(x["y"].mean()) * 100, 2), "med": round(float(x["y"].median()) * 100, 2), "down2": round(float((x["y"] < -0.02).mean()) * 100, 1), "up2": round(float((x["y"] > 0.02).mean()) * 100, 1)} if len(x) >= 200 else None
out = {"all": summ(D)}
for sig in ("s_px", "d_px", "g_px", "s_vol", "d_vol", "g_vol"):
    out[sig] = {}
    for b in ("하락", "보합", "상승"):
        sub = D[D[sig + "_b"] == b]; out[sig][b] = {"all": summ(sub), **{p: summ(sub[sub["per"] == p]) for p in ("2021~22", "2023~24", "2025~26")}, "수도권": summ(sub[sub["cap"]]), "지방": summ(sub[~sub["cap"]]), "잘거래": summ(sub[sub["good"]]), "나머지": summ(sub[~sub["good"]])}
# 동 추세 x 단지 추세 조합
out["combo"] = {f"단지{a_}|동{b_}": summ(D[(D["s_px_b"] == a_) & (D["d_px_b"] == b_)]) for a_ in ("하락", "보합", "상승") for b_ in ("하락", "보합", "상승")}
out["combo_vol"] = {f"동가격{a_}|동거래량{b_}": summ(D[(D["d_px_b"] == a_) & (D["d_vol_b"] == b_)]) for a_ in ("하락", "보합", "상승") for b_ in ("하락", "보합", "상승")}
# 상관(연속값, 기간별)
out["corr"] = {p: {c: round(float(x[[c, "y"]].dropna().corr().iloc[0, 1]), 3) for c in ("s_px", "d_px", "g_px", "s_vol", "d_vol", "g_vol")} for p, x in [("all", D)] + [(p, D[D["per"] == p]) for p in ("2021~22", "2023~24", "2025~26")]}
# 카드 표기용 조회표: (수도권/지방) × (단지 활발도) × 동 가격 구간 × 동 거래량 구간 → 이후 1~3개월 단지 수준 변화. 최근(2023~) 기준 + 시간 분할 검증(2021~24로 만든 표가 2025~26에서도 같은 순서인가)
def cell(x): return summ(x)
def lookup(Dx):
    o = {}
    for cp in (True, False):
        for gd in (True, False):
            for pb in ("하락", "보합", "상승"):
                for vb in ("하락", "보합", "상승"):
                    x = Dx[(Dx["cap"] == cp) & (Dx["good"] == gd) & (Dx["d_px_b"] == pb) & (Dx["d_vol_b"] == vb)]; c = cell(x)
                    if c: o[f"{'수도권' if cp else '지방'}|{'활발' if gd else '보통'}|{pb}|{vb}"] = c
    return o
out["lookup_recent"] = lookup(D[D["t"] >= 36]); out["lookup_train"] = lookup(D[D["t"] <= 59]); out["lookup_test"] = lookup(D[D["t"] >= 60])
json.dump(out, open("market-trend-bt.json", "w", encoding="utf-8"), ensure_ascii=False); print("완료")
