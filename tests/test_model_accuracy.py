import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import pandas as pd
import pytz

from analyzer import MODEL_WEIGHTS
from model_accuracy import (
    MIN_PRECIP_DAYS,
    MIN_TEMP_SAMPLES,
    MODELS,
    build_model_scorecard,
    compute_model_metrics,
    load_accuracy_log,
    log_hourly_verification,
    prune_accuracy_log,
    save_accuracy_log,
    save_morning_model_precip_snapshot,
    score_completed_daily_precip,
)
from scraper_models import MODELS as SCRAPER_MODELS
import main as weather_main


TZ = pytz.timezone("Europe/Istanbul")
STATIONS = ("Emirdağ", "Bolvadin", "Bayat", "Kemerkaya")


def _raw_frame(now, hours=24, temps=None, winds=None, precips=None):
    start = now.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    times = [start + timedelta(hours=i) for i in range(hours)]
    df = pd.DataFrame({"time": times})
    temps = temps or {}
    winds = winds or {}
    precips = precips or {}
    for model in MODELS:
        df[f"temperature_2m_{model}"] = temps.get(model, 5.0)
        df[f"wind_speed_10m_{model}"] = winds.get(model, 8.0)
        df[f"precipitation_{model}"] = precips.get(model, 0.0)
    return df


def _all_results(now, **kwargs):
    results = {}
    for station in list(STATIONS) + ["Avdan (Kemerkaya)"]:
        results[station] = {"raw": _raw_frame(now, **kwargs), "hourly": pd.DataFrame(), "daily": []}
    return results


def _live_map(now, temp=6.0, wind=10.0, stale=False, missing=False):
    live = {}
    obs_dt = now - timedelta(hours=3) if stale else now - timedelta(minutes=8)
    for station in STATIONS:
        if missing:
            live[station] = {"temp": None, "wind_kmh": None, "obs_iso": obs_dt.isoformat()}
        else:
            live[station] = {
                "temp": temp,
                "wind_kmh": wind if station != "Kemerkaya" else None,
                "obs_iso": obs_dt.isoformat(),
                "obs_date": obs_dt.strftime("%d.%m.%Y"),
            }
    return live


class HourlyLoggingTests(unittest.TestCase):
    def test_logs_each_model_and_deduplicates_same_hour(self):
        now = TZ.localize(datetime(2026, 12, 26, 14, 20))
        results = _all_results(
            now,
            temps={
                "ecmwf_ifs025": 5.0,
                "ecmwf_aifs025": 5.4,
                "icon_seamless": 6.2,
                "meteofrance_arpege_europe": 4.8,
                "gfs_seamless": 7.1,
            },
            winds={"ecmwf_ifs025": 9.0},
        )
        live = _live_map(now, temp=6.0, wind=12.0)

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "model_accuracy_log.json")
            added = log_hourly_verification(results, live, now=now, path=path)
            self.assertEqual(added, 4)
            added_again = log_hourly_verification(results, live, now=now, path=path)
            self.assertEqual(added_again, 0)

            log = load_accuracy_log(path)
            self.assertEqual(len(log["hourly"]), 4)
            sample = next(s for s in log["hourly"] if s["station"] == "Emirdağ")
            self.assertEqual(sample["hour_key"], "2026-12-26T14")
            self.assertEqual(sample["obs_temp"], 6.0)
            self.assertEqual(sample["obs_wind"], 12.0)
            self.assertEqual(set(sample["models"].keys()), set(SCRAPER_MODELS))
            self.assertEqual(sample["models"]["ecmwf_ifs025"]["temp"], 5.0)

            kemer = next(s for s in log["hourly"] if s["station"] == "Kemerkaya")
            self.assertIsNone(kemer["obs_wind"])

    def test_skips_stale_and_missing_observations(self):
        now = TZ.localize(datetime(2026, 12, 26, 14, 20))
        results = _all_results(now)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "model_accuracy_log.json")
            self.assertEqual(log_hourly_verification(results, _live_map(now, stale=True), now=now, path=path), 0)
            self.assertEqual(log_hourly_verification(results, _live_map(now, missing=True), now=now, path=path), 0)
            self.assertEqual(load_accuracy_log(path)["hourly"], [])


