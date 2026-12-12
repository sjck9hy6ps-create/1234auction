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

const CASES = [["울산 북구", "울산 북구 명촌동 BL-85"], ["울산 동구", "울산 동구 옥류로 5-1"], ["부산 부산진구", "부산 부산진구 전포동 323-6"], ["부산 부산진구", "부산 부산진구 진남로 347 323-6"], ["대구 달서구", "대구 달서구 본리동 300-1"], ["대구 달서구", "대구 달서구 당산로 7 300-1"], ["대구 북구", "대구 북구 복현동 210-1"], ["서울 강남구", "서울 강남구 역삼동 737"]];
for (const [region, q] of CASES) {
  for (const kind of ["address", "keyword"]) {
    const r = await kf(`https://dapi.kakao.com/v2/local/search/${kind}.json?query=${encodeURIComponent(q)}`);
    const doc = r.json?.documents?.[0];
    console.log(`[${kind}] "${q}" → status ${r.status} · 결과 ${r.json?.documents?.length ?? 'n/a'}건 ${doc ? '· 첫 결과 ' + (doc.address_name || doc.place_name) + ' (' + doc.y + ',' + doc.x + ')' : '· ' + r.raw}`);
    if (doc) {
      const g = await kf(`https://dapi.kakao.com/v2/local/geo/coord2regioncode.json?x=${doc.x}&y=${doc.y}`);
      const b = (g.json?.documents || []).find((d) => d.region_type === 'B');
      const sg = b?.code?.slice(0, 5);
      console.log(`     법정동: status ${g.status} · ${b ? b.region_1depth_name + ' ' + b.region_2depth_name + ' 코드 ' + b.code : g.raw} · 시도 일치(단지 지역 "${region}") ${b ? sameSidoAsRegion(region, sg) : 'n/a'}`);
    }
    await new Promise((r) => setTimeout(r, 300));
  }
}
