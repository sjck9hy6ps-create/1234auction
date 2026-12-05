import { createClient } from '@supabase/supabase-js';
import ws from 'ws';

// [2026-07-18] shared.mjs(아파트/전세 수집 담당)의 LAWD_CODES를 기준으로
// 통일했습니다. shared.mjs가 최근 행정개편(2026-07-01 전남광주통합특별시
// 출범, 2023 대구 군위군 편입, 인천 구 개편)까지 반영된 가장 최신 자료였고,
// 이 파일이 예전에 쓰던 자료는 이런 개편 이전 상태라 오래되고 부정확했습니다.
// 다구(多區) 도시 표기도 shared.mjs 관례(예: '경기 수원 장안구', '시' 없음)를
// 그대로 따릅니다 — 수집·표시 전체에서 지역명 표기를 일치시켜야 하기 때문입니다.
// lawd-codes.mjs와 완전히 동일한 배열입니다.
export const LAWD_CODES = [
  { code: '11110', name: '서울 종로구' },
  { code: '11140', name: '서울 중구' },
  { code: '11170', name: '서울 용산구' },
  { code: '11200', name: '서울 성동구' },
  { code: '11215', name: '서울 광진구' },
  { code: '11230', name: '서울 동대문구' },
  { code: '11260', name: '서울 중랑구' },
  { code: '11290', name: '서울 성북구' },
  { code: '11305', name: '서울 강북구' },
  { code: '11320', name: '서울 도봉구' },
  { code: '11350', name: '서울 노원구' },
  { code: '11380', name: '서울 은평구' },
  { code: '11410', name: '서울 서대문구' },
  { code: '11440', name: '서울 마포구' },
  { code: '11470', name: '서울 양천구' },
  { code: '11500', name: '서울 강서구' },
  { code: '11530', name: '서울 구로구' },
  { code: '11545', name: '서울 금천구' },
  { code: '11560', name: '서울 영등포구' },
  { code: '11590', name: '서울 동작구' },
  { code: '11620', name: '서울 관악구' },
  { code: '11650', name: '서울 서초구' },
  { code: '11680', name: '서울 강남구' },
  { code: '11710', name: '서울 송파구' },
  { code: '11740', name: '서울 강동구' },
  { code: '26110', name: '부산 중구' },
  { code: '26140', name: '부산 서구' },
  { code: '26170', name: '부산 동구' },
  { code: '26200', name: '부산 영도구' },
  { code: '26230', name: '부산 부산진구' },
  { code: '26260', name: '부산 동래구' },
  { code: '26290', name: '부산 남구' },
  { code: '26320', name: '부산 북구' },
  { code: '26350', name: '부산 해운대구' },
  { code: '26380', name: '부산 사하구' },
  { code: '26410', name: '부산 금정구' },
  { code: '26440', name: '부산 강서구' },
  { code: '26470', name: '부산 연제구' },
  { code: '26500', name: '부산 수영구' },
  { code: '26530', name: '부산 사상구' },
  { code: '26710', name: '부산 기장군' },
  { code: '27110', name: '대구 중구' },
  { code: '27140', name: '대구 동구' },
  { code: '27170', name: '대구 서구' },
  { code: '27200', name: '대구 남구' },
  { code: '27230', name: '대구 북구' },
  { code: '27260', name: '대구 수성구' },
  { code: '27290', name: '대구 달서구' },
  { code: '27710', name: '대구 달성군' },
  { code: '27720', name: '대구 군위군' },
  { code: '28125', name: '인천 제물포구' },
  { code: '28155', name: '인천 영종구' },
  { code: '28177', name: '인천 미추홀구' },
  { code: '28185', name: '인천 연수구' },
  { code: '28200', name: '인천 남동구' },
  { code: '28237', name: '인천 부평구' },
  { code: '28245', name: '인천 계양구' },
  { code: '28275', name: '인천 서해구' },
  { code: '28290', name: '인천 검단구' },
  { code: '28710', name: '인천 강화군' },
  { code: '28720', name: '인천 옹진군' },
  { code: '30110', name: '대전 동구' },
  { code: '30140', name: '대전 중구' },
  { code: '30170', name: '대전 서구' },
  { code: '30200', name: '대전 유성구' },
  { code: '30230', name: '대전 대덕구' },
  { code: '31110', name: '울산 중구' },
  { code: '31140', name: '울산 남구' },
  { code: '31170', name: '울산 동구' },
  { code: '31200', name: '울산 북구' },
  { code: '31710', name: '울산 울주군' },
  { code: '36110', name: '세종특별자치시' },
  { code: '41111', name: '경기 수원 장안구' },
  { code: '41113', name: '경기 수원 권선구' },
  { code: '41115', name: '경기 수원 팔달구' },
  { code: '41117', name: '경기 수원 영통구' },
  { code: '41131', name: '경기 성남 수정구' },
  { code: '41133', name: '경기 성남 중원구' },
  { code: '41135', name: '경기 성남 분당구' },
  { code: '41150', name: '경기 의정부시' },
  { code: '41171', name: '경기 안양 만안구' },
  { code: '41173', name: '경기 안양 동안구' },
  // ⚠️ 2026-08: 부천시 2024-01-01 구 재설치(원미/소사/오정) - 옛 통합코드(41190) 대신
  // 세 구코드를 같은 지역명에 매핑해서 기존 DB 데이터를 계속 찾을 수 있게 함
  { code: '41192', name: '경기 부천시' }, // 원미구
  { code: '41194', name: '경기 부천시' }, // 소사구
  { code: '41196', name: '경기 부천시' }, // 오정구
  { code: '41210', name: '경기 광명시' },
  { code: '41220', name: '경기 평택시' },
  { code: '41250', name: '경기 동두천시' },
  { code: '41271', name: '경기 안산 상록구' },
  { code: '41273', name: '경기 안산 단원구' },
  { code: '41281', name: '경기 고양 덕양구' },
  { code: '41285', name: '경기 고양 일산동구' },
  { code: '41287', name: '경기 고양 일산서구' },
  { code: '41290', name: '경기 과천시' },
  { code: '41310', name: '경기 구리시' },
  { code: '41360', name: '경기 남양주시' },
  { code: '41370', name: '경기 오산시' },
  { code: '41390', name: '경기 시흥시' },
  { code: '41410', name: '경기 군포시' },
  { code: '41430', name: '경기 의왕시' },
  { code: '41450', name: '경기 하남시' },
  { code: '41461', name: '경기 용인 처인구' },
  { code: '41463', name: '경기 용인 기흥구' },
  { code: '41465', name: '경기 용인 수지구' },
  { code: '41480', name: '경기 파주시' },
  { code: '41500', name: '경기 이천시' },
  { code: '41550', name: '경기 안성시' },
  { code: '41570', name: '경기 김포시' },
  { code: '41590', name: '경기 화성시' },
  // ⚠️ 2026-10: 화성시 4개 구 신설(만세·효행·병점·동탄) - 새 구 코드도 같은 '경기 화성시'로 묶음(부천시와 같은 방식).
  { code: '41591', name: '경기 화성시' },
  { code: '41593', name: '경기 화성시' },
  { code: '41595', name: '경기 화성시' },
  { code: '41597', name: '경기 화성시' },
  { code: '41610', name: '경기 광주시' },
  { code: '41630', name: '경기 양주시' },
  { code: '41650', name: '경기 포천시' },
  { code: '41670', name: '경기 여주시' },
  { code: '41800', name: '경기 연천군' },
  { code: '41820', name: '경기 가평군' },
  { code: '41830', name: '경기 양평군' },
  // ⚠️ 2026-10: 강원특별자치도(2023-06)·전북특별자치도(2024-01) 출범으로 국토부·카카오 지역코드가 42xxx→51xxx,
  // 45xxx→52xxx로 바뀜 - 옛 코드로는 2026년 거래가 내려오지 않고(실측: 춘천·전주 등 2026-01~04·06~08 0건),
  // 지도는 카카오가 주는 새 코드로 조회해서 이 지역 데이터가 아예 안 보였음. 지역명은 기존 데이터와 맞추려고 그대로 둠.
  { code: '51110', name: '강원 춘천시' },
  { code: '51130', name: '강원 원주시' },
  { code: '51150', name: '강원 강릉시' },
  { code: '51170', name: '강원 동해시' },
  { code: '51190', name: '강원 태백시' },
  { code: '51210', name: '강원 속초시' },
  { code: '51230', name: '강원 삼척시' },
  { code: '51720', name: '강원 홍천군' },
  { code: '51730', name: '강원 횡성군' },
  { code: '51750', name: '강원 영월군' },
  { code: '51760', name: '강원 평창군' },
  { code: '51770', name: '강원 정선군' },
  { code: '51780', name: '강원 철원군' },
  { code: '51790', name: '강원 화천군' },
  { code: '51800', name: '강원 양구군' },
  { code: '51810', name: '강원 인제군' },
  { code: '51820', name: '강원 고성군' },
  { code: '51830', name: '강원 양양군' },
  { code: '43111', name: '충북 청주 상당구' },
  { code: '43112', name: '충북 청주 서원구' },
  { code: '43113', name: '충북 청주 흥덕구' },
  { code: '43114', name: '충북 청주 청원구' },
  { code: '43130', name: '충북 충주시' },
  { code: '43150', name: '충북 제천시' },
  { code: '43720', name: '충북 보은군' },
  { code: '43730', name: '충북 옥천군' },
  { code: '43740', name: '충북 영동군' },
  { code: '43745', name: '충북 증평군' },
  { code: '43750', name: '충북 진천군' },
  { code: '43760', name: '충북 괴산군' },
  { code: '43770', name: '충북 음성군' },
  { code: '43800', name: '충북 단양군' },
  { code: '44131', name: '충남 천안 동남구' },
  { code: '44133', name: '충남 천안 서북구' },
  { code: '44150', name: '충남 공주시' },
  { code: '44180', name: '충남 보령시' },
  { code: '44200', name: '충남 아산시' },
  { code: '44210', name: '충남 서산시' },
  { code: '44230', name: '충남 논산시' },
  { code: '44250', name: '충남 계룡시' },
  { code: '44270', name: '충남 당진시' },
  { code: '44710', name: '충남 금산군' },
  { code: '44760', name: '충남 부여군' },
  { code: '44770', name: '충남 서천군' },
  { code: '44790', name: '충남 청양군' },
  { code: '44800', name: '충남 홍성군' },
  { code: '44810', name: '충남 예산군' },
  { code: '44825', name: '충남 태안군' },
  { code: '52111', name: '전북 전주 완산구' },
  { code: '52113', name: '전북 전주 덕진구' },
  { code: '52130', name: '전북 군산시' },
  { code: '52140', name: '전북 익산시' },
  { code: '52180', name: '전북 정읍시' },
  { code: '52190', name: '전북 남원시' },
  { code: '52210', name: '전북 김제시' },
  { code: '52710', name: '전북 완주군' },
  { code: '52720', name: '전북 진안군' },
  { code: '52730', name: '전북 무주군' },
  { code: '52740', name: '전북 장수군' },
  { code: '52750', name: '전북 임실군' },
  { code: '52770', name: '전북 순창군' },
  { code: '52790', name: '전북 고창군' },
  { code: '52800', name: '전북 부안군' },
  { code: '12110', name: '전남광주 목포시' },
  { code: '12130', name: '전남광주 여수시' },
  { code: '12150', name: '전남광주 순천시' },
  { code: '12170', name: '전남광주 나주시' },
  { code: '12190', name: '전남광주 광양시' },
  { code: '12210', name: '전남광주 동구' },
  { code: '12240', name: '전남광주 서구' },
  { code: '12270', name: '전남광주 남구' },
  { code: '12300', name: '전남광주 북구' },
  { code: '12330', name: '전남광주 광산구' },
  { code: '12710', name: '전남광주 담양군' },
  { code: '12720', name: '전남광주 곡성군' },
  { code: '12730', name: '전남광주 구례군' },
  { code: '12740', name: '전남광주 고흥군' },
  { code: '12750', name: '전남광주 보성군' },
  { code: '12760', name: '전남광주 화순군' },
  { code: '12770', name: '전남광주 장흥군' },
  { code: '12780', name: '전남광주 강진군' },
  { code: '12790', name: '전남광주 해남군' },
  { code: '12800', name: '전남광주 영암군' },
  { code: '12810', name: '전남광주 무안군' },
  { code: '12820', name: '전남광주 함평군' },
  { code: '12830', name: '전남광주 영광군' },
  { code: '12840', name: '전남광주 장성군' },
  { code: '12850', name: '전남광주 완도군' },
  { code: '12860', name: '전남광주 진도군' },
  { code: '12870', name: '전남광주 신안군' },
  { code: '47111', name: '경북 포항 남구' },
  { code: '47113', name: '경북 포항 북구' },
  { code: '47130', name: '경북 경주시' },
  { code: '47150', name: '경북 김천시' },
  { code: '47170', name: '경북 안동시' },
  { code: '47190', name: '경북 구미시' },
  { code: '47210', name: '경북 영주시' },
  { code: '47230', name: '경북 영천시' },
  { code: '47250', name: '경북 상주시' },
  { code: '47280', name: '경북 문경시' },
  { code: '47290', name: '경북 경산시' },
  // ⚠️ 2026-10: 경북 의성~울릉·경남 고성~합천은 코드가 한 칸씩 밀려 있었음(예: 47850을 '예천군'으로 수집했지만 실제론 칠곡군 -
  // 카카오 지역코드로 전수 확인). 실제 코드로 바로잡고, 빠져 있던 울릉군(47940)·함양(48870)·거창(48880)·합천(48890) 추가.
  // 이미 잘못된 이름으로 저장된 기존 거래는 fix-gb-gn-region-labels.sql로 읍·면 기준 재분류함.
  { code: '47730', name: '경북 의성군' },
  { code: '47750', name: '경북 청송군' },
  { code: '47760', name: '경북 영양군' },
  { code: '47770', name: '경북 영덕군' },
  { code: '47820', name: '경북 청도군' },
  { code: '47830', name: '경북 고령군' },
  { code: '47840', name: '경북 성주군' },
  { code: '47850', name: '경북 칠곡군' },
  { code: '47900', name: '경북 예천군' },
  { code: '47920', name: '경북 봉화군' },
  { code: '47930', name: '경북 울진군' },
  { code: '47940', name: '경북 울릉군' },
  { code: '48121', name: '경남 창원 의창구' },
  { code: '48123', name: '경남 창원 성산구' },
  { code: '48125', name: '경남 창원 마산합포구' },
  { code: '48127', name: '경남 창원 마산회원구' },
  { code: '48129', name: '경남 창원 진해구' },
  { code: '48170', name: '경남 진주시' },
  { code: '48220', name: '경남 통영시' },
  { code: '48240', name: '경남 사천시' },
  { code: '48250', name: '경남 김해시' },
  { code: '48270', name: '경남 밀양시' },
  { code: '48310', name: '경남 거제시' },
  { code: '48330', name: '경남 양산시' },
  { code: '48720', name: '경남 의령군' },
  { code: '48730', name: '경남 함안군' },
  { code: '48740', name: '경남 창녕군' },
  { code: '48820', name: '경남 고성군' },
  { code: '48840', name: '경남 남해군' },
  { code: '48850', name: '경남 하동군' },
  { code: '48860', name: '경남 산청군' },
  { code: '48870', name: '경남 함양군' },
  { code: '48880', name: '경남 거창군' },
  { code: '48890', name: '경남 합천군' },
  { code: '50110', name: '제주 제주시' },
  { code: '50130', name: '제주 서귀포시' },
];

