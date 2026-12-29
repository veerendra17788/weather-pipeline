# Weather Pipeline

A small ETL pipeline that pulls daily weather data for 53 cities in 30 countries from the Open-Meteo API, cleans it with pandas, and stores it in a SQLite database with a star schema for SQL analysis. The list of cities is a CSV file, so adding a city is one new line. It runs every day on its own and reports failures through exit codes and a log file.

This is a project I am growing step by step towards a full cloud data pipeline (Spark, Databricks, Azure). Each stage adds one new problem and the tool that solves it.

## Architecture

```
cities.csv -> geocode.py -> cities_resolved.json
                                   |
Open-Meteo API -> raw JSON files -> pandas transform -> SQLite: flat weather table -> star schema -> SQL queries
   extract.py        raw/            transform.py           load.py                  fill_model.py    queries.sql

run_pipeline.py runs: geocode, extract, load (load runs transform), then builds and fills the star schema
config.py holds the paths, the date range and the logging setup
```

The star schema (Stage 4):

```
        dim_date                         dim_city
  (date_key, date, year,            (city_key, source_city_id, city_name, country,
   quarter, month, weekday...)       latitude, longitude, elevation, timezone)
          \                                /
           \                              /
            +------   fact_weather  ------+
                  (city_key, date_key,
                   temp_max, temp_min, temp_avg, rain_mm)
```

| Step | File | What it does |
|---|---|---|
| Config | `config.py` | Defines the paths (`raw/`, `weather.db`, `pipeline.log`), the date range of the date dimension, and the logging setup. All paths are built from the file's own location. |
| Cities | `cities.csv` | The list of cities: a name and a two-letter country code (the same name exists in several countries, for example Hyderabad in India and in Pakistan). |
| Geocode | `geocode.py` | Looks up each **new** city once in the Open-Meteo geocoding API and saves its id, country, coordinates, elevation and timezone in `cities_resolved.json`. A city that is already known costs no API call. It fails loudly if the API answers with a different country than the CSV says. |
| Extract | `extract.py` | Calls the weather API for every resolved city (past 7 days plus forecast). Retries 3 times with a 2 second wait. Saves each response as `raw/<city_id>_<date>.json`. `extract_all()` returns the list of cities that failed. |
| Transform | `transform.py` | Reads a raw file, takes the `city_id` from the file name, renames columns, converts dates and adds `temp_avg`. Drops bad rows and logs how many: `temp_max < temp_min`, nulls, temperatures outside -60 to 60, negative rain. A file name that does not start with a city id is rejected. |
| Load | `load.py` | Loads only the raw files that are new or changed since the last run (tracked in the `load_log` table), oldest first. Each file is written into the `weather` table (key: `city_id`, `date`) with an upsert. Returns the number of files that failed. Stops with a clear error if `weather` still has the old schema. |
| Model | `model.sql`, `build_model.py` | `model.sql` defines the three star schema tables (`dim_city`, `dim_date`, `fact_weather`). `build_model.py` runs it. Safe to run twice. |
| Fill model | `fill_model.py` | Fills the star schema from the flat `weather` table and `cities_resolved.json`: `dim_city` (one row per city), `dim_date` (every day from 2026-01-01 to 2030-12-31), then `fact_weather`. Checks that the fact table has as many rows as `weather`. |
| Run | `run_pipeline.py` | The single entry point. Runs geocode, extract, load, then builds and fills the star schema, and ends with an exit code (see below). |
| Migrate | `migrate_to_city_id.py` | One-time migration of a database made before the city ids (see Design decisions). Dry run by default. |
| Test | `test_transform.py`, `test_load.py` | Unit tests for the quality checks and for the incremental load. They use fake data in a temporary folder. |
| Analyze | `queries.sql` | Seven SQL queries. Four on the flat table (hottest day, total rainfall, average temperature ranking, rolling 3-day average) and three on the star schema (rain per country per month, rainy days per country per quarter, days with no data). |

## How to run

Requires Python 3.

```
pip install -r requirements.txt
python run_pipeline.py      # does everything: geocode, extract, load, build and fill the star schema
python test_transform.py
python test_load.py
```

