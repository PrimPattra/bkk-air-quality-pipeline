import os
from datetime import datetime
from zoneinfo import ZoneInfo
import time

import sys
import psycopg
import requests
from dotenv import load_dotenv

load_dotenv()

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
                raise  # ลองครบแล้ว ยอมแพ้ ส่ง error ต่อ (fail loudly)
            wait = 2 ** attempt  # 2, 4 วินาที
            print(f"Attempt {attempt} failed: {e}. Retrying in {wait}s")
            time.sleep(wait)

def transform(city, data):
    h = data["hourly"]
    return [
        (city, datetime.fromisoformat(t).replace(tzinfo=BKK), pm25, pm10)
        for t, pm25, pm10 in zip(h["time"], h["pm2_5"], h["pm10"], strict=True)
    ]

def load(rows):
    with psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5432"),
        dbname=os.getenv("POSTGRES_DB"),
        user=os.getenv("POSTGRES_USER"),
        password=os.getenv("POSTGRES_PASSWORD"),
    ) as conn:
        with conn.cursor() as cur:
            cur.executemany(UPSERT_SQL, rows)

def main():
    all_rows = []
    failed = []
    for city, (lat, lon) in CITIES.items():
        try:
            data = extract(lat, lon)
            rows = transform(city, data)
        except Exception as e:
            print(f"{city}: FAILED ({e})")
            failed.append(city)
            continue  # ข้ามไปเมืองถัดไป
        print(f"{city}: {len(rows)} rows")
        all_rows.extend(rows)

    if all_rows:
        load(all_rows)
    print(f"Loaded {len(all_rows)} rows, failed cities: {failed or 'none'}")

    if failed:
        sys.exit(1)  # บอกโลกภายนอกว่ารอบนี้ไม่สมบูรณ์

if __name__ == "__main__":
    main()