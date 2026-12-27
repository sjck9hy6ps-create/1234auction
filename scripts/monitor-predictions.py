#!/usr/bin/env python3
"""예측 감시(2026-12-15) - 앱이 입찰 전에 저장한 예측(predSnap)을 실제 낙찰 결과와 맞춰, 아파트·빌라 예상 낙찰가의 쏠림·오차와 추천가 낙찰 가능성이 맞는지 매주 기록한다.
읽기 전용(저장·수정 없음). 알림 기준은 한 주 값이 아니라 '최근 4주 누적'(주 한 번 값은 표본이 작아 ±1.6% 안팎의 잡음이 남).
- 묶음: 예측에 남은 계산 시각(predSnap.cv.at, 2026-12-15부터 기록)·계산 버전별. 기록이 없는 옛 예측은 저장일별로 따로 표시
- 정답: 낙찰사례의 실제 낙찰가(사건번호·법정동·저장일 이후 입찰일·감정가 5% 이내로 맞춤)
- 경보: 최근 4주 쏠림이 2×표준오차를 넘고 1.5% 이상이거나, 평균 낙찰 가능성과 실제 낙찰률이 8%p 이상 어긋나면(표본 충분할 때만) ⚠ 표시. 판단·수정은 사람이 함
사용: python3 scripts/monitor-predictions.py [SITE_URL]"""
import os, re, sys, json, math, statistics as st, collections, datetime as dt, requests

SITE = sys.argv[1] if len(sys.argv) > 1 else (os.environ.get("SITE_URL") or "https://1234auction.vercel.app")
nc = lambda c: re.sub(r"타경\s*", "-", str(c)).replace(" ", "")
KIND = {"villa": re.compile("다세대|연립|빌라|도시형"), "apt": re.compile("아파트")}
OUT = []


def say(s=""):
    print(s, flush=True); OUT.append(s)


def load():
    au = requests.get(SITE + "/api/auction", timeout=300).json()
    bc = requests.get(SITE + "/api/auction?kind=bidCases", timeout=300).json()
    return au, bc



def pre_bid_snap(x):
    """입찰일 이전(당일 포함)에 저장된 마지막 예측. 입찰 뒤에 저장된 값이 섞이면 결과 채점이 어긋나므로 거름(2026-12-27)"""
    bd = str(x.get("bidDate") or "")[:10]
    h = [s for s in (x.get("predHist") or []) if isinstance(s, dict) and s.get("at")]
    if x.get("predSnap") and not any(s.get("at") == x["predSnap"].get("at") for s in h): h.append(x["predSnap"])
    h = [s for s in h if not bd or str(s["at"])[:10] <= bd]
    return sorted(h, key=lambda s: str(s["at"]))[-1] if h else None


def match(au, bc, kind):
    sold = collections.defaultdict(list)
    for c in bc:
        if c.get("status") == "매각" and c.get("finalBidPrice") and KIND[kind].search(str(c.get("propertyType"))): sold[nc(c.get("caseNo"))].append(c)
    rows = []
    for x in au:
        if not isinstance(x, dict) or x.get("isBacktest") or not x.get("predSnap"): continue
        ps = pre_bid_snap(x)
        if not ps: continue
        is_villa = x.get("propType") == "villa" or ps.get("vv") == 2
        if (kind == "villa") != bool(is_villa): continue
        cands = [c for c in sold.get(nc(x.get("caseNo")), []) if str(c.get("dong")) == str(x.get("dong")) and str(c.get("saleDate")) >= str(ps.get("at"))]
        if not cands: continue
        c = cands[0]; ap = float(x.get("appraisal") or 0) * 1e4; ca = float(c.get("appraisalPrice") or 0)
        if ap and ca and abs(ap / ca - 1) > 0.05: continue
        cv = ps.get("cv") or {}
        rows.append({"win": ps.get("win"), "final": c["finalBidPrice"] / 1e4, "rec": ps.get("recBid"), "prob": ps.get("prob"), "sale_date": str(c.get("saleDate")),
                     "snap": str(ps.get("at"))[:10], "calc": cv.get("at"), "ver": cv.get("ver")})
    return rows