const supabaseUrl = process.env.SUPABASE_URL?.trim();
const supabaseKey = process.env.SUPABASE_SERVICE_ROLE_KEY?.trim();

export const supabase = createClient(supabaseUrl, supabaseKey, {
  auth: { persistSession: false },
  // Node 20은 네이티브 WebSocket이 없어 최신 supabase-js의 Realtime 클라이언트
  // 초기화가 실패함 → ws 패키지를 명시적으로 transport로 지정해 우회
  realtime: { transport: ws }
});

export const DELAY_MS = 300;
export const API_KEY  = process.env.PUBLIC_DATA_API_KEY?.trim();
export const sleep = ms => new Promise(r => setTimeout(r, ms));

// ── 파서 (연립다세대 단지명: mhouseNm) ──
export function parseXMLVilla(xml, regionName) {
  const rows  = [];
  const regex = /<item>([\s\S]*?)<\/item>/g;
  const getTag = (block, tag) => {
    const m = block.match(new RegExp(`<${tag}>([^<]*)<\/${tag}>`));
    return m ? m[1].trim() : '';
  };
  let match;
  while ((match = regex.exec(xml)) !== null) {
    const b = match[1];
    const y  = getTag(b, 'dealYear');
    const mm = getTag(b, 'dealMonth').padStart(2, '0');
    const dd = getTag(b, 'dealDay').padStart(2, '0');
    const dealDateInt = parseInt(`${y}${mm}${dd}`);
    rows.push({
      region:     regionName,
      dong:       getTag(b, 'umdNm')     || '',
      danji:      getTag(b, 'mhouseNm')  || '',   // 연립다세대 단지명 필드
      size: (() => {
        const v = getTag(b, 'excluUseAr');
        if (!v) return null;
        const n = parseFloat(v.replace(/,/g, ''));
        return Number.isFinite(n) ? Math.floor(n) : null;
      })(),
      price: (() => {
        const v = getTag(b, 'dealAmount').replace(/,/g, '').trim();
        if (v === '') return 0;
        const n = parseInt(v, 10);
        return Number.isNaN(n) ? 0 : n;
      })(),
      deal_date:  Number.isFinite(dealDateInt) ? dealDateInt : null,
      floor: (() => {
        const v = getTag(b, 'floor').trim();
        if (v === '') return null;
        const n = parseInt(v, 10);
        return Number.isNaN(n) ? null : n;
      })(),
      bunji: (() => {
        const v = getTag(b, 'jibun').trim();
        return (v === '' || v === '0') ? null : v;
      })(),
      main_num: (() => {
        const v = getTag(b, 'bonbun').trim();
        const n = parseInt(v, 10);
        if (v === '' || Number.isNaN(n) || n === 0) return null;
        return n;
      })(),
      sub_num: (() => {
        const v = getTag(b, 'bubun').trim();
        const n = parseInt(v, 10);
        if (v === '' || Number.isNaN(n) || n === 0) return null;
        return n;
      })(),
      build_year: (() => {
        const v = getTag(b, 'buildYear').trim();
        const n = parseInt(v, 10);
        return v === '' || Number.isNaN(n) ? null : n;
      })(),
      road_name:  getTag(b, 'roadNm')    || '',
      // 2026-09 추가: 직거래/중개거래 구분(dealingGbn) - RTMSDataSvcRHTrade 응답에
      // 원래부터 있던 필드인데 지금까지 안 읽고 버리고 있었음. "알 수 없음"은 null로 남김.
      dealing_type: getTag(b, 'dealingGbn') || null,
      cdeal_type: getTag(b, 'cdealType').trim() || null,   // 2026-12-05: 해제 표시(아파트와 같은 칸)
    });
  }
  return rows;
}

