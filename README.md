# Weather Pipeline

A small ETL pipeline that pulls daily weather data for 5 cities from the Open-Meteo API, cleans it with pandas, and stores it in a SQLite database for SQL analysis. It runs every day on its own and reports failures through exit codes and a log file.

This is a project I am growing step by step towards a full cloud data pipeline (Spark, Databricks, Azure). Each stage adds one new problem and the tool that solves it.

## Architecture

```
Open-Meteo API  ->  raw JSON files  ->  pandas transform  ->  SQLite: flat weather table  ->  star schema  ->  SQL queries
  extract.py            raw/              transform.py            load.py                  fill_model.py     queries.sql

                 run_pipeline.py runs extract, then load (load runs transform)
                 build_model.py creates the star schema tables (model.sql), fill_model.py fills them
                 config.py holds the paths, the country list, the date range and the logging setup
```

The star schema (Stage 4):

```
        dim_date                         dim_city
  (date_key, date, year,            (city_key, city_name, country,
   quarter, month, weekday...)       latitude, longitude, elevation, timezone)
          \                                /
           \                              /
            +------   fact_weather  ------+
                  (city_key, date_key,
                   temp_max, temp_min, temp_avg, rain_mm)
```

| Step | File | What it does |
|---|---|---|
| Config | `config.py` | Defines the paths (`raw/`, `weather.db`, `pipeline.log`), the list of cities, and the logging setup. All paths are built from the file's own location. |
| Extract | `extract.py` | Calls the API for Hyderabad, Mumbai, Delhi, London and New York (past 7 days plus forecast). Retries 3 times with a 2 second wait. Saves each response as `raw/<city>_<date>.json`. `extract_all()` returns the list of cities that failed. |
| Transform | `transform.py` | Reads the raw files (oldest first), renames columns, converts dates and adds `temp_avg`. Drops bad rows and logs how many: `temp_max < temp_min`, nulls, temperatures outside -60 to 60, negative rain. |
| Load | `load.py` | Loads only the raw files that are new or changed since the last run (tracked in the `load_log` table), oldest first. Each file is transformed and written into the `weather` table with an upsert. Returns the number of files that failed. |
| Run | `run_pipeline.py` | The single entry point. Runs extract and load, and ends with an exit code (see below). |
| Model | `model.sql`, `build_model.py` | `model.sql` defines the three star schema tables (`dim_city`, `dim_date`, `fact_weather`). `build_model.py` runs it. Safe to run twice. |
| Fill model | `fill_model.py` | Fills the star schema from the flat `weather` table: `dim_city` (5 cities, newest raw file per city), `dim_date` (every day from 2026-01-01 to 2030-12-31), then `fact_weather`. Returns an exit code. |
| Test | `test_transform.py`, `test_load.py` | Unit tests for the quality checks and for the incremental load. They use fake data in a temporary folder. |
| Analyze | `queries.sql` | Seven SQL queries. Four on the flat table (hottest day, total rainfall, average temperature ranking, rolling 3-day average) and three on the star schema (rain per country per month, rainy days per country per quarter, days with no data). |

## How to run

Requires Python 3.

```
pip install -r requirements.txt
python run_pipeline.py      # extract and load the flat weather table
python build_model.py       # create the star schema tables (once)
python fill_model.py        # fill the star schema from the weather table
python test_transform.py
python test_load.py
```

Run `build_model.py` before `fill_model.py`, because the tables must exist first. `fill_model.py` fills the dimensions before the fact table, because the fact table has foreign keys to them.

It works from any folder, because every path is built from the script's own location. Then run the queries in `queries.sql` against `weather.db` (for example with the SQLite Viewer extension in VS Code, or Python's `sqlite3` module).

**Exit codes** (the scheduler reads these):

| Code | Meaning |
|---|---|
| 0 | Everything worked |
| 1 | Some cities failed to extract. The other cities were still loaded. |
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