def stats(G):
    W = [r for r in G if r["win"] and r["final"]]
    if not W: return None
    lr = [math.log(r["win"] / r["final"]) for r in W]; e = [r["win"] / r["final"] - 1 for r in W]
    n = len(W); sd = st.pstdev(lr) if n > 1 else 0.0
    R = [r for r in G if r["rec"] and r["prob"] is not None and r["final"]]
    won = [r["final"] <= r["rec"] for r in R]
    return {"n": n, "bias": st.median(e), "se": 1.2533 * sd / math.sqrt(n) if n > 1 else None, "abs": st.median(abs(x) for x in e), "w10": sum(abs(x) <= .1 for x in e) / n,
            "nrec": len(R), "pmean": (st.mean(r["prob"] for r in R) if R else None), "wonrate": (sum(won) / len(R) if R else None)}


def line(name, s):
    if not s: return f"  {name}: 표본 없음"
    t = f"  {name}: n={s['n']} 쏠림 {s['bias'] * 100:+.1f}%"
    if s["se"] is not None: t += f"(±{2 * s['se'] * 100:.1f}%) "
    t += f"중앙오차 {s['abs'] * 100:.1f}% ±10%이내 {s['w10'] * 100:.0f}%"
    if s["nrec"]: t += f" | 추천가 낙찰: 예측 {s['pmean'] * 100:.0f}% 실제 {s['wonrate'] * 100:.0f}% (n={s['nrec']})"
    return t


def main():
    au, bc = load()
    today = dt.date.today(); flags = []; summary = {}
    for kind, label in (("villa", "빌라"), ("apt", "아파트")):
        rows = match(au, bc, kind)
        say(f"\n■ {label}: 예측 저장분 중 결과와 맞춰진 건 {len(rows):,}건")
        if len(rows) < 20: say("  표본이 적어 채점하지 않음"); continue
        by = collections.defaultdict(list)
        for r in rows:
            k = (f"계산 {dt.datetime.fromtimestamp(r['calc'] / 1000).strftime('%m-%d')} v{r['ver']}" if r["calc"] else f"기록 없음(저장 {r['snap']})")
            by[k].append(r)
        say("  [계산·저장 시점별]")
        keys = [k for k in sorted(by) if len(by[k]) >= 15][-8:]   # 가장 최근 8개 묶음만(옛 묶음은 4주 누적에 이미 들어 있음)
        for k in keys: say(line(k, stats(by[k])))
        def win(days_from, days_to):
            lo = (today - dt.timedelta(days=days_from)).isoformat(); hi = (today - dt.timedelta(days=days_to)).isoformat()
            return [r for r in rows if lo <= r["sale_date"][:10] < hi]
        cur, prev = stats(win(28, -1)), stats(win(56, 28))
        say("  [낙찰일 기준 4주 누적]"); say(line("최근 4주", cur)); say(line("그 전 4주", prev))
        summary[kind] = {"cur": cur, "prev": prev}
        if cur and cur["n"] >= 150 and cur["se"] is not None and abs(cur["bias"]) >= 0.015 and abs(cur["bias"]) > 2 * cur["se"]:
            flags.append(f"{label} 예상 낙찰가 쏠림 {cur['bias'] * 100:+.1f}% (최근 4주 {cur['n']}건, 잡음 범위 ±{2 * cur['se'] * 100:.1f}%)")
        if cur and cur["nrec"] >= 100 and abs(cur["pmean"] - cur["wonrate"]) >= 0.08:
            flags.append(f"{label} 추천가 낙찰 가능성 예측 {cur['pmean'] * 100:.0f}% vs 실제 {cur['wonrate'] * 100:.0f}% (최근 4주 {cur['nrec']}건)")
    say("\n" + ("⚠ 확인 필요:\n  - " + "\n  - ".join(flags) if flags else "✅ 최근 4주 기준 경보 없음(표본이 부족한 항목은 판단하지 않음)"))
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a", encoding="utf-8") as f: f.write("### 예측 감시\n```\n" + "\n".join(OUT) + "\n```\n")
    json.dump({"at": dt.datetime.utcnow().isoformat(), "flags": flags, "summary": summary}, open("prediction-monitor.json", "w", encoding="utf-8"), ensure_ascii=False, default=float)


if __name__ == "__main__":
    try: main()
    except Exception as e:  # 감시 실패가 주간 계산을 막지 않게
        print("예측 감시 실패:", str(e)[:300])
