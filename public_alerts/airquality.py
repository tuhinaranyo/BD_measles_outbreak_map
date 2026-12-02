"""Winter air quality for the 8 division cities: model estimates from Open-Meteo.

    python -m public_alerts.airquality --out DATA_DIR

Open-Meteo serves the CAMS global atmospheric composition forecast (Copernicus,
about 45 km grid), free for non-commercial use under CC BY 4.0. These are model
values, not readings from a monitor. The file keeps the last 7 days and the next
3 days, one value per hour, exactly as the source gives them.

Same rule as the other alerts: a bad fetch never overwrites good data. Only the
status block changes, so the website can say the numbers are old and why.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ID = "airquality"
SCHEMA = 1
API = "https://air-quality-api.open-meteo.com/v1/air-quality"
USER_AGENT = "public-health-alert-fetcher/1.0"
PAST_DAYS, FUTURE_DAYS = 7, 3
HOURS = (PAST_DAYS + FUTURE_DAYS) * 24
# The source's own "current" hour may lag a little; more than this and the feed is stale.
MAX_LAG = timedelta(hours=4)
DHAKA = timezone(timedelta(hours=6))

# Division headquarters. The source snaps each point to its grid (about 45 km),
# so neighbouring cities can share a cell: the page says so.
CITIES = (
    ("dhaka", 23.81, 90.41),
    ("chattogram", 22.36, 91.78),
    ("khulna", 22.85, 89.54),
    ("rajshahi", 24.37, 88.60),
    ("sylhet", 24.90, 91.87),
    ("barishal", 22.70, 90.37),
    ("rangpur", 25.75, 89.25),
    ("mymensingh", 24.75, 90.40),
)
VARS = ("pm2_5", "us_aqi_pm2_5", "pm10")
LIMITS = {"pm2_5": (0, 1000), "us_aqi_pm2_5": (0, 500), "pm10": (0, 2000)}
KEYS = {"pm2_5": "pm25", "us_aqi_pm2_5": "aqi", "pm10": "pm10"}


class Held(Exception):
    """The feed answered but the numbers cannot be trusted."""


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    retry = Retry(total=4, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504), allowed_methods=("GET",))
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


def fetch(s: requests.Session) -> list[dict]:
    params = {
        "latitude": ",".join(str(c[1]) for c in CITIES),
        "longitude": ",".join(str(c[2]) for c in CITIES),
        "hourly": ",".join(VARS),
        "current": "pm2_5,us_aqi_pm2_5",
        "past_days": PAST_DAYS,
        "forecast_days": FUTURE_DAYS,
        "timezone": "Asia/Dhaka",
    }
    r = s.get(API, params=params, timeout=40)
    r.raise_for_status()
    return r.json()


def parse_time(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M").replace(tzinfo=DHAKA)


def build(payload, fetched: datetime) -> dict:
    """Check the response and return the data block. Raises Held on anything odd."""
    if not isinstance(payload, list) or len(payload) != len(CITIES):
        raise Held("the answer did not have one entry per city")
    cities, times, current = [], None, None
    for (cid, lat, lon), item in zip(CITIES, payload):
        hourly = item.get("hourly") or {}
        stamps = hourly.get("time") or []
        if len(stamps) != HOURS:
            raise Held(f"{cid}: expected {HOURS} hours, got {len(stamps)}")
        if times is None:
            times = stamps
        elif stamps != times:
            raise Held(f"{cid}: hours differ from the first city")
        row = {"id": cid, "lat": lat, "lon": lon}
        for var in VARS:
            values = hourly.get(var) or []
            low, high = LIMITS[var]
            if len(values) != HOURS:
                raise Held(f"{cid}: {var} has {len(values)} values")
            for v in values:
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
                    raise Held(f"{cid}: {var} has a missing or impossible value")
            row[KEYS[var]] = values
        now_text = (item.get("current") or {}).get("time")
        if not now_text or now_text not in stamps:
            raise Held(f"{cid}: no current hour")
        if current is None:
            current = now_text
        elif now_text != current:
            raise Held(f"{cid}: current hour differs from the first city")
        cities.append(row)
    stamp = parse_time(current)
    if abs(fetched - stamp) > MAX_LAG:
        raise Held(f"the source's current hour {current} is too far from the time of the fetch")
    # The hourly list must be one unbroken run of hours.
    first = parse_time(times[0])
    for i, t in enumerate(times):
        if parse_time(t) != first + timedelta(hours=i):
            raise Held("the hours are not consecutive")
    return {"start": times[0], "now": current, "cities": cities}


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def save(path: Path, data: dict) -> None:
    """One city per line keeps git diffs readable."""
    parts = []
    for key, value in data.items():
        if key == "cities":
            parts.append('"cities":[\n' + ",\n".join(dumps(c) for c in value) + "\n]")
        else:
            parts.append(f'"{key}":{dumps(value)}')
    tmp = path.with_suffix(".tmp")
    tmp.write_text("{\n" + ",\n".join(parts) + "\n}\n", encoding="utf-8")
    tmp.replace(path)


def run(out: Path, fetcher=fetch, clock=now_utc) -> int:
    path = out / f"{ID}.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    fetched = clock()
    checked = fetched.isoformat(timespec="seconds")
    try:
        block = build(fetcher(session()), fetched.astimezone(DHAKA))
        data = {
            "schema": SCHEMA,
            "alert": ID,
            "status": {"ok": True, "checked_at": checked},
            "source": {
                "name": "Open-Meteo.com (Copernicus CAMS global forecast)",
                "url": "https://open-meteo.com/en/docs/air-quality-api",
                "licence": "CC BY 4.0",
                "grid_km": 45,
            },
            "tz": "Asia/Dhaka",
            **block,
        }
        save(path, data)
        print(f"airquality: ok, hour {block['now']}")
        return 0
    except (Held, requests.RequestException, ValueError, KeyError, TypeError) as error:
        print(f"::warning::air quality fetch failed: {error}", file=sys.stderr)
        if old is None:
            return 1
        last_ok = old["status"].get("last_ok") or (old["status"].get("checked_at") if old["status"].get("ok") else None)
        old["status"] = {"ok": False, "checked_at": checked, "error": str(error)[:200], "last_ok": last_ok}
        save(path, old)
        return 2  # old data stays published; the workflow reports the failure after committing the status


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    return run(args.out)


if __name__ == "__main__":
    sys.exit(main())
