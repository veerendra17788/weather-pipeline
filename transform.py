import json, os
import pandas as pd
import glob, logging

from config import  RAW_DIR, setup_logging

setup_logging()

logger = logging.getLogger(__name__)

def drop_invalid(df, valid, reason, filename):
    bad = (~valid).sum()
    if(bad>0):
        logger.error(f"{filename}: {bad} {reason}")
    return df[valid]


def transform_file(filepath):
    
    filename = os.path.basename(filepath)

    try:
        with open(filepath) as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        logger.error(f"error: {e}")
        return None

    # the file name is <city_id>_<date>.json, for example 1269843_2026-12-17.json
    try:
        city_id = int(filename.rsplit("_", 1)[0])
    except ValueError:
        logger.error(f"{filename}: the file name must start with the city id, for example 1269843_2026-12-17.json")
        return None

    df = pd.DataFrame(data["daily"])
    df["city_id"] = city_id

    df = df.rename(columns={"time": "date", "temperature_2m_max": "temp_max", "temperature_2m_min": "temp_min", "precipitation_sum":"rain_mm"})
    df["date"] = pd.to_datetime(df["date"])
    df["temp_avg"] = (df["temp_max"] + df["temp_min"]) / 2

    valid = (df["temp_max"] >= df["temp_min"]) & df["temp_max"].notnull() & df["temp_min"].notnull()
    reason = 'rows have temp_max < temp_min, dropped'

    df = drop_invalid(df, valid, reason, filename)

    valid_temp_max = df["temp_max"].between(-60, 60) & df["temp_max"].notnull()
    valid_temp_min = df["temp_min"].between(-60, 60) & df["temp_min"].notnull()

    valid = (valid_temp_max & valid_temp_min)
    reason = 'rows have range not between -60 and 60'
    df = drop_invalid(df, valid, reason, filename)

    valid = (df["rain_mm"] >= 0) & df["rain_mm"].notnull()
    reason = "rows have rain_mm < 0"
    df = drop_invalid(df, valid, reason, filename)

    return df

def transform_all(): 
    files = sorted(glob.glob(os.path.join(RAW_DIR, "*.json")))

    frames = []
    for path in files:
        df = transform_file(path)
        if df is None:
            continue
        frames.append(df)

    if not frames:
        raise FileNotFoundError(f"No usable JSON files found in {RAW_DIR}. Run extract.py first.")

    all_data = pd.concat(frames, ignore_index=True)

    return all_data


if __name__ == "__main__":
    print(transform_all())