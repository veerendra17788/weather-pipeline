# test_load.py
# Run with:  python test_load.py
# Tests the incremental load (load_log) using a temporary database and a temporary raw folder.
# The real weather.db and raw/ are never touched.
import gc, json, os, sqlite3, tempfile, logging

import load

# The tests create many warnings and errors on purpose; keep them out of pipeline.log.
logging.disable(logging.CRITICAL)


def daily(rows):
    """rows = list of (date, temp_max, temp_min, rain). Returns the 'daily' dict the API uses."""
    return {
        "time": [r[0] for r in rows],
        "temperature_2m_max": [r[1] for r in rows],
        "temperature_2m_min": [r[2] for r in rows],
        "precipitation_sum": [r[3] for r in rows],
    }


def setup():
    """Create a temp folder with an empty raw/ and point load.py at it."""
    base = tempfile.mkdtemp()
    raw = os.path.join(base, "raw")
    os.makedirs(raw)
    load.RAW_DIR = raw
    load.DB_PATH = os.path.join(base, "test.db")
    return raw


def write_raw(raw, filename, rows, mtime=None):
    path = os.path.join(raw, filename)
    with open(path, "w") as f:
        json.dump({"daily": daily(rows)}, f)
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def query(sql, args=()):
    conn = sqlite3.connect(load.DB_PATH)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def count_weather():
    return query("SELECT COUNT(*) FROM weather")[0][0]


def count_log():
    return query("SELECT COUNT(*) FROM load_log")[0][0]


def test_first_run_loads_all_files():
    raw = setup()
    write_raw(raw, "1001_2026-01-01.json", [("2026-01-01", 30, 20, 0), ("2026-01-02", 31, 21, 1)])
    write_raw(raw, "1002_2026-01-01.json", [("2026-01-01", 33, 25, 0)])

    failed = load.load_data()

    assert failed == 0
    assert count_weather() == 3, f"expected 3 weather rows, got {count_weather()}"
    assert count_log() == 2, f"expected 2 load_log rows, got {count_log()}"
    # the log stores the file name only, not a full path
    names = [r[0] for r in query("SELECT filename FROM load_log ORDER BY filename")]
    assert names == ["1001_2026-01-01.json", "1002_2026-01-01.json"], names


def test_second_run_loads_nothing():
    raw = setup()
    write_raw(raw, "1001_2026-01-01.json", [("2026-01-01", 30, 20, 0)])
    load.load_data()
    # loaded_at only has one-second resolution, so a quick reload would look identical.
    # Set it to the past: if the second run reloads the file, loaded_at changes and the test fails.
    conn = sqlite3.connect(load.DB_PATH)
    conn.execute("UPDATE load_log SET loaded_at = '2000-01-01 00:00:00'")
    conn.commit()
    conn.close()
    log_before = query("SELECT filename, modified_time, loaded_at FROM load_log")
    weather_before = query("SELECT * FROM weather")

    load.load_data()

    assert query("SELECT * FROM weather") == weather_before
    # nothing was reloaded, so the log row (including loaded_at) is unchanged
    assert query("SELECT filename, modified_time, loaded_at FROM load_log") == log_before


def test_changed_file_is_reloaded():
    raw = setup()
    write_raw(raw, "1001_2026-01-01.json", [("2026-01-01", 30, 20, 0)], mtime=1_000_000)
    load.load_data()
    assert query("SELECT temp_max FROM weather") == [(30.0,)]

    # same file name, new content, new modified time
    write_raw(raw, "1001_2026-01-01.json", [("2026-01-01", 35, 20, 0)], mtime=2_000_000)
    load.load_data()

    assert query("SELECT temp_max FROM weather") == [(35.0,)], "changed file was not reloaded"
    assert count_weather() == 1, "reload must replace the row, not duplicate it"
    assert query("SELECT modified_time FROM load_log") == [(2_000_000.0,)]


