import requests, os, json
from datetime import date
URL = "https://api.open-meteo.com/v1/forecast/"

def fetch_city(name, lat, long):
    

    params = {
        "latitude": lat,
        "longitude": long,
        "daily":["temperature_2m_max","temperature_2m_min","precipitation_sum"],
        "timezone":"auto",
        "past_days":7
    }
    try:
        response = requests.get(URL, params=params, timeout=10)
        response.raise_for_status()
    except requests.exceptions.Timeout:
        print(f"{name}: the request timed out")
        return None
    except requests.exceptions.RequestException as e:
        print(f"{name}: request failed: {e}")
        return None

    data = response.json()

    # for key, val in data.items():
    #     print(key, val)

    return data


def save_raw(name, data):
    os.makedirs("raw", exist_ok=True)
    name = name.replace(" ", "_")
    filename = f"raw/{name}_{date.today()}.json"
    try:
        with open(filename, "w") as f:
            json.dump(data, f)
    except OSError as e:
        print(f"{name}: could not save file: {e}")
        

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

    





