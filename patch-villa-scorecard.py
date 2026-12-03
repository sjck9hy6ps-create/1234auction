"""2026-12-03 지난 주간 리포트(최신·같은 주 저장본)에 빌라 성적표·낙찰 구간 성적표만 덧붙임(다른 값은 저장 안 함)"""
import os, json, time, importlib.util
from datetime import datetime, timezone
import requests
HERE = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("ab", os.path.join(HERE, "analyze-bidcases.py")); ab = importlib.util.module_from_spec(sp); sp.loader.exec_module(ab)
v = ab.villa_scorecard()
rep = requests.get(f"{ab.SITE_URL}/api/data-coverage?mode=weeklyReport&nocache={int(time.time())}", timeout=60).json() or {}
if not rep.get("scorecard"):
    raise SystemExit("리포트 없음")
rep["scorecardVilla"] = v
rs = ab.range_scorecard(); rep["rangeScore"] = rs
print("RANGE", json.dumps({k: {"n": o.get("n"), "all": o.get("all"), "cand": o.get("cand"), "byFails": o.get("byFails")} for k, o in rs.items()}, ensure_ascii=False))
wk = str(rep.get("windowTo") or ""); now = datetime.now(timezone.utc).isoformat()
rows = [{"id": "signal|__weekly_report__", "payload": ab.cyc.clean_json(rep), "fetched_at": now}]
if wk: rows.append({"id": f"signal|__weekly_report__|{wk}", "payload": ab.cyc.clean_json(rep), "fetched_at": now})
ab.cyc.upsert_rows(rows)
print("VILLA", json.dumps({k: v.get(k) for k in ("n", "from", "to", "all", "byRegion", "byFails", "rec")}, ensure_ascii=False))
