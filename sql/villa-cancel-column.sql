-- 2026-12-05 비교 기준 통일: 빌라·단독 매매에도 해제 표시 칸 추가. Supabase SQL 편집기에서 한 번 실행한 뒤, 수집기가 값을 채우게 고치고 다시 수집.
alter table villa_trades add column if not exists cdeal_type text;
alter table single_trades add column if not exists cdeal_type text;
