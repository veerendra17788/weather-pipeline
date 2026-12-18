import requests, os, json
from datetime import date
import logging, time
from config import  RAW_DIR, setup_logging
from geocode import load_resolved
URL = "https://api.open-meteo.com/v1/forecast/"

setup_logging()
logger = logging.getLogger(__name__)


def fetch_city(name, lat, long, retries=3, wait=2):
    

    params = {
        "latitude": lat,
        "longitude": long,
        "daily":["temperature_2m_max","temperature_2m_min","precipitation_sum"],
        "timezone":"auto",
        "past_days":7
    }

    for attempt in range(1, retries+1):
        try:
            response = requests.get(URL, params=params, timeout=10)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            logger.warning(f"{name}: attempt {attempt}/{retries} failed: {e}")
            time.sleep(wait)
    logger.error(f"{name}: all {retries} attempts failed")

    # for key, val in data.items():
    #     print(key, val)

    return None


def save_raw(city_id, data):
    # The file name starts with the city id (not the name): two cities can share a name
    # (Hyderabad in India and in Pakistan), but an id is unique.
    try:
        os.makedirs(RAW_DIR, exist_ok=True)
        filename = os.path.join(RAW_DIR, f"{city_id}_{date.today()}.json")
        with open(filename, "w") as f:
            json.dump(data, f)
        return True
    except OSError as e:
        logger.error(f"city {city_id}: could not save file: {e}")
        return False

def extract_all(cities):
    """cities = list of resolved cities (from cities_resolved.json). Returns the labels that failed."""
    failed=[]
    for city in cities:
        label = f"{city['name']}, {city['country_code']}"      # for the log only
        data = fetch_city(label, city["latitude"], city["longitude"])

        if data is None:
            failed.append(label)
            continue
        if save_raw(city["id"], data):
            logger.info(f"{label}: save OK")
        else:
            failed.append(label)
            logger.error(f"{label}: save Failed")
    return failed

if __name__ == "__main__":
    print(extract_all(list(load_resolved().values())))

    





