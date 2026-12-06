"""
신고가 동네 순위 미리 계산(2026-12-06, 조회 1초 이내).
DB 함수(rpc_new_high_dongs)는 부를 때마다 전체 거래를 다시 훑어 너무 느림(구간 6 × 유형 2 × 시·도 18) →
거래를 한 번만 받아 같은 기준으로 여기서 계산: 직거래·해제 제외, 10~300㎡, 같은 (지역·동·단지)의 이전 날짜 최고 평당가 초과,
신축(아파트 2년·빌라 3년 이내) 거래는 세지 않음, 아파트 40일×6구간·빌라 60일×6구간, 합계 순 200곳.
"""
import os, importlib.util
from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("avm", os.path.join(HERE, "train-avm.py"))
avm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(avm)

SIDO = ['서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종', '경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주']
COLS = "region,dong,danji,price,size,deal_date,build_year,dealing_type"
NOW = datetime.now(timezone.utc)

def day_int(ago):
    return int((NOW - timedelta(days=ago)).strftime("%Y%m%d"))

def buckets(typ):
    n = 60 if typ == "villa" else 40
    return [(day_int(n * (6 - i)), day_int(0) + 1 if i == 5 else day_int(n * (5 - i))) for i in range(6)]

def events(typ):
    """신고가 거래만 남김"""
    tables = ["house_trades"] if typ == "apt" else ["villa_trades", "single_trades"]
    parts = []
    for t in tables:
        d = avm.fetch_all_rows(t, cols=COLS)
        for c in ("price", "size", "deal_date", "build_year"):
            d[c] = pd.to_numeric(d[c], errors="coerce")
        d = d[(d["dealing_type"].fillna("") != "직거래") & (d["size"] >= 10) & (d["size"] <= 300) & d["dong"].fillna("").ne("") & d["region"].notna() & d["deal_date"].notna()]
        parts.append(d.drop(columns=["dealing_type"]))
    d = pd.concat(parts, ignore_index=True)
    d["danji"] = d["danji"].fillna("").replace("", "(단지미상)")
    d["ppp"] = d["price"] / d["size"] * 3.305785
    key = ["region", "dong", "danji"]
    day = d.groupby(key + ["deal_date"], sort=True)["ppp"].max()
    prior = day.groupby(level=[0, 1, 2]).cummax().groupby(level=[0, 1, 2]).shift(1)
    prior = prior.groupby(level=[0, 1, 2]).ffill().rename("prior").reset_index()
    d = d.merge(prior, on=key + ["deal_date"], how="left")
    new_from = NOW.year - (2 if typ == "apt" else 3)
    d = d[(d["ppp"] > d["prior"] + 1e-9) & ~(d["build_year"] >= new_from)]
    return d[["region", "dong", "deal_date"]]

def ranking(ev, typ):
    bs = buckets(typ)
    b = np.full(len(ev), -1)
    dd = ev["deal_date"].values
    for i, (s, e) in enumerate(bs):
        b[(dd >= s) & (dd < e)] = i
    x = ev.assign(b=b)
    x = x[x["b"] >= 0]
    tab = x.groupby(["region", "dong", "b"]).size().unstack("b", fill_value=0).reindex(columns=range(6), fill_value=0)
    out = [{"region": r, "dong": g, "counts": [int(v) for v in row], "total": int(sum(row))} for (r, g), row in zip(tab.index, tab.values)]
    out.sort(key=lambda o: (-o["total"], o["region"], o["dong"]))
    return out

def save(typ, sido, lst):
    now = datetime.now(timezone.utc).isoformat()
    r = requests.post(f"{avm.SUPABASE_URL}/rest/v1/leader_follower_cache?on_conflict=id",
                      headers={**avm.HEADERS, "Content-Type": "application/json", "Prefer": "resolution=merge-duplicates"},
                      json=[{"id": f"signal|__newhigh__|{typ}|{sido or 'all'}", "payload": {"list": lst[:200], "generatedAt": now}, "fetched_at": now}], timeout=60)
    r.raise_for_status()

def crosscheck(typ, lst):
    """작은 지역 1곳의 마지막 구간을 DB 함수 결과와 대조(함수가 시간 초과면 건너뜀)"""
    s, e = buckets(typ)[5]
    try:
        r = requests.post(f"{avm.SUPABASE_URL}/rest/v1/rpc/rpc_new_high_dongs", headers={**avm.HEADERS, "Content-Type": "application/json"}, timeout=200,
                          json={"p_cutoff": s, "p_end": e, "p_sido": "세종", "p_type": typ, "p_min_size": 10, "p_max_size": 300, "p_limit": 2000})
        r.raise_for_status()
        db = {(x["region"], x["dong"]): int(x["cnt"]) for x in r.json()}
    except Exception as ex:
        print(f"  대조 건너뜀({typ}): {str(ex)[:150]}")
        return
    mine = {(o["region"], o["dong"]): o["counts"][5] for o in lst if o["counts"][5] > 0}
    diff = [k for k in set(db) | set(mine) if db.get(k, 0) != mine.get(k, 0)]
    print(f"  대조({typ} 세종): DB {len(db)}곳 합 {sum(db.values())} / 여기 {len(mine)}곳 합 {sum(mine.values())} / 다른 곳 {len(diff)}")

def main():
    for typ in ("apt", "villa"):
        ev = events(typ)
        for sido in SIDO:
            lst = ranking(ev[ev["region"].str.startswith(sido)], typ)
            if sido == "세종":
                crosscheck(typ, lst)
            save(typ, sido, lst)
        all_list = ranking(ev, typ)
        save(typ, None, all_list)
        print(f"{typ} 저장 완료: 전국 {len(all_list)}곳, 상위 3곳 {[(o['region'], o['dong'], o['total']) for o in all_list[:3]]}")
        del ev

if __name__ == "__main__":
    main()
