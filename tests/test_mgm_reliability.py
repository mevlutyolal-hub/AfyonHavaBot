import json
import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

import pytz

from daily_rain_logger import _normalize_mgm_precip, fetch_station_instant_obs
import mgm_fast_update


TZ = pytz.timezone("Europe/Istanbul")


class NormalizePrecipTests(unittest.TestCase):
    def test_afternoon_does_not_zero_rain_equal_to_yesterday(self):
        now = TZ.localize(datetime(2026, 12, 26, 20, 15))
        peaks = {
            "2026-12-25": {"Bayat": 0.8},
            "2026-12-26": {"Bayat": 0.6},
        }
        val = _normalize_mgm_precip("Bayat", 0.8, "A", peaks, "2026-12-26", "2026-12-25", now=now)
        self.assertEqual(val, 0.8)

    def test_early_morning_leftover_is_filtered(self):
        now = TZ.localize(datetime(2026, 12, 26, 1, 10))
        peaks = {"2026-12-25": {"Bayat": 0.8}}
        val = _normalize_mgm_precip("Bayat", 0.8, "A", peaks, "2026-12-26", "2026-12-25", now=now)
        self.assertEqual(val, 0.0)


class FastUpdatePreserveTests(unittest.TestCase):
    def test_failed_fetch_keeps_previous_live_values(self):
        previous = {
            "updated_at": "26.12.2026 19:15",
            "updated_iso": "2026-12-26T19:15:15+03:00",
            "live_mgm": {
                "Emirdağ": {
                    "temp": 6.5,
                    "precip": 2.2,
                    "obs_clock": "19:14",
                    "obs_iso": "2026-12-26T19:14:00+03:00",
                    "pred_temp": 5.5,
                }
            },
            "locations": {"Emirdağ": {"precip_stats": {"today_mm": 2.2, "week_mm": 2.2, "month_mm": 2.2, "last_7_days": [{"mm": 2.2}]}}},
        }

        with tempfile.TemporaryDirectory() as tmp:
            docs = os.path.join(tmp, "docs")
            os.makedirs(docs)
            path = os.path.join(docs, "weather_data.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(previous, f)

            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with patch.object(mgm_fast_update, "WEB_DATA_FILE", "docs/weather_data.json"), \
                     patch.object(mgm_fast_update, "update_daily_mgm_checkpoint", lambda: None), \
                     patch.object(mgm_fast_update, "fetch_station_instant_obs", lambda loc: None), \
                     patch.object(mgm_fast_update, "check_and_send_live_rain_alert", lambda *a, **k: None):
                    status = mgm_fast_update.run_fast_mgm()
            finally:
                os.chdir(cwd)

            with open(path, encoding="utf-8") as f:
                saved = json.load(f)

        self.assertEqual(status, 2)
        self.assertEqual(saved["live_mgm"]["Emirdağ"]["temp"], 6.5)
        self.assertEqual(saved["live_mgm"]["Emirdağ"]["obs_clock"], "19:14")
        self.assertEqual(saved["updated_at"], "26.12.2026 19:15")
        self.assertEqual(saved["mgm_fetch"]["failed"], ["Emirdağ", "Bolvadin", "Bayat", "Kemerkaya"])


class LiveMgmFetchTests(unittest.TestCase):
    def test_live_station_fetch_returns_recent_observation(self):
        obs = fetch_station_instant_obs("Emirdağ")
        self.assertIsNotNone(obs)
        self.assertIsNotNone(obs.get("temp"))
        self.assertTrue(obs.get("obs_clock"))
        self.assertTrue(obs.get("obs_iso"))


if __name__ == "__main__":
    unittest.main()
