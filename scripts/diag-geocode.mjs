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

const CASES = ["달서구청", "부산진구청", "울산 북구청", "수원시청", "분당구청", "청주시청", "세종시청", "춘천시청", "전주시청", "창원시청", "제주시청", "구미시청", "포항시청", "천안시청", "서울 강남구 역삼동 737", "수원시 팔달구 인계동 1", "달서구 본리동 300-1"];
for (const q of CASES) {
  for (const kind of ["keyword", "address"]) {
    const r = await kf(`https://dapi.kakao.com/v2/local/search/${kind}.json?query=${encodeURIComponent(q)}`);
    const doc = r.json?.documents?.[0];
    console.log(`[${kind}] "${q}" → ${r.status} · ${r.json?.documents?.length ?? 'n/a'}건 ${doc ? '· ' + (doc.address_name || '') + ' | ' + (doc.road_address_name || doc.road_address?.address_name || '') : ''}`);
    await new Promise((r) => setTimeout(r, 250));
  }
}
