import os, logging


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR  = os.path.join(BASE_DIR, "raw")
DB_PATH = os.path.join(BASE_DIR, "weather.db")
LOG_FILE = os.path.join(BASE_DIR, "pipeline.log")
MODEL_SQL_PATH = os.path.join(BASE_DIR, "model.sql")
START_DATE = '2026-01-01'
END_DATE = '2030-12-31'

# The list of cities is no longer typed here.
# It lives in cities.csv (name, country_code); geocode.py resolves it into cities_resolved.json.

def setup_logging():
    logging.basicConfig(

        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(LOG_FILE), logging.StreamHandler()],
    )