class DailyPrecipScoringTests(unittest.TestCase):
    def test_morning_snapshot_is_kept_and_scored_at_end_of_day(self):
        morning = TZ.localize(datetime(2026, 12, 25, 7, 10))
        evening = TZ.localize(datetime(2026, 12, 25, 21, 10))
        next_day = TZ.localize(datetime(2026, 12, 26, 8, 5))

        morning_results = _all_results(
            morning,
            precips={
                "ecmwf_ifs025": 0.10,  # 2.4 mm / 24h
                "ecmwf_aifs025": 0.05,
                "icon_seamless": 0.00,
                "meteofrance_arpege_europe": 0.20,
                "gfs_seamless": 0.01,
            },
        )
        evening_results = _all_results(evening, precips={m: 0.50 for m in MODELS})

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "model_accuracy_log.json")
            archive = os.path.join(tmp, "yagis_arsivi.csv")
            peaks = os.path.join(tmp, "daily_mgm_peak.json")

            self.assertTrue(save_morning_model_precip_snapshot("2026-12-25", morning_results, now=morning, path=path))
            self.assertFalse(save_morning_model_precip_snapshot("2026-12-25", evening_results, now=evening, path=path))

            log = load_accuracy_log(path)
            snap = log["daily_forecasts"]["2026-12-25"]["Emirdağ"]
            self.assertAlmostEqual(snap["ecmwf_ifs025"], 2.4, places=2)
            self.assertAlmostEqual(snap["icon_seamless"], 0.0, places=2)

            with open(archive, "w", encoding="utf-8") as f:
                f.write("Tarih,Istasyon,Gerceklesen_mm,Tahmin_mm,Fark_mm,Basari_Yuzdesi,Kaynak\n")
                f.write("25.12.2026,Emirdağ,2.0,,,,MGM\n")
                f.write("25.12.2026,Bolvadin,0.0,,,,MGM\n")
                f.write("25.12.2026,Bayat,0.1,,,,MGM\n")
                f.write("25.12.2026,Kemerkaya,1.4,,,,MGM\n")
                f.write("25.12.2026,Avdan (Kemerkaya),1.8,,,,Radar/Grid\n")
            with open(peaks, "w", encoding="utf-8") as f:
                json.dump({"2026-12-25": {"Emirdağ": 2.0}}, f)

            added = score_completed_daily_precip(
                now=next_day, path=path, archive_file=archive, peak_file=peaks
            )
            self.assertEqual(added, 4)
            added_again = score_completed_daily_precip(
                now=next_day, path=path, archive_file=archive, peak_file=peaks
            )
            self.assertEqual(added_again, 0)

            metrics, _ready = compute_model_metrics(load_accuracy_log(path), now=next_day, window_days=30)
            ifs = metrics["ecmwf_ifs025"]
            icon = metrics["icon_seamless"]
            self.assertEqual(ifs["precip_n"], 4)
            self.assertIsNotNone(ifs["precip_mae"])
            self.assertIsNotNone(ifs["precip_bias"])
            self.assertIsNotNone(ifs["rain_hit_rate"])
            # ICON predicted 0.0 every station: misses Emirdağ (2.0) and Kemerkaya (1.4), hits Bolvadin/Bayat dry-ish.
            self.assertEqual(icon["precip_n"], 4)
            self.assertLess(icon["rain_hit_rate"], 100.0)

            scored = load_accuracy_log(path)["daily_scores"]
            emir = next(r for r in scored if r["station"] == "Emirdağ")
            self.assertEqual(emir["actual_mm"], 2.0)
            self.assertAlmostEqual(emir["models"]["ecmwf_ifs025"]["pred_mm"], 2.4, places=2)


class RetentionAndPersistenceTests(unittest.TestCase):
    def test_rolling_window_prunes_old_samples_and_writes_atomically(self):
        now = TZ.localize(datetime(2026, 12, 26, 12, 0))
        log = {
            "version": 1,
            "retention_days": 90,
            "hourly": [
                {"station": "Emirdağ", "hour_key": "2026-09-01T10", "obs_temp": 10.0, "models": {}},
                {"station": "Emirdağ", "hour_key": "2026-12-20T10", "obs_temp": 4.0, "models": {}},
                {"station": "Emirdağ", "hour_key": "2026-12-20T10", "obs_temp": 4.1, "models": {}},
            ],
            "daily_forecasts": {
                "2026-08-01": {"Emirdağ": {"ecmwf_ifs025": 1.0}},
                "2026-12-20": {"Emirdağ": {"ecmwf_ifs025": 0.2}},
            },
            "daily_scores": [
                {"date": "2026-08-02", "station": "Emirdağ", "actual_mm": 0.0, "models": {}},
                {"date": "2026-12-20", "station": "Bayat", "actual_mm": 0.4, "models": {}},
            ],
        }
        prune_accuracy_log(log, now=now)
        self.assertEqual(len(log["hourly"]), 1)
        self.assertEqual(log["hourly"][0]["hour_key"], "2026-12-20T10")
        self.assertEqual(list(log["daily_forecasts"].keys()), ["2026-12-20"])
        self.assertEqual(len(log["daily_scores"]), 1)

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "nested", "model_accuracy_log.json")
            save_accuracy_log(log, path)
            loaded = load_accuracy_log(path)
            self.assertEqual(loaded["hourly"][0]["station"], "Emirdağ")
            leftovers = [name for name in os.listdir(os.path.dirname(path)) if name.startswith(".tmp-")]
            self.assertEqual(leftovers, [])


