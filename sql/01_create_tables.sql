CREATE TABLE IF NOT EXISTS raw_air_quality (
    city       TEXT        NOT NULL,
    ts         TIMESTAMPTZ NOT NULL,
    pm2_5      NUMERIC,
    pm10       NUMERIC,
    loaded_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (city, ts)
);