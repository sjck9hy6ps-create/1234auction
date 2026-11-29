"""빌라 '같은 건물' 묶음 시험(2026-11-29, 측정 전용·앱 불변).
앱은 빌라 실거래를 '이름+동'으로 묶고, 경매 물건의 같은 건물 거래를 그 묶음(최근 거래 번지 일치 → 없으면 이름 포함·본번 ±50)에서 셈.
경매 사건마다 낙찰 35일 전 기준으로 ① 앱 방식 ② 정확한 번지만 ③ 수정안(차수 다르면 제외 + 다른 번지 거래는 준공연도 ±3년만)의 같은 건물 거래 수(730일·면적 ±6㎡)를 셈."""
import os, re, json, importlib.util
import numpy as np, pandas as pd, requests
HERE = os.path.dirname(os.path.abspath(__file__))
s = importlib.util.spec_from_file_location("bv", os.path.join(HERE, "backtest-villa.py")); bv = importlib.util.module_from_spec(s); s.loader.exec_module(bv); avm = bv.avm
FLT = "&or=(" + ",".join('region.like."' + n + '*"' for n in ("서울", "인천", "경기")) + ")"
raw = avm.fetch_all_rows("villa_trades", cols="region,dong,danji,bunji,price,size,floor,deal_date,dealing_type,build_year", extra_filter="&deal_date=gte.20200101" + FLT)
df = bv.prep(raw); del raw
def mnn(n):
    s_ = re.sub(r"[\s()（）\-‐–·,，.．]", "", str(n or "").strip())
    m = re.match(r"^(.+?)((?:\d{1,4})|(?:[가나다라마바사아자차카타파하]{1,2})|(?:[A-Za-z]{1,4}))동$", s_)
    return m.group(1) if m and len(m.group(1)) >= 2 else s_
def dk(d): t = str(d or "").strip().split(); return t[-1] if t else ""
df["dong1"] = df["dong"].map(dk); df["bunji"] = df["bunji"].astype(str).str.strip()
df["gk"] = df["region"].astype(str) + "|" + df["dong1"] + "|" + df["danji"].map(mnn)
df["main"] = pd.to_numeric(df["bunji"].str.split("-").str[0], errors="coerce")
df["by"] = df["build_year"].where(df["build_year"].between(1960, 2026))
print("빌라 거래", len(df), flush=True)
BYD = {k: g for k, g in df.groupby(["region", "dong1"])}
def core(n, dong):
    n = re.sub(r"(아파트|맨션|빌라)$", "", str(n or ""))
    return re.sub("^" + re.escape(dong), "", mnn(n))
def cha(n): m = re.search(r"(\d+)차", str(n or "")); return m.group(1) if m else None
def name_from_addr(addr, dong):
    toks = str(addr or "").split(); d = dong
    if d not in toks: return ""
    rest = toks[toks.index(d) + 1:]
    if rest and re.match(r"^(산)?\d+(-\d+)?(번지)?$", rest[0]): rest = rest[1:]
    rest = [t for t in rest if t and t != d and not re.match(r"^(제)?[\dA-Za-z가-힣]{0,3}\d+(동|호|층)$", t) and not re.match(r"^[가-힣]동$", t)]
    return "".join(rest)
bc = requests.get("https://1234auction.vercel.app/api/auction?kind=bidCases", timeout=300).json()
out = {}
for c in bc:
    if (c.get("propertyType") or "") not in ("다세대주택", "연립주택") or not c.get("saleDate") or c["saleDate"] < "2024-06-01" or not c.get("areaM2"): continue
    addr = c.get("addrJibun") or ""
    reg = next((r for r in BYD if False), None)
    dong = dk(c.get("dong")); bun = str(c.get("bunji") or "").strip()
    # 시군구: 주소에서 지역 문자열 찾기(거래 region과 같은 형식 '서울 강서구' 등)
    cand = [k for k in BYD if k[1] == dong]
    if not cand or not bun: continue
    toks = addr.replace("특별시", "").replace("광역시", "").split()
    regk = None
    for k in cand:
        parts = k[0].split()
        if all(any(p in t or t.startswith(p) for t in toks[:4]) for p in parts[1:]): regk = k; break
    if regk is None: continue
    g = BYD[regk]; cut = pd.Timestamp(c["saleDate"]) - pd.Timedelta(days=35); area = float(c["areaM2"])
    g = g[g["dt"] <= cut]
    if not len(g): continue
    last = g.sort_values("dt").groupby("gk").tail(1).set_index("gk")
    ex = list(last.index[last["bunji"] == bun])
    nm = core(c.get("buildingName") if c.get("buildingName") not in (None, "None") else name_from_addr(addr, dong), dong)
    main = pd.to_numeric(bun.split("-")[0], errors="coerce"); how = "exact"
    if not ex and nm and len(nm) >= 3:
        how = "name"
        for gk, r in last.iterrows():
            n2 = core(r["danji"], dong)
            if not n2 or len(n2) < 3 or not (nm in n2 or n2 in nm): continue
            if pd.isna(main) or pd.isna(r["main"]) or abs(r["main"] - main) <= 50: ex.append(gk)
    win = g[(g["dt"] >= cut - pd.Timedelta(days=730)) & ((g["size"] - area).abs() <= 6)]
    app = win[win["gk"].isin(ex)]
    lot = win[win["bunji"] == bun]
    lot_by = g[g["bunji"] == bun]["by"].dropna()
    by0 = float(lot_by.mode().iloc[0]) if len(lot_by) else None
    myc = cha(nm) if nm else None
    def keep(r):
        if r["bunji"] == bun: return True
        gc = cha(r["danji"])
        if (myc or gc) and myc != gc: return False
        if by0 is not None: return pd.notna(r["by"]) and abs(r["by"] - by0) <= 3
        return r["main"] == main
    fix = app[app.apply(keep, axis=1)] if len(app) else app
    out[c["id"]] = {"app": int(len(app)), "lot": int(len(lot)), "fix": int(len(fix)), "far": int((app["main"] != main).sum()) if len(app) else 0, "how": how, "groups": len(ex)}
json.dump(out, open("villa-merge.json", "w"))
print("완료", len(out), "앱≠정확번지", sum(1 for v in out.values() if v["app"] != v["lot"]), "앱≠수정안", sum(1 for v in out.values() if v["app"] != v["fix"]), flush=True)
