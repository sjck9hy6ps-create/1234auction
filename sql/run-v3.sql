-- [3차] 2026-12-05 비교 기준 통일: 전체를 Supabase SQL 편집기에 한 번에 붙여넣고 실행. 중간에 오류가 나면 아무것도 바뀌지 않음.
begin;

-- 바꾸기 전 함수 내용을 보관(되돌릴 때 사용)
create table if not exists fn_backup_20261205 as
  select proname::text as name, pg_get_functiondef(oid) as definition, now() as saved_at
  from pg_proc where proname in ('rpc_top_dongs', 'rpc_bucket_avg_price', 'rpc_new_high_dongs');
alter table fn_backup_20261205 enable row level security;

-- 같은 이름의 함수는 인자 형태와 상관없이 모두 지우고 새로 만듦(위에 보관해 둠)
do $do$
declare r record;
begin
  for r in select oid::regprocedure as sig from pg_proc
           where proname in ('rpc_bucket_avg_price', 'rpc_new_high_dongs') and pronamespace = 'public'::regnamespace
  loop
    execute 'drop function ' || r.sig;
  end loop;
end
$do$;

-- 1) 지역 순위 함수: 직거래·해제 제외
create or replace function rpc_top_dongs(p_cutoff int, p_sido text, p_type text, p_limit int default 20)
returns table(region text, dong text, cnt bigint)
language sql stable as $$
  select region, dong, count(*) as cnt from (
    select region, dong from house_trades
      where coalesce(dealing_type, '') <> '직거래' and coalesce(trim(cdeal_type), '') = '' and p_type = 'apt' and deal_date >= p_cutoff and dong is not null and dong <> ''
        and (p_sido is null or p_sido = '' or region like p_sido || '%')
    union all
    select region, dong from villa_trades
      where coalesce(dealing_type, '') <> '직거래' and p_type = 'villa' and deal_date >= p_cutoff and dong is not null and dong <> ''
        and (p_sido is null or p_sido = '' or region like p_sido || '%')
    union all
    select region, dong from single_trades
      where coalesce(dealing_type, '') <> '직거래' and p_type = 'villa' and deal_date >= p_cutoff and dong is not null and dong <> ''
        and (p_sido is null or p_sido = '' or region like p_sido || '%')
  ) t
  group by region, dong order by cnt desc limit p_limit;
$$;

create function rpc_bucket_avg_price(p_start int, p_end int, p_sido text, p_type text, p_min_size int, p_max_size int)
returns table(region text, dong text, danji text, avg_price numeric, cnt bigint, new_cnt bigint, new_avg_price numeric)
language sql stable as $$
  with raw as (
    select region, dong, coalesce(nullif(danji, ''), '(단지미상)') as danji, price, size, build_year from house_trades
      where coalesce(dealing_type, '') <> '직거래' and coalesce(trim(cdeal_type), '') = '' and p_type = 'apt' and deal_date >= p_start and deal_date < p_end
        and size >= p_min_size and size <= p_max_size
        and dong is not null and dong <> ''
        and (p_sido is null or p_sido = '' or region like p_sido || '%')
    union all
    select region, dong, coalesce(nullif(danji, ''), '(단지미상)') as danji, price, size, build_year from villa_trades
      where coalesce(dealing_type, '') <> '직거래' and p_type = 'villa' and deal_date >= p_start and deal_date < p_end
        and size >= p_min_size and size <= p_max_size
        and dong is not null and dong <> ''
        and (p_sido is null or p_sido = '' or region like p_sido || '%')
    union all
    select region, dong, coalesce(nullif(danji, ''), '(단지미상)') as danji, price, size, build_year from single_trades
      where coalesce(dealing_type, '') <> '직거래' and p_type = 'villa' and deal_date >= p_start and deal_date < p_end
        and size >= p_min_size and size <= p_max_size
        and dong is not null and dong <> ''
        and (p_sido is null or p_sido = '' or region like p_sido || '%')
  ),
  tagged as (
    select region, dong, danji,
      (price::numeric / nullif(size, 0)) * 3.305785 as ppp,
      (build_year is not null and build_year >= (extract(year from current_date)::int - case when p_type = 'apt' then 2 else 3 end)) as is_new
    from raw
  ),
  existing as (
    select region, dong, danji, ppp from tagged where not is_new
  ),
  stats as (
    select region, dong, avg(ppp) as mean_ppp, stddev_pop(ppp) as sd_ppp
    from existing group by region, dong
  ),
  clipped as (
    select e.region, e.dong, e.danji, e.ppp
    from existing e
    join stats s on s.region = e.region and s.dong = e.dong
    where e.ppp <= s.mean_ppp + 2.5 * coalesce(s.sd_ppp, 0)
      and e.ppp >= s.mean_ppp - 2.5 * coalesce(s.sd_ppp, 0)
  ),
  new_agg as (
    select region, dong, avg(ppp) as new_avg_price, count(*) as new_cnt
    from tagged where is_new group by region, dong
  )
  select c.region, c.dong, c.danji,
    avg(c.ppp) as avg_price,
    count(*) as cnt,
    coalesce(n.new_cnt, 0) as new_cnt,
    n.new_avg_price
  from clipped c
  left join new_agg n on n.region = c.region and n.dong = c.dong
  group by c.region, c.dong, c.danji, n.new_cnt, n.new_avg_price;
