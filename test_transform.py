# test_transform.py
# Run with:  python test_transform.py
import json, os, tempfile
from transform import transform_file


def make_file(rows, filename="999_2026-01-01.json"):
    """Write a fake raw JSON file in a temporary folder and return its path.
    The real raw/ folder is never touched. The file name is <city_id>_<date>.json."""
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, filename)
    with open(path, "w") as f:
        json.dump({"daily": rows}, f)
    return path


def test_drops_bad_rows():
    # One good row (row 1) and one bad row for each quality check.
    rows = {
        "time": [
            "2026-01-01",  # row 1: good
            "2026-01-02",  # row 2: temp_max < temp_min
            "2026-01-03",  # row 3: temp_max is missing (null)
            "2026-01-04",  # row 4: temp_max above 60
            "2026-01-05",  # row 5: temp_min below -60
            "2026-01-06",  # row 6: negative rain
        ],
        "temperature_2m_max": [20, 5, None, 999, 15, 10],
        "temperature_2m_min": [10, 9, 3, 5, -999, 5],
        "precipitation_sum": [0, 0, 1, 0, 0, -4],
    }

    result = transform_file(make_file(rows))

    assert len(result) == 1, f"expected 1 row, got {len(result)}"
    assert result.iloc[0]["temp_max"] == 20, "the wrong row was kept"
    assert result.iloc[0]["city_id"] == 999, "the city id must come from the file name"


def test_keeps_all_good_rows():
    rows = {
        "time": ["2026-01-01", "2026-01-02", "2026-01-03"],
        "temperature_2m_max": [20, 22, 18],
        "temperature_2m_min": [10, 12, 8],
        "precipitation_sum": [0, 5.5, 0],
    }

    result = transform_file(make_file(rows))

    assert len(result) == 3, f"expected 3 rows, got {len(result)}"
    assert result["temp_avg"].tolist() == [15.0, 17.0, 13.0]


def test_file_name_without_city_id_is_rejected():
    rows = {
        "time": ["2026-01-01"],
        "temperature_2m_max": [20],
        "temperature_2m_min": [10],
        "precipitation_sum": [0],
    }
    # an old-style name (city name instead of id) must not be loaded
    assert transform_file(make_file(rows, "Delhi_2026-01-01.json")) is None


if __name__ == "__main__":
    test_drops_bad_rows()
    test_keeps_all_good_rows()
    test_file_name_without_city_id_is_rejected()
    print("All tests passed")
