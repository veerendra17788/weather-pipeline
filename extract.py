import requests, os, json
from datetime import date
import logging, time
URL = "https://api.open-meteo.com/v1/forecast/"


logging.basicConfig(

    level = logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler("pipeline.log"), logging.StreamHandler()],
)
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
    os.makedirs("raw", exist_ok=True)
    name = name.replace(" ", "_")
    filename = f"raw/{name}_{date.today()}.json"
    try:
        with open(filename, "w") as f:
            json.dump(data, f)
    except OSError as e:
        logger.error(f"{name}: could not save file: {e}")
        

cities = {
    "Hyderabad": (17.38, 78.48),
    "Mumbai":    (19.07, 72.88),
    "Delhi":     (28.61, 77.21),
    "London":    (51.51, -0.13),
    "New York":  (40.71, -74.01)
}

if __name__ == "__main__":
    for name, (lat, long) in cities.items():
        data = fetch_city(name, lat, long)

        if data is None:
            continue
        save_raw(name, data)
        logger.info(f"{name}: save OK")

    





