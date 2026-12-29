from config import setup_logging, DB_PATH, START_DATE, END_DATE
from geocode import load_resolved, load_regions
import logging, sqlite3, sys, datetime

setup_logging()

logger = logging.getLogger(__name__)

def build_dim_city():
    # The city details (id, country, coordinates, timezone) come from cities_resolved.json,
    # which geocode.py built from cities.csv. No hand-typed country list any more.
    resolved = load_resolved()
    if not resolved:
        logger.error("cities_resolved.json is empty or missing. Run: python geocode.py")
        return 1

    # The region is read from cities.csv on every run, so editing the CSV and re-running changes it.
    regions = load_regions()

    rows = []
    for key, c in resolved.items():
        region = regions.get(key)
        if not region:
            logger.error(f"no region in cities.csv for {key}")
            return 1
        rows.append((c["id"], c["name"], c["country"], region,
                     c["longitude"], c["latitude"], c["elevation"], c["timezone"]))

    conn = sqlite3.connect(DB_PATH)

    try:
        conn.execute('PRAGMA foreign_keys = ON;')
        # source_city_id is the business key from the geocoding API. city_key (the surrogate key)
        # is created by SQLite. If the city already exists, update it in place and keep its city_key.
        conn.executemany(
            'INSERT INTO dim_city (source_city_id, city_name, country, region, longitude, latitude, elevation, timezone) '
            'VALUES (?,?,?,?,?,?,?,?) '
            'ON CONFLICT (source_city_id) DO UPDATE SET '
            'city_name = excluded.city_name, country = excluded.country, region = excluded.region, '
            'longitude = excluded.longitude, latitude = excluded.latitude, '
            'elevation = excluded.elevation, timezone = excluded.timezone',
            rows)

        conn.commit()
        logger.info(f"dim_city ready: {len(rows)} cities")
        return 0
    except Exception:
        logger.exception("failed")
        return 1
    finally:
        conn.close()

# Fixed name lists: strftime("%A") depends on the computer's language, these do not.
WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTH_NAMES = ["January", "February", "March", "April", "May", "June",
               "July", "August", "September", "October", "November", "December"]


def build_dim_date():
    start = datetime.date.fromisoformat(START_DATE)
    end = datetime.date.fromisoformat(END_DATE)

    rows = []
    day = start
    while day <= end:
        weekday = day.weekday()                      # 0 = Monday ... 6 = Sunday
        rows.append((
            day.year * 10000 + day.month * 100 + day.day,   # date_key, for example 20261207
            day.isoformat(),                                # date, for example 2026-12-07
            day.year,
            (day.month - 1) // 3 + 1,                       # quarter: months 1-3 -> 1, 4-6 -> 2, ...
            day.month,
            MONTH_NAMES[day.month - 1],
            day.day,
            WEEKDAY_NAMES[weekday],
            1 if weekday >= 5 else 0,                       # Saturday (5) or Sunday (6)
        ))
        day += datetime.timedelta(days=1)

    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute('PRAGMA foreign_keys = ON;')
        # INSERT OR IGNORE: a date that already exists is skipped, so running twice is safe.
        # Not INSERT OR REPLACE: REPLACE deletes the old row first, and fact rows will point to it.
        conn.executemany(
            'INSERT OR IGNORE INTO dim_date '
            '(date_key, date, year, quarter, month, month_name, day, weekday_name, is_weekend) '
            'VALUES (?,?,?,?,?,?,?,?,?)',
            rows)
        conn.commit()
        logger.info(f"dim_date ready: {len(rows)} dates from {START_DATE} to {END_DATE}")
        return 0
    except Exception:
        logger.exception("failed to build dim_date")
        return 1
    finally:
        conn.close()

def build_fact_weather():
    
    conn = sqlite3.connect(DB_PATH)

    try:
        conn.execute('PRAGMA foreign_keys = ON;')

        conn.execute(
        'INSERT INTO fact_weather '
        '(city_key, date_key, temp_max, temp_min, temp_avg, rain_mm) '
        'SELECT c.city_key, d.date_key, w.temp_max, w.temp_min, w.temp_avg, w.rain_mm '
        'FROM weather w '
        'JOIN dim_city c ON c.source_city_id = w.city_id '
        'JOIN dim_date d ON d.date = w.date '
        'WHERE true '
        'ON CONFLICT (city_key, date_key) DO UPDATE SET '
            'temp_max = excluded.temp_max, '
            'temp_min = excluded.temp_min, '
            'temp_avg = excluded.temp_avg, '
            'rain_mm  = excluded.rain_mm '
        )

        conn.commit()

        # An inner join drops a row silently when its city or date has no dimension row.
        # So compare the counts: every weather row must have become one fact row.
        weather_rows = conn.execute("SELECT COUNT(*) FROM weather").fetchone()[0]
        fact_rows = conn.execute("SELECT COUNT(*) FROM fact_weather").fetchone()[0]
        if weather_rows != fact_rows:
            logger.error(f"fact_weather has {fact_rows} rows but weather has {weather_rows}: rows were lost in the join")
            return 1
        logger.info(f"fact_weather ready: {fact_rows} rows")
        return 0

    except Exception:
        logger.exception("failed to build fact_weather")
        return 1
    finally:
        conn.close()
        


def build_all():
    """Fill the whole star schema. The order matters: the fact table has foreign keys to both
    dimensions, so they must be filled first. Stops at the first step that fails. Returns 0 or 1."""
    for step in (build_dim_city, build_dim_date, build_fact_weather):
        code = step()
        if code != 0:
            return code
    return 0


if __name__ == "__main__":
    sys.exit(build_all())