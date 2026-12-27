import csv
import json
import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

import pytz

from analyzer import deg_to_turkish_wind
from daily_rain_logger import (
    _normalize_mgm_precip,
    archive_has_date,
    fetch_station_instant_obs,
    get_daily_precipitation_report,
)
from notifier import _encode_ntfy_header
from scraper_models import atomic_write_json, get_retry_session
import daily_rain_logger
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

    def test_pre_reset_leftover_until_0900_tsi_is_filtered(self):
        now = TZ.localize(datetime(2026, 12, 26, 8, 40))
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

    def test_fast_update_preserves_synoptic_ai_cache_and_europe_block(self):
        previous = {
            "updated_at": "26.12.2026 19:15",
            "europe_synoptic": {"headline": "kural", "days": [{"date": "2026-12-26"}]},
            "locations": {
                "Emirdağ": {
                    "synoptic": {"summary": "özet", "ai_assisted": True, "items": []},
                    "precip_stats": {"today_mm": 2.2, "week_mm": 2.2, "month_mm": 2.2, "last_7_days": [{"mm": 2.2}]},
                }
            },
            "live_mgm": {},
        }
        with tempfile.TemporaryDirectory() as tmp:
            docs = os.path.join(tmp, "docs")
            os.makedirs(docs)
            path = os.path.join(docs, "weather_data.json")
            cache_path = os.path.join(tmp, "synoptic_ai_cache.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(previous, f)
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump({"forecast_date": "2026-12-26", "fingerprint": "abc"}, f)

            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with patch.object(mgm_fast_update, "WEB_DATA_FILE", "docs/weather_data.json"), \
                     patch.object(mgm_fast_update, "update_daily_mgm_checkpoint", lambda: None), \
                     patch.object(mgm_fast_update, "fetch_station_instant_obs", lambda loc: None), \
                     patch.object(mgm_fast_update, "check_and_send_live_rain_alert", lambda *a, **k: None):
                    mgm_fast_update.run_fast_mgm()
            finally:
                os.chdir(cwd)

            with open(path, encoding="utf-8") as f:
                saved = json.load(f)
            with open(cache_path, encoding="utf-8") as f:
                cache = json.load(f)

        self.assertEqual(saved["europe_synoptic"]["headline"], "kural")
        self.assertTrue(saved["locations"]["Emirdağ"]["synoptic"]["ai_assisted"])
        self.assertEqual(cache["fingerprint"], "abc")


class ReliabilityFixTests(unittest.TestCase):
    def test_turkish_ntfy_title_is_rfc2047(self):
        encoded = _encode_ntfy_header("Kar Yağışı Başlamak Üzere")
        self.assertTrue(encoded.startswith("=?utf-8?"))
        self.assertNotIn("Yağış", encoded)

    def test_wind_dir_handles_missing_value(self):
        self.assertEqual(deg_to_turkish_wind(None), ("Bilinmiyor", "-"))

    def test_retry_session_ignores_long_retry_after(self):
        session = get_retry_session()
        retry = session.get_adapter("https://").max_retries
        self.assertFalse(retry.respect_retry_after_header)
        self.assertLessEqual(retry.backoff_max, 8)

    def test_atomic_json_write_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "sample.json")
            atomic_write_json(path, {"il": "Afyon", "mm": 2.2})
            with open(path, encoding="utf-8") as f:
                saved = json.load(f)
            self.assertEqual(saved["mm"], 2.2)
            leftovers = [name for name in os.listdir(tmp) if name.startswith(".tmp-")]
            self.assertEqual(leftovers, [])

    def test_precip_stats_roll_over_after_midnight(self):
        stats = {
            "today_mm": 2.2,
            "week_mm": 3.0,
            "week_rainy_days": 4,
            "month_mm": 45.3,
            "month_rainy_days": 17,
            "month_name": "12/2026",
            "last_7_days": [
                {"date": "20.12", "mm": 0.0, "is_today": False},
                {"date": "21.12", "mm": 0.2, "is_today": False},
                {"date": "22.12", "mm": 0.0, "is_today": False},
                {"date": "23.12", "mm": 0.4, "is_today": False},
                {"date": "24.12", "mm": 0.2, "is_today": False},
                {"date": "25.12", "mm": 0.0, "is_today": False},
                {"date": "26.12", "mm": 2.2, "is_today": True},
            ],
        }
        now = TZ.localize(datetime(2026, 12, 27, 0, 20))
        mgm_fast_update._refresh_precip_stats(stats, now, 0.0)
        self.assertEqual(stats["today_mm"], 0.0)
        self.assertEqual(stats["last_7_days"][-1]["date"], "27.12")
        self.assertTrue(stats["last_7_days"][-1]["is_today"])
        self.assertEqual(stats["last_7_days"][-2]["date"], "26.12")
        self.assertFalse(stats["last_7_days"][-2]["is_today"])
        self.assertEqual(stats["week_mm"], 3.0)

    def test_archive_skips_existing_station_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = os.path.join(tmp, "yagis_arsivi.csv")
            with open(archive, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["Tarih", "Istasyon", "Gerceklesen_mm", "Tahmin_mm", "Fark_mm", "Basari_Yuzdesi", "Kaynak"])
                for loc in ["Emirdağ", "Bolvadin", "Bayat", "Kemerkaya", "Avdan (Kemerkaya)"]:
                    writer.writerow(["25.12.2026", loc, "0.0", "0.0", "0.0", "100", "MGM"])

            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with patch.object(daily_rain_logger, "ARCHIVE_FILE", "yagis_arsivi.csv"):
                    self.assertTrue(archive_has_date("25.12.2026"))
                    report = get_daily_precipitation_report(
                        target_day=TZ.localize(datetime(2026, 12, 25, 23, 10)),
                        use_live=False,
                    )
                    self.assertEqual(report, "")
                    with open(archive, encoding="utf-8") as f:
                        rows = list(csv.DictReader(f))
                    self.assertEqual(len(rows), 5)
            finally:
                os.chdir(cwd)


class LiveMgmFetchTests(unittest.TestCase):
    def test_live_station_fetch_returns_recent_observation(self):
        obs = fetch_station_instant_obs("Emirdağ")
        self.assertIsNotNone(obs)
        self.assertIsNotNone(obs.get("temp"))
        self.assertTrue(obs.get("obs_clock"))
        self.assertTrue(obs.get("obs_iso"))


if __name__ == "__main__":
    unittest.main()
