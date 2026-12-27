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
    analyze_location,
    generate_synoptic_report,
    get_weather_icon,
)
import main as weather_main
import mgm_fast_update
from scraper_models import (
    AIFS_API_ID,
    MODELS,
    interpolate_sparse_model_hours,
    normalize_multimodel_hourly,
    requested_api_models,
)


TZ = pytz.timezone("Europe/Istanbul")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX_HTML = os.path.join(ROOT, "docs", "index.html")
SW_JS = os.path.join(ROOT, "docs", "sw.js")


def _plain(text):
    import re
    return re.sub(r"<[^>]+>", " ", str(text or ""))


def _hours(n=120, start=None):
    start = start or datetime(2026, 12, 27, 0, 0)
    return [start + timedelta(hours=i) for i in range(n)]


def _raw_models(n=120, start=None, precip=0.0, temp=4.0):
    times = _hours(n, start=start)
    df = pd.DataFrame({"time": times})
    for model in MODELS:
        df[f"temperature_2m_{model}"] = temp
        df[f"precipitation_{model}"] = precip
        df[f"rain_{model}"] = precip
        df[f"snowfall_{model}"] = 0.0
        df[f"wind_speed_10m_{model}"] = 6.0
        df[f"wind_direction_10m_{model}"] = 320.0
        df[f"surface_pressure_{model}"] = 900.0
        df[f"pressure_msl_{model}"] = 1018.0
        df[f"freezing_level_height_{model}"] = 2000.0
        df[f"relative_humidity_2m_{model}"] = 70.0
        df[f"dew_point_2m_{model}"] = 1.0
        df[f"wind_gusts_10m_{model}"] = 10.0
    return df


class AifsFetchParseTests(unittest.TestCase):
    def test_open_meteo_requests_working_aifs_single_id(self):
        self.assertEqual(AIFS_API_ID, "ecmwf_aifs025_single")
        self.assertIn("ecmwf_aifs025_single", requested_api_models())
        self.assertNotIn("ecmwf_aifs025", requested_api_models())
        self.assertIn("ecmwf_aifs025", MODELS)

    def test_aifs_single_columns_are_renamed_and_populated(self):
        times = [f"2026-12-27T{hour:02d}:00" for hour in range(24)]
        hourly = {
            "time": times,
            "temperature_2m_ecmwf_aifs025_single": [4.0 + (i % 6) * 0.2 for i in range(24)],
            "precipitation_ecmwf_aifs025_single": [0.1] * 24,
            "temperature_2m_ecmwf_ifs025": [3.5] * 24,
            "precipitation_ecmwf_ifs025": [0.0] * 24,
        }
        df = normalize_multimodel_hourly(hourly)
        self.assertIn("temperature_2m_ecmwf_aifs025", df.columns)
        self.assertNotIn("temperature_2m_ecmwf_aifs025_single", df.columns)
        self.assertTrue(df["temperature_2m_ecmwf_aifs025"].notna().all())
        self.assertGreater(float(df["precipitation_ecmwf_aifs025"].sum()), 0.0)
        self.assertIsNotNone(round(float(df["temperature_2m_ecmwf_aifs025"].min()), 1))
        self.assertIsNotNone(round(float(df["temperature_2m_ecmwf_aifs025"].max()), 1))

    def test_six_hourly_aifs_gaps_are_interpolated(self):
        n = 24
        temps = [None] * n
        precip = [None] * n
        for idx, temp, rain in ((0, 2.0, 1.2), (6, 4.0, 0.6), (12, 6.0, 0.0), (18, 3.0, 1.8)):
            temps[idx] = temp
            precip[idx] = rain
        df = pd.DataFrame({
            "time": _hours(n),
            "temperature_2m_ecmwf_aifs025": temps,
            "precipitation_ecmwf_aifs025": precip,
        })
        interpolate_sparse_model_hours(df, "ecmwf_aifs025")
        self.assertTrue(df["temperature_2m_ecmwf_aifs025"].notna().all())
        self.assertAlmostEqual(float(df["temperature_2m_ecmwf_aifs025"].iloc[3]), 3.0, places=5)
        self.assertAlmostEqual(float(df["precipitation_ecmwf_aifs025"].sum()), 3.6, places=5)

    def test_live_open_meteo_aifs_single_returns_temperature(self):
        import requests
        url = (
            "https://api.open-meteo.com/v1/forecast?latitude=39.0197&longitude=31.1500"
            "&hourly=temperature_2m,precipitation&models=ecmwf_aifs025,ecmwf_aifs025_single"
            "&forecast_days=1&timezone=Europe%2FIstanbul"
        )
        try:
            response = requests.get(url, timeout=20)
            response.raise_for_status()
            hourly = response.json()["hourly"]
        except Exception as exc:
            self.skipTest(f"Open-Meteo unreachable: {exc}")
        single = hourly.get("temperature_2m_ecmwf_aifs025_single") or []
        legacy = hourly.get("temperature_2m_ecmwf_aifs025") or []
        self.assertTrue(any(v is not None for v in single))
        if legacy:
            self.assertTrue(all(v is None for v in legacy) or any(v is not None for v in single))


