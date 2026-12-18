# migrate_to_city_id.py
# ONE-TIME migration: the project used city NAMES as identity, now it uses city IDs.
#
#   python migrate_to_city_id.py          -> dry run: only shows what it would do
#   python migrate_to_city_id.py --yes    -> does it
#
# What it does:
#   0. copies weather.db to weather.db.before_city_id_migration (a backup)
#   1. renames the old raw files:  Hyderabad_2026-12-09.json -> 1269843_2026-12-09.json
#      If the id-named file of the same day already exists (the pipeline ran after the code
#      change), the NEWER of the two is kept in raw/ and the other one goes to raw_migration_backup/.
#      Nothing is deleted.
#   2. converts the weather table IN PLACE: city name -> city id, all rows are kept.
#      (The raw folder does not contain the old days any more, so weather is the only copy of
#       that history. Dropping it would lose data.)
#   3. drops the tables that CAN be rebuilt: load_log, dim_city, fact_weather (dim_date is kept)
# After this, rebuild:
#   python run_pipeline.py      (fetches all cities, reloads every raw file)
#   python build_model.py
#   python fill_model.py
import glob, logging, os, sqlite3, sys
from config import BASE_DIR, RAW_DIR, DB_PATH, setup_logging
from geocode import load_resolved, city_key

setup_logging()
logger = logging.getLogger("migrate")

# The 5 cities of the first version, and the country each one meant.
OLD_CITIES = {"Hyderabad": "IN", "Mumbai": "IN", "Delhi": "IN", "London": "GB", "New York": "US"}
REBUILDABLE = ["fact_weather", "dim_city", "load_log"]               # the table with foreign keys first
BACKUP_DIR = os.path.join(BASE_DIR, "raw_migration_backup")
DB_BACKUP = DB_PATH + ".before_city_id_migration"


def name_to_id(resolved):
    """{'Hyderabad': 1269843, ...} for the 5 original cities. Raises KeyError if one is not resolved."""
    return {name: resolved[city_key(name, code)]["id"] for name, code in OLD_CITIES.items()}


def plan_renames(resolved):
    """Returns (renames, duplicates, problems).
    renames    = list of (old_path, new_path)
    duplicates = list of (old_path, existing_new_path): the id-named file of that day already exists"""
    renames, duplicates, problems = [], [], []
    for path in sorted(glob.glob(os.path.join(RAW_DIR, "*.json"))):
        filename = os.path.basename(path)
        prefix, rest = filename.rsplit("_", 1)
        if prefix.isdigit():
            continue                                            # already migrated
        name = prefix.replace("_", " ")
        if name not in OLD_CITIES:
            problems.append(f"{filename}: unknown city '{name}'")
            continue
        key = city_key(name, OLD_CITIES[name])
        if key not in resolved:
            problems.append(f"{filename}: {key} is not in cities_resolved.json (run python geocode.py)")
            continue
        target = os.path.join(RAW_DIR, f"{resolved[key]['id']}_{rest}")
        if os.path.exists(target):
            duplicates.append((path, target))
            continue
        renames.append((path, target))
    return renames, duplicates, problems


def has_old_weather(conn):
    columns = [r[1] for r in conn.execute("PRAGMA table_info(weather)")]
    return "city" in columns and "city_id" not in columns


def convert_weather(conn, ids):
    """Copy every row of the old weather table into a new table keyed by city_id, then swap.
    All or nothing: one transaction. Returns the number of rows."""
    old_rows = conn.execute("SELECT city, date, temp_max, temp_min, rain_mm, temp_avg FROM weather").fetchall()
    unknown = {r[0] for r in old_rows if r[0] not in ids}
    if unknown:
        raise ValueError(f"weather contains cities that are not in the migration list: {sorted(unknown)}")
    new_rows = [(ids[r[0]],) + tuple(r[1:]) for r in old_rows]

    conn.execute("BEGIN")
    try:
        conn.execute("DROP TABLE IF EXISTS weather_new")
        conn.execute("""
            CREATE TABLE weather_new (
                city_id INTEGER, date TEXT,
                temp_max REAL, temp_min REAL, rain_mm REAL, temp_avg REAL,
                PRIMARY KEY (city_id, date)
            )""")
        conn.executemany("INSERT INTO weather_new VALUES (?,?,?,?,?,?)", new_rows)
        copied = conn.execute("SELECT COUNT(*) FROM weather_new").fetchone()[0]
        if copied != len(old_rows):
            raise RuntimeError(f"copied {copied} rows but the old table has {len(old_rows)}")
        conn.execute("DROP TABLE weather")
        conn.execute("ALTER TABLE weather_new RENAME TO weather")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return copied


def migrate(apply):
    resolved = load_resolved()
    renames, duplicates, problems = plan_renames(resolved)

    conn = sqlite3.connect(DB_PATH, isolation_level=None)      # we control the transaction ourselves
    try:
        old_schema = has_old_weather(conn)
        old_count = conn.execute("SELECT COUNT(*) FROM weather").fetchone()[0] if old_schema else 0
    finally:
        conn.close()

    print(f"raw files to rename: {len(renames)}")
    print(f"same-day duplicates (the newer file stays in raw/, the other goes to {os.path.basename(BACKUP_DIR)}/): {len(duplicates)}")
    for old, new in renames[:3]:
        print(f"   {os.path.basename(old)} -> {os.path.basename(new)}")
    if len(renames) > 3:
        print("   ...")
    print(f"weather table: {'old schema, ' + str(old_count) + ' rows will be converted to city_id' if old_schema else 'already converted'}")
    print(f"tables to drop (they are rebuilt): {REBUILDABLE}")

    if problems:
        for p in problems:
            logger.error(p)
        logger.error("nothing was changed: fix the problems above first")
        return 1

    if not apply:
        print("DRY RUN: nothing was changed. Run again with --yes to apply.")
        return 0

    # SQLite's backup function gives a consistent copy even in WAL mode (a plain file copy may miss data)
    source, target = sqlite3.connect(DB_PATH), sqlite3.connect(DB_BACKUP)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    logger.info(f"database backup: {os.path.basename(DB_BACKUP)}")

    for old, new in renames:
        os.rename(old, new)

    if duplicates:
        os.makedirs(BACKUP_DIR, exist_ok=True)
    for old, existing in duplicates:
        if os.path.getmtime(old) > os.path.getmtime(existing):
            # the old-named file is the newer download: it becomes the id-named file
            os.replace(existing, os.path.join(BACKUP_DIR, "replaced_" + os.path.basename(existing)))
            os.rename(old, existing)
        else:
            os.replace(old, os.path.join(BACKUP_DIR, os.path.basename(old)))

    conn = sqlite3.connect(DB_PATH, isolation_level=None)
    try:
        converted = 0
        if old_schema:
            converted = convert_weather(conn, name_to_id(resolved))
        for table in REBUILDABLE:
            conn.execute(f"DROP TABLE IF EXISTS {table}")
    finally:
        conn.close()

    logger.info(f"migration done: {len(renames)} files renamed, {len(duplicates)} duplicates handled, "
                f"{converted} weather rows converted, {len(REBUILDABLE)} tables dropped")
    return 0


if __name__ == "__main__":
    sys.exit(migrate(apply="--yes" in sys.argv))
