// 호가 보내기 - 네이버 부동산 단지 페이지에 📤 호가 보내기 버튼 하나를 띄움. 눌렀을 때만 동작: 매물 목록을 끝까지 내려 모두 불러온 뒤 읽어 앱으로 보냄.
// 자동 이동·자동 순회·자동 펼치기 없음(2026-11-19 자동 펼치기는 사용자 요청으로 삭제). 버튼을 누른 그 페이지에서만 스크롤함.
(function () {
  if (document.getElementById('hg-send-btn')) return;
  // 매물 한 건의 가격 줄('매매2억 5,700' · '매매2억 5,000~2억 6,000' · '매매3억'). 단지 요약 줄('매매3.5억~5.5억', 소수점)과 구분
  const ITEM = /^매매\s*\d[\d,]*(?:억|만)?(?:\s*[\d,]+)?(?:\s*~\s*[\d,억만\s]+)?$/;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  // ---- 버튼 ----
  const mkBtn = (id, label, bottom, bg) => {
    const b = document.createElement('button');
    b.id = id; b.textContent = label;
    b.style.cssText = 'position:fixed;right:16px;bottom:' + bottom + 'px;z-index:2147483647;background:' + bg + ';color:#fff;border:none;border-radius:20px;padding:10px 16px;font-size:14px;font-weight:700;cursor:pointer;box-shadow:0 2px 10px rgba(0,0,0,.3);';
    document.body.appendChild(b); return b;
  };
  const btn = mkBtn('hg-send-btn', '📤 호가 보내기', 16, '#1e5eff');
  try { btn.title = '호가 보내기 확장 v' + chrome.runtime.getManifest().version; } catch (e) {}   // 확장을 새로 불러왔는지 버전으로 확인
  const toast = (t, ok) => { btn.textContent = t; btn.style.background = ok === false ? '#c62828' : (ok ? '#2e7d32' : (ok === null ? '#ef6c00' : '#1e5eff')); };

  // ---- 매물 읽기 ----
  // 스크롤하며 보이는 매물 덩어리를 계속 모음(목록이 화면 밖 항목을 지우는 방식이어도 빠지지 않게). 매물 하나 = '머리줄(단지+동) → 매매 줄 → … → 확인매물/등록일 줄'
  // (2026-11-19: 예전엔 머리줄을 '○○ 101동'으로만 알아봐서 '비동'·'에이동' 단지는 같은 매물이 여러 번 겹쳐 담겼음 - 보라맨션 8건→18건)
  let blocks = new Map(), blocksFor = location.pathname;
  const resetIfMoved = () => { if (blocksFor !== location.pathname) { blocks = new Map(); blocksFor = location.pathname; } };   // 같은 화면 안에서 다른 단지로 바뀌면 처음부터
  const harvest = () => {
    resetIfMoved();
    const lines = (document.body.innerText || '').split(/\r?\n/).map((x) => x.trim()).filter(Boolean);
    for (let i = 1; i < lines.length; i++) {
      if (!ITEM.test(lines[i])) continue;
      const hdr = lines[i - 1]; if (!hdr || /^(매매|전세|월세)/.test(hdr) || hdr.length > 60) continue;
      const blk = [hdr, lines[i]];
      for (let j = i + 1; j < lines.length && j < i + 12; j++) {
        if (ITEM.test(lines[j]) || lines[j] === '지역 선택') break;
        blk.push(lines[j]);
        if (/^(확인매물|등록일)/.test(lines[j])) break;
      }
      blocks.set(blk.join('\n'), 1);
    }
    return blocks.size;
  };
  const expectedOf = () => { const m = (document.body.innerText || '').match(/(\d{1,4})\s*개\s*매물이\s*있습니다/); return m ? +m[1] : 0; };   // '54\n개 매물이 있습니다'

  // ---- 목록 펼치기(스크롤) ----
  // 네이버는 처음에 20건만 보여 주고 목록을 아래로 내리면 더 불러옴. 어느 요소가 스크롤 영역인지 속성으로 알 수 없어서 여러 방법을 함께 씀:
  // ① 화면의 '마지막 매물' 요소를 찾아 그 요소를 감싸는 모든 부모를 맨 아래로 내림 ② 마지막 매물을 화면 끝으로(scrollIntoView) ③ 휠·스크롤 신호 ④ 페이지 자체 ⑤ '더보기' 버튼
  // ⑥ 맨 아래에서 조금 올렸다 다시 내림(위치가 바뀌어야 더 불러오는 목록 대응)
  const lastItemEl = () => {
    let found = null;
    document.querySelectorAll('div,li,span,a,p,dd').forEach((e) => { if (e.children.length > 4) return; const t = String(e.innerText || '').trim(); if (t.length < 80 && ITEM.test(t.split('\n')[0].trim())) found = e; });
    return found;
  };
  const moreButtons = () => [...document.querySelectorAll('button,a,div,span')].filter((e) => e.children.length <= 2 && /(매물\s*)?더\s*보기|더\s*많은\s*매물|매물\s*더/.test(String(e.innerText || '').trim()) && String(e.innerText || '').trim().length < 14);
  // 2026-12-27(새 네이버부동산: 일반 스크롤로는 29건에서 멈춤) - 멈췄을 때 돌려 가며 쓰는 펼치기 방식들. 방식별로 늘어난 건수를 기록해 앱에 보고(어느 방식이 먹는지 확인용)
  const scrollers = () => { const el = lastItemEl(), out = []; for (let p = el && el.parentElement; p && p !== document.body && p !== document.documentElement; p = p.parentElement) if (p.scrollHeight > p.clientHeight + 5) out.push(p); return out; };
  const sentinelEl = () => { let f = null; document.querySelectorAll('div,span,p,li').forEach((e) => { if (e.children.length === 0 && String(e.textContent || '').trim() === '로딩중') f = e; }); return f; };
  const STRATS = [
    ['센티널보기', async () => { const e = sentinelEl(); if (e) { try { e.scrollIntoView({ block: 'center' }); } catch (x) {} for (const p of scrollers()) { try { p.scrollTop = p.scrollHeight; } catch (x) {} } } }],
    ['휠이벤트', async () => { for (const p of scrollers().slice(0, 2)) { const r = p.getBoundingClientRect(), t = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) || p; for (let k = 0; k < 6; k++) { try { t.dispatchEvent(new WheelEvent('wheel', { deltaY: 300, bubbles: true, cancelable: true, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 })); } catch (x) {} await sleep(80); } } }],
    ['조금씩내리기', async () => { for (const p of scrollers().slice(0, 1)) { for (let k = 0; k < 10; k++) { try { p.scrollTop = p.scrollTop + 180; p.dispatchEvent(new Event('scroll', { bubbles: true })); } catch (x) {} await sleep(90); } } }],
    ['위로갔다내리기', async () => { for (const p of scrollers().slice(0, 1)) { try { p.scrollTop = Math.max(0, p.scrollHeight * 0.5); } catch (x) {} await sleep(500); try { p.scrollTop = p.scrollHeight; p.dispatchEvent(new Event('scroll', { bubbles: true })); } catch (x) {} } }],
    ['키보드끝', async () => { for (const p of scrollers().slice(0, 1)) { try { p.setAttribute('tabindex', '-1'); p.focus({ preventScroll: true }); for (const key of ['PageDown', 'End']) { p.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true })); await sleep(120); } } catch (x) {} } }],
  ];
  const stratGain = {};
  const expandList = async (onProgress) => {
    resetIfMoved();
    const expected = expectedOf();
    let same = 0, last = harvest(), info = '', rounds = 0;
    let loadWaits = 0;
    for (let i = 0; i < 200 && same < 6; i++) {
      rounds++;
      const el = lastItemEl(), used = [];
      if (el) {
        for (let p = el.parentElement; p && p !== document.body && p !== document.documentElement; p = p.parentElement) {
          if (p.scrollHeight > p.clientHeight + 5) {
            const bottom = p.scrollHeight - p.clientHeight;
            try { if (i % 2 === 1) { p.scrollTop = Math.max(0, bottom - 80); await sleep(120); } p.scrollTop = bottom + 1000; p.dispatchEvent(new Event('scroll', { bubbles: true })); } catch (e) {}
            used.push(p.tagName.toLowerCase() + '.' + String(p.className || '').split(/\s+/)[0].slice(0, 18));
          }
        }
        try { el.scrollIntoView({ block: 'end' }); } catch (e) {}
        try { el.dispatchEvent(new WheelEvent('wheel', { deltaY: 800, bubbles: true })); } catch (e) {}
      }
      try { window.scrollTo(0, document.documentElement.scrollHeight); } catch (e) {}
      const mb = moreButtons()[0]; if (mb) { try { mb.click(); used.push('더보기 버튼'); } catch (e) {} }
      if (used.length) info = used.slice(0, 3).join(' > ');
      await sleep(1300);
      let n = harvest();
      // 2026-12-27(새 네이버부동산): 목록 맨 아래에 '로딩중'이 떠 있는 동안은 더 불러오는 중이라 끝난 게 아님 - 최대 약 15초씩 더 기다린 뒤 다시 셈
      for (let w = 0; w < 2 && /(^|\n)\s*로딩중\s*(\n|$)/.test(document.body.innerText || ''); w++) { loadWaits++; await sleep(1500); n = harvest(); }
      // 건수가 안 늘면 다른 펼치기 방식을 차례로 써 보고, 방식별로 늘어난 건수를 기록
      if (n === last && same >= 1) {
        for (const [nm, fn] of STRATS) {
          const before = harvest();
          try { await fn(); } catch (x) {}
          await sleep(1500); n = harvest();
          stratGain[nm] = (stratGain[nm] || 0) + (n - before);
          if (n > before) break;
        }
      }
      same = n === last ? same + 1 : 0; last = n;
      if (onProgress) onProgress(n, expected, i);
      if (expected && n >= expected) break;
    }
    return { n: last, expected, info: info || '스크롤 영역 못 찾음', rounds, loadWaits, strat: Object.keys(stratGain).map((k) => k + '+' + stratGain[k]).join(' ') };
  };

  // 읽은 매물 글(덩어리) → { text, n }
  const readListings = () => {
    harvest();
    const text = blocks.size ? [...blocks.keys()].join('\n\n') : (document.body.innerText || '');
    const n = text.split(/\r?\n/).filter((l) => ITEM.test(l.trim())).length;
    return { text, n };
  };
  // 목록을 끝까지 펼친 뒤 읽기(보내기 버튼과 시험이 같이 씀) → { text, n, expected, info }
  const collectListings = async (onProgress) => {
    const ex = await expandList(onProgress);
    const r = readListings();
    return { text: r.text, n: r.n, expected: ex.expected, info: ex.info, rounds: ex.rounds, loadWaits: ex.loadWaits, strat: ex.strat };
  };
  window.hgCollect = collectListings;   // 시험(tests/listing-collect.test.cjs)용
  window.hgExpand = expandList;

  const idleLabel = () => { btn.textContent = '📤 호가 보내기'; btn.style.background = '#1e5eff'; };

  // ---- 🔍 화면 글자 복사 (2026-12-27) - 네이버 새 화면(fin.land)에서 '매매 매물을 못 찾았어요'가 나올 때, 이 화면의 글자를 한 번에 복사해 개발 쪽에 붙여 줄 수 있게 함(읽는 방식을 새 화면에 맞추기 위한 진단용, 보내는 곳 없음·클립보드에만 복사)
  let diagBtn = null;
  const showDiag = () => {
    if (diagBtn) return;
    diagBtn = mkBtn('hg-diag-btn', '🔍 화면 글자 복사 (진단)', 64, '#6d4c41');
    diagBtn.onclick = async () => {
      const txt = '[주소] ' + location.href.replace(/(layer|center)=[^&]*/g, '$1=…') + '\n[화면 글자]\n' + String(document.body.innerText || '').slice(0, 60000);
      let ok = false;
      try { await navigator.clipboard.writeText(txt); ok = true; } catch (e) {}
      if (!ok) { try { const ta = document.createElement('textarea'); ta.value = txt; ta.style.cssText = 'position:fixed;left:-9999px;top:0;'; document.body.appendChild(ta); ta.select(); ok = document.execCommand('copy'); ta.remove(); } catch (e) {} }
      diagBtn.textContent = ok ? '✅ 복사됨 (' + txt.length + '자) - 채팅에 붙여 넣어 주세요' : '❌ 복사 실패 - 화면에서 Cmd+A, Cmd+C 해 주세요';
    };
  };

  // ---- 자동 실행(사건별) ----
  // 앱에서 물건 하나의 네이버 링크를 직접 눌렀을 때만(앱이 2분짜리 신호를 남김) 열린 화면에서 매물이 보이면 한 번 자동으로 펼치고 보냄. 신호는 읽는 즉시 지워 한 번만 쓰이고, 다른 단지로 이동하거나 여러 단지를 돌지 않음(일괄 자동 수집 아님)
  const autoRunOnce = async () => {
    let at = 0;
    try { at = (await chrome.storage.local.get('autoRunAt')).autoRunAt || 0; } catch (e) { return; }
    if (!at || Date.now() - at > 120000) return;
    for (let w = 0; w < 60; w++) { if (harvest() > 0) break; await sleep(1000); }   // 최대 60초 동안 매물이 나타나길 기다림
    try { const cur = (await chrome.storage.local.get('autoRunAt')).autoRunAt || 0; if (cur !== at) return; await chrome.storage.local.remove('autoRunAt'); } catch (e) { return; }
    if (harvest() > 0) { await sleep(800); btn.click(); }
  };
  window.hgAutoRunOnce = autoRunOnce;

  // ---- 빌라 지도 화면 판별·좌표(0.9.2) ----
  // 빌라 지도: 주소에 realEstateTypes=A05-A06-A07-C02(빌라류)가 있고 아파트 A01은 없음. 좌표: center=경도-위도(숫자)면 그대로, 네이버가 암호처럼 바꿨으면 처음 열 때 기억해 둔 값(content-villa-early.js, 같은 탭 sessionStorage).
  // 처음 열고 3초 뒤의 center와 지금 center가 다르면(지도를 움직임) 기억해 둔 좌표가 맞지 않아 보내지 않음.
  const centerParam = () => { try { return new URL(location.href).searchParams.get('center') || ''; } catch (e) { return ''; } };
  const parseCenter = (c) => { const mm = String(c).match(/^(1[2-3]\d\.\d+)[-,:](3[3-9]\.\d+)$/); return mm ? { lon: +mm[1], lat: +mm[2] } : null; };
  let center0 = null; setTimeout(() => { center0 = centerParam(); }, 3000);
  const villaMapInfo = () => {
    let rt = ''; try { rt = new URL(location.href).searchParams.get('realEstateTypes') || ''; } catch (e) {}
    if (!/A0[567]|C02/.test(rt) || /A01/.test(rt)) return null;
    const cur = centerParam(); let pos = parseCenter(cur), z = 0;
    try { z = +(new URL(location.href).searchParams.get('zoom') || 0); } catch (e) {}
    if (!pos) {
      if (center0 !== null && cur !== center0) return { err: '지도를 움직였어요 - 앱의 네이버 링크로 다시 열어 처음 화면에서 눌러 주세요' };
      let st = null; try { st = JSON.parse(sessionStorage.getItem('hg_ms0') || 'null'); } catch (e) {}
      if (st && st.lat) pos = { lat: st.lat, lon: st.lon }; if (st && st.z && !z) z = st.z;
    }
    if (!pos) return { err: '지도 좌표를 못 찾았어요 - 앱의 네이버 링크로 열어 주세요' };
    return { lat: pos.lat, lon: pos.lon, z: z, enc: cur };
  };

  // ---- 📤 호가 보내기 ----
  let closePending = false;   // 보낸 뒤 창 닫기 카운트다운 중(이때 버튼은 '닫기 취소'로만 동작)
  btn.onclick = async () => {
    if (closePending) return;
    btn.disabled = true;
    try {
      toast('매물 읽는 중…');
      // 이미 화면에 다 불러와져 있으면(읽은 건수가 화면 표시 건수에 닿았으면) 다시 내리지 않고 바로 읽음
      resetIfMoved(); let exp = expectedOf(), got = harvest(), n, text, expected = exp, dg = '';
      if (!exp || got < exp) { const c = await collectListings((nn, ee) => toast('매물 펼치는 중 ' + nn + (ee ? '/' + ee : '') + '건')); text = c.text; n = c.n; expected = c.expected; dg = '펼침 ' + c.rounds + '회 · 로딩대기 ' + c.loadWaits + '회 · 스크롤영역 ' + c.info + ' · 방식별 늘어난 건수 ' + (c.strat || '없음'); if (expected && n < expected * 0.9) { toast('↻ ' + n + '/' + expected + '건만 읽혀 한 번 더 내려요…'); const c2 = await collectListings(); if (c2.n > n) { text = c2.text; n = c2.n; } } }
      else { const r = readListings(); text = r.text; n = r.n; }
      if (!n) {
        toast('매매 매물을 못 찾았어요 - 화면 구조를 앱에 보고하는 중…', false); showDiag(); btn.disabled = false;
        // 2026-12-27(사용자: 문제마다 스크린샷을 보내는 건 비효율) - 못 읽으면 이 화면의 글자를 앱 수신함에 '참고자료(probe)'로 자동 보관해 개발 쪽이 직접 확인(권리분석·호가에는 반영 안 됨). 사용자가 누른 이 한 번의 클릭에서만 동작
        try {
          const rep = '[네이버부동산 화면 구조 보고 ' + chrome.runtime.getManifest().version + ']\n[주소] ' + location.href.replace(/(layer|center)=[^&]*/g, '$1=…') + '\n[읽은 매물 0건 / 화면 표시 ' + expectedOf() + '건]\n' + String(document.body.innerText || '').slice(0, 100000);
          chrome.runtime.sendMessage({ type: 'send', kind: 'probe', text: rep, url: location.href }, () => { void chrome.runtime.lastError; toast('매매 매물을 못 찾았어요 - 화면 구조를 앱에 보냈어요(개발 쪽에서 확인)', false); });
        } catch (e) {}
        return;
      }
      // 2026-12-27 빌라 호가(0.9.2): 새 지도 주소(realEstateTypes에 빌라 코드 A05·A06·A07·C02, 아파트 A01 없음)에서 누르면 지도 목록 전체를 빌라 호가로 보냄(서버 api/villa-asks). 좌표는 주소의 center=경도-위도(숫자일 때) 또는 처음 열었을 때 기억해 둔 값
      const vm = villaMapInfo();
      if (vm) {
        if (vm.err) { toast(vm.err, false); btn.disabled = false; setTimeout(idleLabel, 6000); return; }
        toast('빌라 호가 보내는 중… (' + n + '건)');
        chrome.runtime.sendMessage({ type: 'sendVillaAsks', lat: vm.lat, lon: vm.lon, zoom: vm.z || null, enc: vm.enc, url: location.href.replace(/(layer)=[^&]*/g, '$1=…'), items: [...blocks.keys()] }, (res) => {
          if (!res || !res.ok) toast('❌ 빌라 호가 보내기 실패' + (res && res.error ? ': ' + res.error : ''), false);
          else toast('✅ 빌라 호가 저장됨: ' + res.n + '건', true);
          setTimeout(() => { idleLabel(); btn.disabled = false; }, 8000);
        });
        return;
      }
      toast('보내는 중… (' + n + '건' + (expected ? ' / 화면 표시 ' + expected + '건' : '') + ')');
      chrome.runtime.sendMessage({ type: 'send', text, url: location.href }, (res) => {
        if (!res || !res.ok) toast('❌ 보내기 실패', false);
        else if (res.applied) {
          const a = (res.result && res.result.applied) || [];
          if (a.length) {
            const msgOk = '✅ 앱에 반영됨: ' + a.slice(0, 2).map((x) => x.name + ' ' + x.pyung + '평 매물 ' + x.n + '건').join(' · ');
            toast(msgOk, true);
            // 앱에 반영되면 이 네이버 창을 닫음(3초 안에 이 버튼을 누르면 닫지 않음). 반영 안 됐거나 실패하면 닫지 않음
            let cancel = false; const stopClose = () => { cancel = true; toast(msgOk + ' (창 닫기 취소)', true); };
            closePending = true; btn.disabled = false; btn.addEventListener('click', stopClose, { once: true });
            (async () => {
              for (let s2 = 3; s2 > 0 && !cancel; s2--) { toast(msgOk + ' · ' + s2 + '초 뒤 이 창을 닫아요(누르면 취소)', true); await sleep(1000); }
              btn.removeEventListener('click', stopClose); closePending = false;
              if (!cancel) {
                // 닫기 요청 → 실패하면 이유를 버튼에 보여 주고(2026-11-21: 닫히지 않는데 이유를 알 수 없었음) 마지막 수단으로 window.close도 시도
                const showFail = (why) => { try { window.close(); } catch (e) {} setTimeout(() => toast('⚠️ 창을 자동으로 닫지 못했어요(' + why + ') - 직접 닫아 주세요', false), 500); };
                try { chrome.runtime.sendMessage({ type: 'closeSelf' }, (r) => { const err = chrome.runtime.lastError; if (err) showFail(err.message || '확장 연결 끊김'); else if (r && r.ok === false) showFail(r.reason || r.error || '닫기 거부'); }); } catch (e) { showFail(String(e && e.message || e)); }
              }
              else setTimeout(idleLabel, 6000);
            })();
            return;
          }
          else {
            toast('⚠️ 받았지만 반영된 물건이 없어요 (' + ((res.result && res.result.text) || '대상 단지가 아니거나 같은 평형 없음') + ')', false);
            // 2026-12-27: 반영이 안 됐을 때 읽은 건수·펼침 정보를 참고자료로 보관(원인 확인용, 호가·판정에는 반영 안 됨)
            try { chrome.runtime.sendMessage({ type: 'send', kind: 'probe', text: '[읽기 결과 보고 ' + chrome.runtime.getManifest().version + '] 읽은 매물 ' + n + '건 / 화면 표시 ' + (expected || '알 수 없음') + ' · ' + dg + '\n[주소] ' + location.href.replace(/(layer|center)=[^&]*/g, '$1=…') + '\n' + String(document.body.innerText || '').slice(0, 20000), url: location.href }, () => { void chrome.runtime.lastError; }); } catch (e) {}
          }
        } else toast(res.noApp ? '⏳ 앱 탭이 안 열려 있어요 - 앱을 열면 자동 반영돼요' : '⏳ 앱이 아직 처리 중이에요 - 앱 화면에서 확인하세요', null);
        setTimeout(() => { idleLabel(); btn.disabled = false; }, 8000);
      });
      return;
    } catch (e) { toast('오류: ' + e.message, false); }
    setTimeout(() => { idleLabel(); btn.disabled = false; }, 4000);
  };
  autoRunOnce();
})();