// ── 파서 (단독/다가구 — 단지명 없음, 지번으로 식별) ──
export function parseXMLSingle(xml, regionName) {
  const rows  = [];
  const regex = /<item>([\s\S]*?)<\/item>/g;
  const getTag = (block, tag) => {
    const m = block.match(new RegExp(`<${tag}>([^<]*)<\/${tag}>`));
    return m ? m[1].trim() : '';
  };
  let match;
  while ((match = regex.exec(xml)) !== null) {
    const b = match[1];
    const y  = getTag(b, 'dealYear');
    const mm = getTag(b, 'dealMonth').padStart(2, '0');
    const dd = getTag(b, 'dealDay').padStart(2, '0');
    const dealDateInt = parseInt(`${y}${mm}${dd}`);
    // 단독/다가구는 단지명이 없으므로 dong+jibun 조합으로 식별
    const dong  = getTag(b, 'umdNm') || '';
    const jibun = getTag(b, 'jibun') || '';
    const danji = dong && jibun ? `${dong} ${jibun}` : (dong || jibun || '');
    rows.push({
      region:     regionName,
      dong:       dong,
      danji:      danji,
      size: (() => {
        // 단독/다가구는 totalFloorAr(연면적) 또는 plottageAr(대지면적) 사용
        const v = getTag(b, 'totalFloorAr') || getTag(b, 'plottageAr');
        if (!v) return null;
        const n = parseFloat(v.replace(/,/g, ''));
        return Number.isFinite(n) ? Math.floor(n) : null;
      })(),
      price: (() => {
        const v = getTag(b, 'dealAmount').replace(/,/g, '').trim();
        if (v === '') return 0;
        const n = parseInt(v, 10);
        return Number.isNaN(n) ? 0 : n;
      })(),
      deal_date:  Number.isFinite(dealDateInt) ? dealDateInt : null,
      floor:      null,   // 단독/다가구는 층 개념 없음
      bunji: (() => {
        const v = getTag(b, 'jibun').trim();
        return (v === '' || v === '0') ? null : v;
      })(),
      main_num: (() => {
        const v = getTag(b, 'bonbun').trim();
        const n = parseInt(v, 10);
        if (v === '' || Number.isNaN(n) || n === 0) return null;
        return n;
      })(),
      sub_num: (() => {
        const v = getTag(b, 'bubun').trim();
        const n = parseInt(v, 10);
        if (v === '' || Number.isNaN(n) || n === 0) return null;
        return n;
      })(),
      build_year: (() => {
        const v = getTag(b, 'buildYear').trim();
        const n = parseInt(v, 10);
        return v === '' || Number.isNaN(n) ? null : n;
      })(),
      road_name:  getTag(b, 'roadNm') || '',
      // 2026-09 추가: 직거래/중개거래 구분(dealingGbn). RTMSDataSvcSHTrade(단독/다가구)
      // 응답에 동일한 필드가 있는지는 실사용 데이터로 아직 확인 못 했음(RTMSDataSvcAptTradeDev/
      // RHTrade 두 API에서는 문서로 확인됨) - 태그가 없으면 그냥 null로 남으니 안전함.
      dealing_type: getTag(b, 'dealingGbn') || null,
      cdeal_type: getTag(b, 'cdealType').trim() || null,   // 2026-12-05: 해제 표시(아파트와 같은 칸)
    });
  }
  return rows;
}

