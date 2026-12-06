#!/usr/bin/env python3
"""최근 N시간(기본 36) 자동 실행 중 실패·중단된 작업을 원인(시간 초과/메모리 부족/기타)과 함께 알려줌(2026-12-06). 사용: GH=gh경로 python3 scripts/check-runs.py [시간]"""
import json, os, subprocess, sys
from datetime import datetime, timedelta, timezone

GH = os.environ.get("GH", "gh"); R = "sjck9hy6ps-create/1234auction"

def gh(*a):
    return subprocess.run([GH, *a], capture_output=True, text=True, check=True).stdout

def cause(text):
    t = text.lower()
    if "maximum execution time" in t or "has timed out" in t: return "시간 초과"
    if any(k in t for k in ("exit code 137", "shutdown signal", "out of memory", "memoryerror", "heap out of memory", "lost communication")): return "메모리 부족 의심"
    if "timeouterror" in t or "timeout" in t: return "응답 대기 시간 초과"
    return "기타 오류"

since = datetime.now(timezone.utc) - timedelta(hours=float(sys.argv[1]) if len(sys.argv) > 1 else 36)
runs = json.loads(gh("run", "list", "-R", R, "-L", "200", "--json", "databaseId,workflowName,status,conclusion,createdAt,updatedAt,url"))
runs = [x for x in runs if datetime.fromisoformat(x["updatedAt"].replace("Z", "+00:00")) >= since]
found = 0
for x in runs:
    if x["conclusion"] not in ("failure", "timed_out", "cancelled", "startup_failure"): continue
    jobs = json.loads(gh("run", "view", str(x["databaseId"]), "-R", R, "--json", "jobs"))["jobs"]
    lines = []
    for j in jobs:
        if j["conclusion"] not in ("failure", "timed_out", "cancelled"): continue
        notes = " ".join(a.get("message", "") for a in json.loads(gh("api", f"repos/{R}/check-runs/{j['databaseId']}/annotations")) if a.get("annotation_level") == "failure")
        c = cause(notes)
        if j["conclusion"] == "cancelled" and c != "시간 초과": continue   # 사람이 취소한 것
        if c == "기타 오류":
            try: log = gh("run", "view", "-R", R, "--job", str(j["databaseId"]), "--log-failed")[-6000:]
            except subprocess.CalledProcessError: log = ""
            c = cause(log)
        lines.append(f"    - {j['name']}: {c} · {notes[:160]}")
    if lines:
        found += 1
        print(f"❌ {x['workflowName']} ({x['createdAt'][:16]}Z) {x['url']}"); print("\n".join(lines))
running = [x for x in runs if x["status"] != "completed"]
print(f"확인한 실행 {len(runs)}개 · 문제 {found}개 · 아직 도는 중 {len(running)}개" + (": " + ", ".join(x["workflowName"] for x in running) if running else ""))