To add a city, add a line (`name,country_code`) to `cities.csv`. The next run looks it up and includes it. The steps can also be run on their own: `python geocode.py`, `python build_model.py`, `python fill_model.py`.

It works from any folder, because every path is built from the script's own location. Then run the queries in `queries.sql` against `weather.db` (for example with the SQLite Viewer extension in VS Code, or Python's `sqlite3` module).

If you have a database from the first version of this project (city names, no ids), run `python migrate_to_city_id.py` first to see what it would do, then `python migrate_to_city_id.py --yes`. `load.py` refuses to run on the old schema.

**Exit codes** (the scheduler reads these):

| Code | Meaning |
|---|---|
| 0 | Everything worked |
| 1 | Something failed but the pipeline went on: a city could not be looked up or extracted, a file could not be loaded, or the star schema could not be refreshed. The cities and files that worked were still processed. |
| 2 | The pipeline crashed. The full error is in `pipeline.log`. |

## Scheduling (Windows Task Scheduler)

Run once in PowerShell to create a daily task at 7:00 am:

```powershell
$action = New-ScheduledTaskAction -Execute "<path to venv>\Scripts\python.exe" -Argument '"<path to project>\run_pipeline.py"'
$trigger = New-ScheduledTaskTrigger -Daily -At 7:00AM
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable
Register-ScheduledTask -TaskName "WeatherPipeline" -Action $action -Trigger $trigger -Settings $settings
```

The command uses the full path of the virtual environment's Python, because the scheduler does not know about the venv. After a run, check that `pipeline.log` ends with `exit code 0`. The scheduler's own result only says that the task was started.

## Design decisions

