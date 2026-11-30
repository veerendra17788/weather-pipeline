import json, os
import pandas as pd
import glob

# Resolve raw/ relative to this file, so the script works from any working directory
RAW_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "raw")

def transform_file(filepath):
    
    filename = os.path.basename(filepath)

    try:
        with open(filepath) as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        print(f"error: {e}")
        return None

    df = pd.DataFrame(data["daily"])
    df["city"] = filename.rsplit("_", 1)[0].replace("_", " ")

    df = df.rename(columns={"time": "date", "temperature_2m_max": "temp_max", "temperature_2m_min": "temp_min", "precipitation_sum":"rain_mm"})
    df["date"] = pd.to_datetime(df["date"])
    df["temp_avg"] = (df["temp_max"] + df["temp_min"]) / 2
    
    return df

def transform_all(): 
    files = glob.glob(os.path.join(RAW_DIR, "*.json"))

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