// ── API 호출 ──
// ⚠️ 2026-09(확정 원인 - shared.mjs fetchMonth와 동일): GitHub Actions에서 국토부 API를
// 직접 부르면 전 지역 100%에서 UND_ERR_CONNECT_TIMEOUT 재현(Vercel 네트워크는 정상) -
// GitHub Actions는 이제 국토부 API를 직접 부르지 않고 Vercel의 get-house.js?action=
// molitProxy를 경유함. SITE_URL/COLLECT_PROXY_SECRET 없으면 기존 직접호출로 폴백.
const SITE_URL      = process.env.SITE_URL?.trim();
const PROXY_SECRET  = process.env.COLLECT_PROXY_SECRET?.trim();

export async function fetchMonthVilla(code, name, ym) {
  const directUrl = `https://apis.data.go.kr/1613000/RTMSDataSvcRHTrade/getRTMSDataSvcRHTrade`
    + `?serviceKey=${encodeURIComponent(API_KEY)}&LAWD_CD=${code}&DEAL_YMD=${ym}&numOfRows=1000&pageNo=1`;
  const proxyUrl = SITE_URL && PROXY_SECRET
    ? `${SITE_URL}/api/get-house?action=molitProxy&endpoint=rhTrade&code=${code}&ym=${ym}&secret=${encodeURIComponent(PROXY_SECRET)}`
    : null;
  const MAX_ATTEMPTS = 3;
  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
    try {
      const res  = await fetch(proxyUrl || directUrl, { signal: AbortSignal.timeout(20000) });
      const text = await res.text();
      return parseXMLVilla(text, name);
    } catch (e) {
      const causeInfo = e.cause ? ` / cause: ${e.cause.code || e.cause.message || e.cause}` : '';
      console.error(`❌ ${code}${ym} 연립다세대 실패(시도 ${attempt}/${MAX_ATTEMPTS}, ${proxyUrl ? 'proxy' : 'direct'}): ${e.message}${causeInfo}`);
      if (attempt < MAX_ATTEMPTS) await sleep(1000 * attempt);
    }
  }
  return [];
}

