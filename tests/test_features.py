import csv
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import pandas as pd
import pytz

from analyzer import (
    MODEL_WEIGHTS,
    analyze_location,
    build_model_breakdown,
    compute_agri_outdoor,
    feels_like_temperature,
    format_celsius,
    round_celsius,
)
import main as weather_main
import notifier


TZ = pytz.timezone("Europe/Istanbul")


def _hours(n=48, start=None):
    start = start or datetime(2026, 12, 26, 0, 0)
    return [start + timedelta(hours=i) for i in range(n)]


def _hourly_frame(
    n=48,
    start=None,
    temp=8.0,
    precip=0.0,
    snow=0.0,
    rain=0.0,
    wind=6.0,
    wind_dir=320.0,
    humidity=60.0,
    dew_point=1.0,
    gust=10.0,
    hour_overrides=None,
):
    times = _hours(n, start=start)
    df = pd.DataFrame({
        "time": times,
        "temp": [temp] * n,
        "precip": [precip] * n,
        "rain": [rain] * n,
        "snow": [snow] * n,
        "wind": [wind] * n,
        "wind_dir": [wind_dir] * n,
        "humidity": [humidity] * n,
        "dew_point": [dew_point] * n,
        "gust": [gust] * n,
        "freezing_level": [2000.0] * n,
    })
    if hour_overrides:
        for idx, values in hour_overrides.items():
            for col, val in values.items():
                df.at[idx, col] = val
    return df


def _raw_models(n=48, start=None, precip_by_model=None, temp_by_model=None):
    times = _hours(n, start=start)
    df = pd.DataFrame({"time": times})
    precip_by_model = precip_by_model or {}
    temp_by_model = temp_by_model or {}
    for model in MODEL_WEIGHTS:
        df[f"precipitation_{model}"] = precip_by_model.get(model, 0.0)
        df[f"temperature_2m_{model}"] = temp_by_model.get(model, 4.0)
        df[f"rain_{model}"] = precip_by_model.get(model, 0.0)
        df[f"snowfall_{model}"] = 0.0
        df[f"wind_speed_10m_{model}"] = 6.0
        df[f"wind_direction_10m_{model}"] = 320.0
        df[f"surface_pressure_{model}"] = 900.0
        df[f"pressure_msl_{model}"] = 1018.0
        df[f"freezing_level_height_{model}"] = 2000.0
        df[f"relative_humidity_2m_{model}"] = 60.0
        df[f"dew_point_2m_{model}"] = 1.0
        df[f"wind_gusts_10m_{model}"] = 10.0
    return df


class FeelsLikeTests(unittest.TestCase):
    def test_cold_wind_chill_is_colder_than_air(self):
        feels = feels_like_temperature(-2.0, humidity=70.0, wind_kmh=20.0)
        self.assertIsNotNone(feels)
        self.assertLess(feels, -2.0)

    def test_mild_calm_equals_actual_temp(self):
        feels = feels_like_temperature(14.0, humidity=55.0, wind_kmh=3.0)
        self.assertEqual(feels, 14.0)

    def test_warm_humid_heat_index_or_steadman_differs(self):
        feels = feels_like_temperature(32.0, humidity=75.0, wind_kmh=6.0)
        self.assertIsNotNone(feels)
        self.assertGreater(feels, 32.0)

    def test_analyze_location_adds_feels_like_column(self):
        start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        raw = _raw_models(n=36, start=start, temp_by_model={m: -1.0 for m in MODEL_WEIGHTS})
        for model in MODEL_WEIGHTS:
            raw[f"wind_speed_10m_{model}"] = 18.0
        result = analyze_location(raw)
        self.assertIn("feels_like", result["hourly"].columns)
        self.assertTrue(result["hourly"]["feels_like"].notna().all())
        self.assertLess(float(result["hourly"]["feels_like"].iloc[0]), float(result["hourly"]["temp"].iloc[0]))


