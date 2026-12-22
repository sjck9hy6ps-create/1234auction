/* 2026-12-12(사용자: 서버(Supabase) 상태에 따라 앱 사용 여부가 갈리면 안 됨) - 입찰후보 사전 계산 결과(leader_follower_cache 'board|…')를 정적 파일로 내보냄.
   내보낸 파일은 Cloudflare Pages(무료)에 올라가 앱이 먼저 읽고, 못 읽을 때만 서버(API)를 씀. 파일 이름: 'board|cache|meta' → cache_meta.json, 'board|villa|3' → villa_3.json */
import { createClient } from '@supabase/supabase-js';
import ws from 'ws';
import fs from 'fs';
const url = process.env.SUPABASE_URL?.trim(), key = process.env.SUPABASE_SERVICE_ROLE_KEY?.trim();
if (!url || !key) { console.error('❌ SUPABASE_URL/KEY 없음'); process.exit(1); }
const supabase = createClient(url, key, { auth: { persistSession: false }, realtime: { transport: ws } });
fs.rmSync('dist', { recursive: true, force: true }); fs.mkdirSync('dist/b', { recursive: true });
const PRE = ['board|cache|', 'board|villa|', 'board|chart|', 'board|hist|', 'board|band|', 'board|top10|', 'board|diff|'];
let files = 0, bytes = 0; const seen = {};
for (const pre of PRE) {
  let last = '';
  for (;;) {
    let data = null, error = null;
    for (let t = 1; t <= 4; t++) {
      ({ data, error } = await supabase.from('leader_follower_cache').select('id,payload').like('id', pre + '%').gt('id', last).order('id', { ascending: true }).limit(40));
      if (!error) break;
      console.error(`⚠️ ${pre} 읽기 실패(${t}/4): ${error.message}`); await new Promise(r => setTimeout(r, 2000 * t));
    }
    if (error) { console.error('❌ 읽기 실패로 중단(이전에 올린 파일은 그대로 유지)'); process.exit(1); }
    if (!data || !data.length) break;
    for (const r of data) {
      /* 2026-12-23: 저장된 행마다 계산 때 쓴 '대장·후발 자료 전체'의 사본(_uvV·_ovV, 행당 약 0.7MB)이 들어가 묶음이 26MB를 넘어 올리기가 실패함. 이 두 값은 같은 자료인지 확인용 표시일 뿐이라(불러오면 다시 만들어짐) 빼도 값은 같음 */
      try { const its = r.payload && r.payload.items; if (its) for (const k of Object.keys(its)) { const rw = its[k] && its[k].row; if (rw) { delete rw._uvV; delete rw._ovV; } } } catch (e) {}
      const name = r.id.slice(6).replace(/\|/g, '_') + '.json', body = JSON.stringify(r.payload ?? {});
      if (body.length > 19 * 1024 * 1024 && body.length <= 24 * 1024 * 1024) console.log(`::warning::${name} ${(body.length / 1048576).toFixed(1)}MB - Pages 한도(25MB)의 80%를 넘었어요(한도에 닿기 전에 줄여야 해요)`);
      if (body.length > 24 * 1024 * 1024) { console.error(`❌ ${name} ${(body.length / 1048576).toFixed(1)}MB - Pages 파일 한도(25MB) 초과`); process.exit(1); }
      fs.writeFileSync('dist/b/' + name, body); files++; bytes += body.length; seen[pre] = (seen[pre] || 0) + 1; last = r.id;
    }
    if (data.length < 40) break;
  }
}
// 안전 확인: 입찰후보 저장 계산(cache_meta)이 없거나 비어 있으면 올리지 않음(빈 파일로 이전 것을 덮어쓰지 않도록)
let meta = null; try { meta = JSON.parse(fs.readFileSync('dist/b/cache_meta.json', 'utf8')); } catch (e) {}
if (!meta || !meta.n || !meta.at) { console.error('❌ board|cache|meta가 없거나 비어 있음 - 내보내기 중단'); process.exit(1); }
const missing = []; for (let i = 0; i < meta.n; i++) if (!fs.existsSync(`dist/b/cache_${i}.json`)) missing.push(i);
if (missing.length) { console.error(`❌ 입찰후보 묶음 ${missing.length}개 빠짐(예: ${missing.slice(0, 5)}) - 내보내기 중단`); process.exit(1); }
fs.writeFileSync('dist/_headers', '/b/*\n  Access-Control-Allow-Origin: *\n  Cache-Control: public, max-age=60\n');
console.log(`✔ 내보냄: 파일 ${files}개 · ${(bytes / 1048576).toFixed(1)}MB · 입찰후보 묶음 ${meta.n}개(저장 ${new Date(meta.at).toISOString()}) · ` + Object.entries(seen).map(([k, v]) => `${k}${v}`).join(' '));
