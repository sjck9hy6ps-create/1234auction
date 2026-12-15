"""🧮 빌라 낙찰가 종합 보정 모델 (2026-12-15) - 안전장치를 넣어 새로 만든 물건별 보정(public/villa-wb-adj.json 의 후속)

하는 일: 기본 낙찰가 모델(요인 가산식)이 낸 '로그 예상 낙찰가'에 더할 물건별 보정량 d = log(실제 낙찰가 ÷ 예상) 을 작은 나무 모델로 맞춘다.
앱은 이 파일의 나무를 그대로 따라가 값을 더한다(villaWbAdjOf).

안전장치(점검 2026-12-15):
 ① 시세는 사례 입찰 30일 전 기준(as-of)·학습 거래 cutoff 이전 모델로 계산한 값만 쓴다(compute-villa-stack.py 의 CASE_CUTOFF 경로).
 ② 입력 정의는 앱과 같게: 유찰 횟수 = 법원 저감 단계(fails_stage), 기본 모델 예측은 지역 자동 보정(corr) 앞의 값.
 ③ 오늘 기준 최근 3·6·9·12개월 4구간: 각 구간 직전까지의 사례로만 학습하고 그 구간을 채점. 시험 구간에 나온 건물은 학습에서 뺀다(같은 건물 연속 경매 누수 방지).
 ④ 채택 기준(전부 충족): 12개월 구간에서 '보정 없음'보다 오차 중앙값이 줄고 95% 신뢰구간이 0을 안 걸침 / 나머지 구간 점추정 개선 / 각 구간 쏠림 절댓값이 안 커짐 /
    표본 100건 이상 하위 구분(서울·인천경기, 유찰 0·1+)에서 악화가 표준오차 2배를 넘지 않음. 하나라도 어긋나면 채택하지 않음(지금 모델 유지).
 ⑤ 낙찰 확률 분포(resQ)는 학습에 안 쓴 구간(시간 순 확장 창)의 잔차로만 만든다.
 ⑥ 내보낸 파일은 점검(유한값·크기·파이썬 흉내와 sklearn 예측 일치·보정량 범위)을 통과해야 후보로 남는다. 보정량은 학습 잔차 범위(clip)로 앱에서도 한 번 더 막는다.
 ⑦ 로그·산출물에는 합계·분위수만 남긴다(사건번호·주소 없음).
저장·수정은 하지 않는다(후보 파일과 보고서만 만든다) - 교체는 워크플로의 별도 단계가 승인 입력(apply)이 있을 때만 한다."""
import json, math, os
from datetime import datetime, timezone
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

FEATS = ["fails", "lnMbEst", "lnWbEst", "lnEst", "q10Est", "area", "by", "floor", "sido", "month"]   # 앱 villaWinbid 의 X 순서와 같음(바꾸면 앱도 같이)
ARMS = {
    "깊은 나무(200그루·깊이5)": dict(max_iter=200, learning_rate=0.05, max_depth=5, min_samples_leaf=40, l2_regularization=1.0),
    "얕은 나무(150그루·깊이2)": dict(max_iter=150, learning_rate=0.05, max_depth=2, min_samples_leaf=80, l2_regularization=1.0),
}
MAX_BYTES = 1_500_000
MIN_CASES = 3000


def _q10(F, cols, mq, calib, pb_edges, pb_labels):
    """종합 시세의 하위 10% 값(as-of): compute-villa-stack.py export_cases 와 같은 계산"""
    Fx = F
    lg = mq[0.1].predict(Fx[cols])
    if calib:
        stk = (Fx["lvl"].astype(str) + "|" + pd.cut(Fx["base"], pb_edges, labels=pb_labels).astype(str)).values
        lg = lg - np.array([calib[0.1]["by"].get(k, calib[0.1]["all"]) for k in stk])
    return (Fx["base"] * np.exp(lg)).values