class AgriOutdoorTests(unittest.TestCase):
    def test_strong_frost_level_and_guidance(self):
        hourly = _hourly_frame(temp=1.0, wind=5.0, humidity=70.0, gust=8.0)
        hourly.loc[5, "temp"] = -5.2
        now = TZ.localize(datetime(2026, 12, 26, 0, 10))
        agri = compute_agri_outdoor(hourly, now=now)
        self.assertEqual(agri["frost"]["level"], "kuvvetli")
        self.assertEqual(agri["frost"]["min_temp"], -5.2)
        self.assertTrue(agri["frost"]["time_window"])
        self.assertIn("don", agri["frost"]["guidance"].lower())

    def test_no_frost_when_min_above_zero(self):
        hourly = _hourly_frame(temp=4.5)
        now = TZ.localize(datetime(2026, 12, 26, 8, 0))
        agri = compute_agri_outdoor(hourly, now=now)
        self.assertEqual(agri["frost"]["level"], "yok")

    def test_negative_zero_frost_guidance_uses_positive_zero(self):
        self.assertEqual(round_celsius(-0.01), 0.0)
        self.assertEqual(round_celsius(-0.0), 0.0)
        self.assertEqual(format_celsius(-0.01), "0.0")
        self.assertEqual(format_celsius(-0.0), "0.0")
        self.assertNotEqual(repr(round_celsius(-0.01)), "-0.0")

        hourly = _hourly_frame(temp=1.0, wind=5.0, humidity=70.0, gust=8.0)
        hourly.loc[5, "temp"] = -0.01
        now = TZ.localize(datetime(2026, 12, 26, 0, 10))
        agri = compute_agri_outdoor(hourly, now=now)
        self.assertEqual(agri["frost"]["min_temp"], 0.0)
        self.assertEqual(repr(agri["frost"]["min_temp"]), "0.0")
        self.assertIn("0.0°C", agri["frost"]["guidance"])
        self.assertNotIn("-0.0°C", agri["frost"]["guidance"])
        self.assertIn("Hafif don/kırağı riski var (0.0°C)", agri["frost"]["guidance"])

    def test_spray_window_detects_calm_daytime_hours(self):
        hourly = _hourly_frame(temp=12.0, precip=0.0, wind=8.0, gust=14.0, humidity=55.0)
        now = TZ.localize(datetime(2026, 12, 26, 6, 0))
        agri = compute_agri_outdoor(hourly, now=now)
        self.assertTrue(agri["spray"]["suitable"])
        self.assertTrue(agri["spray"]["windows"])
        self.assertIn("label", agri["spray"]["windows"][0])

    def test_spray_blocked_by_wind_and_rain(self):
        hourly = _hourly_frame(temp=11.0, precip=0.4, wind=22.0, gust=30.0, humidity=80.0)
        now = TZ.localize(datetime(2026, 12, 26, 7, 0))
        agri = compute_agri_outdoor(hourly, now=now)
        self.assertFalse(agri["spray"]["suitable"])
        self.assertEqual(agri["spray"]["windows"], [])
        reason = agri["spray"]["reason"].lower()
        self.assertTrue("yağış" in reason or "rüzgâr" in reason or "rüzgar" in reason)