class SuggestedWeightTests(unittest.TestCase):
    def _seed_hourly(self, path, now, n, model_errors):
        log = load_accuracy_log(path)
        for i in range(n):
            hour = now - timedelta(hours=i + 1)
            for station in STATIONS:
                models = {}
                for model, err in model_errors.items():
                    models[model] = {"temp": 5.0 + err, "wind": 10.0 + err}
                log["hourly"].append({
                    "station": station,
                    "hour_key": hour.strftime("%Y-%m-%dT%H"),
                    "obs_temp": 5.0,
                    "obs_wind": 10.0,
                    "models": models,
                })
        save_accuracy_log(log, path)

    def test_weights_are_null_below_threshold(self):
        now = TZ.localize(datetime(2026, 12, 26, 18, 0))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "model_accuracy_log.json")
            self._seed_hourly(path, now, n=3, model_errors={m: 0.4 for m in MODELS})
            card = build_model_scorecard(now=now, path=path)
            self.assertFalse(card["ready_for_weighting"])
            self.assertEqual(card["status"], "Veri birikiyor")
            for item in card["overall"]["models"]:
                self.assertIsNone(item["suggested_weight_pct"])
                self.assertEqual(item["status"], "Veri birikiyor")
                self.assertLess(item["temp_n"], MIN_TEMP_SAMPLES)

    def test_weights_normalize_to_100_when_ready(self):
        now = TZ.localize(datetime(2026, 12, 26, 18, 0))
        errors = {
            "ecmwf_ifs025": 0.3,
            "ecmwf_aifs025": 0.6,
            "icon_seamless": 0.9,
            "meteofrance_arpege_europe": 1.2,
            "gfs_seamless": 1.8,
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "model_accuracy_log.json")
            # 6 hours * 4 stations = 24 samples, meets MIN_TEMP_SAMPLES.
            self._seed_hourly(path, now, n=6, model_errors=errors)
            card = build_model_scorecard(now=now, path=path)
            self.assertTrue(card["ready_for_weighting"])
            weights = [item["suggested_weight_pct"] for item in card["overall"]["models"]]
            self.assertTrue(all(w is not None for w in weights))
            self.assertAlmostEqual(sum(weights), 100.0, places=1)
            ranked = card["overall"]["models"]
            self.assertEqual(ranked[0]["id"], "ecmwf_ifs025")
            self.assertGreater(ranked[0]["suggested_weight_pct"], ranked[-1]["suggested_weight_pct"])
            self.assertGreaterEqual(ranked[0]["temp_n"], MIN_TEMP_SAMPLES)

    def test_live_forecast_weights_are_unchanged(self):
        self.assertEqual(MODEL_WEIGHTS["ecmwf_ifs025"], 0.30)
        self.assertEqual(MODEL_WEIGHTS["ecmwf_aifs025"], 0.25)
        self.assertEqual(MODEL_WEIGHTS["icon_seamless"], 0.20)
        self.assertEqual(MODEL_WEIGHTS["meteofrance_arpege_europe"], 0.15)
        self.assertEqual(MODEL_WEIGHTS["gfs_seamless"], 0.10)
        self.assertEqual(MIN_PRECIP_DAYS, 5)


