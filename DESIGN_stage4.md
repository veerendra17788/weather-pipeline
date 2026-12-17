# Stage 4 Design Note: Star Schema for the Weather Data

## 1. Business process
Daily weather observations for cities.

## 2. Grain
One row in `fact_weather` = the weather of one city on one date.

## 3. Dimensions

### dim_city (one row per city)
| Column | Type (SQLite) | Notes |
|---|---|---|
| city_key | INTEGER | **Primary key.** Surrogate key (1, 2, 3...), created by the warehouse. |
| city_name | TEXT | From `config.py`. |
| country | TEXT | Added by me, the API does not give it (see section 7). |
| latitude | REAL | From the API. |
| longitude | REAL | From the API. |
| elevation | REAL | From the API (metres). |
| timezone | TEXT | From the API, for example `Asia/Kolkata`. |

- **Unique constraint** on (`city_name`, `country`), so the same city cannot be added twice.
- **Why a surrogate key:** the city name can repeat in different countries (Hyderabad in India and Pakistan), and names can change or be spelled differently in different sources. A surrogate key stays stable, is small and fast to join, and the fact table does not need to repeat text.

### dim_date (one row per calendar day)
| Column | Type (SQLite) | Notes |
|---|---|---|
| date_key | INTEGER | **Primary key.** The date as a number, for example `20261207`. |
| date | TEXT | `2026-12-07` |
| year | INTEGER | 2026 |
| quarter | INTEGER | 1 to 4 |
| month | INTEGER | 1 to 12 |
| month_name | TEXT | December |
| day | INTEGER | 1 to 31 |
| weekday_name | TEXT | Monday |
| is_weekend | INTEGER | 0 or 1 |

- **Why a separate table:** it contains every date in the range, including days with no weather row, so I can find gaps. It also holds attributes that need one agreed definition (weekday, quarter, weekend), so all queries use the same one.
- **Why `date_key` is an integer like `20261207`:** it is small, it sorts in date order, and it is readable. (Date dimensions are the usual case where a meaningful key is accepted.)

## 4. Fact table

### fact_weather
| Column | Type (SQLite) | Kind |
|---|---|---|
| city_key | INTEGER | Foreign key to `dim_city.city_key` |
| date_key | INTEGER | Foreign key to `dim_date.date_key` |
| temp_max | REAL | Fact, non-additive |
| temp_min | REAL | Fact, non-additive |
| temp_avg | REAL | Fact, non-additive (calculated from max and min) |
| rain_mm | REAL | Fact, additive |

- **Primary key:** (`city_key`, `date_key`). This is the grain: one row per city per date.
- **Additive** means a sum makes sense (total rain for a month). **Non-additive** means a sum makes no sense (adding temperatures), so I use average, min or max.

## 5. Diagram

```
                dim_date
        (date_key PK, date, year, quarter,
         month, month_name, day,
         weekday_name, is_weekend)
                  |
                  | date_key
                  |
          +--------------------+
          |    fact_weather    |
          | city_key  (FK)     |
          | date_key  (FK)     |
          | temp_max           |
          | temp_min           |
          | temp_avg           |
          | rain_mm            |
          +--------------------+
                  |
                  | city_key
                  |
                dim_city
        (city_key PK, city_name, country,
         latitude, longitude, elevation, timezone)
```

## 6. Business questions the star answers
The flat `weather` table has no country, month name, or weekday, so these are hard there.
1. Total rain per country per month.
2. In each country, which month has the most heavy-rain days (more than 10 mm)?
3. Average max temperature by quarter for each country, to compare seasons.

## 7. Where the country data comes from
The API gives latitude, longitude, elevation and timezone, but not the country. I will add a dictionary in `config.py` that maps each city to its country (for example `"Delhi": "India"`). When `dim_city` is built, a city without a country makes the build **fail with a clear error**, instead of loading an "Unknown" value that would silently break country reports.
Alternative: a geocoding API that looks up the country for a city. I would need to check its documentation first, and it adds a dependency on another service, so a manual dictionary is simpler for 5 cities.
