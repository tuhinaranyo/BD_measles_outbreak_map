"""python -m unittest discover -s public_alerts/tests -t ."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from public_alerts import airquality as aq

DHAKA = timezone(timedelta(hours=6))
START = datetime(2026, 11, 25, tzinfo=DHAKA)
NOW = datetime(2026, 12, 2, 11, tzinfo=DHAKA)
STAMPS = [(START + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(aq.HOURS)]


def payload():
    return [
        {
            "hourly": {"time": list(STAMPS), "pm2_5": [20.0 + i % 5 for i in range(aq.HOURS)],
                       "us_aqi_pm2_5": [70 + i % 9 for i in range(aq.HOURS)], "pm10": [30.0] * aq.HOURS},
            "current": {"time": "2026-12-02T11:00", "pm2_5": 21.0, "us_aqi_pm2_5": 71},
        }
        for _ in aq.CITIES
    ]


class AirQuality(unittest.TestCase):
    def test_good_answer(self):
        block = aq.build(payload(), NOW)
        self.assertEqual(block["now"], "2026-12-02T11:00")
        self.assertEqual(len(block["cities"]), 8)
        self.assertEqual(len(block["cities"][0]["pm25"]), aq.HOURS)

    def test_rejects_bad_answers(self):
        def broken(change):
            p = payload()
            change(p)
            with self.assertRaises(aq.Held):
                aq.build(p, NOW)

        broken(lambda p: p.pop())  # a city missing
        broken(lambda p: p[3]["hourly"]["pm2_5"].__setitem__(5, None))  # a gap
        broken(lambda p: p[3]["hourly"]["us_aqi_pm2_5"].__setitem__(5, 9999))  # impossible
        broken(lambda p: p[2]["hourly"]["time"].__setitem__(10, "2026-11-25T11:30"))  # hours differ
        broken(lambda p: p[0]["hourly"]["pm10"].pop())  # short list
        broken(lambda p: p[1]["current"].update(time="2026-12-02T12:00"))  # cities disagree on "now"

    def test_stale_feed(self):
        with self.assertRaises(aq.Held):
            aq.build(payload(), NOW + timedelta(hours=9))

    def test_failure_keeps_old_numbers(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            self.assertEqual(aq.run(out, lambda s: payload(), lambda: NOW.astimezone(timezone.utc)), 0)
            good = json.loads((out / "airquality.json").read_text(encoding="utf-8"))
            self.assertTrue(good["status"]["ok"])

            def down(s):
                raise aq.requests.ConnectionError("no network")

            later = (NOW + timedelta(hours=2)).astimezone(timezone.utc)
            self.assertEqual(aq.run(out, down, lambda: later), 2)
            kept = json.loads((out / "airquality.json").read_text(encoding="utf-8"))
            self.assertFalse(kept["status"]["ok"])
            self.assertEqual(kept["status"]["last_ok"], good["status"]["checked_at"])
            self.assertEqual(kept["cities"], good["cities"])

    def test_first_run_failure_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            def down(s):
                raise aq.requests.ConnectionError("no network")

            self.assertEqual(aq.run(Path(d), down, lambda: NOW.astimezone(timezone.utc)), 1)
            self.assertFalse((Path(d) / "airquality.json").exists())


if __name__ == "__main__":
    unittest.main()
