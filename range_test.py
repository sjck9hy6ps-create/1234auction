"""
예상 낙찰가 상한·하한(오차 범위) 방식 비교 시험 (2026-12-06, 사용자 요청) - 저장 없음
목표: 실제 낙찰가가 범위 안에 거의 항상 들어오고(적중 80·90·95%), 범위는 물건마다 정보에 맞게 달라야 함.
방식 (모두 '그 시점 이전 자료로만' 학습·보정, 분기마다 앞으로 굴려 가며 전수 채점):
  M0  현재 방식: 유찰 횟수 3군 고정 오차표(보정 구간 오차의 분위수)
  M0b 전체 고정 한 줄: 모든 물건 같은 폭(정보 없음 기준선)
  M2  물건별 GBM 분위수(그대로)
  M3  물건별 GBM 분위수 + 보정(과거 6개월에서 못 맞춘 만큼 넓힘, CQR)
  M4  물건별 오차 크기 예측으로 과거 오차를 나눠 표준화 → 분위수 × 그 물건 크기
지표: 적중%(목표), 폭(중앙값 %), 구간 점수(낮을수록 좋음), 집단별 적중(최악 집단), 분기별 최악 적중, 폭-실제오차 상관(변별력)
"""
import json, os
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

LEVELS = (0.80, 0.90, 0.95)
METHODS = ("M0 현재(유찰별 표)", "M0b 전체 한 줄", "M2 물건별 GBM", "M3 GBM+보정", "M4 오차크기 표준화", "M5 GBM+집단별 보정", "M6 GBM+집단별+최근가중")


def _hgb(loss, q=None, it=150):
    kw = dict(loss=loss, max_iter=it, learning_rate=0.06, max_leaf_nodes=15, min_samples_leaf=40, l2_regularization=1.0, random_state=0)
    if q is not None: kw["quantile"] = q
    return HistGradientBoostingRegressor(**kw)


def _wq(v, w, k):
    o = np.argsort(v); v = np.asarray(v)[o]; w = np.asarray(w)[o]; c = np.cumsum(w); t = min(1.0, k) * c[-1]
    return float(v[min(len(v) - 1, int(np.searchsorted(c, t, "left")))])


def _spearman(a, b):
    a = pd.Series(a).rank().values; b = pd.Series(b).rank().values
    if len(a) < 10 or np.std(a) == 0 or np.std(b) == 0: return None
    return float(np.corrcoef(a, b)[0, 1])