class ModelBreakdownTests(unittest.TestCase):
    def test_breakdown_has_five_models_and_rainy_spread(self):
        raw = _raw_models(
            n=48,
            precip_by_model={
                "ecmwf_ifs025": 0.20,
                "ecmwf_aifs025": 0.10,
                "icon_seamless": 0.0,
                "meteofrance_arpege_europe": 0.05,
                "gfs_seamless": 0.30,
            },
            temp_by_model={
                "ecmwf_ifs025": 3.0,
                "ecmwf_aifs025": 3.5,
                "icon_seamless": 6.0,
                "meteofrance_arpege_europe": 4.2,
                "gfs_seamless": 5.1,
            },
        )
        days = build_model_breakdown(raw, max_days=5)
        self.assertGreaterEqual(len(days), 1)
        first = days[0]
        self.assertEqual(set(first["models"].keys()), set(MODEL_WEIGHTS.keys()))
        ifs = first["models"]["ecmwf_ifs025"]
        self.assertEqual(ifs["name"], "ECMWF IFS")
        self.assertIsNotNone(ifs["t_min"])
        self.assertIsNotNone(ifs["t_max"])
        self.assertGreater(ifs["precip_mm"], 0)
        self.assertTrue(ifs["rainy_hours"])
        self.assertIn("precip_spread", first["spread"])

    def test_all_null_model_series_are_exported_as_missing(self):
        raw = _raw_models(n=24)
        raw["temperature_2m_ecmwf_aifs025"] = None
        raw["precipitation_ecmwf_aifs025"] = None
        days = build_model_breakdown(raw, max_days=1)
        aifs = days[0]["models"]["ecmwf_aifs025"]
        self.assertIsNone(aifs["t_min"])
        self.assertIsNone(aifs["t_max"])
        self.assertIsNone(aifs["precip_mm"])

    def test_missing_raw_returns_empty_list(self):
        self.assertEqual(build_model_breakdown(None), [])
        self.assertEqual(build_model_breakdown(pd.DataFrame()), [])

    def test_export_adds_new_fields_and_keeps_legacy_keys(self):
        now = TZ.localize(datetime(2026, 12, 26, 10, 0))
        hourly = _hourly_frame(n=24, start=datetime(2026, 12, 26, 10, 0), temp=-1.5, wind=16.0)
        hourly["feels_like"] = [
            feels_like_temperature(t, h, w) for t, h, w in zip(hourly["temp"], hourly["humidity"], hourly["wind"])
        ]
        daily = [{
            "date": "26.12 (Cmt)",
            "icon": "⛅",
            "t_min": -2,
            "t_max": 4,
            "total_precip": 0.0,
            "total_snow": 0.0,
            "rain_window": None,
            "card_lines": ["Yağışsız"],
            "card_type": "DRY",
            "max_wind": 16,
            "max_gust": 22,
            "wind_dir_short": "KB",
            "min_freezing_m": 1400,
        }]
        raw = _raw_models(n=24, start=datetime(2026, 12, 26, 0, 0))
        all_results = {
            "Emirdağ": {
                "hourly": hourly,
                "daily": daily,
                "rainy_hours": [],
                "consensus_pct": 80,
                "raw": raw,
            }
        }
        archive = {
            "Emirdağ": {
                "monthly_totals": [{"month": "2026-12", "label": "Ara 2026", "total_mm": 12.4, "rainy_days": 6}],
                "top_rainy_days": [{"date": "2026-12-10", "mm": 8.2}],
                "recent_days": [{"date": "2026-12-25", "mm": 0.0}],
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
                    weather_main.export_pwa_weather_json(
                        now, all_results, {"Emirdağ": {"temp": -1.0, "humidity": 80, "wind_kmh": 14}},
                        "özet", {"Emirdağ": {"today_mm": 0.0}}, precip_archive=archive
                    )
            finally:
                os.chdir(cwd)
            with open(os.path.join(docs, "weather_data.json"), encoding="utf-8") as f:
                payload = json.load(f)

        loc = payload["locations"]["Emirdağ"]
        self.assertIn("hourly_48h", loc)
        self.assertIn("feels_like", loc["hourly_48h"][0])
        self.assertIn("agri_outdoor", loc)
        self.assertIn("frost", loc["agri_outdoor"])
        self.assertIn("spray", loc["agri_outdoor"])
        self.assertIn("model_breakdown", loc)
        self.assertIn("precip_archive", loc)
        self.assertEqual(loc["precip_archive"]["monthly_totals"][0]["month"], "2026-12")
        self.assertIn("daily", loc)
        self.assertIn("alerts", loc)
        self.assertIn("station_coords", payload)
        self.assertEqual(payload["station_coords"]["Kemerkaya"]["lat"], 38.8898)
        self.assertEqual(payload["station_coords"]["Avdan (Kemerkaya)"]["lat"], 38.8612)
        self.assertGreater(
            payload["station_coords"]["Kemerkaya"]["lat"],
            payload["station_coords"]["Avdan (Kemerkaya)"]["lat"],
        )
        self.assertEqual(loc["lat"], 39.0197)
        self.assertEqual(loc["lon"], 31.1500)


class PrecipArchiveTests(unittest.TestCase):
    def test_missing_file_returns_empty_station_blocks(self):
        archive = weather_main.build_precip_archive(path="/tmp/does-not-exist-yagis.csv")
        self.assertIn("Emirdağ", archive)
        self.assertEqual(archive["Emirdağ"]["monthly_totals"], [])
        self.assertEqual(archive["Bayat"]["top_rainy_days"], [])

    def test_empty_file_is_handled(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "yagis_arsivi.csv")
            open(path, "w", encoding="utf-8").close()
            archive = weather_main.build_precip_archive(path=path)
            self.assertEqual(archive["Bolvadin"]["recent_days"], [])

    def test_monthly_totals_top_days_and_dedup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "yagis_arsivi.csv")
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["Tarih", "Istasyon", "Gerceklesen_mm", "Tahmin_mm", "Fark_mm", "Basari_Yuzdesi", "Kaynak"])
                writer.writerow(["10.12.2026", "Emirdağ", "1.0", "", "", "", "MGM"])
                writer.writerow(["10.12.2026", "Emirdağ", "8.2", "", "", "", "MGM"])  # duplicate, keep last
                writer.writerow(["11.12.2026", "Emirdağ", "3.4", "", "", "", "MGM"])
                writer.writerow(["12.12.2026", "Emirdağ", "0.0", "", "", "", "MGM"])
                writer.writerow(["05.11.2026", "Emirdağ", "6.0", "", "", "", "MGM"])
                writer.writerow(["10.12.2026", "Bayat", "2.2", "", "", "", "MGM"])
            now = TZ.localize(datetime(2026, 12, 26, 12, 0))
            archive = weather_main.build_precip_archive(path=path, now=now)

        emir = archive["Emirdağ"]
        months = {item["month"]: item for item in emir["monthly_totals"]}
        self.assertIn("2026-12", months)
        self.assertEqual(months["2026-12"]["label"], "Ara 2026")
        self.assertEqual(months["2026-12"]["total_mm"], 11.6)
        self.assertEqual(months["2026-12"]["rainy_days"], 2)
        self.assertEqual(emir["top_rainy_days"][0]["mm"], 8.2)
        self.assertEqual(emir["top_rainy_days"][0]["date"], "2026-12-10")
        dates = [d["date"] for d in emir["recent_days"]]
        self.assertEqual(dates, sorted(dates))
        self.assertLessEqual(len(emir["recent_days"]), 30)
        self.assertEqual(archive["Bayat"]["top_rainy_days"][0]["mm"], 2.2)


