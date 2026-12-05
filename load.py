from transform import transform_all
from config import  DB_PATH, setup_logging

setup_logging()

import sqlite3

def load_data():
    df = transform_all()

    df["date"] = df["date"].dt.strftime("%Y-%m-%d")

    conn = sqlite3.connect(DB_PATH)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS weather (
            city Text, date Text, 
            temp_max Real, temp_min Real, rain_mm Real, temp_avg Real,
            Primary Key (city, date)
        )
""")

    rows = df[["city", "date", "temp_max", "temp_min", "rain_mm", "temp_avg"]].values.tolist()
    conn.executemany("Insert Or Replace into weather values (?,?,?,?,?,?)", rows)

    conn.commit()
    conn.close()

if __name__ == '__main__':
    load_data()
    