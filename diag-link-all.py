"""2026-12-05 전체 매매 거래(아파트·빌라, 전국, 2023~) ↔ 건축물대장 연결률 + 대장이 안 붙은 입찰 예정 경매 물건이 왜 안 붙는지(거래 연결 문제 vs 거래 없음). 읽기만."""
import os, re, json, importlib.util, collections
import numpy as np, pandas as pd, requests
HERE = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("cyc", os.path.join(HERE, "analyze-cycle.py")); cyc = importlib.util.module_from_spec(sp); sp.loader.exec_module(cyc); avm = cyc.avm
spf = importlib.util.spec_from_file_location("vf", os.path.join(HERE, "analyze-villa-factors.py")); vf = importlib.util.module_from_spec(spf); spf.loader.exec_module(vf)
cc = avm.fetch_all_rows("complex_coords", cols="cache_key,sigungu_cd,bjdong_cd", order_col="id")
cmap = {str(r.cache_key).lower(): (r.sigungu_cd, r.bjdong_cd) for r in cc.itertuples()}
B = avm.fetch_all_rows("building_info", cols="sigungu_cd,bjdong_cd,bun,ji", order_col="id", extra_filter="&title_json=not.is.null")
bset = set(zip(B["sigungu_cd"].astype(str), B["bjdong_cd"].astype(str), B["bun"].astype(str), B["ji"].astype(str)))
print("좌표 키", len(cmap), "대장(내용 있음)", len(bset), flush=True)
def num(x):
    try: return int(float(x))
    except Exception: return None
def s(x): return "" if x is None or (isinstance(x, float) and np.isnan(x)) else (str(int(x)) if isinstance(x, (int, float, np.integer, np.floating)) and float(x) == int(float(x)) else str(x))
trade_by_lot = collections.defaultdict(lambda: [0, 0])
for table, kind in (("house_trades", "아파트"), ("villa_trades", "빌라")):
    T = avm.fetch_all_rows(table, cols="region,dong,danji,bunji,road_name,main_num,sub_num", extra_filter="&deal_date=gte.20230101")
    cnt = collections.Counter()
    for r in T.itertuples(index=False):
        mn = num(r.main_num) or 0; sn = num(r.sub_num)
        k1 = "|".join([s(r.dong), s(r.danji), s(r.bunji), s(r.road_name), str(mn), str(sn) if sn else ""]).lower()
        k2 = "|".join([s(r.dong), s(r.danji), s(r.bunji), s(r.road_name), s(r.main_num), s(r.sub_num)]).lower()
        k3 = "|".join([s(r.dong), s(r.danji), s(r.bunji), s(r.road_name), s(r.main_num), s(r.sub_num) if s(r.sub_num) else "0"]).lower()
        cnt[(k1, k2, k3, s(r.region), s(r.dong), s(r.bunji))] += 1
    res = collections.Counter(); byreg = collections.defaultdict(collections.Counter); tot = 0
    for (k1, k2, k3, reg, dong, bunji), n in cnt.items():
        tot += n; v = cmap.get(k1) or cmap.get(k2) or cmap.get(k3)
        if not v: stage = "좌표(법정동코드) 행 없음"
        elif not v[0] or not v[1]: stage = "법정동코드 비어 있음"
        else:
            bb = vf.bunji_to_bunji(bunji)
            if not bb: stage = "지번 해석 실패"
            elif (str(v[0]), str(v[1]), str(bb[0]), str(bb[1])) in bset: stage = "연결"
            else: stage = "대장 없음(미조회·빈 결과)"
        res[stage] += n; rg = reg.split()[0] if reg else "?"; byreg[rg]["all"] += n; byreg[rg]["ok"] += n if stage == "연결" else 0
        t = trade_by_lot[(dong.split()[-1] if dong else "", bunji)]; t[0] += n; t[1] += n if stage == "연결" else 0
    print(f"\n== {kind} 매매 2023~ {tot}건 (건물 키 {len(cnt)}) 대장 연결:")
    for k, v in res.most_common(): print(f"   {k}: {v} ({100*v/tot:.1f}%)")
    low = sorted(((100 * c["ok"] / c["all"], rg, c["all"]) for rg, c in byreg.items() if c["all"] > 500))[:5]
    print("   연결률 낮은 시도:", [(rg, f"{p:.1f}%", n) for p, rg, n in low])
au = requests.get("https://1234auction.vercel.app/api/auction?kind=auctions", timeout=300).json()
au = au if isinstance(au, list) else au.get("items", [])
up = [a for a in au if a.get("propType") in ("apt", "villa") and str(a.get("bidDate") or "") >= "2026-12-05" and not a.get("buildYear")]
cat = collections.Counter(); ex = collections.defaultdict(list)
for a in up:
    dong = str(a.get("dong") or "").split()[-1] if a.get("dong") else ""; bj = str(a.get("bunji") or "")
    if not dong or not bj: c = "경매 주소에서 동·번지를 못 읽음"
    else:
        t = trade_by_lot.get((dong, bj))
        if not t: c = "같은 동·번지의 매매 기록이 없음(2023~)"
        elif t[1] > 0: c = "그 번지 거래는 대장 연결됨 → 경매 쪽 연결 문제"
        else: c = "그 번지 거래도 대장 미연결"
    cat[(a["propType"], c)] += 1; ex[c].append(f"{a.get('caseNo')} {a.get('addr', '')[:40]}")
print(f"\n== 대장(연식) 없는 입찰 예정 경매 {len(up)}건 원인")
for (tp, c), v in sorted(cat.items(), key=lambda x: -x[1]): print(f"   [{tp}] {c}: {v}")
for c, L in ex.items(): print("   예)", c, "→", L[:2])
