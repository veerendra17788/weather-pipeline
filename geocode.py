# geocode.py
# Reads cities.csv (name, country_code) and looks up each NEW city once in the Open-Meteo
# geocoding API. The result (id, country, latitude, longitude, elevation, timezone) is saved
# in cities_resolved.json. Cities that are already in that file are not looked up again.
import csv, json, logging, os, sys, time
import requests
from config import BASE_DIR, setup_logging

CITIES_CSV = os.path.join(BASE_DIR, "cities.csv")
CITIES_RESOLVED = os.path.join(BASE_DIR, "cities_resolved.json")
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"

setup_logging()
logger = logging.getLogger(__name__)


def city_key(name, country_code):
    """The same name can exist in several countries, so name + country is the identity."""
    return f"{name}|{country_code}"


def lookup(name, country_code, retries=3, wait=2):
    """Ask the API for one city. Returns the best match (dict) or None."""
    params = {"name": name, "count": 1, "countryCode": country_code, "language": "en", "format": "json"}
    for attempt in range(1, retries + 1):
        try:
            response = requests.get(GEOCODE_URL, params=params, timeout=10)
            response.raise_for_status()
            results = response.json().get("results")
            return results[0] if results else None
        except requests.exceptions.HTTPError as e:
            status = e.response.status_code
            logger.warning(f"{name} {country_code}: attempt {attempt}/{retries} failed: {e}")
            if status < 500 and status != 429:      # our request is wrong: retrying will not help
                return None
        except requests.exceptions.RequestException as e:
            logger.warning(f"{name} {country_code}: attempt {attempt}/{retries} failed: {e}")
        time.sleep(wait)
    return None


def load_regions():
    """{'Mumbai|IN': 'Asia-Pacific', ...} read from cities.csv, fresh on every call."""
    regions = {}
    with open(CITIES_CSV, "r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            key = city_key(row["name"].strip(), row["country_code"].strip().upper())
            regions[key] = (row.get("region") or "").strip()
    return regions


def load_resolved():
    if not os.path.exists(CITIES_RESOLVED):
        return {}
    with open(CITIES_RESOLVED, "r", encoding="utf-8") as f:
        return json.load(f)


def save_resolved(resolved):
    # write to a temporary file first, then replace: a crash cannot leave a half-written file
    tmp = CITIES_RESOLVED + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(resolved, f, indent=2, ensure_ascii=False)
    os.replace(tmp, CITIES_RESOLVED)


def geocode_cities(pause=0.2):
    """Returns 0 if every city is resolved, 1 if at least one failed."""
    with open(CITIES_CSV, "r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    resolved = load_resolved()
    new_cities = 0
    failed = []

    for row in rows:
        name = row["name"].strip()
        code = row["country_code"].strip().upper()
        key = city_key(name, code)
        if key in resolved:
            continue                                  # already looked up: no API call

        new_cities += 1
        match = lookup(name, code)
        if match is None:
            logger.error(f"{key}: no result from the geocoding API")
            failed.append(key)
        elif match["country_code"] != code:
            # a wrong country would silently put the city in the wrong place: fail loudly
            logger.error(f"{key}: API returned country {match['country_code']}, expected {code}")
            failed.append(key)
        else:
            resolved[key] = {
                "id": match["id"],
                "name": name,
                "geocoded_name": match["name"],
                "country": match["country"],
                "country_code": match["country_code"],
                "admin1": match.get("admin1"),
                "latitude": match["latitude"],
                "longitude": match["longitude"],
                "elevation": match.get("elevation"),
                "timezone": match["timezone"],
                "population": match.get("population"),
            }
            logger.info(f"{key}: resolved (id {match['id']})")
        time.sleep(pause)                             # be polite to a free service

    ids = [c["id"] for c in resolved.values()]
    if len(ids) != len(set(ids)):
        logger.error("two cities in cities.csv resolved to the same place (duplicate id)")
        failed.append("duplicate ids")

    if new_cities:
        save_resolved(resolved)                       # keep the good ones even if some failed
    logger.info(f"geocode: {new_cities} new cities looked up, {len(resolved)} in total, {len(failed)} failed")
    if failed:
        logger.error(f"failed: {failed}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(geocode_cities())