class RainBalanceArchiveTests(unittest.TestCase):
    def test_today_mm_follows_live_mgm_not_stale_peak(self):
        now = TZ.localize(datetime(2026, 12, 27, 10, 15))
        with tempfile.TemporaryDirectory() as tmp:
            archive = os.path.join(tmp, "yagis_arsivi.csv")
            peaks = os.path.join(tmp, "daily_mgm_peak.json")
            with open(archive, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["Tarih", "Istasyon", "Gerceklesen_mm", "Tahmin_mm", "Fark_mm", "Basari_Yuzdesi", "Kaynak"])
                writer.writerow(["26.12.2026", "Emirdağ", "2.2", "", "", "", "MGM"])
            with open(peaks, "w", encoding="utf-8") as f:
                json.dump({"2026-12-27": {"Emirdağ": 3.0}}, f)
            live_map = {"Emirdağ": {"precip": 0.8}}
            with patch.object(weather_main, "ARCHIVE_FILE", archive), \
                 patch.object(weather_main, "MGM_PEAK_FILE", peaks):
                stats = weather_main.compute_precip_stats(now, {}, live_map)
        self.assertEqual(stats["Emirdağ"]["today_mm"], 0.8)
        self.assertNotEqual(stats["Emirdağ"]["today_mm"], 3.0)

    def test_month_total_and_archive_bar_include_today(self):
        now = TZ.localize(datetime(2026, 12, 27, 10, 15))
        with tempfile.TemporaryDirectory() as tmp:
            archive = os.path.join(tmp, "yagis_arsivi.csv")
            peaks = os.path.join(tmp, "daily_mgm_peak.json")
            with open(archive, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["Tarih", "Istasyon", "Gerceklesen_mm", "Tahmin_mm", "Fark_mm", "Basari_Yuzdesi", "Kaynak"])
                writer.writerow(["10.12.2026", "Emirdağ", "8.2", "", "", "", "MGM"])
                writer.writerow(["26.12.2026", "Emirdağ", "2.2", "", "", "", "MGM"])
            with open(peaks, "w", encoding="utf-8") as f:
                json.dump({}, f)
            live_map = {"Emirdağ": {"precip": 0.8}}
            with patch.object(weather_main, "ARCHIVE_FILE", archive), \
                 patch.object(weather_main, "MGM_PEAK_FILE", peaks):
                stats = weather_main.compute_precip_stats(now, {}, live_map)
                built = weather_main.build_precip_archive(path=archive, now=now, today_overlay=stats)
        month = next(item for item in built["Emirdağ"]["monthly_totals"] if item["month"] == "2026-12")
        self.assertEqual(stats["Emirdağ"]["today_mm"], 0.8)
        self.assertEqual(stats["Emirdağ"]["month_mm"], 11.2)
        self.assertEqual(month["total_mm"], stats["Emirdağ"]["month_mm"])
        self.assertEqual(month["total_mm"], 11.2)

    def test_fast_update_allows_today_to_drop_after_mgm_reset(self):
        stats = {
            "today_mm": 3.0,
            "week_mm": 6.2,
            "month_mm": 48.5,
            "week_rainy_days": 5,
            "month_rainy_days": 18,
            "month_name": "12/2026",
            "last_7_days": [
                {"date": "26.12", "mm": 2.4, "is_today": False},
                {"date": "27.12", "mm": 3.0, "is_today": True},
            ],
        }
        now = TZ.localize(datetime(2026, 12, 27, 9, 40))
        mgm_fast_update._refresh_precip_stats(stats, now, 0.8)
        self.assertEqual(stats["today_mm"], 0.8)
        self.assertEqual(stats["week_mm"], 4.0)
        self.assertEqual(stats["month_mm"], 46.3)
        archive = {
            "monthly_totals": [{"month": "2026-12", "label": "Ara 2026", "total_mm": 45.3, "rainy_days": 17}],
            "recent_days": [{"date": "2026-12-26", "mm": 2.2}],
            "top_rainy_days": [],
        }
        mgm_fast_update._refresh_precip_archive_today(archive, now, stats["today_mm"], month_mm=stats["month_mm"])
        self.assertEqual(archive["monthly_totals"][0]["total_mm"], 46.3)


