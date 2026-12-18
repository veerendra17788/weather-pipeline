from transform import transform_file
from config import  DB_PATH, RAW_DIR, setup_logging
import os, glob, logging, datetime

setup_logging()

logger = logging.getLogger("LoadPipeline")

import sqlite3

def load_data():
    
    conn = sqlite3.connect(DB_PATH)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS weather (
            city_id INTEGER, date Text,
            temp_max Real, temp_min Real, rain_mm Real, temp_avg Real,
            Primary Key (city_id, date)
        )
    """)

    # CREATE TABLE IF NOT EXISTS does not change a table that already exists. An old weather table
    # (with a city name column) would silently accept city ids as text, so stop here instead.
    columns = [r[1] for r in conn.execute("PRAGMA table_info(weather)")]
    if "city_id" not in columns:
        conn.close()
        raise RuntimeError("weather has the old schema (city name). Run: python migrate_to_city_id.py --yes")

    conn.execute("""
        CREATE TABLE IF NOT EXISTS load_log(
            filename TEXT PRIMARY KEY,
            modified_time REAL,
            loaded_at TEXT
        )
    """)

    files = sorted(glob.glob(os.path.join(RAW_DIR, "*.json")))
    loaded_count=0
    failed_count=0

    for file in files:
        filename = os.path.basename(file)
        mtime = os.path.getmtime(file)

        row = conn.execute("SELECT modified_time FROM load_log WHERE filename = ?", (filename,)).fetchone()

        if row is None or row[0] != mtime:
            df = transform_file(file)
            if(df is None):
                logger.warning(f"{filename} is failed to load")
                failed_count += 1
                continue
            else:
                df["date"] = df["date"].dt.strftime("%Y-%m-%d")

            rows = df[["city_id", "date", "temp_max", "temp_min", "rain_mm", "temp_avg"]].values.tolist()
            conn.executemany(
                "Insert Or Replace into weather (city_id, date, temp_max, temp_min, rain_mm, temp_avg) values (?,?,?,?,?,?)",
                rows)

            rows = (filename, mtime, datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            conn.execute("insert or Replace into load_log values(?,?,?)", rows)
            conn.commit()

            loaded_count += 1

    if loaded_count == 0:
        logger.info("0 new files, nothing to load")
    else:
        logger.info(f"loaded {loaded_count} new files")

    if failed_count != 0:
        logger.warning(f"{failed_count} file(s) failed")
       
    conn.close()
    return failed_count

if __name__ == '__main__':
    load_data()
    