class NotifierTuningTests(unittest.TestCase):
    def _results(self, wind=10.0, gust=12.0, precip=0.0, snow=0.0, rain=0.0, temp=4.0):
        hourly = _hourly_frame(
            n=16,
            start=datetime(2026, 12, 26, 2, 0),
            temp=temp,
            precip=precip,
            snow=snow,
            rain=rain,
            wind=wind,
            gust=gust,
        )
        return {
            "Emirdağ": {"hourly": hourly},
            "Bolvadin": {"hourly": hourly.copy()},
        }

    def test_gust_threshold_triggers_without_strong_sustained_wind(self):
        now = TZ.localize(datetime(2026, 12, 26, 14, 0))
        results = self._results(wind=18.0, gust=54.0)
        hits, peak = notifier.collect_wind_alert_hits(results, now)
        self.assertTrue(hits)
        self.assertGreaterEqual(peak, 54.0)
        self.assertTrue(any("hamle" in line for line in hits))

    def test_quiet_hours_window(self):
        self.assertTrue(notifier.is_quiet_hours(TZ.localize(datetime(2026, 12, 26, 1, 0))))
        self.assertTrue(notifier.is_quiet_hours(TZ.localize(datetime(2026, 12, 26, 6, 29))))
        self.assertFalse(notifier.is_quiet_hours(TZ.localize(datetime(2026, 12, 26, 6, 30))))
        self.assertFalse(notifier.is_quiet_hours(TZ.localize(datetime(2026, 12, 26, 0, 50))))

    def test_quiet_hours_suppress_light_rain_but_allow_snow(self):
        quiet_now = TZ.localize(datetime(2026, 12, 26, 3, 10))
        sent = []

        def fake_send(title, message, priority="default", tags=""):
            sent.append(title)
            return True

        light = self._results(precip=0.6, rain=0.6, temp=3.0)
        snow = self._results(precip=0.8, snow=0.6, rain=0.0, temp=-1.0)

        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with patch.dict(os.environ, {"NTFY_TOPIC": "afyon-test"}), \
                     patch.object(notifier, "send_ntfy_push", fake_send):
                    notifier.check_and_send_forecast_alerts(light, {}, quiet_now)
                    self.assertEqual(sent, [])
                    notifier.check_and_send_forecast_alerts(snow, {}, quiet_now)
                    self.assertTrue(any("Kar" in title for title in sent))
            finally:
                os.chdir(cwd)

    def test_quiet_hours_allow_severe_gusts_and_heavy_live_rain(self):
        quiet_now = TZ.localize(datetime(2026, 12, 26, 2, 40))
        sent = []

        def fake_send(title, message, priority="default", tags=""):
            sent.append((title, message))
            return True

        storm = self._results(wind=28.0, gust=70.0, temp=2.0)
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with patch.dict(os.environ, {"NTFY_TOPIC": "afyon-test"}), \
                     patch.object(notifier, "send_ntfy_push", fake_send):
                    notifier.check_and_send_forecast_alerts(storm, {}, quiet_now)
                    self.assertTrue(any("Rüzgar" in title or "Rüzgar" in title for title, _ in sent))
                    sent.clear()
                    notifier.check_and_send_live_rain_alert(
                        {"Emirdağ": {"precip": 1.2, "temp": 3.0, "obs_clock": "02:40"}},
                        quiet_now,
                    )
                    self.assertEqual(sent, [])
                    notifier.check_and_send_live_rain_alert(
                        {"Emirdağ": {"precip": 5.4, "temp": 3.0, "obs_clock": "02:40"}},
                        quiet_now,
                    )
                    self.assertTrue(sent)
            finally:
                os.chdir(cwd)

    def test_daytime_moderate_wind_still_sends(self):
        day_now = TZ.localize(datetime(2026, 12, 26, 14, 0))
        sent = []

        def fake_send(title, message, priority="default", tags=""):
            sent.append(title)
            return True

        windy = self._results(wind=34.0, gust=40.0)
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with patch.dict(os.environ, {"NTFY_TOPIC": "afyon-test"}), \
                     patch.object(notifier, "send_ntfy_push", fake_send):
                    notifier.check_and_send_forecast_alerts(windy, {}, day_now)
                    self.assertTrue(any("Rüzgar" in title for title in sent))
            finally:
                os.chdir(cwd)


if __name__ == "__main__":
    unittest.main()