- **Raw data is saved before transforming.** If the transform logic changes or has a bug, I can rebuild the clean data from the raw files without calling the API again. This only works if the raw files are kept: when I changed the keys, the raw folder held files from 5 Dec onwards only, so the `weather` table was the only copy of the older days.
- **The load is idempotent.** The `weather` table has a primary key on `(city_id, date)` and the load uses `INSERT OR REPLACE`. Running the pipeline twice gives the same result with no duplicate rows. This matters because every API response overlaps with earlier ones.
- **Raw files are loaded oldest first.** The files overlap, and the last one loaded wins the upsert. Files are sorted by name, which is city id then date, so the newest file of each city is loaded last.
- **A file ledger decides what to load.** The source is one JSON file per city per day, so `load_log` stores each loaded file's name (the primary key) and its modified time. A file is loaded if it is not in the log, or if its modified time is different from the stored one. I compare with "different", not "greater", because a restored older copy has an older time. Because extract writes today's files again on every run, a second run on the same day reloads them. That is harmless because of the upsert.
- **The modified time is read before the file is read.** If the file changes while it is being loaded, the stored time is the old one, so the change is caught on the next run.
- **Rows and the log entry are saved in one commit, rows first.** If the program crashes in between, nothing is saved and the file loads again on the next run. Doing the work twice is safe because of the upsert. Skipping work that never finished would lose data.
- **Parameterized inserts.** Values are passed with `?` placeholders instead of being built into the SQL string, which prevents SQL injection.
- **Absolute paths.** A scheduler does not start in the project folder, so relative paths would write files in the wrong place.
- **Exit codes.** A scheduler only reads the exit code, not the logs. If one city fails, the pipeline still loads the others, but it exits with 1 so the failure is visible. The trade-off is partial data in the database.
- **Bad rows are dropped and counted in the log.** A sudden jump in dropped rows is a sign that the source changed.
- **A city is identified by an id, never by its name.** The same name exists in several countries (Hyderabad in India and Pakistan, London in the UK and Canada). A name as the key would make two cities overwrite each other's file and rows. The id comes from the geocoding API and is used in the raw file names, in `weather`, and as the business key `source_city_id` in `dim_city`.
- **Business key and surrogate key.** `dim_city` keeps the id from the source (`source_city_id`, unique) and its own number `city_key`, created by SQLite (`INTEGER PRIMARY KEY`). Facts point to `city_key`, so the warehouse does not depend on how the source identifies things.
- **Cities are geocoded once and the answer is validated.** The country code is sent with the request and compared with the answer. A wrong match would put a city in the wrong country without any error. The result is saved, so the pipeline does not call the geocoding API again for a known city.
- **The grain is declared first.** One row in `fact_weather` is the weather of one city on one date. The primary key `(city_key, date_key)` enforces that rule, so a duplicate row is impossible. An extra `id` column would not prevent duplicates and nothing points to fact rows.
- **The dimension is loaded with an upsert, not `INSERT OR REPLACE`.** `REPLACE` deletes the old row and inserts a new one, which changes the surrogate key and leaves fact rows pointing to nothing. `ON CONFLICT DO UPDATE` updates the row in place and keeps its key. `dim_date` uses `INSERT OR IGNORE`, because a date never changes.
- **`dim_date` has every date, not only the dates with data.** It covers 2026 to 2030, so future forecast days always find their dimension row. It also makes missing days visible: a query found 16 days (10 to 25 Nov 2026) with no data, because the pipeline did not run then.
- **The fact table is filled with one SQL statement (set-based).** `INSERT ... SELECT` joins the flat table to both dimensions to look up the keys, and an upsert makes it safe to repeat.
- **An inner join can drop rows without an error.** A weather row with no matching dimension row is simply left out. So after each fill I check that `fact_weather` has the same number of rows as `weather`, and the pipeline exits with 1 if not. In a test on a copy, removing one date from `dim_date` made the fact table lose 5 rows, and the function still returned success before this check existed.
- **The star schema is refreshed on every run.** `run_pipeline.py` calls `build_model()` (creates the tables if they are missing) and then `build_all()`. Before this, the fact table fell behind `weather` until I ran the fill by hand.
- **The key migration converts the `weather` table in place and makes a backup first.** `migrate_to_city_id.py` renames the old raw files, converts the table in one transaction (all rows kept), and saves a consistent copy of the database with SQLite's backup function (a plain file copy can miss data in WAL mode). My first version dropped and rebuilt the table, and a comparison with the old data showed 80 rows would be lost.
- **Fail loudly on an unexpected schema.** `CREATE TABLE IF NOT EXISTS` does not change an existing table, so an old `weather` table would have silently stored city ids in the name column. `load.py` checks the columns and stops with an error that names the fix.
- **Foreign keys are switched on for every connection.** SQLite does not enforce them by default, so each script runs `PRAGMA foreign_keys = ON`.
- **Weekday and month names are fixed lists in the code.** `strftime("%A")` depends on the language of the computer.

## Sample result

Rain per country (sum of the rain of its cities) and the number of cities, for 10 to 21 Dec 2026, top 5:

| Country | Cities | Total rain (mm) |
|---|---|---|
| United States | 7 | 278.2 |
| Canada | 3 | 133.0 |
| Indonesia | 1 | 123.9 |
| United Kingdom | 3 | 102.5 |
| China | 2 | 91.1 |

Average temperature over the same days: Bangkok 29.5 C, Lagos 29.3 C and Jakarta 28.7 C are the warmest. Beijing (-4.9 C), Chicago (1.3 C) and London in Canada (1.5 C) are the coldest.

This period is used because the 48 cities added later have data only from 10 Dec. The first 5 cities have data from 27 Oct. The flat table could not answer the country question, because it has no country column.

## Stages done

- **Stage 0: ETL and an idempotent load.**
  Problem: pulling data by hand creates duplicates when I run it again.
  Solution: extract, transform and load as separate steps, and an upsert on a key.

- **Stage 1: reliability.**
  Problem: the pipeline fails silently, and bad data can enter the database.
  Solution: logging, retries with a wait, data quality checks, and a unit test.
  Trade-off: retries make a failed run slower, and dropping bad rows means less data. Quarantining bad rows in a separate table would keep them for review.

- **Stage 2: scheduling.**
  Problem: the pipeline does not run on its own. I have to start it manually every time.
  Solution: I added `run_pipeline.py` with exit codes and registered it in Windows Task Scheduler to run every day at 7:00 am. A missed run starts when the laptop is available again.
  Limitation: it runs only when the laptop is on and plugged in. It also has no alert when a run fails and no dependency handling between steps. A real orchestrator such as Airflow or Azure Data Factory solves these.

