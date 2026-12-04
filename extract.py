import requests, os, json
from datetime import date
import logging, time
from config import RAW_DIR, setup_logging

URL = "https://api.open-meteo.com/v1/forecast/"

setup_logging()
logger = logging.getLogger(__name__)


def fetch_city(name, lat, long, retries=3, wait=2):
    params = {
        "latitude": lat,
        "longitude": long,
        "daily": ["temperature_2m_max", "temperature_2m_min", "precipitation_sum"],
        "timezone": "auto",
        "past_days": 7,
    }

    for attempt in range(1, retries + 1):
        try:
            response = requests.get(URL, params=params, timeout=10)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            logger.warning(f"{name}: attempt {attempt}/{retries} failed: {e}")
            if attempt < retries:  # no point waiting after the last attempt
                time.sleep(wait)
    logger.error(f"{name}: all {retries} attempts failed")
    return None


def save_raw(name, data):
    """Save one city's raw JSON. Returns True if saved, False if not."""
    os.makedirs(RAW_DIR, exist_ok=True)
    name = name.replace(" ", "_")
    filename = os.path.join(RAW_DIR, f"{name}_{date.today()}.json")
    try:
        with open(filename, "w") as f:
            json.dump(data, f)
        return True
    except OSError as e:
        logger.error(f"{name}: could not save file: {e}")
        return False


cities = {
    "Hyderabad": (17.38, 78.48),
    "Mumbai": (19.07, 72.88),
    "Delhi": (28.61, 77.21),
    "London": (51.51, -0.13),
    "New York": (40.71, -74.01),
}


def extract_all():
    """Fetch and save every city. Returns the list of cities that failed."""
    failed = []
    for name, (lat, long) in cities.items():
        data = fetch_city(name, lat, long)
        if data is None or not save_raw(name, data):
            failed.append(name)
            continue
        logger.info(f"{name}: save OK")
    return failed


if __name__ == "__main__":
    extract_all()