def test_new_file_loads_only_the_new_file():
    raw = setup()
    write_raw(raw, "1001_2026-01-01.json", [("2026-01-01", 30, 20, 0)])
    load.load_data()
    first_loaded_at = query("SELECT loaded_at FROM load_log WHERE filename = '1001_2026-01-01.json'")

    write_raw(raw, "1001_2026-01-02.json", [("2026-01-02", 31, 21, 0)])
    load.load_data()

    assert count_weather() == 2
    assert count_log() == 2
    # the old file was not touched
    assert query("SELECT loaded_at FROM load_log WHERE filename = '1001_2026-01-01.json'") == first_loaded_at


def test_corrupt_file_is_skipped_and_counted():
    raw = setup()
    write_raw(raw, "1001_2026-01-01.json", [("2026-01-01", 30, 20, 0)])
    # named "1000_" so it is processed BEFORE the good file (files are loaded in name order); a bad file written to the log
    # would then be committed together with the good file and the test can see it
    with open(os.path.join(raw, "1000_2026-01-01.json"), "w") as f:
        f.write("{this is not json")

    failed = load.load_data()

    assert failed == 1, f"expected 1 failed file, got {failed}"
    assert count_weather() == 1, "the good file must still load"
    names = [r[0] for r in query("SELECT filename FROM load_log")]
    assert names == ["1001_2026-01-01.json"], "a failed file must not be written to load_log"


def test_newer_file_wins_when_files_overlap():
    raw = setup()
    # both files contain 2026-01-05 for Delhi; the later file has the corrected value
    write_raw(raw, "1001_2026-01-03.json", [("2026-01-05", 25, 15, 0)])
    write_raw(raw, "1001_2026-01-04.json", [("2026-01-05", 22, 15, 0)])

    load.load_data()

    assert query("SELECT temp_max FROM weather WHERE date = '2026-01-05'") == [(22.0,)], \
        "the older file overwrote the newer one"


def test_crash_before_log_write_saves_nothing_and_recovers():
    raw = setup()
    write_raw(raw, "1001_2026-01-01.json", [("2026-01-01", 30, 20, 0)])

    # make the log write fail: the loaded_at timestamp is created after the weather rows are inserted
    class BrokenDatetime:
        class datetime:
            @staticmethod
            def now():
                raise RuntimeError("simulated crash")

    real_datetime = load.datetime
    load.datetime = BrokenDatetime
    try:
        try:
            load.load_data()
            raise AssertionError("expected the simulated crash")
        except RuntimeError:
            pass
    finally:
        load.datetime = real_datetime

    # load_data() does not close its connection when it crashes (there is no try/finally yet),
    # so the open transaction keeps the database locked until Python cleans it up.
    # If you add try/finally to load_data(), this line is no longer needed.
    gc.collect()

    # nothing may be saved: no weather rows without a log entry, and no log entry without rows
    assert count_weather() == 0, "weather rows were saved even though the log write crashed"
    assert query("SELECT name FROM sqlite_master WHERE name = 'load_log'") == [("load_log",)]
    assert count_log() == 0

    # the next run repairs it
    load.load_data()
    assert count_weather() == 1
    assert count_log() == 1


def test_old_schema_stops_with_a_clear_error():
    raw = setup()
    # a database made by the old version: the weather table has a city NAME column
    conn = sqlite3.connect(load.DB_PATH)
    conn.execute("CREATE TABLE weather (city TEXT, date TEXT, temp_max REAL, temp_min REAL, rain_mm REAL, "
                 "temp_avg REAL, PRIMARY KEY (city, date))")
    conn.commit()
    conn.close()
    write_raw(raw, "1001_2026-01-01.json", [("2026-01-01", 30, 20, 0)])

    try:
        load.load_data()
        raise AssertionError("expected an error about the old schema")
    except RuntimeError as e:
        assert "migrate_to_city_id" in str(e), str(e)

    # nothing may be written into the old table (city ids would be stored in the city name column)
    assert count_weather() == 0


if __name__ == "__main__":
    tests = [
        test_first_run_loads_all_files,
        test_second_run_loads_nothing,
        test_changed_file_is_reloaded,
        test_new_file_loads_only_the_new_file,
        test_corrupt_file_is_skipped_and_counted,
        test_newer_file_wins_when_files_overlap,
        test_crash_before_log_write_saves_nothing_and_recovers,
        test_old_schema_stops_with_a_clear_error,
    ]
    for t in tests:
        t()
        print("ok  ", t.__name__)
    print("All tests passed")