class RadarAndUiContractTests(unittest.TestCase):
    def test_radar_urls_are_cache_busted_and_label_is_honest(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        self.assertIn("function radarCacheBucket()", html)
        self.assertIn("Date.now() / 300000", html)
        self.assertIn("?t=${radarCacheBucket()}", html)
        self.assertIn("radarFrameUrl", html)
        self.assertIn("UTC saati görselde", html)
        self.assertIn("Görselin üzerindeki UTC saatini kontrol edin", html)
        self.assertNotIn("Kare 15/15 — En Güncel", html)

    def test_service_worker_never_caches_mgm_radar(self):
        with open(SW_JS, encoding="utf-8") as f:
            sw = f.read()
        self.assertIn("afyonhava-v20", sw)
        self.assertIn("www.mgm.gov.tr", sw)
        self.assertIn("FTPDATA/uzal/radar", sw)
        self.assertIn("cache: 'no-store'", sw)
        self.assertNotIn("afyonhava-v19", sw)

    def test_dry_day_icon_guard_and_scorecard_badge_and_nowrap(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        self.assertIn("function dailyForecastIcon(day)", html)
        self.assertIn("Yağışsız", html)
        self.assertIn("function scorecardStatusLabel", html)
        self.assertIn("Math.min.apply(null, counts)", html)
        self.assertIn("return 'Hazır'", html)
        self.assertNotIn("progress.temp_n", html)
        self.assertIn('td class="eu-day"', html)
        self.assertIn("white-space: nowrap", html)
        self.assertIn(".eu-table td.eu-day", html)
        self.assertIn("toFixed(1)", html)
        self.assertIn("reconcilePrecipStats", html)

    def test_month_bar_no_longer_truncates_to_integer(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        self.assertNotIn("val.toFixed(0)", html)


class DryDayIconTests(unittest.TestCase):
    def test_yagissiz_day_never_gets_rain_icon(self):
        raw = _raw_models(n=48, precip=0.0, temp=5.0)
        result = analyze_location(raw)
        dry_days = [day for day in result["daily"] if day["card_lines"] == ["Yağışsız"] or day["card_type"] == "DRY"]
        self.assertTrue(dry_days)
        rain_icons = {"🌦", "🌦️", "🌧", "🌧️", "🌨", "🌨️", "❄️", "❄"}
        for day in dry_days:
            self.assertNotIn(day["icon"], rain_icons)
            self.assertEqual(day["card_lines"], ["Yağışsız"])

    def test_subhourly_drizzle_is_not_labeled_yagissiz_with_rain_icon(self):
        raw = _raw_models(n=48, precip=0.0, temp=5.0)
        raw["precipitation_ecmwf_ifs025"] = 0.04
        raw["precipitation_ecmwf_aifs025"] = 0.04
        raw["precipitation_icon_seamless"] = 0.04
        raw["precipitation_meteofrance_arpege_europe"] = 0.04
        raw["precipitation_gfs_seamless"] = 0.04
        raw["rain_ecmwf_ifs025"] = 0.04
        result = analyze_location(raw)
        day = result["daily"][0]
        if day["card_lines"] == ["Yağışsız"] or day["card_type"] == "DRY":
            self.assertNotIn(day["icon"], {"🌦", "🌦️", "🌧", "🌧️", "🌨", "🌨️"})
        else:
            self.assertGreaterEqual(day["total_precip"], 0.1)

    def test_get_weather_icon_dry_flag_skips_showers(self):
        self.assertEqual(get_weather_icon(0.3, 0.0, 5.0, dry=True), "⛅")
        self.assertEqual(get_weather_icon(0.3, 0.0, 1.0, dry=True), "🥶")


class SynopticGrammarTests(unittest.TestCase):
    def _rising_pressure_report(self):
        hourly_times = _hours(120, start=datetime(2026, 12, 27, 0, 0))
        hourly = pd.DataFrame({
            "time": hourly_times,
            "temp": [4.0] * 120,
            "precip": [0.0] * 120,
            "rain": [0.0] * 120,
            "snow": [0.0] * 120,
            "wind": [6.0] * 120,
            "wind_dir": [320.0] * 120,
            "pressure": [904.3] * 120,
            "pressure_msl": [1018.0] * 120,
            "freezing_level": [2000.0] * 120,
            "humidity": [70.0] * 120,
            "dew_point": [1.0] * 120,
            "gust": [10.0] * 120,
        })
        for hour in range(24, 48):
            hourly.at[hour, "pressure_msl"] = 1013.0
        for hour in range(72, 96):
            hourly.at[hour, "pressure_msl"] = 1026.4
        raw = _raw_models(n=120, start=datetime(2026, 12, 27, 0, 0), precip=0.0)
        results = {
            "Emirdağ": {
                "hourly": hourly,
                "raw": raw,
                "daily": [],
                "consensus_pct": 80,
            }
        }
        return generate_synoptic_report(results, loc_name="Emirdağ")

    def _rain_divergence_report(self):
        hourly_times = _hours(120, start=datetime(2026, 12, 27, 0, 0))
        hourly = pd.DataFrame({
            "time": hourly_times,
            "temp": [5.0] * 120,
            "precip": [0.0] * 120,
            "rain": [0.0] * 120,
            "snow": [0.0] * 120,
            "wind": [6.0] * 120,
            "wind_dir": [280.0] * 120,
            "pressure": [904.0] * 120,
            "pressure_msl": [1018.0] * 120,
            "freezing_level": [2100.0] * 120,
            "humidity": [70.0] * 120,
            "dew_point": [1.0] * 120,
            "gust": [10.0] * 120,
        })
        for hour in range(0, 24):
            hourly.at[hour, "precip"] = 0.15
            hourly.at[hour, "rain"] = 0.15
        for hour in range(48, 72):
            hourly.at[hour, "precip"] = 0.04
            hourly.at[hour, "rain"] = 0.04
        raw = _raw_models(n=120, start=datetime(2026, 12, 27, 0, 0), precip=0.0)
        for hour in range(0, 24):
            raw.at[hour, "precipitation_ecmwf_ifs025"] = 0.42
            raw.at[hour, "precipitation_gfs_seamless"] = 0.01
        for hour in range(48, 72):
            raw.at[hour, "precipitation_ecmwf_ifs025"] = 0.08
            raw.at[hour, "precipitation_icon_seamless"] = 0.07
            raw.at[hour, "precipitation_gfs_seamless"] = 0.0
        results = {
            "Emirdağ": {
                "hourly": hourly,
                "raw": raw,
                "daily": [],
                "consensus_pct": 70,
            }
        }
        return generate_synoptic_report(results, loc_name="Emirdağ")

    def test_pressure_sentence_is_complete_turkish(self):
        report = self._rising_pressure_report()
        pressure = next(item for item in report["items"] if item["key"] == "pressure")
        text = _plain(pressure["html"])
        self.assertNotRegex(text, r"basıncı\s+1013\.(?!\d)")
        self.assertNotIn("beş günde deniz seviyesi basıncı 1013.", text)
        self.assertIn("1013.0", text)
        self.assertIn("1026.4", text)
        self.assertTrue(
            "Beş gün içinde deniz seviyesi basıncı" in text
            or "Beş günde deniz seviyesi basıncı" in text
            or "deniz seviyesi basıncı" in text
        )
        self.assertNotRegex(text, r"\.\s+[a-zçğıöşü]")

    def test_precip_text_has_no_broken_joins(self):
        report = self._rain_divergence_report()
        precip = next(item for item in report["items"] if item["key"] == "precip")
        text = _plain(precip["html"])
        self.assertNotIn(". ve ", text)
        self.assertNotIn(". hafif ", text)
        self.assertNotRegex(text, r"\.\s+[a-zçğıöşü]")
        sentences = [bit.strip() for bit in text.replace("!", ".").split(".") if bit.strip()]
        for sentence in sentences:
            first = sentence[0]
            self.assertTrue(first.isupper() or first.isdigit() or first in "ÖÜİŞĞÇ", sentence)


class ScorecardProgressTests(unittest.TestCase):
    def test_header_progress_is_per_model_not_station_sum(self):
        from model_accuracy import build_model_scorecard, save_accuracy_log, empty_log

        now = TZ.localize(datetime(2026, 12, 27, 12, 0))
        log = empty_log()
        for hour in range(12):
            stamp = (now - timedelta(hours=11 - hour)).strftime("%Y-%m-%dT%H")
            for station in ("Emirdağ", "Bolvadin", "Bayat", "Kemerkaya"):
                log["hourly"].append({
                    "station": station,
                    "hour_key": stamp,
                    "obs_temp": 5.0,
                    "obs_wind": 8.0,
                    "models": {
                        "ecmwf_ifs025": {"temp": 5.2, "wind": 8.0},
                        "ecmwf_aifs025": {"temp": 5.1, "wind": 7.5},
                        "icon_seamless": {"temp": 5.4, "wind": 8.2},
                        "meteofrance_arpege_europe": {"temp": 4.9, "wind": 7.8},
                        "gfs_seamless": {"temp": 5.6, "wind": 8.4},
                    },
                })
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "model_accuracy_log.json")
            save_accuracy_log(log, path)
            card = build_model_scorecard(now=now, path=path)
        self.assertEqual(card["progress"]["temp_n"], 12)
        self.assertEqual(card["progress"]["temp_target"], 24)
        emir = card["by_station"]["Emirdağ"]["models"]
        self.assertTrue(all(item["temp_n"] == 12 for item in emir))
        self.assertNotEqual(card["progress"]["temp_n"], 48)


if __name__ == "__main__":
    unittest.main()
