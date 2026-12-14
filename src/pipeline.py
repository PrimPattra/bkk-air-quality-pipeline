import logging
import os
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import psycopg
import requests
from dotenv import load_dotenv

from quality import run_checks

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("pipeline")


API_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
BKK = ZoneInfo("Asia/Bangkok")

CITIES = {
    "Bangkok": (13.7563, 100.5018),
    "Chiang Mai": (18.7883, 98.9853),
    "Khon Kaen": (16.4322, 102.8236),
    "Nakhon Ratchasima": (14.9799, 102.0978),
    "Phuket": (7.8804, 98.3923),
    "Hat Yai": (7.0086, 100.4747),
}

UPSERT_SQL = """
    INSERT INTO raw_air_quality (city, ts, pm2_5, pm10)
    VALUES (%s, %s, %s, %s)
    ON CONFLICT (city, ts) DO UPDATE
    SET pm2_5 = EXCLUDED.pm2_5,
        pm10 = EXCLUDED.pm10,
        loaded_at = now();
"""

MAX_RETRIES = 3


def extract(lat, lon):
    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": "pm10,pm2_5",
        "timezone": "Asia/Bangkok",
        "past_days": 1,
        "forecast_days": 1,
    }
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.get(API_URL, params=params, timeout=30)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as e:
            if attempt == MAX_RETRIES:
                raise  # ลองครบแล้ว ยอมแพ้และส่ง error ต่อ
            wait = 2**attempt  # 2, 4 วินาที
            log.warning("Attempt %d failed: %s. Retrying in %ds", attempt, e, wait)
            time.sleep(wait)


def transform(city, data):
    h = data["hourly"]
    return [
        (city, datetime.fromisoformat(t).replace(tzinfo=BKK), pm25, pm10)
        for t, pm25, pm10 in zip(h["time"], h["pm2_5"], h["pm10"], strict=True)
    ]


def get_connection():
    return psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5432"),
        dbname=os.getenv("POSTGRES_DB"),
        user=os.getenv("POSTGRES_USER"),
        password=os.getenv("POSTGRES_PASSWORD"),
    )


def load(rows):
    with get_connection() as conn, conn.cursor() as cur:
        cur.executemany(UPSERT_SQL, rows)


def main():
    all_rows = []
    failed = []
    for city, (lat, lon) in CITIES.items():
        try:
            data = extract(lat, lon)
            rows = transform(city, data)
        except (requests.RequestException, KeyError, ValueError) as e:
            log.error("%s: FAILED after retries (%s)", city, e)
            failed.append(city)
            continue
        log.info("%s: %d rows", city, len(rows))
        all_rows.extend(rows)

    if all_rows:
        load(all_rows)
    log.info("Loaded %d rows, failed cities: %s", len(all_rows), failed or "none")

    with get_connection() as conn:
        dq_ok = run_checks(conn, CITIES)

    if failed or not dq_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