- **Stage 3: incremental loading.**
  Problem: every run re-read all raw files and saved all their rows again, even files that were already loaded. This gets slower and more expensive as the raw folder grows.
  Solution: a `load_log` table with the filename and modified time. Only new or changed files are loaded, oldest first, and the rows and the log entry are saved together.
  Trade-off: there is extra state to maintain. A file that is re-written with identical content is reloaded, which wastes a little work but is harmless because of the upsert.
  Limitation: this works because the source is files. For a database table or an API without files, I would use a watermark (for example `updated_at`) with a lookback window instead. A corrupt file is retried on every run and counted as failed.

- **Stage 4: dimensional modeling (star schema).**
  Problem: the flat `weather` table has no country, month or quarter, so a question like "rain per country per month" needs repeated columns or text tricks. It also cannot show which days have no data.
  Solution: a star schema. `fact_weather` (grain: one city on one date) holds the measures, `dim_city` and `dim_date` describe them. Surrogate keys, foreign keys, and upserts keep it safe to rebuild, and the pipeline refreshes it on every run. The design note is in `DESIGN_stage4.md`.
  Trade-off: more tables, a join in every query, and an extra build step. For a few cities this is more structure than the data needs. I did it to learn the pattern, and it pays off when the data and the questions grow.
  Limitation: history is not tracked. If a city's attributes change, the old value is overwritten (slowly changing dimensions solve this).

- **Stage 4b: from 5 to 53 cities.**
  Problem: the cities and their countries were typed by hand, and a city was identified by its name. Adding cities exposed that the same name exists in several countries, so two cities would have overwritten each other.
  Solution: a CSV list of cities, a geocoding step that looks up each new city once and validates the country, and city ids as the key everywhere. A migration script moved the existing data to the new keys without losing any row.
  Trade-off: a dependency on a second API, and a one-time migration. A run takes about 40 seconds instead of 5, because the cities are fetched one after the other.
  Limitation: the 48 new cities have no history before 10 Dec. Some city calls fail now and then (the API answered 503 for a few seconds), and nothing yet checks that every city has a row for every day. The API is free for non-commercial use with rate limits, so a few hundred cities would need pacing.

## What I learned

- How an extract, transform, load pipeline fits together and why each step is a separate file.
- Why a load must be idempotent, and how a primary key plus an upsert achieves it.
- How to use window functions (`rank`, rolling `avg`) for analysis, and why padding a rolling average with zeros gives wrong values at the edges.
- Why scheduled jobs need absolute paths: the current folder and the script folder are different things.
- How a scheduler knows a job failed: by the exit code, so catching and logging an error is not enough.
- Why a log must not lie: `save_raw` now returns True or False, so "save OK" only appears when the file was saved.
- Why the "done" record is written after the data is saved, and why the modified time must be read before the file is read.
- The options for detecting new data (file ledger, watermark, lookback, hash) and when each one fits.
- What a fact, a dimension and the grain are, and why the grain is declared first.
- Why a surrogate key is better than a natural key, and why `INSERT OR REPLACE` is dangerous on a dimension.
- That a join can silently lose rows, so row counts must be compared after a load.
- That a full date dimension shows the days with no data, which a fact table alone cannot show.
- Why two things with the same name need an id, and the difference between a business key and a surrogate key.
- How to change a key safely: a dry run, a backup, a conversion in place, and a comparison of the old and the new data.
- That "raw is the source of truth" is only true while the raw files are kept.

## What's next

- **A completeness check:** after each load, every city should have a row for every recent day. Since 10 Dec some days are missing for a few cities, and nothing reports it.
- **Stage 4, part 2:** a slowly changing dimension (type 2) on `dim_city`, so a change of a city's attributes keeps its history, with a simulated change to show it. Then a bridge table for a many-to-many relationship.
- **Tests** for `geocode.py`, `fill_model.py` and the migration.
- **Stage 5:** Spark, for the moment when 53 cities become 50,000 and pandas runs out of memory.
- **Later:** Delta Lake on Databricks, and Azure.
