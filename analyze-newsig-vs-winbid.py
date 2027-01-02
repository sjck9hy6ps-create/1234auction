"""🧪 새 동(洞) 신호가 '예상 낙찰가 오차(잔차)'를 설명하는가 (2027-01-03, 사용자 지시 "4번 시험해줘").
입력: ROWS_DIR(채점 사례 rows.json: 운영 낙찰가 모델 예측 wbP·실제 act·정보 기준일 cutoff), SITE_URL(낙찰사례 API).
신호(사건의 동, 정보 기준일 cutoff가 속한 달의 '전월'까지 자료만): 동 가격 흐름(px), 최근 1개월 흐름(px1), 전세 가격 흐름(jpx), 세대수 대비 거래 회전율 백분위(tp), 신고가 단지 비율(nh).
잔차 res = ln(실제 낙찰가 ÷ 모델 예측). ① 신호↔잔차 순위상관(전체·수도권·지방·앞뒤 절반) ② 표준 검증 구간(오늘 기준 최근 3·6·9·12개월, 구간 시작 전 사례로만 학습): 신호로 잔차를 선형 보정(ridge)했을 때 보통오차·10% 이내 비율이
   (a) 보정 없음 (b) 잔차 평균만 옮김(편향 보정만) (c) 신호 보정 중 어느 쪽이 나은가. 저장 없음, 앱 계산 그대로."""
