import logging

log = logging.getLogger("pipeline.quality")


def check_range(cur):  # Validity
    cur.execute("""
        SELECT count(*) FROM raw_air_quality
        WHERE pm2_5 < 0 OR pm2_5 > 1000 OR pm10 < 0 OR pm10 > 2000
    """)
    bad = cur.fetchone()[0]
    return bad == 0, f"{bad} rows out of range"


def check_freshness(cur, max_age_hours=2):  # Freshness
    cur.execute("SELECT now() - max(loaded_at) FROM raw_air_quality")
    age = cur.fetchone()[0]
    ok = age is not None and age.total_seconds() < max_age_hours * 3600
    return ok, f"last load was {age} ago"


def check_completeness(cur, cities):  # Completeness ครบ 24 ชม.ไหม
    cur.execute("""
        SELECT city, count(*) FROM raw_air_quality
        WHERE ts >= (date_trunc('day', now() AT TIME ZONE 'Asia/Bangkok')
                    - interval '1 day') AT TIME ZONE 'Asia/Bangkok'
        AND ts < date_trunc('day', now() AT TIME ZONE 'Asia/Bangkok')
                    AT TIME ZONE 'Asia/Bangkok'
        GROUP BY city
    """)
    counts = dict(cur.fetchall())
    bad = {c: counts.get(c, 0) for c in cities if counts.get(c, 0) != 24}
    return not bad, f"cities without 24 rows yesterday: {bad or 'none'}"


def run_checks(conn, cities):
    with conn.cursor() as cur:
        results = {
            "range": check_range(cur),
            "freshness": check_freshness(cur),
            "completeness": check_completeness(cur, cities),
        }
    all_ok = True
    for name, (ok, detail) in results.items():
        if ok:
            log.info("DQ %s: PASS (%s)", name, detail)
        else:
            log.error("DQ %s: FAIL (%s)", name, detail)
            all_ok = False
    return all_ok
