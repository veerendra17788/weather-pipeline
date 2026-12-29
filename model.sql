CREATE TABLE IF NOT EXISTS dim_city (
    city_key INTEGER PRIMARY KEY,
    source_city_id INTEGER NOT NULL UNIQUE,
    city_name TEXT NOT NULL,
    country TEXT NOT NULL,
    region TEXT,
    latitude REAL,
    longitude REAL,
    elevation REAL,
    timezone TEXT,
    UNIQUE (city_name, country)
);

CREATE TABLE IF NOT EXISTS dim_date (
    date_key INTEGER PRIMARY KEY,
    date TEXT NOT NULL UNIQUE,
    year INTEGER,
    quarter INTEGER,
    month INTEGER,
    month_name TEXT,
    day INTEGER,
    weekday_name TEXT,
    is_weekend INTEGER
);

CREATE TABLE IF NOT EXISTS fact_weather (
    city_key INTEGER NOT NULL,
    date_key INTEGER NOT NULL,
    temp_max REAL,
    temp_min REAL,
    temp_avg REAL,
    rain_mm REAL,
    PRIMARY KEY (city_key, date_key),
    FOREIGN KEY (city_key) REFERENCES dim_city (city_key),
    FOREIGN KEY (date_key) REFERENCES dim_date (date_key)
);