$$;

create function rpc_new_high_dongs(p_cutoff int, p_end int, p_sido text, p_type text, p_min_size int default 10, p_max_size int default 300, p_limit int default 50)
returns table(region text, dong text, cnt bigint)
language sql stable as $$
  with raw as (
    select region, dong, coalesce(nullif(danji, ''), '(단지미상)') as danji, deal_date, build_year,
      (price::numeric / nullif(size, 0)) * 3.305785 as ppp
    from house_trades
      where coalesce(dealing_type, '') <> '직거래' and coalesce(trim(cdeal_type), '') = '' and p_type = 'apt' and size >= p_min_size and size <= p_max_size
        and dong is not null and dong <> ''
        and (p_sido is null or p_sido = '' or region like p_sido || '%')
    union all
    select region, dong, coalesce(nullif(danji, ''), '(단지미상)') as danji, deal_date, build_year,
      (price::numeric / nullif(size, 0)) * 3.305785 as ppp
    from villa_trades
      where coalesce(dealing_type, '') <> '직거래' and p_type = 'villa' and size >= p_min_size and size <= p_max_size
        and dong is not null and dong <> ''
        and (p_sido is null or p_sido = '' or region like p_sido || '%')
    union all
    select region, dong, coalesce(nullif(danji, ''), '(단지미상)') as danji, deal_date, build_year,
      (price::numeric / nullif(size, 0)) * 3.305785 as ppp
    from single_trades
      where coalesce(dealing_type, '') <> '직거래' and p_type = 'villa' and size >= p_min_size and size <= p_max_size
        and dong is not null and dong <> ''
        and (p_sido is null or p_sido = '' or region like p_sido || '%')
  ),
  ranked as (
    select region, dong, danji, deal_date, build_year, ppp,
      max(ppp) over (
        partition by region, dong, danji
        order by deal_date
        range between unbounded preceding and 1 preceding
      ) as prior_max_ppp
    from raw
  )
  select region, dong, count(*) as cnt
  from ranked
  where deal_date >= p_cutoff
    and (p_end is null or deal_date < p_end)
    and prior_max_ppp is not null and ppp > prior_max_ppp
    -- 신축(아파트 준공 2년 이내, 빌라 3년 이내) 거래는 신고가 이벤트로 셈하지 않음
    and not (build_year is not null
             and build_year >= (extract(year from current_date)::int - case when p_type = 'apt' then 2 else 3 end))
  group by region, dong
  order by cnt desc
  limit p_limit;
$$;

-- 2) 빌라·단독 매매에 해제 표시 칸 추가
alter table villa_trades add column if not exists cdeal_type text;
alter table single_trades add column if not exists cdeal_type text;

commit;

-- 확인용: 보관된 함수 3개가 보이면 정상
select name, saved_at from fn_backup_20261205;