def run(name, D, y, F, fit, pred, groups, g3, min_tr=1000, min_cal=100, min_te=20, start=20210101):
    """D: sale(int yyyymmdd) 열이 있는 DataFrame(0..n-1 인덱스), y: log(낙찰가/예상), F: 숫자 요인 표, fit(idx)->모델, pred(모델, idx)->중심 로그비,
    groups: {집단이름: 라벨 배열}, g3: 유찰 3군 라벨 배열(현재 방식 재현용)"""
    sale = D["sale"].values.astype(int); y = np.asarray(y, float); n = len(D)
    d = pd.to_datetime(pd.Series(sale).astype(str), format="%Y%m%d")
    qid = (d.dt.year * 10 + (d.dt.month - 1) // 3 + 1).values
    qs = sorted(set(qid[sale >= start]))
    rows = []; used = []
    for q in qs:
        qst = int(pd.Timestamp(year=q // 10, month=((q % 10) - 1) * 3 + 1, day=1).strftime("%Y%m%d"))
        c0 = int((pd.Timestamp(str(qst)) - pd.DateOffset(months=6)).strftime("%Y%m%d"))
        tr = np.where(sale < c0)[0]; cal = np.where((sale >= c0) & (sale < qst))[0]; te = np.where(qid == q)[0]
        if len(tr) < min_tr or len(cal) < min_cal or len(te) < min_te: continue
        m = fit(tr); pc = np.full(n, np.nan); pc[cal] = pred(m, cal); pc[te] = pred(m, te)
        rc, rt = y[cal] - pc[cal], y[te] - pc[te]
        # M4: 물건별 오차 크기 모델
        ptr = pred(m, tr); ga = _hgb("absolute_error").fit(F.iloc[tr], np.abs(y[tr] - ptr))
        sc = np.clip(ga.predict(F.iloc[cal]), 0.01, None); st = np.clip(ga.predict(F.iloc[te]), 0.01, None); z = rc / sc
        g3c, g3t = np.asarray(g3)[cal], np.asarray(g3)[te]
        for L in LEVELS:
            a = 1 - L; qlo, qhi = a / 2, 1 - a / 2
            out = {}
            # M0b
            lo0, hi0 = np.quantile(rc, qlo), np.quantile(rc, qhi)
            out[METHODS[1]] = (pc[te] + lo0, pc[te] + hi0)
            # M0
            lo = np.zeros(len(te)); hi = np.zeros(len(te))
            for gv in set(g3t):
                mk = g3c == gv
                l_, h_ = (np.quantile(rc[mk], qlo), np.quantile(rc[mk], qhi)) if mk.sum() >= 30 else (lo0, hi0)
                lo[g3t == gv] = l_; hi[g3t == gv] = h_
            out[METHODS[0]] = (pc[te] + lo, pc[te] + hi)
            # M2, M3
            gl = _hgb("quantile", qlo).fit(F.iloc[tr], y[tr]); gh = _hgb("quantile", qhi).fit(F.iloc[tr], y[tr])
            cl, ch = gl.predict(F.iloc[cal]), gh.predict(F.iloc[cal]); tl, th = gl.predict(F.iloc[te]), gh.predict(F.iloc[te])
            cl, ch = np.minimum(cl, ch), np.maximum(cl, ch); tl, th = np.minimum(tl, th), np.maximum(tl, th)
            out[METHODS[2]] = (tl, th)
            s = np.maximum(cl - y[cal], y[cal] - ch); k = min(1.0, np.ceil((len(s) + 1) * L) / len(s)); Qa = float(np.quantile(s, k))
            out[METHODS[3]] = (tl - Qa, th + Qa)
            # M5 집단별(유찰군) 보정 - 표본 적은 집단은 전체 보정과 섞음 / M6 + 최근 사례 가중(3개월마다 반감)
            agem = (pd.Timestamp(str(qst)) - pd.to_datetime(pd.Series(sale[cal]).astype(str), format="%Y%m%d")).dt.days.values / 30.4; wr = 0.5 ** (agem / 3.0)
            for mi, wts in ((5, np.ones(len(s))), (6, wr)):
                Qall = _wq(s, wts, k); Qg = {}
                for gv in set(g3c):
                    mk = g3c == gv; ng = int(mk.sum())
                    Qg[gv] = (ng * _wq(s[mk], wts[mk], k) + 30 * Qall) / (ng + 30) if ng >= 5 else Qall
                Qt = np.array([Qg.get(gv, Qall) for gv in g3t])
                out[METHODS[mi]] = (tl - Qt, th + Qt)
            # M4
            out[METHODS[4]] = (pc[te] + st * np.quantile(z, qlo), pc[te] + st * np.quantile(z, qhi))
            for mn, (lw, up) in out.items():
                yt = y[te]; hit = (yt >= lw) & (yt <= up); w = up - lw
                isc = w + (2 / a) * np.maximum(lw - yt, 0) + (2 / a) * np.maximum(yt - up, 0)
                dfq = pd.DataFrame({"q": q, "m": mn, "L": L, "hit": hit.astype(float), "w": w, "is": isc, "ae": np.abs(rt), "sale": sale[te], "i": te})
                rows.append(dfq)
        used.append((q, len(tr), len(cal), len(te)))
        print(f"  [{name}] 분기 {q}: 학습 {len(tr):,} 보정 {len(cal):,} 채점 {len(te):,}", flush=True)
    if not rows: print("  채점할 분기가 없음"); return None
    S = pd.concat(rows, ignore_index=True)
    last = pd.Timestamp(str(int(S["sale"].max())))
    res = {"이름": name, "사례 수(채점)": int(len(S) // (len(LEVELS) * len(METHODS))), "기간": [int(S["sale"].min()), int(S["sale"].max())], "분기": [int(u[0]) for u in used], "결과": {}}
    for L in LEVELS:
        SL = S[S["L"] == L]; blk = {}
        for mn in METHODS:
            G = SL[SL["m"] == mn]
            if not len(G): continue
            r = {"n": int(len(G)), "적중%": round(float(G["hit"].mean()) * 100, 1), "폭 중앙%": round(float(np.median(np.exp(G["w"]) - 1)) * 100, 1),
                 "구간점수": round(float(G["is"].mean()), 4), "폭-오차 상관": (None if _spearman(G["w"], G["ae"]) is None else round(_spearman(G["w"], G["ae"]), 3))}
            qh = G.groupby("q")["hit"].agg(["mean", "count"]); qh = qh[qh["count"] >= 30]
            if len(qh): r["분기 최악 적중%"] = round(float(qh["mean"].min()) * 100, 1); r["분기 적중 범위%"] = [round(float(qh["mean"].min()) * 100, 1), round(float(qh["mean"].max()) * 100, 1)]
            gh = {}
            for gn, lab in groups.items():
                lab = np.asarray(lab, dtype=object)[G["i"].values]; tmp = pd.DataFrame({"g": lab, "h": G["hit"].values}).groupby("g")["h"].agg(["mean", "count"])
                for k, v in tmp.iterrows():
                    if v["count"] >= 100: gh[f"{gn}={k}"] = [int(v["count"]), round(float(v["mean"]) * 100, 1)]
            if gh:
                worst = min(gh.items(), key=lambda kv: kv[1][1]); r["최악 집단"] = {worst[0]: worst[1]}
                r["집단 적중 범위%"] = [min(v[1] for v in gh.values()), max(v[1] for v in gh.values())]
            r["집단별 적중%"] = gh
            wins = {}
            for mo in (3, 6, 9, 12):
                since = int((last - pd.DateOffset(months=mo)).strftime("%Y%m%d")); GG = G[G["sale"] >= since]
                if len(GG) >= 50: wins[f"최근{mo}개월"] = [int(len(GG)), round(float(GG["hit"].mean()) * 100, 1), round(float(np.median(np.exp(GG["w"]) - 1)) * 100, 1)]
            r["최근 구간 [n, 적중%, 폭%]"] = wins
            blk[mn] = r
        res["결과"][f"{int(L * 100)}%"] = blk
        print(f"\n  ===== [{name}] 목표 적중 {int(L * 100)}% =====")
        for mn, r in blk.items():
            print(f"  {mn}: 적중 {r['적중%']}% · 폭 중앙 {r['폭 중앙%']}% · 점수 {r['구간점수']} · 변별 {r['폭-오차 상관']} · 분기 최악 {r.get('분기 최악 적중%')} · 집단 범위 {r.get('집단 적중 범위%')} · 최악 {r.get('최악 집단')}")
    print("📋 RANGE_JSON " + json.dumps(res, ensure_ascii=False, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(f"### 낙찰가 범위 방식 비교 - {name}\n```json\n" + json.dumps(res, ensure_ascii=False, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))[:900000] + "\n```\n")
    return res


def lbrange_test(name, D, y, lmin, fit, pred, edges_list=((-0.35, -0.2, -0.1, 0.0), (-0.5, -0.3, -0.15, -0.05, 0.05)), min_tr=600, start=20220701, level=0.90, min_group=40, shrink=60):
    """물건별 범위 시험(2026-12-06): 최저가÷예상매도가(lmin=log) 구간별 잔차 분포로 범위를 만들면 적중이 목표(90%)에 맞고 폭이 줄어드나.
    잔차는 '그 시기 이전 자료로 학습한 모델'의 앞으로 굴린 예측 오차(분기마다)만 사용. 범위는 그 시기 이전 잔차로만 만들고 이후 분기에서 채점."""
    sale = D["sale"].values.astype(int); y = np.asarray(y, float); n = len(D); lmin = np.asarray(lmin, float)
    d = pd.to_datetime(pd.Series(sale).astype(str), format="%Y%m%d")
    qid = (d.dt.year * 10 + (d.dt.month - 1) // 3 + 1).values
    qs = sorted(set(qid[sale >= start])); res = np.full(n, np.nan)
    for q in qs:
        qst = int(pd.Timestamp(year=q // 10, month=((q % 10) - 1) * 3 + 1, day=1).strftime("%Y%m%d"))
        c0 = int((pd.Timestamp(str(qst)) - pd.DateOffset(months=6)).strftime("%Y%m%d"))
        tr = np.where(sale < c0)[0]; te = np.where(qid == q)[0]
        if len(tr) < min_tr or len(te) < 20: continue
        m = fit(tr); res[te] = y[te] - pred(m, te)
    ok = ~np.isnan(res); a = 1 - level; qlo, qhi = a / 2, 1 - a / 2
    qs2 = [q for q in qs if (qid[ok] == q).sum() >= 30]
    rows = []
    for q in qs2[2:]:
        qst = int(pd.Timestamp(year=q // 10, month=((q % 10) - 1) * 3 + 1, day=1).strftime("%Y%m%d"))
        past = ok & (sale < qst); te = np.where(ok & (qid == q))[0]
        if past.sum() < 150: continue
        rp = res[past]; g_lo, g_hi = np.quantile(rp, qlo), np.quantile(rp, qhi)
        out = {"M0 전체 한 줄": (np.full(len(te), g_lo), np.full(len(te), g_hi))}
        for ei, edges in enumerate(edges_list):
            gp = np.searchsorted(edges, lmin[past]); gt = np.searchsorted(edges, lmin[te]); lo = np.zeros(len(te)); hi = np.zeros(len(te))
            for g in set(gt):
                mk = gp == g; ng = int(mk.sum()); w = ng / (ng + shrink)
                l_, h_ = (np.quantile(rp[mk], qlo), np.quantile(rp[mk], qhi)) if ng >= 10 else (g_lo, g_hi)
                lo[gt == g] = w * l_ + (1 - w) * g_lo; hi[gt == g] = w * h_ + (1 - w) * g_hi
            out[f"M{ei + 1} 최저가비율 {len(edges) + 1}구간"] = (lo, hi)
        for mn, (lo, hi) in out.items():
            yt = res[te]; rows.append(pd.DataFrame({"q": q, "m": mn, "hit": ((yt >= lo) & (yt <= hi)).astype(float), "w": hi - lo, "lmin": lmin[te]}))
    if not rows: print("  채점할 분기가 없음"); return None
    S = pd.concat(rows, ignore_index=True); R = {"이름": name, "목표": level, "분기": [int(x) for x in qs2[2:]], "결과": {}}
    for mn, G in S.groupby("m"):
        qh = G.groupby("q")["hit"].agg(["mean", "count"]); qh = qh[qh["count"] >= 30]
        lg = G.assign(b=np.searchsorted((-0.35, -0.15, 0.0), G["lmin"])).groupby("b")["hit"].agg(["mean", "count"])
        R["결과"][mn] = {"n": int(len(G)), "적중%": round(float(G["hit"].mean()) * 100, 1), "폭 중앙%": round(float(np.median(np.exp(G["w"]) - 1)) * 100, 1),
                       "분기 적중 범위%": [round(float(qh["mean"].min()) * 100, 1), round(float(qh["mean"].max()) * 100, 1)] if len(qh) else None,
                       "최저가비율별 적중%": {int(k): [int(v["count"]), round(float(v["mean"]) * 100, 1)] for k, v in lg.iterrows() if v["count"] >= 30}}
        print(f"  {mn}: 적중 {R['결과'][mn]['적중%']}% 폭 {R['결과'][mn]['폭 중앙%']}% 분기범위 {R['결과'][mn]['분기 적중 범위%']} 비율별 {R['결과'][mn]['최저가비율별 적중%']}")
    print("📋 LBRANGE_JSON " + json.dumps(R, ensure_ascii=False))
    if os.environ.get("GITHUB_STEP_SUMMARY"): open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(f"### 최저가비율별 범위 시험 - {name}\n```json\n" + json.dumps(R, ensure_ascii=False, indent=1) + "\n```\n")
    return R


def qr_range_test(name, D, y, F, fit, pred, min_tr=1000, start=20210101, level=0.90, first_hist=300):
    """상수 없는 물건별 범위 시험(2026-12-06, 사용자: 결과에 맞춘 상수·기준 금지): 분기마다 앞으로 굴린 예측 오차(그 시기 이전 자료로 학습)를 모으고,
    범위는 '그 분기 이전의 오차'로만 만든다 - ①전체 한 줄 ②분위수 회귀(5·95%)를 최저가비율 / +유찰 / +시세·평형·연식 으로. 구간 수·섞는 비율 같은 손잡이 없음."""
    from sklearn.linear_model import QuantileRegressor
    sale = D["sale"].values.astype(int); y = np.asarray(y, float); n = len(D)
    d = pd.to_datetime(pd.Series(sale).astype(str), format="%Y%m%d")
    qid = (d.dt.year * 10 + (d.dt.month - 1) // 3 + 1).values
    qs = sorted(set(qid[sale >= start])); res = np.full(n, np.nan)
    for q in qs:
        qst = int(pd.Timestamp(year=q // 10, month=((q % 10) - 1) * 3 + 1, day=1).strftime("%Y%m%d"))
        c0 = int((pd.Timestamp(str(qst)) - pd.DateOffset(months=6)).strftime("%Y%m%d"))
        tr = np.where(sale < c0)[0]; te = np.where(qid == q)[0]
        if len(tr) < min_tr or len(te) < 20: continue
        m = fit(tr); res[te] = y[te] - pred(m, te); print(f"  [{name}] 분기 {q}: 학습 {len(tr):,} 채점 {len(te):,}", flush=True)
    a = 1 - level; rows = []
    METH = (("QR 최저가비율", ["lmin"]), ("QR 최저가비율+유찰", ["lmin", "fails"]), ("QR 최저가비율+유찰+시세·평형·연식", ["lmin", "fails", "lest", "area", "age"]))
    for q in [q for q in qs if (qid[~np.isnan(res)] == q).sum() >= 30]:
        qst = int(pd.Timestamp(year=q // 10, month=((q % 10) - 1) * 3 + 1, day=1).strftime("%Y%m%d"))
        tr = np.where(~np.isnan(res) & (sale < qst))[0]; te = np.where(~np.isnan(res) & (qid == q))[0]
        if len(tr) < first_hist: continue
        M = {"G 전체 한 줄": (np.full(len(te), np.quantile(res[tr], a / 2)), np.full(len(te), np.quantile(res[tr], 1 - a / 2)))}
        for nm, cols in METH:
            Xt = F.iloc[tr][cols]; Xe = F.iloc[te][cols]; med = Xt.median(); Xt = Xt.fillna(med).values; Xe = Xe.fillna(med).values; mu = Xt.mean(0); sd = Xt.std(0) + 1e-9
            lo = QuantileRegressor(quantile=a / 2, alpha=0.0, solver="highs").fit((Xt - mu) / sd, res[tr]).predict((Xe - mu) / sd)
            hi = QuantileRegressor(quantile=1 - a / 2, alpha=0.0, solver="highs").fit((Xt - mu) / sd, res[tr]).predict((Xe - mu) / sd)
            M[nm] = (np.minimum(lo, hi), np.maximum(lo, hi))
        for mn, (lo, hi) in M.items():
            yt = res[te]; rows.append(pd.DataFrame({"q": q, "m": mn, "hit": ((yt >= lo) & (yt <= hi)).astype(float), "w": hi - lo, "is": (hi - lo) + (2 / a) * (np.maximum(lo - yt, 0) + np.maximum(yt - hi, 0)), "lmin": F["lmin"].values[te]}))
    if not rows: print("  채점할 분기가 없음"); return None
    S = pd.concat(rows, ignore_index=True); R = {"이름": name, "목표": level, "결과": {}}
    for mn, G in S.groupby("m"):
        qh = G.groupby("q")["hit"].agg(["mean", "count"]); qh = qh[qh["count"] >= 30]
        lg = G.assign(b=pd.qcut(G["lmin"], 4, labels=False, duplicates="drop")).groupby("b")["hit"].mean()
        R["결과"][mn] = {"n": int(len(G)), "적중%": round(float(G["hit"].mean()) * 100, 1), "폭 중앙%": round(float(np.median(np.exp(G["w"]) - 1)) * 100, 1), "구간점수": round(float(G["is"].mean()), 4),
                       "분기 적중 범위%": [round(float(qh["mean"].min()) * 100, 1), round(float(qh["mean"].max()) * 100, 1)] if len(qh) else None, "최저가비율 4분위별 적중%": [round(float(v) * 100, 1) for v in lg.values]}
        print(f"  {mn}: " + json.dumps(R["결과"][mn], ensure_ascii=False))
    print("📋 QRRANGE_JSON " + json.dumps(R, ensure_ascii=False, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    if os.environ.get("GITHUB_STEP_SUMMARY"): open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(f"### 상수 없는 물건별 범위 시험 - {name}\n```json\n" + json.dumps(R, ensure_ascii=False, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)) + "\n```\n")
    return R
