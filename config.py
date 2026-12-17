import os, logging


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR  = os.path.join(BASE_DIR, "raw")
DB_PATH = os.path.join(BASE_DIR, "weather.db")
LOG_FILE = os.path.join(BASE_DIR, "pipeline.log")
MODEL_SQL_PATH = os.path.join(BASE_DIR, "model.sql")
START_DATE = '2026-01-01'
END_DATE = '2030-12-31'

cities = {
    "Hyderabad": (17.38, 78.48),
    "Mumbai":    (19.07, 72.88),
    "Delhi":     (28.61, 77.21),
    "London":    (51.51, -0.13),
    "New York":  (40.71, -74.01)
}

country_city_mapping = {
   "Hyderabad":  "India",
    "Mumbai":    "India",
    "Delhi":     "India",
    "New York":    "United States",
    "London":  "United Kingdom"
}

def setup_logging():
    logging.basicConfig(

        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(LOG_FILE), logging.StreamHandler()],
    )