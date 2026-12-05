import requests, os, json
from datetime import date
import logging, time
from config import  RAW_DIR, setup_logging, cities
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


def save_raw(name, data):
    try:
        os.makedirs(RAW_DIR, exist_ok=True)
        name = name.replace(" ", "_")
        filename = os.path.join(RAW_DIR, f"{name}_{date.today()}.json")
        with open(filename, "w") as f:
            json.dump(data, f)
        return True
    except OSError as e:
        logger.error(f"{name}: could not save file: {e}")
        return False

def extract_all(cities):
    failed=[]
    for name, (lat, long) in cities.items():
        data = fetch_city(name, lat, long)

        if data is None:
            failed.append(name)
            continue
        if save_raw(name, data): 
            logger.info(f"{name}: save OK")
        else:
            failed.append(name)
            logger.error(f"{name}: save Failed")
    return failed

if __name__ == "__main__":
    print(extract_all(cities))

    