export async function fetchMonthSingle(code, name, ym) {
  const directUrl = `https://apis.data.go.kr/1613000/RTMSDataSvcSHTrade/getRTMSDataSvcSHTrade`
    + `?serviceKey=${encodeURIComponent(API_KEY)}&LAWD_CD=${code}&DEAL_YMD=${ym}&numOfRows=1000&pageNo=1`;
  const proxyUrl = SITE_URL && PROXY_SECRET
    ? `${SITE_URL}/api/get-house?action=molitProxy&endpoint=shTrade&code=${code}&ym=${ym}&secret=${encodeURIComponent(PROXY_SECRET)}`
    : null;
  const MAX_ATTEMPTS = 3;
  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
    try {
      const res  = await fetch(proxyUrl || directUrl, { signal: AbortSignal.timeout(20000) });
      const text = await res.text();
      return parseXMLSingle(text, name);
    } catch (e) {
      const causeInfo = e.cause ? ` / cause: ${e.cause.code || e.cause.message || e.cause}` : '';
      console.error(`❌ ${code}/${ym} 단독/다가구 실패(시도 ${attempt}/${MAX_ATTEMPTS}, ${proxyUrl ? 'proxy' : 'direct'}): ${e.message}${causeInfo}`);
      if (attempt < MAX_ATTEMPTS) await sleep(1000 * attempt);
    }
  }
  return [];
}

// ── upsert ──
// 같은 키에 해제 건과 다시 신고한 건이 함께 오면 해제 안 된 건을 남김(2026-12-05)
function uniqueTrades(rows) {
  const m = new Map();
  rows.forEach(r => {
    const k = `${r.region}_${r.dong}_${r.danji}_${r.size}_${r.floor}_${r.deal_date}`, old = m.get(k);
    if (!old || old.cdeal_type || !r.cdeal_type) m.set(k, r);
  });
  return Array.from(m.values());
}

export async function upsertVilla(rows) {
  if (!rows.length) return;
  const uniqueRows = uniqueTrades(rows);
  const { error } = await supabase.from('villa_trades').upsert(uniqueRows, {
    onConflict: 'region,dong,danji,size,floor,deal_date'
  });
  if (error) console.error('❌ villa_trades upsert 에러:', error.message);
}

export async function upsertSingle(rows) {
  if (!rows.length) return;
  const uniqueRows = uniqueTrades(rows);
  const { error } = await supabase.from('single_trades').upsert(uniqueRows, {
    onConflict: 'region,dong,danji,size,floor,deal_date'
  });
  if (error) console.error('❌ single_trades upsert 에러:', error.message);
}
