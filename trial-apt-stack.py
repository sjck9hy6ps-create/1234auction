"""종합 보정(apt-stack) 재학습 시험 - 저장 없음. 특징 만들기는 eval-apt-stack.py 앞부분을 그대로 씀(같은 정의)."""
import os, sys, json
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
cur = json.load(open("public/apt-stack.json")); FEAT = cur["feat"]
src = open("eval-apt-stack.py").read().split("def metr(e):")[0]
os.environ.pop("MACRO", None)
exec(src)
miss = [f for f in FEAT if f not in X.columns]
print("지금 모델 특징 중 새 자료에 없는 것:", miss)
Xm = X.reindex(columns=FEAT).astype(float)
def walk(M, A):
    out = np.empty(len(A))
    for k, row in enumerate(A):
        v = M["base"]
        for t in M["trees"]:
            i = 0
            while t[i][0] >= 0:
                f, th, l, r, ml, _ = t[i]; x = row[f]
                i = (l if ml else r) if x != x else (l if x <= th else r)
            v += t[i][5]
        out[k] = max(-M["clip"], min(M["clip"], v)) if np.isscalar(M["clip"]) else max(M["clip"][0], min(M["clip"][1], v))
    return out
params = dict(loss="absolute_error", max_iter=300, learning_rate=0.04, max_depth=5, min_samples_leaf=120, l2_regularization=2.0, random_state=0)
def fit(mask): return HistGradientBoostingRegressor(**params).fit(Xm[mask], df.y[mask])
def met(y, p):
    e = np.expm1(-(y - p))   # 예상÷실제 - 1
    return None if len(e) == 0 else dict(n=int(len(e)), 오차=round(float(np.median(np.abs(e))) * 100, 2), 평균오차=round(float(np.mean(np.abs(e))) * 100, 2), 쏠림=round(float(np.median(e)) * 100, 2), 안10=round(float((np.abs(e) <= .1).mean()) * 100, 1), 높게10=round(float((e > .1).mean()) * 100, 1))
is12 = df.lawd.str.startswith("12").values; cut = df.cutoff.values.astype(str); y = df.y.values
res = {"rows": int(len(df)), "전남광주 행": int(is12.sum()), "시점별 행": df.cutoff.value_counts().sort_index().to_dict()}
def groups(te):
    g = {"전체": te, "전남광주": te & is12, "전남광주 외": te & ~is12}
    for c in ("서울", "경기·인천", "지방"): g[c] = te & (df.cls == c).values
    return g
# ① 맞대결: 두 모델 모두 2026-09-01 시점까지만 학습, 2026-10-12 이후 거래로 채점
tr = cut <= "2026-09-01"; te = cut >= "2026-10-01"
p0 = np.zeros(len(df)); p_old = np.zeros(len(df)); p_new = np.zeros(len(df)); p_no12 = np.zeros(len(df))
p_old[te] = walk(cur, Xm.values[te]); p_new[te] = fit(tr).predict(Xm[te]); p_no12[te] = fit(tr & ~is12).predict(Xm[te])
res["맞대결(2026-10-12 이후)"] = {k: {"보정 없음": met(y[m], p0[m]), "지금 모델": met(y[m], p_old[m]), "새 모델": met(y[m], p_new[m]), "새 모델(전남광주 빼고 학습)": met(y[m], p_no12[m])} for k, m in groups(te).items() if m.sum() >= 50}
# ② 3·6·9·12개월: 구간 시작 전 시점으로만 학습
today = pd.Timestamp("2026-12-05"); res["기간별"] = {}
for k in (3, 6, 9, 12):
    st = (today - pd.Timedelta(days=30 * k + (5 if k == 12 else 0))).strftime("%Y-%m-%d")
    te = cut >= st; tr = (pd.to_datetime(df.cutoff) + pd.Timedelta(days=40) <= pd.Timestamp(st)).values
    if tr.sum() < 3000 or te.sum() < 500: res["기간별"][f"{k}개월"] = {"표본 부족": [int(tr.sum()), int(te.sum())]}; continue
    pn = np.zeros(len(df)); px = np.zeros(len(df)); pn[te] = fit(tr).predict(Xm[te]); px[te] = fit(tr & ~is12).predict(Xm[te])
    res["기간별"][f"{k}개월"] = {"학습": int(tr.sum()), **{g: {"보정 없음": met(y[m], p0[m]), "새 모델": met(y[m], pn[m]), "전남광주 빼고 학습": met(y[m], px[m])} for g, m in groups(te).items() if m.sum() >= 50}}
mm = fit(np.ones(len(df), bool))
trees = []
for it in mm._predictors:
    nd = it[0].nodes
    trees.append([[-1 if n["is_leaf"] else int(n["feature_idx"]), min(1e30, max(-1e30, float(n["num_threshold"]))), int(n["left"]), int(n["right"]), 1 if n["missing_go_to_left"] else 0, round(float(n["value"]), 6)] for n in nd])
new = {"ver": 1, "feat": FEAT, "base": float(mm._baseline_prediction.ravel()[0]), "trees": trees, "trainN": int(len(df)), "cutoffs": sorted(df.cutoff.unique().tolist()), "generatedAt": pd.Timestamp.utcnow().isoformat(), "clip": cur["clip"]}
smp = Xm.sample(min(1000, len(Xm)), random_state=1)
raw = mm.predict(smp); mine = walk({**new, "clip": [-9, 9]}, smp.values)
res["내보내기 검증 최대 차이"] = float(np.abs(raw - mine).max())
json.dump(new, open("apt-stack-new.json", "w"), ensure_ascii=False, separators=(",", ":"))
json.dump(res, open("apt-stack-trial.json", "w"), ensure_ascii=False)
print(json.dumps(res, ensure_ascii=False, indent=1))
