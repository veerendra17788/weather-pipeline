-- The hottest day in each city (max temp_max).
-- The total rainfall per city.
-- The average temperature per city, ranked from highest to lowest.
-- A rolling 3-day average of temp_avg per city using a window function: AVG(temp_avg) OVER (PARTITION BY city ORDER BY date ROWS BETWEEN 2 PRECEDING AND CURRENT ROW).


select city, date, temp_max from (
    select city, date, temp_max,
           rank() over (partition by city order by temp_max desc) as rnk
    from weather
) t where rnk = 1;

select
    city, 
    round(sum(rain_mm), 1) as total_rainfall
from weather
group by city;


select city,
       round(avg(temp_avg), 1) as avg_temp,
       rank() over (order by avg(temp_avg) desc) as rnk
from weather
group by city;


SELECT
    city, 
    temp_avg,
    avg(temp_avg) over(partition by city order by date rows between 2 preceding and current row) as rolling_avg
from weather;
