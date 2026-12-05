"""읽기 전용(2026-12-05 비교 기준 전수조사): 거래 표마다 해제(cdeal_type)·직거래 행 수를 셈. 저장 없음."""
import os, requests
U = os.environ["SUPABASE_URL"].rstrip("/"); K = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
H = {"apikey": K, "Authorization": "Bearer " + K, "Prefer": "count=exact", "Range": "0-0"}
def count(t, f):
    r = requests.get(f"{U}/rest/v1/{t}?select=id&{f}", headers=H, timeout=180)
    if r.status_code >= 300: return "오류 %s %s" % (r.status_code, r.text[:120])
    return int(r.headers.get("content-range", "/0").split("/")[-1])
for t in ("house_trades", "villa_trades", "single_trades"):
    for y in ("20240101", "20260101"):
        base = f"deal_date=gte.{y}"
        a = count(t, base); c = count(t, base + "&cdeal_type=not.is.null&cdeal_type=neq."); d = count(t, base + "&dealing_type=eq.%EC%A7%81%EA%B1%B0%EB%9E%98"); n = count(t, base + "&dealing_type=is.null")
        print(t, y, "전체", a, "| 해제", c, "| 직거래", d, "| 거래유형 비어 있음", n, flush=True)