import os, re, json, glob, importlib.util, warnings
import numpy as np, pandas as pd, requests
from scipy.stats import spearmanr
warnings.simplefilter("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("avm", os.path.join(HERE, "train-avm.py")); avm = importlib.util.module_from_spec(_s); _s.loader.exec_module(avm)
_s2 = importlib.util.spec_from_file_location("abc", os.path.join(HERE, "analyze-bidcases.py")); abc = importlib.util.module_from_spec(_s2); _s2.loader.exec_module(abc)
OOS = "2025-10-30"; BASEY = 2023


def mi_of(dd): dd = np.asarray(dd, dtype=np.int64); return (dd // 10000 - BASEY) * 12 + (dd // 100 % 100) - 1


def load(tbl, cols):
    a = avm.fetch_all_rows(tbl, cols=cols, extra_filter=f"&deal_date=gte.{BASEY}0101")
    a["dd"] = pd.to_numeric(a["deal_date"], errors="coerce"); a["size"] = pd.to_numeric(a["size"], errors="coerce"); a = a.dropna(subset=["dd", "size"]); a["mi"] = mi_of(a["dd"].values)
    a["rn"] = a["region"].map(abc.region_norm); a["dk"] = a["dong"].map(abc.dong_key); a["dongk"] = a["rn"].astype(str) + "|" + a["dk"].astype(str)
    a["ck"] = a["region"].astype(str) + "|" + a["dong"].astype(str) + "|" + a["danji"].astype(str); a["key"] = a["dongk"] + "|" + a["danji"].astype(str) + "|" + a["size"].round(0).astype("Int64").astype(str); return a


def panel():
    S = load("house_trades", "region,dong,danji,price,size,deal_date,dealing_type,cdeal_type")
    S = S[(S["dealing_type"].fillna("") != "직거래") & (S["cdeal_type"].fillna("").astype(str).str.strip() == "")]; S["v"] = pd.to_numeric(S["price"], errors="coerce"); S = S[S["v"] > 0]
    R = load("house_rent", "region,dong,danji,deposit,monthly_rent,size,deal_date"); R["dep"] = pd.to_numeric(R["deposit"], errors="coerce"); R["mr"] = pd.to_numeric(R["monthly_rent"], errors="coerce").fillna(0); R = R[(R["dep"] > 0) & (R["mr"] == 0)]
    NM = int(max(S["mi"].max(), R["mi"].max())) + 1; print("매매", len(S), "전세", len(R), "월수", NM, flush=True)
    keys = pd.Index(pd.concat([S["key"], R["key"]]).unique()); km = pd.Series(np.arange(len(keys)), index=keys)

    def grid(df, col, agg):
        return df.groupby([df["key"].map(km).values, df["mi"].values])[col].agg(agg).unstack().reindex(columns=range(NM)).reindex(range(len(keys))).values
    Ms = grid(S, "v", "median"); Ns = np.nan_to_num(grid(S, "v", "size")); Mj = grid(R, "dep", "median")
    meta = pd.concat([S.drop_duplicates("key")[["key", "dongk", "ck"]], R.drop_duplicates("key")[["key", "dongk", "ck"]]]).drop_duplicates("key").set_index("key").loc[keys]
    dong_id, dong_names = pd.factorize(meta["dongk"].values)
    def nm(x): return re.sub(r"[^0-9A-Za-z가-힣]", "", avm.normalize_complex_name(x or "")).replace("아파트", "")
    kp = avm.fetch_all_rows("kapt_complex_info", cols="kapt_code,kapt_name,as3,households", order_col="kapt_code", extra_filter="&households=gt.0"); hmap = {}
    for r in kp.itertuples(): hmap.setdefault((str(r.as3).strip().split()[-1] if r.as3 else "", nm(r.kapt_name)), set()).add(int(r.households))
    ck = meta["ck"].values; hh_c = {}
    for c in pd.unique(ck):
        p = c.split("|"); v = hmap.get((p[1], nm(p[2]))) if len(p) >= 3 else None
        if v and len(v) == 1: hh_c[c] = next(iter(v))
    matched = np.array([c in hh_c for c in ck]); hh_first = np.zeros(len(keys)); seen = set()
    for i, c in enumerate(ck):
        if c in hh_c and c not in seen: hh_first[i] = hh_c[c]; seen.add(c)
    print("세대수 연결 단지", len(hh_c), flush=True)
    nmed = lambda X: np.nanmedian(X, axis=1); nmax = lambda X: np.nanmax(X, axis=1)
    PAN = {}
    for t in range(24, NM):
        w0 = slice(t - 2, t + 1); w1 = slice(t - 8, t - 2)
        sn, so = nmed(Ms[:, w0]), nmed(Ms[:, w1]); px = sn / so - 1; px1 = nmed(Ms[:, t:t + 1]) / nmed(Ms[:, t - 3:t]) - 1; jpx = nmed(Mj[:, w0]) / nmed(Mj[:, w1]) - 1
        cm, pm = nmax(Ms[:, w0]), nmax(Ms[:, t - 23:t - 2]); nh = np.where(~np.isnan(cm) & ~np.isnan(pm), (cm > pm).astype(float), np.nan)
        df = pd.DataFrame({"d": dong_id, "px": px, "px1": px1, "jpx": jpx, "nh": nh, "tn": Ns[:, w0].sum(1) * matched, "hh": hh_first})
        med = df.groupby("d")[["px", "px1", "jpx", "nh"]].median(); sm = df.groupby("d")[["tn", "hh"]].sum()
        tt = (sm["tn"] / sm["hh"].where(sm["hh"] >= 300)); med["tp"] = tt.rank(pct=True) * 100; med.index = dong_names[med.index.values]; PAN[t] = med
    return PAN


def main():
    PAN = panel(); tmax = max(PAN)
    json.dump({"base": BASEY, "t": {str(t): {k: [None if not np.isfinite(v) else round(float(v), 5) for v in row] for k, row in zip(P.index, P[["px", "px1", "jpx", "tp", "nh"]].values)} for t, P in PAN.items() if t >= tmax - 16}}, open("newsig-panel.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))   # 로컬 채점 사례와 붙여 보려고 동·월 신호표 저장(저장소 밖 산출물)
    cases = {c["id"]: c for c in requests.get(os.environ.get("SITE_URL", "https://1234auction.vercel.app") + "/api/auction?kind=bidCases", timeout=180).json() if isinstance(c, dict) and c.get("id")}
    rows = []
    for f in glob.glob(os.path.join(os.environ.get("ROWS_DIR", "."), "**", "rows.json"), recursive=True): rows += json.load(open(f))
    out = []
    for r in rows:
        if r.get("err") or r["saleDate"] < OOS or not r.get("wbP") or not r.get("act") or r["act"] <= 0: continue
        c = cases.get(r["id"])
        if not c: continue
        cd = int(str(r["cutoff"]).replace("-", "")); t = int(mi_of([cd])[0]) - 1   # 정보 기준일이 속한 달의 전월까지
        dk = abc.region_norm(c.get("addrJibun")) + "|" + abc.dong_key(c.get("dong"))
        P = PAN.get(t); x = {"id": r["id"], "sale": r["saleDate"], "res": float(np.log(r["act"] / r["wbP"])), "cap": str(r["lawd"])[:2] in ("11", "28", "41")}
        if P is not None and dk in P.index:
            for s in ("px", "px1", "jpx", "nh", "tp"): x[s] = float(P.loc[dk, s]) if pd.notna(P.loc[dk, s]) else np.nan
        out.append(x)
    O = pd.DataFrame(out); O = O[O["res"].abs() < 0.6].sort_values("sale").reset_index(drop=True); SIG = ["px", "px1", "jpx", "tp", "nh"]
    for s in SIG:
        if s not in O.columns: O[s] = np.nan
    print(f"사례 {len(O):,}건, 신호 연결", {s: int(O[s].notna().sum()) for s in SIG}, flush=True)
    res = {"n": int(len(O)), "연결": {s: int(O[s].notna().sum()) for s in SIG}, "상관": {}, "보정": {}}
    half = len(O) // 2
    for s in SIG:
        d = {}
        for nm_, sub in (("전체", O), ("수도권", O[O["cap"]]), ("지방", O[~O["cap"]]), ("앞 절반", O.iloc[:half]), ("뒤 절반", O.iloc[half:])):
            S = sub[[s, "res"]].dropna()
            d[nm_] = {"n": int(len(S)), "rho": round(float(spearmanr(S[s], S["res"])[0]), 3)} if len(S) > 100 else None
        res["상관"][s] = d; print(s, json.dumps(d, ensure_ascii=False), flush=True)
    last = pd.to_datetime(O["sale"].max()); D = O.copy(); D["d"] = pd.to_datetime(D["sale"])
    for H in (3, 6, 9, 12):
        cut = last - pd.DateOffset(months=H); tr = D[D["d"] < cut]; te = D[D["d"] >= cut]; o = {"학습": int(len(tr)), "시험": int(len(te))}
        def rec(e): return {"보통오차%": round(float(np.median(np.abs(np.expm1(e)))) * 100, 3), "10%이내%": round(float((np.abs(np.expm1(e)) <= 0.10).mean()) * 100, 1), "쏠림%": round(float(np.median(np.expm1(e))) * 100, 2)}
        o["보정 없음"] = rec(te["res"].values); o["편향만 보정"] = rec(te["res"].values - tr["res"].median())
        for nm_, cols in (("신호 전부", SIG), ("px1+tp", ["px1", "tp"]), ("px1", ["px1"]), ("tp", ["tp"]), ("jpx", ["jpx"]), ("nh", ["nh"]), ("px", ["px"])):
            X = []
            for df_ in (tr, te):
                m = []
                for s in cols:
                    v = df_[s].values.astype(float); mu, sd = np.nanmean(tr[s].values), np.nanstd(tr[s].values) + 1e-9; z = np.where(np.isfinite(v), (v - mu) / sd, 0.0); m += [np.clip(z, -3, 3), np.isfinite(v).astype(float)]
                X.append(np.c_[m].T)
            A, B = X; lam = 50.0; y = tr["res"].values; ym = y.mean()
            w = np.linalg.solve(A.T @ A + lam * np.eye(A.shape[1]), A.T @ (y - ym)); o[nm_] = rec(te["res"].values - (B @ w + ym))
        res["보정"][f"최근 {H}개월"] = o; print(H, json.dumps(o, ensure_ascii=False), flush=True)
    json.dump(res, open("newsig-vs-winbid.json", "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
