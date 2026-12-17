from config import RAW_DIR, country_city_mapping, setup_logging, DB_PATH, START_DATE, END_DATE
import glob, os, json, logging, sqlite3, sys, datetime

setup_logging()

logger = logging.getLogger(__name__)

def build_dim_city():
    files = sorted(glob.glob(os.path.join(RAW_DIR, "*.json")))
    # keep only the newest file of each city (files are sorted by name, so the last one per city is the newest)
    latest_file = {}
    for file in files:
        filename = os.path.basename(file)
        city_name = filename.rsplit("_", 1)[0].replace("_", " ")
        latest_file[city_name] = file

    city_dict = {}
    for city_name, file in latest_file.items():
        with open(file, 'r') as f:
            test = json.load(f)
        if(city_name not in country_city_mapping):
            logger.warning(f"no country for {city_name}")
            return 1

        city_dict[city_name] = (city_name, country_city_mapping[city_name], test["longitude"], test["latitude"], test["elevation"], test["timezone"])
   

    conn = sqlite3.connect(DB_PATH)
    
    try:
        conn.execute('PRAGMA foreign_keys = ON;')
        for key, value in city_dict.items():
            conn.execute(
                'INSERT INTO dim_city (city_name, country, longitude, latitude, elevation, timezone) '
                'VALUES (?,?,?,?,?,?) '
                'ON CONFLICT (city_name, country) DO UPDATE SET '
                'longitude = excluded.longitude, latitude = excluded.latitude, '
                'elevation = excluded.elevation, timezone = excluded.timezone',
                value)
            
        conn.commit()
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
        'JOIN dim_city c ON c.city_name = w.city '
        'JOIN dim_date d ON d.date = w.date '
        'WHERE true '
        'ON CONFLICT (city_key, date_key) DO UPDATE SET '
            'temp_max = excluded.temp_max, '
            'temp_min = excluded.temp_min, '
            'temp_avg = excluded.temp_avg, '
            'rain_mm  = excluded.rain_mm '
        )

        conn.commit()
        return 0

    except Exception:
        logger.exception("failed to build fact_weather")
        return 1
    finally:
        conn.close()
        


if __name__ == "__main__":
    code = build_dim_city()
    if code == 0:
        code = build_dim_date()
    if code == 0:
        code = build_fact_weather()
    sys.exit(code)