def fails_from_ratio_np(minb, appr):
    """앱 villaFailsFromRatio 와 같음(감정가 비율 구간) - 지금 앱 보정 모델의 입력 재현용(판단 기준으로는 쓰지 않음)"""
    if not appr or not minb or appr <= 0 or appr != appr: return None
    r = minb / appr
    for k, lim in enumerate((0.9, 0.72, 0.58, 0.47, 0.38, 0.31, 0.25)):
        if r >= lim: return k
    return 6


def feature_table(D, pred, l10):
    X = pd.DataFrame(index=D.index)
    X["fails"] = pd.to_numeric(D["fails"], errors="coerce").fillna(-1).clip(upper=4).astype(float)   # 앱 villaFailsKey 와 같은 정의(법원 저감 단계, 4회 이상은 4)
    X["lnMbEst"] = np.log(D["minbid"].values / D["stack"].values)
    X["lnWbEst"] = pred
    X["lnEst"] = np.log(D["stack"].values)
    X["q10Est"] = l10 / D["stack"].values
    X["area"] = D["area"].astype(float).values
    X["by"] = pd.to_numeric(D["by"], errors="coerce").values
    X["floor"] = pd.to_numeric(D["fl"], errors="coerce").values
    X["sido"] = pd.to_numeric(D["sido"], errors="coerce").values
    X["month"] = ((D["sale"].values // 100) % 100).astype(float)
    return X[FEATS]


def export_trees(model):
    """sklearn HistGradientBoostingRegressor → 앱 형식 [특성, 기준값, 왼쪽, 오른쪽, 결측은 왼쪽, 잎 여부, 값]. 내부 속성(_predictors)을 쓰므로 sklearn 버전을 고정하고 아래 일치 시험을 반드시 통과해야 함"""
    trees = []
    for it in model._predictors:
        nd = it[0].nodes
        # 기준값이 무한대(그 분기 위쪽에 값이 없음)이거나 잎이면 JSON 에 못 쓰므로 같은 뜻의 큰 값/0 으로 바꿈(v <= 1e30 은 항상 참)
        fix = lambda n: 0.0 if int(n["is_leaf"]) else (1e30 if float(n["num_threshold"]) > 1e30 else (-1e30 if float(n["num_threshold"]) < -1e30 else float(n["num_threshold"])))
        trees.append([[int(n["feature_idx"]), fix(n), int(n["left"]), int(n["right"]), int(n["missing_go_to_left"]), int(n["is_leaf"]), float(n["value"])] for n in nd])
    return {"feat": FEATS, "base": float(np.asarray(model._baseline_prediction).ravel()[0]), "trees": trees}


def apply_trees(J, X):
    """앱 villaWbAdjOf 와 같은 걸음(왼쪽 = 값 ≤ 기준 또는 결측이면 결측 방향)"""
    X = np.asarray(X, dtype=float); out = np.full(len(X), J["base"], dtype=float)
    for t in J["trees"]:
        for i in range(len(X)):
            n = t[0]
            while not n[5]:
                v = X[i, n[0]]; left = (n[4] == 1) if v != v else v <= n[1]
                n = t[n[2] if left else n[3]]
            out[i] += n[6]
    return out


def _boot_diff(e_new, e_ref, B=600, seed=7):
    """오차 중앙값(새 − 기준)의 쌍 부트스트랩 95% 구간"""
    rng = np.random.default_rng(seed); n = len(e_new); a, b = np.abs(e_new), np.abs(e_ref)
    d = np.empty(B)
    for k in range(B):
        ix = rng.integers(0, n, n); d[k] = np.median(a[ix]) - np.median(b[ix])
    return float(np.median(a) - np.median(b)), float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def _err(stack, minbid, pred_total, actual):
    pmin = np.log(minbid / stack); p = np.maximum(pred_total, pmin)          # 낙찰가는 최저가 아래일 수 없음(앱과 같은 바닥)
    return stack * np.exp(p) / actual - 1


def _ev(e):
    return {"n": int(len(e)), "오차%": round(float(np.median(np.abs(e))) * 100, 2), "쏠림%": round(float(np.median(e)) * 100, 2), "±10%": round(float((np.abs(e) <= .1).mean()) * 100, 1)}


def run(D, F, T, Xs, mq, CU, CAL, FAC, fit_additive, predict_additive, pb_edges, pb_labels, apply_flag=False):
    now = datetime.now(timezone.utc)
    today = pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None).normalize()
    rep = {"generatedAt": now.isoformat(), "windows": {}, "notes": []}
    D = D.copy(); D["bld"] = T["bld"].reindex(D.index).values
    n0 = len(D)
    D = D.drop_duplicates(subset=["caseNo", "dong", "bunji", "sale"])                       # 같은 사례가 두 번 들어온 것
    D = D[D["actual"] >= D["minbid"] * 0.98]                                              # 낙찰가가 최저가보다 낮으면 입력 오류(사건 금액 섞임 등)
    D = D[(D["fails"].notna())]
    rep["정리"] = {"전": n0, "후": int(len(D)), "제외": int(n0 - len(D))}
    Xs = Xs.reindex(D.index); Fx = F.reindex(D.index)
    l10 = _q10(Fx, CU, mq, CAL, pb_edges, pb_labels)
    stack = D["stack"].values; act = D["actual"].values; minb = D["minbid"].values; y = np.log(act / stack)
    sale = D["sale"].values
    if len(D) < MIN_CASES: rep["결론"] = f"사례 {len(D)}건 < {MIN_CASES}건이라 학습하지 않음"; return _finish(rep, None, None)

    def split(cut):
        te = sale >= cut; trp = ~te
        blds = set(D["bld"].values[te]); trp = trp & ~np.isin(D["bld"].values, list(blds))   # 시험 구간에 나온 건물은 학습에서 뺌
        return trp, te

    def fit_pred(trm, params):
        m = fit_additive(Xs[trm], y[trm], FAC); pred = predict_additive(m, Xs, FAC)
        Xf = feature_table(D, pred, l10); r = y - pred
        mod = HistGradientBoostingRegressor(loss="absolute_error", random_state=1, **params).fit(Xf[trm], r[trm])
        return pred, Xf, mod

    OLD = None
    try:
        OLD = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "public", "villa-wb-adj.json"), encoding="utf-8"))
        ratio_fl = np.array([-1 if (f is None) else min(int(f), 4) for f in (fails_from_ratio_np(m_, a_) for m_, a_ in zip(minb, D["appr"].values))], dtype=float)
    except Exception as e:
        rep["notes"].append(f"지금 앱 보정 모델을 못 불러와 직접 비교 생략: {e}")
    def old_adj(pred):
        Xo = feature_table(D, pred, l10); Xo["fails"] = ratio_fl                                  # 지금 앱이 쓰는 입력(유찰은 감정가 비율 구간, 지역 자동 보정 제외)
        return apply_trees(OLD, np.clip(Xo.values, -1e30, 1e30))
    results = {}
    POST = int(os.environ.get("ADJ_POST_CUT", "20261128"))   # 지금 앱 보정 모델이 학습에 못 본 구간(그 모델 학습 마지막 사례일 다음날부터)
    for W in (3, 6, 9, 12, "후속"):
        cut = POST if W == "후속" else int((today - pd.DateOffset(months=W)).strftime("%Y%m%d"))
        trm, te = split(cut)
        if te.sum() < (60 if W == "후속" else 150) or trm.sum() < 1500: rep["windows"][W] = {"건너뜀": f"학습 {int(trm.sum())} / 시험 {int(te.sum())}"}; continue
        out = {"학습": int(trm.sum()), "시험": int(te.sum()), "시험 시작": cut}
        pred0 = None; arms = {}
        for name, params in ARMS.items():
            pred, Xf, mod = fit_pred(trm, params); pred0 = pred
            adj = mod.predict(Xf)
            arms[name] = {"e": _err(stack, minb, pred + adj, act), "adj": adj, "mod": mod, "Xf": Xf}
            out[name + " 학습구간 오차%"] = round(float(np.median(np.abs(arms[name]["e"][trm]))) * 100, 2)
        e_none = _err(stack, minb, pred0, act)
        out["보정 없음"] = _ev(e_none[te])
        if OLD is not None:
            e_old = _err(stack, minb, pred0 + old_adj(pred0), act); out["지금 앱 보정"] = _ev(e_old[te])
            if W != "후속": out["지금 앱 보정"]["주의"] = "이 모델은 11-27까지의 사례로 학습돼 이 구간 대부분이 학습에 쓰인 사례(유리함)"
        for name in ARMS:
            e = arms[name]["e"]; out[name] = _ev(e[te])
            dlt, lo, hi = _boot_diff(e[te], e_none[te]); out[name]["오차 변화(%p)"] = {"점": round(dlt * 100, 2), "95%구간": [round(lo * 100, 2), round(hi * 100, 2)]}
            if OLD is not None:
                d3, l3, h3 = _boot_diff(e[te], e_old[te]); out[name]["지금 앱 보정 대비(%p)"] = {"점": round(d3 * 100, 2), "95%구간": [round(l3 * 100, 2), round(h3 * 100, 2)]}
            strata = {}
            for nm, mk in (("서울", D["sido"].values == 0), ("인천·경기", D["sido"].values > 0), ("유찰 0회", D["fails"].values == 0), ("유찰 1회+", D["fails"].values >= 1),
                           ("건물 3건+", D["lvl"].astype(str).values == "건물3+"), ("건물 2건 이하", D["lvl"].astype(str).values != "건물3+")):
                mm = te & mk
                if mm.sum() >= 100:
                    d2, l2, h2 = _boot_diff(e[mm], e_none[mm]); strata[nm] = {"n": int(mm.sum()), "점": round(d2 * 100, 2), "95%구간": [round(l2 * 100, 2), round(h2 * 100, 2)]}
            out[name]["하위 구분"] = strata
        results[W] = out; rep["windows"][W] = {k: v for k, v in out.items()}
    # ── 채택 판단 ──
    passed = {}
    for name in ARMS:
        ok = True; why = []
        for W in (3, 6, 9, 12, "후속"):
            o = results.get(W)
            if not o:
                if W != "후속": ok = False; why.append(f"{W}개월 구간 표본 부족")
                continue
            if W == "후속":
                c = o[name].get("지금 앱 보정 대비(%p)")
                if c and c["점"] >= 0: ok = False; why.append(f"지금 앱 보정이 못 본 구간에서 지금 모델보다 안 나아요({c})")
                continue
            a = o[name]; dl = a["오차 변화(%p)"]
            if dl["점"] >= 0: ok = False; why.append(f"{W}개월 오차가 안 줄었어요({dl['점']:+.2f}%p)")
            if W == 12 and not dl["95%구간"][1] < 0: ok = False; why.append(f"12개월 95% 구간이 0을 걸쳐요({dl['95%구간']})")
            if abs(a["쏠림%"]) > abs(o["보정 없음"]["쏠림%"]) + 0.3:   # 쏠림은 중앙값 잡음(±0.3%p) 안에서는 같은 것으로 봄
                ok = False; why.append(f"{W}개월 쏠림이 커졌어요({o['보정 없음']['쏠림%']:+.2f}→{a['쏠림%']:+.2f}%)")
            for sn, s in a["하위 구분"].items():
                se = (s["95%구간"][1] - s["95%구간"][0]) / 3.92
                if s["점"] > 2 * se: ok = False; why.append(f"{W}개월 {sn} 악화({s['점']:+.2f}%p)")
        passed[name] = {"통과": ok, "이유": why}
    rep["채택 판단"] = passed
    cand = [n for n in ARMS if passed[n]["통과"]]
    if not cand: rep["결론"] = "채택 기준을 통과한 보정 모델이 없어 지금 모델을 그대로 둠"; return _finish(rep, None, None)
    best = min(cand, key=lambda n: results[12][n]["오차%"])
    # ── 최종 학습(전체 사례) + 학습에 안 쓴 구간 잔차로 확률 분포 ──
    all_m = np.ones(len(D), bool); pred, Xf, mod = fit_pred(all_m, ARMS[best]); J = export_trees(mod)
    order = np.argsort(sale, kind="stable"); K = 5; folds = np.array_split(order, K); oos_res = []; oos_adj = []
    for k in range(1, K):                                                                    # 확장 창: 앞 k개 구간으로 학습 → 다음 구간 예측
        trm = np.zeros(len(D), bool); trm[np.concatenate(folds[:k])] = True; tem = np.zeros(len(D), bool); tem[folds[k]] = True
        trm &= ~np.isin(D["bld"].values, list(set(D["bld"].values[tem])))
        p_k, X_k, m_k = fit_pred(trm, ARMS[best]); a_k = m_k.predict(X_k)
        tot = np.maximum(p_k + a_k, np.log(minb / stack))
        oos_res.append((y - tot)[tem]); oos_adj.append(a_k[tem])
    res = np.concatenate(oos_res); adjs = np.concatenate(oos_adj)
    J.update({"failsDef": "stage", "n": int(len(D)), "to": str(int(sale.max())), "gen": now.isoformat(), "ver": 2, "arm": best,
              "resQ": [round(float(np.quantile(res, q / 100)), 4) for q in range(1, 100)], "resN": int(len(res)),
              "clip": [round(float(np.quantile(adjs, 0.005)), 4), round(float(np.quantile(adjs, 0.995)), 4)]})
    ok, msg = validate(J, Xf.values[:3000], mod.predict(Xf.values[:3000]))
    rep["파일 점검"] = {"통과": ok, "내용": msg}
    if not ok: rep["결론"] = "파일 점검을 통과하지 못해 후보를 만들지 않음: " + "; ".join(msg); return _finish(rep, None, None)
    rep["결론"] = f"채택 기준 통과: {best}" + (" (apply 입력이 있어 교체 대상)" if apply_flag else " (apply 입력 없음 - 후보 파일만 만듦)")
    return _finish(rep, J, best)