- **Raw data is saved before transforming.** If the transform logic changes or has a bug, I can rebuild the clean data from the raw files without calling the API again.
- **The load is idempotent.** The `weather` table has a primary key on `(city, date)` and the load uses `INSERT OR REPLACE`. Running the pipeline twice gives the same result with no duplicate rows. This matters because every API response overlaps with earlier ones.
- **Raw files are loaded oldest first.** The files overlap, and the last one loaded wins the upsert. Sorting makes sure the newest data wins.
- **A file ledger decides what to load.** The source is one JSON file per city per day, so `load_log` stores each loaded file's name (the primary key) and its modified time. A file is loaded if it is not in the log, or if its modified time is different from the stored one. I compare with "different", not "greater", because a restored older copy has an older time.
- **The modified time is read before the file is read.** If the file changes while it is being loaded, the stored time is the old one, so the change is caught on the next run.
- **Rows and the log entry are saved in one commit, rows first.** If the program crashes in between, nothing is saved and the file loads again on the next run. Doing the work twice is safe because of the upsert. Skipping work that never finished would lose data.
- **Parameterized inserts.** Values are passed with `?` placeholders instead of being built into the SQL string, which prevents SQL injection.
- **Absolute paths.** A scheduler does not start in the project folder, so relative paths would write files in the wrong place.
- **Exit codes.** A scheduler only reads the exit code, not the logs. If one city fails, the pipeline still loads the others, but it exits with 1 so the failure is visible. The trade-off is partial data in the database.
- **Bad rows are dropped and counted in the log.** A sudden jump in dropped rows is a sign that the source changed.
- **The grain is declared first.** One row in `fact_weather` is the weather of one city on one date. The primary key `(city_key, date_key)` enforces that rule, so a duplicate row is impossible. An extra `id` column would not prevent duplicates and nothing points to fact rows.
- **Dimensions use surrogate keys.** `city_key` is a number created by SQLite (`INTEGER PRIMARY KEY`). City names can repeat across countries and can change, so the name is not a safe key. A unique constraint on `(city_name, country)` protects against duplicates.
- **The dimension is loaded with an upsert, not `INSERT OR REPLACE`.** `REPLACE` deletes the old row and inserts a new one, which changes the surrogate key and leaves fact rows pointing to nothing. `ON CONFLICT DO UPDATE` updates the row in place and keeps its key. `dim_date` uses `INSERT OR IGNORE`, because a date never changes.
- **`dim_date` has every date, not only the dates with data.** It covers 2026 to 2030, so future forecast days always find their dimension row. It also makes missing days visible: a query found 16 days (10 to 25 Nov 2026) with no data, because the pipeline did not run then.
- **The fact table is filled with one SQL statement (set-based).** `INSERT ... SELECT` joins the flat table to both dimensions to look up the keys, and an upsert makes it safe to repeat.
- **An inner join can drop rows without an error.** A weather row with no matching dimension row is simply left out. So after each load I check that `fact_weather` has the same number of rows as `weather` (194 and 194). I tested this by deleting one date from `dim_date`: the fact table lost 5 rows and the function still returned success.
- **Foreign keys are switched on for every connection.** SQLite does not enforce them by default, so each script runs `PRAGMA foreign_keys = ON`.
- **Weekday and month names are fixed lists in the code.** `strftime("%A")` depends on the language of the computer.

## Sample result

Average temperature per city (query 3), for 27 Oct to 9 Nov 2026:

| City | Avg temp (C) | Rank |
|---|---|---|
| Mumbai | 30.2 | 1 |
| Hyderabad | 25.5 | 2 |
| Delhi | 22.9 | 3 |
| New York | 13.3 | 4 |
| London | 10.6 | 5 |

The table had 70 rows at that time: 5 cities x 14 days.

Total rain in mm per country per month (query 5, on the star schema), for 27 Oct to 20 Dec 2026:

| Country | Oct | Nov | Dec |
|---|---|---|---|
| India | 115.1 | 16.5 | 4.2 |
| United Kingdom | 4.0 | 14.6 | 51.0 |
| United States | 0.0 | 53.4 | 56.2 |

India has 3 cities, so its numbers add up three cities. The flat table could not answer this question, because it has no country column.

## Stages done

- **Stage 0: ETL and an idempotent load.**
  Problem: pulling data by hand creates duplicates when I run it again.
  Solution: extract, transform and load as separate steps, and an upsert on `(city, date)`.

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
  Solution: a star schema. `fact_weather` (grain: one city on one date) holds the measures, `dim_city` and `dim_date` describe them. Surrogate keys, foreign keys, and upserts keep it safe to rebuild. The design note is in `DESIGN_stage4.md`. Result: 5 cities, 1,826 dates and 194 facts, and the average max temperature per city is identical in the flat table and in the star schema.
  Trade-off: more tables, a join in every query, and an extra build step. For 5 cities this is more structure than the data needs. I did it to learn the pattern, and it pays off when the data and the questions grow.
  Limitation: the countries are typed by hand in `config.py` (a geocoding API is the planned replacement). The fact table is rebuilt from the flat table, not loaded directly. `fill_model.py` is not yet called from `run_pipeline.py`. History is not tracked: if a city's attributes change, the old value is overwritten (slowly changing dimensions solve this).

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

## What's next

- **Stage 4, part 2:** slowly changing dimensions (history of changed attributes) and bridge tables, with `fill_model.py` added to `run_pipeline.py`, and a geocoding API instead of the hand-typed country list.
- **Stage 5:** Spark, for the moment when 5 cities become 50,000 and pandas runs out of memory.
- **Later:** Delta Lake on Databricks, and Azure.
