/* 메인 검색칸 사건번호 검색 시험(2026-12-27): 띄어쓰기가 낀 사건번호·짧은 번호도 찾는지 */
import http from 'node:http'; import fs from 'node:fs'; import path from 'node:path';
import { fileURLToPath } from 'node:url';
const ROOT=path.join(path.dirname(fileURLToPath(import.meta.url)),'..','public');
let pw; try{pw=await import('playwright');}catch(e){pw=await import('playwright-core');}
const {chromium}=pw.default&&pw.default.chromium?pw.default:pw;
const server=http.createServer((q,r)=>{const u=decodeURIComponent((q.url||'/').split('?')[0]);const f=path.join(ROOT,u==='/'?'index.html':u);if(!fs.existsSync(f)||fs.statSync(f).isDirectory()){r.writeHead(404);r.end('{}');return;}r.writeHead(200,{'Content-Type':f.endsWith('.html')?'text/html; charset=utf-8':'application/octet-stream'});r.end(fs.readFileSync(f));});
await new Promise(r=>server.listen(0,'127.0.0.1',r));const base='http://127.0.0.1:'+server.address().port;
const b=await chromium.launch(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{});const p=await (await b.newContext({viewport:{width:1200,height:900}})).newPage();
await p.route(u=>!String(u).startsWith(base),r=>r.abort());await p.route(u=>String(u).startsWith(base+'/api/'),r=>r.fulfill({status:404,body:'{}'}));
await p.goto(base+'/index.html',{waitUntil:'domcontentloaded'});await p.waitForFunction(()=>typeof searchAuctionItems==='function');
const r=await p.evaluate(()=>{window.auctionList=[{id:'1',caseNo:'2025타경 805',name:'A빌라',addr:'경기 안산시 일동 624-9',dong:'일동'},{id:'2',caseNo:'2024-56632',name:'B',addr:'서울 x',dong:'가'},{id:'3',caseNo:'2025-1234(1)',name:'C',addr:'y',dong:'나'},{id:'4',caseNo:'2026-100101',name:'D',addr:'충북 청주시 사천로 100-101',dong:'다'},{id:'5',caseNo:'2026-50105(2)',name:'E',addr:'충북 청주시 사천로 100-101',dong:'다'}];
return ['2025타경805','2025타경 805','2025 타경 805','2025-805','25-805','25타경805','2025 - 805','805','100101','2024-56632','2024타경56632','2024 타경 56632','2025타경1234','1234'].map(q=>[q,searchAuctionItems(q).map(x=>x.auction.id).join(',')]);});
const want={'2025타경805':'1','2025타경 805':'1','2025 타경 805':'1','2025-805':'1','25-805':'1','100101':'4','25타경805':'1','2025 - 805':'1','805':'1','2024-56632':'2','2024타경56632':'2','2024 타경 56632':'2','2025타경1234':'3','1234':'3'};
let bad=0;for(const [q,got] of r){if(want[q]!==undefined&&want[q]!==got){bad++;console.log('실패',q,'기대',want[q],'실제',got);}}
await b.close();server.close();
if(bad){process.exit(1);}console.log('사건번호 검색 시험 모두 통과');