def validate(J, X, sk_pred):
    msg = []
    s = json.dumps(J, ensure_ascii=False, separators=(",", ":"))
    if len(s.encode("utf-8")) > MAX_BYTES: msg.append(f"파일이 너무 큼({len(s)})")
    if J["n"] < MIN_CASES: msg.append("학습 사례 부족")
    nums = [J["base"]] + [v for t in J["trees"] for n in t for v in (n[1], n[6])]
    nbad = sum(1 for v in nums if not math.isfinite(v))
    if nbad: msg.append(f"유한하지 않은 값 {nbad}개")
    mine = apply_trees(J, X)
    if float(np.max(np.abs(mine - sk_pred))) > 1e-6: msg.append(f"파이썬 흉내와 sklearn 예측이 달라요(최대 {float(np.max(np.abs(mine - sk_pred))):.2e}) - sklearn 버전 확인")
    lo, hi = J["clip"]
    if not (-0.6 < lo < 0.05 and -0.05 < hi < 0.6): msg.append(f"보정량 범위가 이상해요({lo},{hi})")
    if len(J["resQ"]) != 99 or any(J["resQ"][i] > J["resQ"][i + 1] for i in range(98)): msg.append("확률 분포가 단조롭지 않아요")
    return (not msg), (msg or ["유한값·크기·sklearn 일치·보정량 범위 통과"])


def _finish(rep, J, best):
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    json.dump(rep, open("villa-adj-report.json", "w", encoding="utf-8"), ensure_ascii=False)
    if J is not None: json.dump(J, open("villa-wb-adj.candidate.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":")); print("후보 파일 villa-wb-adj.candidate.json")
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a", encoding="utf-8") as f: f.write("### 빌라 종합 보정 모델 시험\n" + rep.get("결론", "") + "\n```json\n" + json.dumps({k: v for k, v in rep.items() if k != "windows"}, ensure_ascii=False, indent=1) + "\n```\n")
    return rep
