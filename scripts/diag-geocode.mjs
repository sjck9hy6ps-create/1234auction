/* 좌표 실패 원인 진단(2026-12-12): DB를 읽지 않고 실패한 주소 몇 개를 카카오에 직접 물어 단계별 결과를 보여 줌 */
const KEY = process.env.KAKAO_REST_API_KEY?.trim();
async function kf(url) { const r = await fetch(url, { headers: { Authorization: `KakaoAK ${KEY}` } }); const t = await r.text(); let j = null; try { j = JSON.parse(t); } catch (e) {} return { status: r.status, json: j, raw: t.slice(0, 200) }; }
const SIDO_BY_CODE = { '11': '서울', '26': '부산', '27': '대구', '28': '인천', '29': '광주', '30': '대전', '31': '울산', '36': '세종', '41': '경기', '42': '강원', '51': '강원', '43': '충북', '44': '충남', '45': '전북', '52': '전북', '46': '전남', '12': '전남광주', '47': '경북', '48': '경남', '50': '제주' };
function sameSidoAsRegion(regionName, sigunguCd) {
  const s = String(regionName || '').trim().split(' ')[0];
  const want = s.startsWith('전남광주') ? '전남광주' : s.slice(0, 2);
  const got = SIDO_BY_CODE[String(sigunguCd || '').slice(0, 2)];
  if (!got) return true; // 모르는 코드면 막지 않음
  if (want === got) return true;
  const gj = (x) => x === '광주' || x === '전남' || x === '전남광주';
  return gj(want) && gj(got);
}
let geoTrace = 0;

const SITE = process.env.SITE_URL || "https://1234auction.vercel.app", SEC = (process.env.COLLECT_PROXY_SECRET || "").trim();
console.log("프록시 비밀 길이:", SEC.length);
const CASES = [["parcel", "대구광역시 달서구 본리동 300-1"], ["parcel", "대구광역시 달서구 본리동 300-5"], ["parcel", "울산광역시 북구 명촌동 85"], ["parcel", "부산광역시 부산진구 전포동 323-6"], ["parcel", "대구광역시 북구 복현동 210-1"], ["road", "대구광역시 달서구 당산로 7"], ["parcel", "서울특별시 강남구 역삼동 737"]];
for (const [type, q] of CASES) {
  const url = `${SITE}/api/get-house?action=vworldProxy&secret=${encodeURIComponent(SEC)}&kind=address&service=address&request=getcoord&version=2.0&crs=epsg:4326&refine=true&simple=false&format=json&type=${type}&address=${encodeURIComponent(q)}`;
  try {
    const r = await fetch(url); const w = await r.json(); let j = null; try { j = JSON.parse(w.body || "{}"); } catch (e) {}
    const st = j?.response?.status, pt = j?.response?.result?.point, rf = j?.response?.refined?.text;
    console.log(`[vworld ${type}] "${q}" → 프록시 ${r.status}/vworld ${w.status} · ${st}${pt ? ' · ' + pt.y + ',' + pt.x : ''}${rf ? ' · ' + rf : ''}${st !== 'OK' ? ' · ' + JSON.stringify(w).slice(0, 200) : ''}`);
  } catch (e) { console.log(`[vworld ${type}] "${q}" → 오류 ${String(e).slice(0, 100)}`); }
  await new Promise((r) => setTimeout(r, 400));
}
