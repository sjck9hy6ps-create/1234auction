/* ════════════════════════════════════
   전체 지역 좌표/법정동코드/건축물대장 웜업 스크립트 (최종 통합본)
   - house_trades(아파트), villa_trades(연립다세대) 테이블에서 고유 단지를 뽑아
     아직 complex_coords에 없는 것만 카카오 REST API로 지오코딩 + 법정동코드 조회 → 저장
   - 좌표를 구한 단지는 이어서 배포된 /api/get-building 을 호출해 건축물대장도 함께 캐시
     (단독/다가구는 원래 앱에서도 지오코딩·건축물대장 대상이 아니라 웜업에서도 제외)
   - 이미 좌표는 있지만 건축물대장이 아직 없는 단지는 좌표 재조회 없이
     건축물대장만 따로 재시도합니다 (좌표 캐시 여부와 건축물대장 캐시 여부를
     독립적으로 추적 - 예전에 있던 "좌표는 성공했는데 건축물대장만 계속
     빠짐" 버그 수정본입니다).
   - 카카오 API 일일 할당량이 소진되면(429 반복 또는 400+code:-10) 즉시
     감지해서 남은 대상을 헛되이 호출하지 않고 깔끔하게 중단합니다.
   - 이미 처리된 단지는 건너뛰므로, 시간이 부족해 중간에 멈춰도 다시
     실행하면 이어서 처리됩니다.
   ⚠️ 건축물대장(get-building)은 PUBLIC_DATA_API_KEY 하나를 이 웜업 스크립트와
      낮 시간 실사용(브라우저에서 매물 패널 열 때)이 함께 나눠 씁니다. 전국
      단위로 밀린 백로그가 많으면, 이 스크립트가 새벽에 그날 할당량을 혼자
      다 써버려서 낮에 실사용할 때 정작 할당량이 없는 상황이 생길 수 있습니다
      (2026-07 실사용 중 "API limit has been exceeded" 반복 발생으로 확인됨).
      그래서 건축물대장 웜업 호출 수에 실행당 상한(MAX_BUILDING_WARMUP_PER_RUN)을
      둬서, 낮 시간용 할당량을 항상 일부 남겨두도록 했습니다. 상한에 도달하면
      나머지는 다음 실행(다음날 새벽)으로 넘어가며, 이미 처리된 건 건너뛰므로
      결국엔 전부 처리됩니다 - 그냥 하루에 몰아서 처리하지 않을 뿐입니다.
   ⚠️ 2026-09(사용자 피드백): 두 가지를 고쳤습니다.
      1) house_trades처럼 행이 아주 많은 테이블을 OFFSET(.range()) 페이지네이션으로 돌면
         뒤쪽 페이지일수록 앞부분을 다 스캔하고 버리는 비용이 커져 statement_timeout에
         걸리기 쉬웠고, 실패하면 그 지점에서 조용히 "부분 목록"만으로 계속 진행되고
         있었습니다 - id 기준 키셋(커서) 페이지네이션으로 바꿔 이 문제의 근본 원인을
         없앴습니다(fetchDistinctComplexes/fetchExistingCoords 참고).
      2) 좌표 웜업(coordTargets) 단계가 매번 건축물대장 웜업 한도(MAX_BUILDING_WARMUP_PER_RUN)
         전체를 먼저 써버려서, "좌표는 있지만 건축물대장만 없는" 재시도 대상이 매 실행
         0건 처리된 채 계속 이월되고 있었습니다 - 이 재시도 대상을 좌표 웜업보다 먼저,
         한도의 절반을 예약해서 처리하도록 순서를 바꿔 매 실행마다 반드시 진행되게
         했습니다(processBuildingOnlyBatch 참고).
   ⚠️ 2026-09(사용자가 공유해준 data.go.kr 활용신청 현황): get-building.js가 부르는
      건축HUB 세부 API 4개(getBrTitleInfo/getBrHsprcInfo/getBrFlrOulnInfo/
      getBrExposPubuseAreaInfo) 모두 일일 트래픽 한도가 각각 10,000건임을 확인했습니다.
      건물 1건 조회 = 4개 API 각 1회 소모(1:1)이므로 실질 하루 한도는 약 10,000건 -
      예전엔 이 숫자를 몰라 500건(5%)으로만 보수적으로 잡았던 걸, 낮 시간 실사용 몫
      (6,000건 이상)을 넉넉히 남기면서 MAX_BUILDING_WARMUP_PER_RUN을 4,000건으로
      올렸습니다. 대신 한도가 8배 늘어난 만큼 순차 처리로는 실행시간이 너무 길어져
      processBuildingOnlyBatch를 동시처리(BUILDING_CONCURRENCY=6)로 바꿨습니다.
════════════════════════════════════ */
import { createClient } from '@supabase/supabase-js';
import ws from 'ws';
const supabase = createClient(
  process.env.SUPABASE_URL?.trim(),
  process.env.SUPABASE_SERVICE_ROLE_KEY?.trim(),
  {
    auth: { persistSession: false },
    // Node 20은 네이티브 WebSocket이 없어 Realtime 클라이언트 초기화가 실패함 → ws로 우회
    realtime: { transport: ws },
  }
);
const KAKAO_REST_KEY = process.env.KAKAO_REST_API_KEY?.trim();
// 2026-12-12 시작 점검: 카카오 키가 실제로 주소를 찾아 주는지 먼저 한 번 확인(전부 실패하는데 1시간 반 돌고서야 알던 문제). 응답을 그대로 보여 주고, 못 찾으면 바로 끝냄
{
  const tr = await fetch('https://dapi.kakao.com/v2/local/search/address.json?query=' + encodeURIComponent('서울 중구 세종대로 110'), { headers: { Authorization: `KakaoAK ${KAKAO_REST_KEY}` } }).catch((e) => ({ status: 'ERR ' + e.message, text: async () => '' }));
  const tt = await tr.text();
  console.log(`🔎 카카오 자체 점검: status ${tr.status} · 키 길이 ${(KAKAO_REST_KEY || '').length} · 응답 ${String(tt).slice(0, 300)}`);
  if (tr.status !== 200 || !/"documents":\[\{/.test(tt)) { console.error('🛑 카카오 주소 검색이 정상 응답하지 않아 중단합니다(위 응답 확인).'); process.exit(1); }
}
const SITE_URL = (process.env.SITE_URL?.trim()) || 'https://1234auction.vercel.app';
const DELAY_MS = 250;          // 카카오 REST API 호출 사이 간격 (레이트리밋 안전 마진)
const BUILDING_DELAY_MS = 300; // 건축물대장만 재시도할 때 동시처리 워커 사이 시작 간격(레이트리밋 안전마진)
const BUILDING_CONCURRENCY = 6; // 건축물대장 재시도 동시 처리 수 - 아래 MAX_BUILDING_WARMUP_PER_RUN
                                 // 상향에 맞춰 순차(1개씩)로는 실행시간이 너무 길어져 동시처리로 전환.
const CONCURRENCY = 3;         // 동시 처리 단지 수
const PAGE_SIZE = 1000;        // Supabase 페이지네이션 단위
// ⚠️ 2026-09(사용자가 공유해준 data.go.kr 활용신청 현황): get-building.js 한 번 호출이
// 내부적으로 건축HUB의 getBrTitleInfo/getBrHsprcInfo/getBrFlrOulnInfo/getBrExposPubuseAreaInfo
// 4개 세부 API를 동시에 부르는데(각 API 일일 트래픽 10,000건, PUBLIC_DATA_API_KEY로 공유),
// 이 4개가 전부 같은 만큼(1:1) 소모되니 사실상 "하루 10,000번 건물 조회"까지 여유가 있음.
// 예전엔 이 숫자를 몰라서 500건(전체의 5%)으로만 아주 보수적으로 잡았었는데, 실제 한도를
// 알고 나니 너무 낮았음 - 낮 시간 실사용(개인 앱이라 하루 수십~수백 건 수준으로 추정)에
// 넉넉한 여유(10,000건 중 6,000건 이상)를 남기면서도 19,623건 백로그를 며칠 안에 털어낼 수
// 있도록 4,000건으로 올림. 그래도 환경변수로 조절 가능하게 유지함(필요시 낮추거나 더 올릴 수 있음).
// 2026-10-13(사용자: 평일은 출퇴근으로 빌라를 볼 수 없고 주말에만 확인) - 평일(한국 시각 월~금)에는 낮 사용 몫이 거의 필요 없어 상한을 최대로(8,000건: 하루 한도 1만 건 중 입찰물건 대장 수집 최대 1,500건 + 여유 500건을 남김),
// 주말(토·일)은 낮에 앱을 쓰므로 예전처럼 3,000건. 건축HUB 한도 초과 응답이 오면 어느 경우든 그 자리에서 멈춤. 한도는 한국 시각 자정에 새로 시작하므로 실행 시각의 한국 요일로 정함.
const KST_DOW = new Date(Date.now() + 9 * 3600 * 1000).getUTCDay(); // 0 일 ~ 6 토
const IS_WEEKDAY_KST = KST_DOW >= 1 && KST_DOW <= 5;
const MAX_BUILDING_WARMUP_PER_RUN = parseInt(process.env.MAX_BUILDING_WARMUP_PER_RUN || (IS_WEEKDAY_KST ? '8000' : '3000'), 10); // 2026-10-11: 5000→3000(하루 한도가 오전에 바닥나 입찰물건 수집·낮 사용분이 부족했음). 2026-10-10: 7000→5000(00:10 입찰물건 수집이 최대 1500건 먼저 씀 → 낮 사용분 약 3,500건 남김). 이전 2026-10: 4000→7000(한도 초과 시 자동 중단되므로 새벽 3시 실행이 그날 할당량 대부분을 쓰고, 낮 사용분 약 3천 건 남김)
let buildingWarmupCount = 0;
const sleep = ms => new Promise(r => setTimeout(r, ms));
/* ── 호출 제한 대응 ──
   카카오 로컬 API의 "일일 할당량 초과"는 429가 아니라 HTTP 400 + code:-10
   으로 내려옵니다. 이 경우는 초당 제한이 아니라 오늘 할당량이 완전히
   소진된 것이므로, 재시도해도 절대 풀리지 않습니다 → 즉시 감지해서
   바로 중단합니다 (그렇지 않으면 남은 대상 전부에 대해 헛되이 계속
   호출하며 전부 "못 찾음"으로 오판하게 됩니다). 429가 연속으로 여러 번
   나는 경우도 같은 방식으로 안전하게 중단 처리합니다. */
let consecutive429 = 0;
const MAX_CONSECUTIVE_429 = 5;
let quotaExhausted = false;
let debugLogCount = 0;
async function kakaoFetch(url) {
  if (quotaExhausted) return null;
  let res;
  try {
    res = await fetch(url, { headers: { Authorization: `KakaoAK ${KAKAO_REST_KEY}` } });
  } catch (e) {
    console.error('❌ 카카오 API 네트워크 오류:', e.message);
    return null;
  }
  if (res.status === 429) {
    consecutive429++;
    console.error(`⚠️  카카오 API 호출 제한(429) 감지 (연속 ${consecutive429}회)`);
    if (consecutive429 >= MAX_CONSECUTIVE_429 && !quotaExhausted) {
      stopForQuota('호출 제한(429)이 계속 걸림');
    }
    return null;
  }
  if (res.status === 400) {
    let body = null;
    try { body = await res.json(); } catch (e) { /* ignore */ }
    if (body && (body.code === -10 || /API limit has been exceeded/i.test(body.message || ''))) {
      stopForQuota('일일 호출 할당량 초과 (code -10)');
      return null;
    }
    if (debugLogCount < 5) { debugLogCount++; console.error(`❌ 카카오 400 응답(할당량 아님) - ${url.slice(0, 160)} / 본문: ${JSON.stringify(body).slice(0, 200)}`); }
    return null;
  }
  consecutive429 = 0;
  if (!res.ok) {
    if (debugLogCount < 3) {
      debugLogCount++;
      let bodyText = '';
      try { bodyText = await res.text(); } catch (e) { bodyText = '(본문 읽기 실패)'; }
      console.error(`❌ 카카오 API 실패 (원인불명) - status:${res.status}, url:${url}`);
      console.error(`   응답 본문: ${bodyText.slice(0, 300)}`);
    }
    return null;
  }
  try {
    return await res.json();
  } catch (e) {
    return null;
  }
}
function stopForQuota(reason) {
  if (quotaExhausted) return;
  quotaExhausted = true;
  console.error(`\n🛑 ${reason} → 여기서 중단합니다.`);
  console.error(`   ⚠️  이 할당량은 앱(App) 단위라서, 실제 서비스 화면(브라우저)의 카카오맵 주소 검색도 같이 막혀 있을 수 있습니다.`);
  console.error(`   이미 처리된 단지는 저장되어 있으니, 할당량이 초기화된 뒤(보통 자정 기준) workflow를 다시 실행하면 남은 단지부터 이어서 처리됩니다.\n`);
}
// ⚠️ 2026-10(#504): 앱(index.html)은 get-house가 정규화한 값으로 키를 만듦 - 본번(main_num)이 비면 0,
// 부번(sub_num)이 비면 빈 값. 예전엔 여기서 DB 원본(빈 본번 → 빈 칸)으로 키를 만들어 저장해서, 같은
// 건물인데 앱이 "…||0|"로 찾고 DB엔 "…|||"로 있어 좌표가 있어도 배지가 안 떴음. 이제 앱과 같은 규칙으로
// 저장하고, 예전 방식 키(buildLegacyCacheKey)로 이미 저장된 좌표도 "있음"으로 인정함.
function buildCacheKey(dong, danji, bunji, roadName, mainNum, subNum) {
  return [dong || '', danji || '', bunji || '', roadName || '', mainNum || 0, subNum || ''].join('|').toLowerCase();
}
function buildLegacyCacheKey(dong, danji, bunji, roadName, mainNum, subNum) {
  return [dong, danji, bunji, roadName, mainNum, subNum].join('|').toLowerCase();
}
const legacyKeyOf = (row) => buildLegacyCacheKey(row.dong, row.danji, row.bunji, row.road_name, row.main_num, row.sub_num);
/* 건축물대장 캐시 키 (get-building.js가 building_info에 저장할 때 쓰는 유니크 키와 동일한 개념) */
function computeBunJi(row) {
  let main = null, sub = null;
  if (row.bunji) {
    const parts = String(row.bunji).split('-');
    const m1 = parseInt(parts[0], 10);
    const m2 = parts[1] !== undefined ? parseInt(parts[1], 10) : null;
    main = Number.isNaN(m1) ? null : m1;
    sub = (m2 === null || Number.isNaN(m2) || m2 === 0) ? null : m2;
  }
  if (!main && row.road_name && row.main_num) { main = row.main_num; sub = row.sub_num; }
  if (!main) return null;
  return { bun: String(main).padStart(4, '0'), ji: String(sub || 0).padStart(4, '0') };
}
function buildBuildingKey(sigunguCd, bjdongCd, bun, ji, bldNm) {
  return [sigunguCd, bjdongCd, bun, ji, (bldNm || '').trim()].join('|');
}
/* ── 테이블에서 고유 단지 목록(주소 관련 컬럼만) 페이지네이션으로 전부 뽑아 dedupe ──
   ⚠️ 2026-09(사용자 피드백: 실행 로그에 "house_trades 조회 에러: canceling statement
   due to statement timeout"가 찍히고 그 뒤로 조용히 부분 목록만으로 계속 진행됨을 발견):
   원래는 .range(from, from+999)로 OFFSET 기반 페이지네이션을 했는데, house_trades처럼
   행이 아주 많은 테이블에서는 오프셋이 커질수록 Postgres가 앞부분을 다 스캔하고
   버리는 비용이 계속 늘어나(전형적인 "깊은 OFFSET 페이지네이션" 문제) 뒤쪽 페이지에서
   service_role의 statement_timeout(30s, migration_service_role_timeout.sql 참고)에
   걸리기 쉬웠음. 그리고 실패하면 그 지점에서 바로 break해서 "그 뒤 오프셋에 있던 단지들"이
   그날 목록에서 통째로 누락됐는데도 로그상 개수만 보면 정상 완료처럼 보였음.
   → id 기준 키셋(커서) 페이지네이션(.gt('id', lastId).order('id').limit(n))으로 바꿔서
   페이지 비용이 오프셋 크기와 무관하게 항상 비슷하게 유지되도록 함 - 애초에 이 타임아웃의
   근본 원인을 없앰. 그래도 일시적 오류(네트워크 등)가 나면 페이지 크기를 절반씩 줄여가며
   몇 차례 재시도하고, 그래도 안 되면 그 지점에서 멈추되 "부분 목록"이라는 걸 명확히 로그로
   남김(예전처럼 조용히 넘어가지 않음). */
async function fetchDistinctComplexes(table) {
  const map = new Map();
  let lastId = 0;
  let pageSize = PAGE_SIZE;
  const MAX_ATTEMPTS_PER_PAGE = 4;
  while (true) {
    let data = null, error = null, attemptSize = pageSize;
    for (let attempt = 1; attempt <= MAX_ATTEMPTS_PER_PAGE; attempt++) {
      const res = await supabase
        .from(table)
        .select('id,region,dong,danji,bunji,road_name,main_num,sub_num')
        .gt('id', lastId)
        .order('id', { ascending: true })
        .limit(attemptSize);
      data = res.data; error = res.error;
      if (!error) break;
      console.error(`⚠️  ${table} 조회 실패(id>${lastId}, 페이지크기 ${attemptSize}, 시도 ${attempt}/${MAX_ATTEMPTS_PER_PAGE}): ${error.message}`);
      attemptSize = Math.max(50, Math.floor(attemptSize / 2)); // 다음 시도는 더 작은 페이지로
      await sleep(1000 * attempt);
    }
    if (error) {
      console.error(`❌ ${table} 조회 에러: id>${lastId} 지점에서 ${MAX_ATTEMPTS_PER_PAGE}회 재시도 후에도 실패 - 이 지점부터는 이번 실행에서 건너뜁니다(⚠️ 부분 목록):`, error.message);
      break;
    }
    if (!data || data.length === 0) break;
    for (const row of data) {
      const key = buildCacheKey(row.dong, row.danji, row.bunji, row.road_name, row.main_num, row.sub_num);
      const ex0 = map.get(key);
      if (!ex0) { row._n = 1; map.set(key, row); } else ex0._n++; // 거래 건수(2026-10-13: 거래 많은 건물부터 대장 연결)
      lastId = row.id;
    }
    if (data.length < attemptSize) break;
    pageSize = PAGE_SIZE; // 다음 페이지는 원래 크기로 복귀 (이전 페이지에서만 줄었을 수 있으므로)
  }
  return map;
}
/* ── 이미 캐시된 좌표: cache_key → {lat,lon,sigunguCd,bjdongCd} ──
   ⚠️ 2026-09: complex_coords도 house_trades와 같은 id 컬럼 구조(complex_coords_table.sql
   참고)라 같은 깊은 OFFSET 페이지네이션 위험이 있음 - 25만건을 이미 넘어 계속 느는
   테이블이라 미리 id 기준 키셋 페이지네이션으로 바꿔둠(fetchDistinctComplexes 상단
   주석 참고 - 같은 문제, 같은 해법). */
async function fetchExistingCoords() {
  const map = new Map();
  let lastId = 0;
  while (true) {
    const { data, error } = await supabase
      .from('complex_coords')
      .select('id,cache_key,lat,lon,sigungu_cd,bjdong_cd')
      .gt('id', lastId)
      .order('id', { ascending: true })
      .limit(PAGE_SIZE);
    if (error) { console.error('❌ complex_coords 조회 에러:', error.message); break; }
    if (!data || data.length === 0) break;
    data.forEach(r => { map.set(r.cache_key, { lat: r.lat, lon: r.lon, sigunguCd: r.sigungu_cd, bjdongCd: r.bjdong_cd }); lastId = r.id; });
    if (data.length < PAGE_SIZE) break;
  }
  return map;
}
/* ── 이미 캐시된 건축물대장 조합(sigunguCd|bjdongCd|bun|ji|bldNm) 전부 가져오기 ── */
async function fetchExistingBuildingKeys() {
  const set = new Set();
  let from = 0;
  while (true) {
    const { data, error } = await supabase
      .from('building_info')
      .select('sigungu_cd,bjdong_cd,bun,ji,bld_nm')
      .range(from, from + PAGE_SIZE - 1);
    if (error) { console.error('❌ building_info 조회 에러:', error.message); break; }
    if (!data || data.length === 0) break;
    data.forEach(r => set.add(buildBuildingKey(r.sigungu_cd, r.bjdong_cd, r.bun, r.ji, r.bld_nm)));
    if (data.length < PAGE_SIZE) break;
    from += PAGE_SIZE;
  }
  return set;
}
/* ── 카카오 REST 주소 검색 ── */
async function kakaoAddressSearch(query) {
  const url = `https://dapi.kakao.com/v2/local/search/address.json?query=${encodeURIComponent(query)}`;
  const json = await kakaoFetch(url);
  const doc = json?.documents?.[0];
  if (!doc) return null;
  return { lat: parseFloat(doc.y), lon: parseFloat(doc.x) };
}
/* ── 카카오 REST 키워드(장소) 검색 - 주소 검색 실패 시 fallback ── */
async function kakaoKeywordSearch(query) {
  const url = `https://dapi.kakao.com/v2/local/search/keyword.json?query=${encodeURIComponent(query)}`;
  const json = await kakaoFetch(url);
  const doc = json?.documents?.[0];
  if (!doc) return null;
  return { lat: parseFloat(doc.y), lon: parseFloat(doc.x) };
}
/* ── 카카오 REST 좌표 → 법정동코드 ── */
async function kakaoCoordToRegionCode(lat, lon) {
  const url = `https://dapi.kakao.com/v2/local/geo/coord2regioncode.json?x=${lon}&y=${lat}`;
  const json = await kakaoFetch(url);
  const b = (json?.documents || []).find(d => d.region_type === 'B');
  if (!b || !b.code || b.code.length < 10) return null;
  return { sigunguCd: b.code.slice(0, 5), bjdongCd: b.code.slice(5, 10) };
}
/* ── 클라이언트의 buildGeocodeCandidates()와 동일한 우선순위 ──
   1) 동 + 지번   2) 동 + 단지명   3) (아파트만) 도로명 + 본번(-부번) */
function buildCandidates(row, buildingType) {
  const region = (row.region || '').trim();
  const dong = (row.dong || '').trim();
  const danji = (row.danji || '').trim();
  const bunji = (row.bunji || '').trim();
  const road = (row.road_name || '').trim();
  const main = row.main_num;
  const sub = row.sub_num;
  const candidates = [];
  if (dong && bunji) candidates.push(`${region} ${dong} ${bunji}`.trim());
  if (dong && danji) candidates.push(`${region} ${dong} ${danji}`.trim());
  if (buildingType === 'apt' && road && main) {
    let addr = `${road} ${main}`;
    if (sub && sub !== 0) addr += `-${sub}`;
    candidates.push(`${region} ${addr}`.trim());
  }
  return candidates;
}
// 2026-10(좌표 점검: 김해 단지가 부산에, 김포 단지가 인천·서울에 찍힘): 주소·키워드 검색 첫 결과를 확인 없이 쓰던 것을
// 좌표의 법정동코드 시도가 그 단지 지역(시도)과 같을 때만 쓰도록 바꿈. 다르면 다음 후보로.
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
let geoTrace = 0, nameFallbackOk = 0, nearLotOk = 0;
async function kakaoKeywordDocs(query) {
  const json = await kakaoFetch(`https://dapi.kakao.com/v2/local/search/keyword.json?query=${encodeURIComponent(query)}`);
  return json?.documents || [];
}
async function geocodeComplex(row, buildingType) {
  const candidates = buildCandidates(row, buildingType);
  for (const q of candidates) {
    if (!q || q.length < 2) continue;
    for (const finder of [kakaoAddressSearch, kakaoKeywordSearch]) {
      const coord = await finder(q);
      await sleep(DELAY_MS);
      if (!coord) { if (geoTrace < 10) { geoTrace++; console.log(`   🔬 ${finder.name} 결과 없음: ${q}`); } continue; }
      const region = await kakaoCoordToRegionCode(coord.lat, coord.lon);
      await sleep(DELAY_MS);
      if (geoTrace < 10) { geoTrace++; console.log(`   🔬 ${finder.name} "${q}" → 좌표 ${coord.lat},${coord.lon} · 법정동 ${JSON.stringify(region)} · 시도 일치 ${region ? sameSidoAsRegion(row.region, region.sigunguCd) : 'n/a'} (단지 지역 ${row.region})`); }
      if (region && !sameSidoAsRegion(row.region, region.sigunguCd)) continue; // 다른 시도 결과는 버림
      return { ...coord, region, via: '지번·도로명' };
    }
  }
  // 2026-12-12 보강: 지번·도로명 검색이 안 되는 단지(블록·빌라·번지 오류)는 '이름'으로 찾음.
  // 괄호·끝 숫자·'맨션/아파트' 같은 군더더기를 뗀 이름으로 키워드 검색 → 결과 주소가 같은 시군구·같은 동일 때만 채택(다른 동네 같은 이름 방지)
  const danji = (row.danji || '').trim(), toks = String(row.region || '').trim().split(/\s+/), dongN = (row.dong || '').trim();
  if (danji && toks.length >= 2) {
    const base = danji.replace(/\([^)]*\)/g, '').trim();
    const names = [...new Set([base, base.replace(/(맨션|아파트|빌라|빌리지|주택|타운)$/, '').trim(), base.replace(/\d+(차|단지)?$/, '').trim()])].filter((v) => v.length >= 2);
    for (const nm of names) {
      const docs = await kakaoKeywordDocs(`${row.region} ${nm}`);
      await sleep(DELAY_MS);
      for (const d of docs) {
        const addr = String(d.address_name || '');
        if (!toks.slice(1).every((t) => addr.includes(t))) continue;
        if (dongN && !addr.includes(dongN)) continue;
        if (!/주거시설|아파트|빌라|주택/.test(String(d.category_name || ''))) continue;   // 2026-12-13: 이름만 비슷한 가게·주유소를 잡은 사례(동방빌라→동방석유) - 주거시설만 채택
        const coord = { lat: parseFloat(d.y), lon: parseFloat(d.x) };
        const region = await kakaoCoordToRegionCode(coord.lat, coord.lon);
        await sleep(DELAY_MS);
        if (region && !sameSidoAsRegion(row.region, region.sigunguCd)) continue;
        nameFallbackOk++;
        if (nameFallbackOk <= 5) console.log(`   🧭 이름 검색으로 찾음: ${row.region} ${dongN} ${danji} → ${d.place_name} (${addr})`);
        return { ...coord, region, via: '이름', place: `${d.place_name} (${d.address_name})` };
      }
    }
  }
  // 2026-12-12 보강 2: 신고 지번이 카카오 지번 목록에 없는 경우(합필·분필·신고 지번 오기 - 예: 대구 본리동 성당보성은 신고 300-1, 실제 300-5, 카카오는 300-3·300-4만 있음)
  // 같은 본번의 가까운 부번(±1~±6)·본번만을 차례로 찾아 같은 동 안의 가까운 필지 좌표를 씀(한 블록 안, 수십~백여 m 오차 - 생활권·법정동 판단에는 충분)
  const bj = String(row.bunji || '').trim(), mm = bj.match(/^(\d+)(?:-(\d+))?$/);
  if (mm && dongN && toks.length >= 2) {
    const mainN = parseInt(mm[1], 10), subN = mm[2] ? parseInt(mm[2], 10) : 0, tried = new Set([bj]);
    const order = [];
    for (let k = 1; k <= 6; k++) { if (subN + k <= 99) order.push(`${mainN}-${subN + k}`); if (subN - k >= 1) order.push(`${mainN}-${subN - k}`); }
    order.push(String(mainN));
    for (const cand of order) {
      if (tried.has(cand)) continue; tried.add(cand);
      const q = `${row.region} ${dongN} ${cand}`;
      const coord = await kakaoAddressSearch(q);
      await sleep(DELAY_MS);
      if (!coord) continue;
      const region = await kakaoCoordToRegionCode(coord.lat, coord.lon);
      await sleep(DELAY_MS);
      if (region && !sameSidoAsRegion(row.region, region.sigunguCd)) continue;
      nearLotOk++;
      if (nearLotOk <= 5) console.log(`   📍 이웃 필지 좌표 사용: ${row.region} ${dongN} ${bj} → ${cand}`);
      return { ...coord, region, via: `이웃 필지 ${cand}` };
    }
  }
  return null;
}
async function saveCoord(cacheKey, lat, lon, sigunguCd, bjdongCd) {
  const { error } = await supabase.from('complex_coords').upsert({
    cache_key: cacheKey, lat, lon,
    sigungu_cd: sigunguCd || null, bjdong_cd: bjdongCd || null,
  }, { onConflict: 'cache_key' });
  if (error) console.error('❌ complex_coords 저장 에러:', error.message);
}
/* ── 건축물대장 웜업: 이미 배포된 /api/get-building을 그대로 호출 →
      그 안에서 알아서 building_info 테이블에 캐시해줌 (로직 중복 없이 재사용)
      ⚠️ 실행당 MAX_BUILDING_WARMUP_PER_RUN 개까지만 호출하고, 넘어가면
      스킵함 (호출 자체를 안 하므로 building_info에 저장도 안 되고, 다음
      실행 때 "아직 캐시 안 된 것"으로 다시 잡혀서 이어서 처리됨) ── */
async function warmBuildingInfo(row, sigunguCd, bjdongCd) {
  if (buildingWarmupCount >= MAX_BUILDING_WARMUP_PER_RUN) return;
  const bunJi = computeBunJi(row);
  if (!bunJi) return;
  buildingWarmupCount++;
  const url = `${SITE_URL}/api/get-building?sigunguCd=${sigunguCd}&bjdongCd=${bjdongCd}`
    + `&bun=${bunJi.bun}&ji=${bunJi.ji}&bldNm=${encodeURIComponent(row.danji || '')}`;
  try {
    const r = await fetch(url, { signal: AbortSignal.timeout(15000) });
    const j = await r.json().catch(() => null);
    // ⚠️ 2026-10: 건축HUB 일일 한도를 넘기면 이후 호출은 전부 실패하므로 이번 실행의 건축물대장 웜업을 멈춤
    // (예전엔 한도 초과 응답을 "건물 없음"으로 캐시하며 계속 호출했음 - get-building.js 주석 참고)
    if (j && j.quotaExceeded) {
      if (buildingWarmupCount < MAX_BUILDING_WARMUP_PER_RUN) console.log(`⛔ 건축HUB 일일 한도 초과 - 건축물대장 웜업 중단(${buildingWarmupCount}건 시도)`);
      buildingWarmupCount = MAX_BUILDING_WARMUP_PER_RUN;
    }
  } catch (e) {
    console.error('❌ 건축물대장 웜업 실패:', e.message);
  }
}
async function processQueue(items, worker, concurrency) {
  let idx = 0, done = 0;
  const total = items.length;
  async function runOne() {
    while (idx < items.length) {
      if (quotaExhausted) return; // 할당량 소진 시 남은 큐 처리 중단 (Actions 시간 낭비 방지)
      const item = items[idx++];
      await worker(item);
      done++;
      if (done % 50 === 0 || done === total) console.log(`   진행: ${done}/${total}`);
    }
  }
  await Promise.all(Array.from({ length: concurrency }, runOne));
}
/* 저장한 좌표 재검사(2026-12-13): 이름 검색이 주유소 같은 엉뚱한 곳을 잡은 것을 찾음. 최근에 저장한 좌표(id 큰 것)를 지금의 엄격한 방법으로 다시 찾아 비교.
   RECHECK_LAST=건수 → 점검만(목록 출력·저장), RECHECK_APPLY=1 → 저장해 둔 목록대로만 삭제·교체 */
const RECHECK_ROW = 'warmup|coord-recheck';
const meters = (a, b) => Math.hypot((a.lat - b.lat) * 111000, (a.lon - b.lon) * 88800);
async function recheckCoords() {
  if (process.env.RECHECK_APPLY === '1') {
    const { data } = await supabase.from('leader_follower_cache').select('payload').eq('id', RECHECK_ROW).maybeSingle();
    const list = (data && data.payload && data.payload.list) || [];
    if (!list.length) { console.error('저장된 점검 목록이 없어요'); process.exit(1); }
    let del = 0, upd = 0;
    for (const it of list) {
      if (it.act === '삭제') { const { error } = await supabase.from('complex_coords').delete().eq('cache_key', it.key).eq('lat', it.lat).eq('lon', it.lon); if (error) console.error(error.message); else del++; }
      else { await saveCoord(it.key, it.to.lat, it.to.lon, it.to.sgg, it.to.bjd); upd++; }
    }
    console.log(`적용 완료: 삭제 ${del}건 · 위치 교체 ${upd}건`);
    return;
  }
  const n = parseInt(process.env.RECHECK_LAST, 10), saved = [];
  for (let from = 0; saved.length < n; from += 1000) {
    const { data, error } = await supabase.from('complex_coords').select('id,cache_key,lat,lon').order('id', { ascending: false }).range(from, Math.min(from + 999, n - 1));
    if (error) { console.error(error.message); process.exit(1); }
    if (!data.length) break; saved.push(...data);
  }
  const rows = new Map();
  for (const [table, type] of [['house_trades', 'apt'], ['villa_trades', 'villa']]) for (const [k, r] of await fetchDistinctComplexes(table)) if (!rows.has(k)) rows.set(k, [r, type]);
  console.log(`재검사 대상 ${saved.length}건(최근 저장) · 단지 목록 ${rows.size}개`);
  const list = [], cnt = { 유지: 0, 삭제: 0, 교체: 0, 단지목록에없음: 0 };
  geoTrace = 99;
  await processQueue(saved, async (c) => {
    const hit = rows.get(c.cache_key); if (!hit) { cnt.단지목록에없음++; return; }
    const [row, type] = hit;
    let nc = await geocodeComplex(row, type); if (!nc) { await sleep(1500); nc = await geocodeComplex(row, type); }
    if (nc && meters(c, nc) <= 300) { cnt.유지++; return; }
    const label = `${row.region} ${row.dong || ''} ${row.danji} (${row.bunji || '-'})`;
    if (!nc) { cnt.삭제++; list.push({ key: c.cache_key, lat: c.lat, lon: c.lon, act: '삭제', label }); return; }
    const reg = nc.region || await kakaoCoordToRegionCode(nc.lat, nc.lon);
    cnt.교체++; list.push({ key: c.cache_key, lat: c.lat, lon: c.lon, act: '교체', label, m: Math.round(meters(c, nc)), via: nc.via, place: nc.place, to: { lat: nc.lat, lon: nc.lon, sgg: reg && reg.sigunguCd, bjd: reg && reg.bjdongCd } });
  }, CONCURRENCY);
  if (quotaExhausted) { console.error('🛑 카카오 호출 한도 소진 - 못 찾은 것이 삭제 후보로 잘못 잡힐 수 있어 목록을 저장하지 않아요'); process.exit(1); }
  console.log('📋 점검 결과', JSON.stringify(cnt));
  list.forEach((it) => console.log(`📋 ${it.act} | ${it.label}${it.act === '교체' ? ` | ${it.m}m 이동 → ${it.via}${it.place ? ' ' + it.place : ''}` : ''}`));
  await supabase.from('leader_follower_cache').upsert({ id: RECHECK_ROW, payload: { list, cnt, at: new Date().toISOString() }, fetched_at: new Date().toISOString() }, { onConflict: 'id' });
}

async function main() {
  if (!KAKAO_REST_KEY) {
    console.error('❌ KAKAO_REST_API_KEY 환경변수가 없습니다. GitHub 저장소 Secrets에 추가해 주세요.');
    process.exit(1);
  }
  if (process.env.RECHECK_LAST || process.env.RECHECK_APPLY) return recheckCoords();
  console.log('📦 기존 캐시된 좌표 목록 불러오는 중...');
  const existingCoords = await fetchExistingCoords();
  console.log(`   → 이미 캐시된 단지 ${existingCoords.size}개`);
  console.log('📦 기존 캐시된 건축물대장 목록 불러오는 중...');
  const existingBuildingKeys = await fetchExistingBuildingKeys();
  console.log(`   → 이미 건축물대장 캐시된 조합 ${existingBuildingKeys.size}개`);
  console.log(`📦 건축물대장 웜업 실행당 상한: ${MAX_BUILDING_WARMUP_PER_RUN}건 (${IS_WEEKDAY_KST ? '평일 - 최대치' : '주말 - 낮 사용 몫 보호'})`);
  // 단독/다가구(single_trades)는 원래 앱에서도 지오코딩·건축물대장 대상이 아니므로 웜업에서도 제외
  const tableTypes = [
    { table: 'house_trades', type: 'apt' },
    { table: 'villa_trades', type: 'villa' },
  ];
  const allEntries = []; // [cacheKey, row, type]
  const seen = new Set();
  for (const { table, type } of tableTypes) {
    console.log(`\n📦 ${table} 고유 단지 목록 추출 중...`);
    const map = await fetchDistinctComplexes(table);
    console.log(`   → ${table}: 고유 단지 ${map.size}개`);
    for (const [key, row] of map) {
      if (seen.has(key)) continue;
      seen.add(key);
      allEntries.push([key, row, type]);
    }
  }
  console.log(`\n📦 전체 고유 단지: ${allEntries.length}개`);
  // 2026-12-12: 데이터베이스가 응답하지 않을 때 목록이 0개로 읽혀도 '웜업 완료(0건)'으로 끝나 성공 처리되던 것을 실패로 바꿈(12/12 실행이 단지 0개·기존 좌표 0개로 3분 만에 '완료'였음 -
  // 실제로는 아무것도 읽지 못했는데 진행 상황 점검에서 '수집 끝'으로 오해됨). 읽은 자료가 비어 있으면 아무 것도 하지 않고 오류로 끝냄.
  if (allEntries.length === 0 || existingCoords.size === 0) {
    console.error(`❌ 자료를 읽지 못함(고유 단지 ${allEntries.length}개, 기존 좌표 ${existingCoords.size}개) - 데이터베이스 응답 이상으로 보고 실패로 끝냅니다. 완료가 아닙니다.`);
    process.exit(1);
  }
  // 좌표가 아예 없는 단지 → 신규 웜업 대상
  // 2026-12-12: 찾지 못한 단지를 매주 2천 건씩 다시 검색하는 낭비(카카오 호출량·실행 시간) 방지 - 실패 기록을 남겨 RETRY_DAYS(기본 60일) 동안은 건너뜀. 기록은 leader_follower_cache 'warmup|coord-fail'
  const FAIL_ROW = 'warmup|coord-fail', RETRY_DAYS = parseInt(process.env.COORD_RETRY_DAYS || '60', 10), todayN = Math.floor(Date.now() / 86400000);
  let failMap = {};
  try { const { data: fr } = await supabase.from('leader_follower_cache').select('payload').eq('id', FAIL_ROW).maybeSingle(); failMap = (fr && fr.payload && fr.payload.failed) || {}; } catch (e) { console.log('실패 기록 읽기 오류(무시):', String(e.message || e).slice(0, 80)); }
  const coordTargetsAll = allEntries.filter(([key, row]) => !existingCoords.has(key) && !existingCoords.has(legacyKeyOf(row)));
  const coordTargets = coordTargetsAll.filter(([key]) => !(failMap[key] && todayN - failMap[key] < RETRY_DAYS));
  console.log(`📦 좌표 없는 단지 ${coordTargetsAll.length}개 중 최근 ${RETRY_DAYS}일 안에 이미 실패한 ${coordTargetsAll.length - coordTargets.length}개는 건너뜀`);
  // 좌표는 있지만 건축물대장이 아직 캐시 안 된 단지 → 건축물대장만 재시도 대상
  const buildingOnlyTargets = allEntries.filter(([key, row]) => {
    const coord = existingCoords.get(key) || existingCoords.get(legacyKeyOf(row));
    if (!coord) return false; // 좌표 없는 건 위에서 이미 처리
    if (!coord.sigunguCd || !coord.bjdongCd) return false; // 법정동코드 자체가 없으면 재시도 불가
    const bunJi = computeBunJi(row);
    if (!bunJi) return false;
    const bKey = buildBuildingKey(coord.sigunguCd, coord.bjdongCd, bunJi.bun, bunJi.ji, row.danji);
    return !existingBuildingKeys.has(bKey);
  });
  // 2026-10(사용자: "입찰희망 지역 우선으로") - 등록한 입찰물건이 있는 시군구 → 같은 시도 → 나머지 순으로 처리
  try {
    const auctions = await fetch(`${SITE_URL}/api/auction`).then((r) => r.json());
    const sgg = new Set(), sido = new Set(), dong = new Set();
    (Array.isArray(auctions) ? auctions : []).forEach((a) => {
      if (!a || a.isBacktest) return;
      const full = String(a.bCode || a._lawd || '');
      const code = full.slice(0, 5);
      if (code.length === 5) { sgg.add(code); sido.add(code.slice(0, 2)); }
      if (full.length === 10) dong.add(full); // 법정동 단위(시군구 5 + 법정동 5)
    });
    // 2026-10-13(사용자: 빌라 대장 연결을 입찰 후보 지역 위주로 앞당기고 70~80%에서 보정 모델 재검증): 입찰물건과 같은 법정동 → 같은 시군구 → 같은 시도 → 나머지.
    // 시군구만 보면 191곳이 전체의 대부분(8만 단지)이라 우선순위가 거의 안 갈렸음. 같은 우선순위 안에서는 빌라 먼저(아파트는 이미 95% 연결), 그다음 거래 많은 건물 순.
    const coordOf = ([key, row]) => existingCoords.get(key) || existingCoords.get(legacyKeyOf(row)) || {};
    const rank = (c) => (c.sigunguCd && c.bjdongCd && dong.has(c.sigunguCd + c.bjdongCd) ? 0 : (c.sigunguCd && sgg.has(c.sigunguCd) ? 1 : (c.sigunguCd && sido.has(String(c.sigunguCd).slice(0, 2)) ? 2 : 3)));
    const typeOf = new Map(allEntries.map(([k, , t]) => [k, t]));
    const vr = (x) => (typeOf.get(x[0]) === 'villa' ? 0 : 1);
    buildingOnlyTargets.sort((x, y) => (rank(coordOf(x)) - rank(coordOf(y))) || (vr(x) - vr(y)) || ((y[1]._n || 0) - (x[1]._n || 0)));
    const cnt = [0, 0, 0, 0]; buildingOnlyTargets.forEach((x) => { cnt[rank(coordOf(x))]++; });
    console.log(`📦 입찰희망 지역 우선: 입찰물건 같은 법정동 ${dong.size}곳의 단지 ${cnt[0]}개 → 같은 시군구 ${cnt[1]}개 → 같은 시도 ${cnt[2]}개 → 나머지 ${cnt[3]}개 (같은 순위 안에서는 빌라·거래 많은 순)`);
  } catch (e) { console.log('⚠️ 입찰물건 목록을 못 불러와 기본 순서로 진행:', e.message); }
  console.log(`📦 신규 좌표 웜업 대상: ${coordTargets.length}개`);
  console.log(`📦 건축물대장만 재시도 대상: ${buildingOnlyTargets.length}개\n`);
  { // 대장 연결률 진행 상황(좌표가 있는 건물 기준) - 빌라 70~80%에 닿으면 보정 모델 재검증(2026-10-13)
    const tot = { apt: 0, villa: 0 }, pend = { apt: 0, villa: 0 };
    const pendSet = new Set(buildingOnlyTargets.map((x) => x[0]));
    for (const [key, row, type] of allEntries) { const c = existingCoords.get(key) || existingCoords.get(legacyKeyOf(row)); if (!c || !c.sigunguCd || !c.bjdongCd) continue; tot[type]++; if (pendSet.has(key)) pend[type]++; }
    console.log(`📊 대장 연결률(좌표·법정동코드가 있는 건물 기준): 아파트 ${((1 - pend.apt / Math.max(1, tot.apt)) * 100).toFixed(1)}% (${tot.apt - pend.apt}/${tot.apt}) · 빌라 ${((1 - pend.villa / Math.max(1, tot.villa)) * 100).toFixed(1)}% (${tot.villa - pend.villa}/${tot.villa})`);
  }

  // ⚠️ 2026-09(사용자 요청: "건축물대장도 같이 웜업할 수 있게 해줘"): 원래는 좌표 웜업
  // (coordTargets) 단계에서 새로 지오코딩에 성공할 때마다 그 자리에서 warmBuildingInfo를
  // 호출했는데, coordTargets가 많은 날은 이 단계만으로 MAX_BUILDING_WARMUP_PER_RUN
  // 전체를 다 써버려서 "좌표는 이미 있는데 건축물대장만 없는" 재시도 대상(buildingOnlyTargets)이
  // 매번 0건 처리된 채 그대로 다음날로 밀리기만 했음(실행 로그에서 19623건 전체 이월로
  // 확인됨). 그래서 이 재시도 대상을 좌표 웜업보다 먼저, 전체 한도의 절반을 예약해서
  // 먼저 처리하도록 순서를 바꿈 - 매 실행마다 이 백로그도 최소한만큼은 반드시 줄어듦.
  // 재시도 대상이 예약분보다 적으면 남는 한도는 그대로 좌표 웜업 단계로 넘어가 낭비되지
  // 않고, 좌표 웜업이 끝난 뒤에도 한도가 남으면 재시도 대상을 이어서 더 처리함.
  // ⚠️ 2026-09: MAX_BUILDING_WARMUP_PER_RUN을 500→4,000으로 올리면서, 예전처럼 한 건씩
  // 순차 처리(건당 BUILDING_DELAY_MS 대기)하면 4,000건 × 0.3초만 해도 20분에 이 API
  // 호출 자체의 소요시간(초 단위)까지 겹쳐 실행시간이 지나치게 길어짐 - coordTargets
  // 웜업(processQueue)과 동일하게 동시처리(BUILDING_CONCURRENCY)로 바꿔서 늘어난 상한
  // 만큼의 실행시간 증가를 감당 가능한 수준으로 유지함.
  async function processBuildingOnlyBatch(targets, startIdx, budgetCap) {
    let success = 0, idx = startIdx, doneInBatch = 0;
    const batchTotal = Math.max(0, Math.min(targets.length, budgetCap - buildingWarmupCount) );
    async function runOne() {
      while (idx < targets.length && buildingWarmupCount < budgetCap) {
        const [, row] = targets[idx++];
        const key = buildCacheKey(row.dong, row.danji, row.bunji, row.road_name, row.main_num, row.sub_num);
        const coord = existingCoords.get(key) || existingCoords.get(legacyKeyOf(row));
        if (coord && coord.sigunguCd && coord.bjdongCd) {
          await warmBuildingInfo(row, coord.sigunguCd, coord.bjdongCd);
          success++;
        }
        doneInBatch++;
        await sleep(BUILDING_DELAY_MS);
        if (doneInBatch % 200 === 0) console.log(`   진행: ${doneInBatch}${batchTotal ? '/' + batchTotal : ''}건 처리`);
      }
    }
    await Promise.all(Array.from({ length: BUILDING_CONCURRENCY }, runOne));
    return { success, nextIdx: idx };
  }

  const MAX_BUILDING_RETRY_RESERVE = Math.ceil(MAX_BUILDING_WARMUP_PER_RUN / 2);
  let buildingOnlyNextIdx = 0;
  if (buildingOnlyTargets.length > 0) {
    console.log(`📦 건축물대장 재시도 우선 처리 시작 (좌표는 있지만 아직 건축물대장이 없는 단지, 전체 ${buildingOnlyTargets.length}개 중 이번 실행 예약분 최대 ${MAX_BUILDING_RETRY_RESERVE}개)...`);
    const { success: bSuccess, nextIdx } = await processBuildingOnlyBatch(buildingOnlyTargets, 0, MAX_BUILDING_RETRY_RESERVE);
    buildingOnlyNextIdx = nextIdx;
    console.log(`🎉 건축물대장 재시도(우선분) 완료! 처리 ${bSuccess}건\n`);
  }

  let success = 0, fail = 0;
  await processQueue(coordTargets, async ([cacheKey, row, type]) => {
    const coord = await geocodeComplex(row, type);
    if (!coord) { fail++; failMap[cacheKey] = todayN; if (fail <= 8) console.log(`   ↳ 좌표 못 찾음 예시: ${JSON.stringify(buildCandidates(row, type))}`); return; }
    const region = coord.region || await kakaoCoordToRegionCode(coord.lat, coord.lon);
    await saveCoord(cacheKey, coord.lat, coord.lon, region?.sigunguCd, region?.bjdongCd);
    success++;
    if (region) {
      await warmBuildingInfo(row, region.sigunguCd, region.bjdongCd);
    }
  }, CONCURRENCY);
  try {   // 실패 기록 저장(찾은 단지는 기록에서 뺌, 60일 넘은 기록은 정리)
    const keep = {}; Object.keys(failMap).forEach((k) => { if (todayN - failMap[k] < RETRY_DAYS * 2) keep[k] = failMap[k]; });
    const { error: fe } = await supabase.from('leader_follower_cache').upsert({ id: FAIL_ROW, payload: { failed: keep, n: Object.keys(keep).length, at: new Date().toISOString() }, fetched_at: new Date().toISOString() }, { onConflict: 'id' });
    if (fe) console.log('실패 기록 저장 오류:', fe.message); else console.log(`📝 좌표 실패 기록 ${Object.keys(keep).length}건 저장(다음 ${RETRY_DAYS}일 동안 재시도 안 함)`);
  } catch (e) { console.log('실패 기록 저장 오류(무시):', String(e.message || e).slice(0, 80)); }
  if (quotaExhausted) {
    console.log(`\n⏸️  일일 호출 제한으로 좌표 웜업 중간에 중단됨. 성공 ${success}건 / 실패 ${fail}건 / 미처리 ${coordTargets.length - success - fail}건`);
    console.log(`   나중에(예: 다음날) 이 workflow를 다시 실행하면 미처리 단지부터 이어서 진행됩니다.`);
  } else {
    console.log(`\n🎉 좌표 웜업 완료! 성공 ${success}건 / 실패 ${fail}건 (이름 검색 보강 ${nameFallbackOk}건 · 이웃 필지 좌표 ${nearLotOk}건)`);
    if (fail > 0) {
      console.log(`   (실패한 단지는 주소 정보가 부실하거나 카카오에서 찾지 못한 경우입니다. 다시 실행하면 재시도됩니다.)`);
    }
  }

  // 건축물대장 재시도 이어서 처리 (좌표 웜업 단계에서 얼마나 소진했는지에 따라 남는 한도로)
  if (buildingOnlyNextIdx < buildingOnlyTargets.length) {
    if (buildingWarmupCount < MAX_BUILDING_WARMUP_PER_RUN) {
      const remaining = buildingOnlyTargets.length - buildingOnlyNextIdx;
      console.log(`\n📦 건축물대장 재시도 이어서 처리 (좌표 웜업 이후 남은 한도 ${MAX_BUILDING_WARMUP_PER_RUN - buildingWarmupCount}건, 남은 대상 ${remaining}건 중)...`);
      const { success: bSuccess2, nextIdx: nextIdx2 } = await processBuildingOnlyBatch(buildingOnlyTargets, buildingOnlyNextIdx, MAX_BUILDING_WARMUP_PER_RUN);
      buildingOnlyNextIdx = nextIdx2;
      console.log(`\n🎉 건축물대장 재시도(이어서분) 완료! 처리 ${bSuccess2}건`);
    }
    if (buildingOnlyNextIdx < buildingOnlyTargets.length) {
      console.log(`\n⏸️  건축물대장 웜업 실행당 상한(${MAX_BUILDING_WARMUP_PER_RUN}건)에 도달 - 전체 미처리 ${buildingOnlyTargets.length - buildingOnlyNextIdx}건은 다음 실행으로 넘어갑니다.`);
    }
  }
}
main().catch(e => { console.error('❌ 치명적 오류:', e); process.exit(1); });
