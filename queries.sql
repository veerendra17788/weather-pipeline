-- The hottest day in each city (max temp_max).
-- The total rainfall per city.
-- The average temperature per city, ranked from highest to lowest.
-- A rolling 3-day average of temp_avg per city using a window function: AVG(temp_avg) OVER (PARTITION BY city ORDER BY date ROWS BETWEEN 2 PRECEDING AND CURRENT ROW).
-- Total rain per country per month (use dim_city.country and dim_date.month_name).
-- The number of rainy days (more than 10 mm) per country, per quarter.
-- dates in dim_date between 2026-10-27 and 2026-12-20 with no row in fact_weather (a LEFT JOIN or NOT EXISTS, the anti-join from your practice). It should return 16 days.

-- Queries 1-4 use the flat weather table. It has only city_id, so we join dim_city to show the name.
-- We group and partition by city_id (not by name), because two cities can have the same name.

select city_name, country, date, temp_max from (
    select c.city_name, c.country, w.date, w.temp_max,
           rank() over (partition by w.city_id order by w.temp_max desc) as rnk
    from weather w
    join dim_city c on c.source_city_id = w.city_id
) t where rnk = 1;

select
    c.city_name,
    c.country,
    round(sum(w.rain_mm), 1) as total_rainfall
from weather w
join dim_city c on c.source_city_id = w.city_id
group by w.city_id, c.city_name, c.country;


select c.city_name,
       c.country,
       round(avg(w.temp_avg), 1) as avg_temp,
       rank() over (order by avg(w.temp_avg) desc) as rnk
from weather w
join dim_city c on c.source_city_id = w.city_id
group by w.city_id, c.city_name, c.country;


SELECT
    c.city_name,
    c.country,
    w.date,
    w.temp_avg,
    avg(w.temp_avg) over(partition by w.city_id order by w.date rows between 2 preceding and current row) as rolling_avg
from weather w
join dim_city c on c.source_city_id = w.city_id;

SELECT
    c.country,
    d.year,
    d.month,
    round(sum(w.rain_mm), 1) as total_rain
FROM fact_weather w
join dim_city c on w.city_key = c.city_key
join dim_date d on w.date_key = d.date_key
group by c.country, d.year, d.month
order by c.country, d.year, d.month;

SELECT
    c.country,
    d.quarter,
    count(1) as no_of_rainy_days
from fact_weather w
join dim_city c on w.city_key = c.city_key
join dim_date d on w.date_key = d.date_key
where w.rain_mm > 10
group by c.country, d.quarter;


select
    d.date
from dim_city c
cross join dim_date d
left join fact_weather w on d.date_key = w.date_key
where w.date_key is null
and 
d.date between '2026-10-27' and '2026-12-20'
order by d.date;

-- Q8: rain per region per month (full months only). Uses the CURRENT region of each city (type 1).
select
    c.region,
    d.year,
    d.month,
    round(sum(w.rain_mm), 1) as total_rain_mm,
    count(*) as city_days
from fact_weather w
join dim_city c on w.city_key = c.city_key
join dim_date d on w.date_key = d.date_key
where d.date < '2026-12-01'
group by c.region, d.year, d.month
order by c.region, d.year, d.month;
