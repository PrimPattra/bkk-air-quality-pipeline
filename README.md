# Bangkok Air Quality Pipeline
![CI](https://github.com/PrimPattra/bkk-air-quality-pipeline/actions/workflows/ci.yml/badge.svg)

An automated batch data pipeline that ingests hourly **PM2.5** and **PM10** air-quality data for six Thai cities from the [Open-Meteo Air Quality API](https://open-meteo.com/en/docs/air-quality-api) and loads it into **PostgreSQL**. It is built to be safe to re-run, resilient to API failures, and checked for data quality on every run.

## Architecture

```mermaid
flowchart LR
    A[Open-Meteo<br/>Air Quality API] -->|HTTP GET, JSON| B[Extract<br/>retry + backoff]
    B --> C[Transform<br/>columns to rows,<br/>timezone-aware timestamps]
    C --> D[Load<br/>upsert in one transaction]
    D --> E[(PostgreSQL 16<br/>in Docker)]
    E --> F[Data quality checks<br/>validity, freshness,<br/>completeness]
```

Cities: Bangkok, Chiang Mai, Khon Kaen, Nakhon Ratchasima, Phuket, Hat Yai.

## Tech stack

- **Python**: requests, psycopg 3, python-dotenv, logging
- **PostgreSQL 16** running in **Docker Compose** with a persistent volume
- **pytest** for unit tests
- **Docker** (Dockerfile for the pipeline) and **Docker Compose** for the full stack
- **Git / GitHub**, developed on **Linux** (Ubuntu on WSL2)
- **GitHub Actions** CI running ruff and pytest on every push

## Key design decisions

### 1. Idempotent loads with upsert
Each run fetches a rolling 48-hour window (yesterday + today), so consecutive runs overlap. The table has a composite primary key `(city, ts)` and rows are loaded with:

```sql
INSERT ... ON CONFLICT (city, ts) DO UPDATE SET pm2_5 = EXCLUDED.pm2_5, ...
```

- New hours are **inserted**, existing hours are **updated** with the latest values (forecast hours get revised by the API).
- Re-running the pipeline never creates duplicates, so it is safe to retry at any time.
- **Self-healing**: if a run fails, the next successful run fills the gap automatically because the window still covers the missing hours.

| Approach | Result on re-run |
|---|---|
| Plain `INSERT` | Duplicate-key error, whole batch rolled back |
| `ON CONFLICT DO NOTHING` | Stale forecast values never get corrected |
| Truncate and reload | History older than 48 hours is lost |
| **`ON CONFLICT DO UPDATE`** | **New rows added, existing rows refreshed** |

### 2. Resilient extraction
- HTTP timeouts so a slow API cannot hang the pipeline.
- Retries with **exponential backoff** (2s, 4s) on network errors and 5xx responses.
- A failing city is **logged and skipped**; the other cities still load. The process exits with code `1` so a scheduler can detect a partial failure.

### 3. Fail loudly on bad data
- `zip(..., strict=True)` raises an error if the API returns lists of different lengths, instead of silently mis-aligning timestamps and values.
- All loads run in a single transaction: either every row is written or none is.

### 4. Timezone-aware timestamps
The API returns local times without an offset. They are converted to `Asia/Bangkok` before loading into a `TIMESTAMPTZ` column, avoiding a silent 7-hour shift.

### 5. Data quality checks after every load
| Check | Rule |
|---|---|
| Validity | PM2.5 and PM10 are not negative and within realistic bounds |
| Freshness | Last successful load was less than 2 hours ago |
| Completeness | Every city has 24 hourly rows for yesterday |

Uniqueness is not checked in code because the primary key enforces it. Any failed check is logged as `ERROR` and the run exits with code `1`.

## Project structure

```
.
├── docker-compose.yml      # PostgreSQL 16 + persistent volume
├── .env.example            # Copy to .env and fill in credentials
├── sql/
│   └── 01_create_tables.sql  # Runs automatically on first DB start
├── src/
│   ├── pipeline.py         # Extract, transform, load
│   └── quality.py          # Data quality checks
├── tests/
│   └── test_transform.py   # Unit tests
├── requirements.txt
├── requirements-dev.txt
└── pytest.ini
```

## Getting started

Prerequisites: Docker

```bash
cp .env.example .env
docker compose up --build
```

This starts PostgreSQL (the table is created automatically), builds the pipeline image, runs one load and the data quality checks. Run the pipeline again at any time with:

```bash
docker compose run --rm pipeline
```

### Local development

Prerequisites: Python 3.12+

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

docker compose up -d db     # start only the database
python src/pipeline.py      # run the pipeline locally
pytest -v                   # run the tests
ruff check src tests        # lint
```

Example output:

```
INFO Bangkok: 48 rows
...
INFO Loaded 288 rows, failed cities: none
INFO DQ range: PASS (0 rows out of range)
INFO DQ freshness: PASS (last load was 0:00:01 ago)
INFO DQ completeness: PASS (cities without 24 rows yesterday: none)
```

## Data model

`raw_air_quality`

| Column | Type | Description |
|---|---|---|
| city | TEXT | City name |
| ts | TIMESTAMPTZ | Hour of the measurement |
| pm2_5 | NUMERIC | PM2.5 (μg/m³) |
| pm10 | NUMERIC | PM10 (μg/m³) |
| loaded_at | TIMESTAMPTZ | When the row was last written |

Primary key: `(city, ts)`

## What I learned

- **Real API outages happen.** During development the API returned `502 Bad Gateway` and read timeouts. The retry logic, per-city error handling and exit codes were added because of this, and the logs made the cause obvious.
- **Docker bind mounts and permissions.** Starting Compose before creating `./sql` made Docker create the folder as `root`. Init scripts also run only when the data volume is empty.
- **Counting is the simplest data quality check.** Comparing expected vs actual row counts caught issues faster than reading the data.

## Roadmap

- [x] CI with GitHub Actions (tests + linting on every push)
- [x] Containerize the pipeline and run the whole stack with one `docker compose up`
- [ ] Hourly scheduling
- [ ] Monitoring dashboard (Grafana) for run status, row counts and freshness
- [ ] At larger scale: orchestration with Airflow, streaming ingestion with Kafka, processing with Spark