class ScorecardExportTests(unittest.TestCase):
    def test_export_keeps_legacy_fields_and_adds_model_scorecard(self):
        now = TZ.localize(datetime(2026, 12, 26, 16, 40))
        hourly = pd.DataFrame({
            "time": [now.replace(tzinfo=None, minute=0, second=0, microsecond=0)],
            "temp": [4.5],
            "precip": [0.0],
            "snow": [0.0],
            "rain": [0.0],
            "wind": [6.0],
            "wind_dir": [320.0],
            "freezing_level": [2000.0],
        })
        daily = [{
            "date": "26.12 (Cmt)",
            "icon": "⛅",
            "t_min": 1,
            "t_max": 7,
            "total_precip": 0.2,
            "total_snow": 0.0,
            "rain_window": None,
            "card_lines": ["Yağışsız"],
            "card_type": "DRY",
            "max_wind": 8,
            "max_gust": 12,
            "wind_dir_short": "KB",
            "min_freezing_m": 1900,
        }]
        all_results = {}
        for loc in list(STATIONS) + ["Avdan (Kemerkaya)"]:
            all_results[loc] = {
                "hourly": hourly.copy(),
                "daily": [dict(daily[0])],
                "rainy_hours": [],
                "consensus_pct": 80,
                "raw": _raw_frame(now),
            }

        scorecard = {
            "updated_at": "26.12.2026 16:40",
            "window_days": 30,
            "ready_for_weighting": False,
            "models": [{"id": m, "label": m} for m in MODELS],
            "overall": {"ready_for_weighting": False, "models": []},
            "by_station": {s: {"ready_for_weighting": False, "models": []} for s in STATIONS},
        }

        with tempfile.TemporaryDirectory() as tmp:
            docs = os.path.join(tmp, "docs")
            os.makedirs(docs)
            out_path = os.path.join(docs, "weather_data.json")
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with patch.object(weather_main, "WEB_DATA_FILE", "docs/weather_data.json"), \
                     patch.object(weather_main, "generate_synoptic_report", lambda *a, **k: {"summary": "ok", "badges": [], "items": []}), \
                     patch.object(weather_main, "generate_synoptic_commentary", lambda *a, **k: "özet"):
                    weather_main.export_pwa_weather_json(
                        now,
                        all_results,
                        {"Emirdağ": {"temp": 5.1, "precip": 0.0}},
                        "özet",
                        {"Emirdağ": {"today_mm": 0.0}},
                        model_scorecard=scorecard,
                    )
            finally:
                os.chdir(cwd)

            with open(out_path, encoding="utf-8") as f:
                payload = json.load(f)

        self.assertIn("updated_at", payload)
        self.assertIn("live_mgm", payload)
        self.assertIn("locations", payload)
        self.assertIn("Emirdağ", payload["locations"])
        self.assertIn("hourly_48h", payload["locations"]["Emirdağ"])
        self.assertEqual(payload["model_scorecard"]["window_days"], 30)
        self.assertIn("overall", payload["model_scorecard"])
        self.assertIn("by_station", payload["model_scorecard"])
        self.assertFalse(payload["model_scorecard"]["ready_for_weighting"])

    def test_export_without_scorecard_stays_backward_compatible(self):
        now = TZ.localize(datetime(2026, 12, 26, 16, 40))
        hourly = pd.DataFrame({
            "time": [now.replace(tzinfo=None, minute=0, second=0, microsecond=0)],
            "temp": [4.5],
            "precip": [0.0],
            "snow": [0.0],
            "rain": [0.0],
            "wind": [6.0],
            "wind_dir": [320.0],
            "freezing_level": [2000.0],
        })
        daily = [{
            "date": "26.12 (Cmt)",
            "icon": "⛅",
            "t_min": 1,
            "t_max": 7,
            "total_precip": 0.0,
            "total_snow": 0.0,
            "rain_window": None,
            "card_lines": ["Yağışsız"],
            "card_type": "DRY",
            "max_wind": 8,
            "max_gust": None,
            "wind_dir_short": "KB",
            "min_freezing_m": 1900,
        }]
        all_results = {
            "Emirdağ": {
                "hourly": hourly,
                "daily": daily,
                "rainy_hours": [],
                "consensus_pct": 77,
                "raw": hourly,
            }
        }
        with tempfile.TemporaryDirectory() as tmp:
            docs = os.path.join(tmp, "docs")
            os.makedirs(docs)
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with patch.object(weather_main, "WEB_DATA_FILE", "docs/weather_data.json"), \
                     patch.object(weather_main, "generate_synoptic_report", lambda *a, **k: {"summary": "ok", "badges": [], "items": []}), \
                     patch.object(weather_main, "generate_synoptic_commentary", lambda *a, **k: "özet"):
                    weather_main.export_pwa_weather_json(now, all_results, {}, "özet", {})
            finally:
                os.chdir(cwd)
            with open(os.path.join(docs, "weather_data.json"), encoding="utf-8") as f:
                payload = json.load(f)
        self.assertNotIn("model_scorecard", payload)
        self.assertIn("locations", payload)


if __name__ == "__main__":
    unittest.main()
