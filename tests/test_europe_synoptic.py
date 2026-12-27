import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytz

import europe_synoptic as eu
import main as weather_main


TZ = pytz.timezone("Europe/Istanbul")


def _anchor_block(z500, msl, t850_min=4.0, t850_mean=6.0, precip=0.0):
    return {
        "z500_dam": z500,
        "msl_hpa": msl,
        "t850_min_c": t850_min,
        "t850_mean_c": t850_mean,
        "precip_mm": precip,
    }


def _day(
    idx,
    europe,
    balkans,
    afyon,
    east,
    azores=None,
    start=None,
):
    start = start or datetime(2026, 12, 26)
    date_obj = start + timedelta(days=idx)
    return {
        "date": date_obj.strftime("%Y-%m-%d"),
        "day_index": idx + 1,
        "day_label": eu._day_label(date_obj, idx),
        "is_early_trend": idx >= 6,
        "anchors": {
            "azores": azores or _anchor_block(572.0, 1024.0),
            "europe": europe,
            "balkans": balkans,
            "afyon": afyon,
            "east": east,
        },
    }


def _blocking_window():
    days = []
    for idx in range(10):
        days.append(
            _day(
                idx,
                europe=_anchor_block(548.0, 1006.0, t850_min=1.0, precip=3.0),
                balkans=_anchor_block(560.0, 1016.0),
                afyon=_anchor_block(569.0, 1024.0, t850_min=3.5, precip=0.0),
                east=_anchor_block(568.0, 1028.0),
            )
        )
    return days


def _arrival_window(arrival_idx):
    days = []
    for idx in range(10):
        if idx < arrival_idx:
            days.append(
                _day(
                    idx,
                    europe=_anchor_block(549.0, 1007.0, precip=4.0),
                    balkans=_anchor_block(562.0, 1018.0),
                    afyon=_anchor_block(568.0, 1023.0, t850_min=4.0, precip=0.0),
                    east=_anchor_block(570.0, 1027.0),
                )
            )
        else:
            days.append(
                _day(
                    idx,
                    europe=_anchor_block(552.0, 1009.0, precip=2.0),
                    balkans=_anchor_block(551.0, 1009.0),
                    afyon=_anchor_block(
                        553.0,
                        1010.0,
                        t850_min=-1.2,
                        t850_mean=0.4,
                        precip=4.6,
                    ),
                    east=_anchor_block(558.0, 1017.0),
                )
            )
    return days


def _corridor_window():
    days = []
    for idx in range(10):
        days.append(
            _day(
                idx,
                europe=_anchor_block(574.0, 1025.0, precip=0.0),
                balkans=_anchor_block(560.0, 1016.0),
                afyon=_anchor_block(
                    549.0,
                    1008.0,
                    t850_min=-2.0,
                    t850_mean=0.2,
                    precip=5.4,
                ),
                east=_anchor_block(552.0, 1011.0),
            )
        )
    return days


def _hourly_payload(z500=5600.0, t850=2.0, msl=1016.0, precip=0.1, hours=24):
    times = [
        (datetime(2026, 12, 26) + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M")
        for i in range(hours)
    ]
    locations = []
    for _ in eu.ANCHORS:
        locations.append(
            {
                "hourly": {
                    "time": times,
                    "geopotential_height_500hPa": [z500] * hours,
                    "temperature_850hPa": [t850] * hours,
                    "pressure_msl": [msl] * hours,
                    "precipitation": [precip] * hours,
                }
            }
        )
    return locations


class DipoleClassificationTests(unittest.TestCase):
    def test_europe_trough_turkey_ridge_is_blocking(self):
        day = _blocking_window()[0]
        info = eu.classify_dipole(day)
        self.assertEqual(info["dipole_state"], eu.DIPOLE_BLOCKING)
        self.assertGreaterEqual(info["dipole_z500_dam"], 8.0)
        self.assertGreater(info["dipole_hpa"], 0)

        report = eu.analyze_daily_window(_blocking_window(), models_used=["gfs_seamless"])
        self.assertEqual(report["regime_badge"]["severity"], "blocking")
        self.assertEqual(report["regime_badge"]["label"], "YB Blokajı")
        self.assertIsNone(report["arrival_window"])
        self.assertIn("ulaşması beklenmiyor", report["headline"])
        self.assertEqual(len(report["days"]), 10)
        self.assertTrue(all(not d["is_arrival"] for d in report["days"]))
        self.assertIn("yüksek basınç duvarı", report["east_block_status"])
        self.assertIn("1028", report["east_block_status"])

    def test_reverse_dipole_opens_turkey_corridor(self):
        day = _corridor_window()[0]
        info = eu.classify_dipole(day)
        self.assertEqual(info["dipole_state"], eu.DIPOLE_CORRIDOR)
        self.assertLessEqual(info["dipole_z500_dam"], -8.0)

        report = eu.analyze_daily_window(_corridor_window())
        self.assertEqual(report["regime_badge"]["severity"], "corridor_open")
        self.assertEqual(report["regime_badge"]["label"], "Koridor Açık")
        self.assertIn("koridor Türkiye'ye açık", report["headline"])
        self.assertIn("yüksek basınç", report["headline"])
        self.assertIsNone(report["arrival_window"])
        self.assertGreaterEqual(report["days"][0]["tr_precip"], 1.5)


class EastwardProgressionTests(unittest.TestCase):
    def test_block_break_arrival_in_high_confidence_window(self):
        days = _arrival_window(arrival_idx=4)
        arrival = eu.detect_eastward_progression(days)
        self.assertEqual(arrival, 4)

        report = eu.analyze_daily_window(days)
        self.assertEqual(report["regime_badge"]["severity"], "approaching")
        self.assertEqual(report["regime_badge"]["label"], "Doğulama Sinyali")
        self.assertIsNotNone(report["arrival_window"])
        self.assertEqual(report["arrival_window"]["day_index"], 5)
        self.assertEqual(report["arrival_window"]["confidence"], "Orta-Yüksek (1–6. gün)")
        self.assertTrue(report["days"][4]["is_arrival"])
        self.assertFalse(report["days"][4]["is_early_trend"])
        self.assertIn("Türkiye'ye kayması bekleniyor", report["headline"])
        self.assertIn("zayıflıyor", report["east_block_status"])
        self.assertIn("mm", report["afyon_rain_signal"])

    def test_block_break_arrival_in_early_trend_window(self):
        days = _arrival_window(arrival_idx=7)
        arrival = eu.detect_eastward_progression(days)
        self.assertEqual(arrival, 7)

        report = eu.analyze_daily_window(days)
        self.assertEqual(report["regime_badge"]["severity"], "approaching")
        self.assertEqual(report["arrival_window"]["day_index"], 8)
        self.assertEqual(report["arrival_window"]["confidence"], "Erken Trend (7–10. gün)")
        self.assertTrue(report["days"][7]["is_arrival"])
        self.assertTrue(report["days"][7]["is_early_trend"])
        self.assertTrue(report["days"][6]["is_early_trend"])
        self.assertFalse(report["days"][5]["is_early_trend"])
        self.assertIn("erken eğilim", report["headline"])
        self.assertIn("Türkiye'ye doğru kayma", report["headline"])


class AggregationAndFetchTests(unittest.TestCase):
    def test_hourly_values_become_daily_dam_and_mm(self):
        series = []
        hours = 48
        times = [
            (datetime(2026, 12, 26) + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M")
            for i in range(hours)
        ]
        for anchor in eu.ANCHORS:
            precip = [0.0] * hours
            t850 = [3.0] * hours
            if anchor["id"] == "afyon":
                precip = [0.2] * 24 + [0.0] * 24
                t850 = [-1.5] * 24 + [2.0] * 24
            series.append(
                {
                    "anchor": anchor,
                    "hourly": {
                        "time": times,
                        "geopotential_height_500hPa": [5560.0] * hours,
                        "temperature_850hPa": t850,
                        "pressure_msl": [1014.0] * hours,
                        "precipitation": precip,
                    },
                }
            )
        days = eu.aggregate_daily_summaries(series)
        self.assertEqual(len(days), 2)
        self.assertEqual(days[0]["anchors"]["europe"]["z500_dam"], 556.0)
        self.assertEqual(days[0]["anchors"]["afyon"]["precip_mm"], 4.8)
        self.assertEqual(days[0]["anchors"]["afyon"]["t850_min_c"], -1.5)
        self.assertFalse(days[0]["is_early_trend"])

    def test_both_models_are_averaged_when_pressure_levels_exist(self):
        gfs = _hourly_payload(z500=5500.0, msl=1010.0)
        ecmwf = _hourly_payload(z500=5600.0, msl=1020.0)
        averaged = eu.average_model_locations(
            [("gfs_seamless", gfs), ("ecmwf_ifs025", ecmwf)]
        )
        z_vals = averaged[1]["hourly"]["geopotential_height_500hPa"]
        msl_vals = averaged[1]["hourly"]["pressure_msl"]
        self.assertTrue(all(abs(v - 5550.0) < 0.01 for v in z_vals))
        self.assertTrue(all(abs(v - 1015.0) < 0.01 for v in msl_vals))

    def test_fetch_uses_retry_session_and_falls_back_to_single_model(self):
        session = Mock()

        def fake_get(url, params=None, timeout=30):
            response = Mock()
            if params["models"] == "ecmwf_ifs025":
                response.status_code = 429
                response.json.return_value = {"error": True, "reason": "limit"}
                return response
            response.status_code = 200
            response.raise_for_status.return_value = None
            response.json.return_value = _hourly_payload()
            return response

        session.get.side_effect = fake_get
        series, models = eu.fetch_anchor_forecasts(session=session)
        self.assertEqual(models, ["gfs_seamless"])
        self.assertEqual(len(series), 5)
        self.assertEqual(session.get.call_count, 2)
        first_params = session.get.call_args_list[0].kwargs["params"]
        self.assertEqual(first_params["forecast_days"], 10)
        self.assertEqual(first_params["timezone"], "Europe/Istanbul")
        self.assertIn("38.89", first_params["latitude"])
        self.assertIn("geopotential_height_500hPa", first_params["hourly"])


class FallbackAndExportTests(unittest.TestCase):
    def test_api_failure_keeps_previous_block(self):
        previous = eu.analyze_daily_window(_blocking_window())
        with patch.object(eu, "build_europe_synoptic", side_effect=RuntimeError("429")):
            kept = eu.resolve_europe_synoptic(previous=previous)
        self.assertEqual(kept["headline"], previous["headline"])
        self.assertEqual(len(kept["days"]), 10)

    def test_api_failure_without_previous_returns_none(self):
        with patch.object(eu, "build_europe_synoptic", side_effect=RuntimeError("429")):
            self.assertIsNone(eu.resolve_europe_synoptic(previous=None))
            self.assertIsNone(eu.resolve_europe_synoptic(previous={"headline": "eski"}))

    def test_export_writes_europe_synoptic_and_legacy_payload_still_loads(self):
        hourly = weather_main_hourly()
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
        all_results = {
            "Emirdağ": {
                "hourly": hourly,
                "daily": daily,
                "rainy_hours": [],
                "consensus_pct": 80,
                "raw": None,
            }
        }
        now = TZ.localize(datetime(2026, 12, 26, 12, 0))
        block = eu.analyze_daily_window(_arrival_window(4), models_used=["gfs_seamless", "ecmwf_ifs025"])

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
                        now,
                        all_results,
                        {"Emirdağ": {"temp": -1.0, "humidity": 80, "wind_kmh": 14}},
                        "özet",
                        {"Emirdağ": {"today_mm": 0.0}},
                        europe_synoptic=block,
                    )
                    with open("docs/weather_data.json", encoding="utf-8") as f:
                        payload = json.load(f)
                    self.assertIn("europe_synoptic", payload)
                    self.assertEqual(payload["europe_synoptic"]["regime_badge"]["severity"], "approaching")
                    self.assertEqual(len(payload["europe_synoptic"]["days"]), 10)

                    weather_main.export_pwa_weather_json(
                        now,
                        all_results,
                        {"Emirdağ": {"temp": -1.0}},
                        "özet",
                        {"Emirdağ": {"today_mm": 0.0}},
                    )
                    with open("docs/weather_data.json", encoding="utf-8") as f:
                        legacy = json.load(f)
                    self.assertNotIn("europe_synoptic", legacy)
                    self.assertIn("locations", legacy)
                    self.assertIn("Emirdağ", legacy["locations"])
            finally:
                os.chdir(cwd)

    def test_index_places_card_immediately_below_synoptic_and_hides_legacy(self):
        html_path = os.path.join(os.path.dirname(__file__), "..", "docs", "index.html")
        with open(html_path, encoding="utf-8") as f:
            html = f.read()
        syn_idx = html.find('id="synopticList"')
        eu_idx = html.find('id="europeSynopticCard"')
        score_idx = html.find('id="modelScorecardCard"')
        rain_idx = html.find('id="precipArchiveCard"')
        self.assertGreater(syn_idx, 0)
        self.assertGreater(score_idx, syn_idx)
        self.assertGreater(rain_idx, score_idx)
        self.assertGreater(eu_idx, rain_idx)
        self.assertIn("Avrupa–Türkiye 10 Günlük Sistem Takibi", html[eu_idx:eu_idx + 400])
        self.assertIn("europe_synoptic", html)
        self.assertIn("card.style.display = 'none'", html)
        sw_path = os.path.join(os.path.dirname(__file__), "..", "docs", "sw.js")
        with open(sw_path, encoding="utf-8") as f:
            sw = f.read()
        self.assertIn("afyonhava-v21", sw)
        self.assertIn("Teknik Detayları Göster", html)
        self.assertIn("Detaylı Analizi Göster", html)
        self.assertIn("europeAiNote", html)
        self.assertIn("Yapay zeka destekli özet", html)


def _days_from_weather_json():
    path = os.path.join(os.path.dirname(__file__), "..", "docs", "weather_data.json")
    with open(path, encoding="utf-8") as handle:
        payload = json.load(handle)
    block = payload.get("europe_synoptic") or {}
    days = []
    for item in block.get("days") or []:
        days.append(
            {
                "date": item["date"],
                "day_index": item["day_index"],
                "day_label": item["day_label"],
                "is_early_trend": item["is_early_trend"],
                "anchors": {
                    "azores": _anchor_block(item.get("azores_z500") or 570.0, item.get("azores_msl") or 1020.0),
                    "europe": _anchor_block(item["eu_z500"], item["eu_msl"]),
                    "balkans": _anchor_block(item["balkans_z500"], item["balkans_msl"]),
                    "afyon": _anchor_block(
                        item["tr_z500"],
                        item["tr_msl"],
                        t850_min=item.get("tr_t850_min") if item.get("tr_t850_min") is not None else 4.0,
                        t850_mean=item.get("tr_t850") if item.get("tr_t850") is not None else 6.0,
                        precip=item.get("tr_precip") or 0.0,
                    ),
                    "east": _anchor_block(item.get("east_z500") or 560.0, item.get("east_msl") or 1020.0),
                },
            }
        )
    return days


class ChronologicalHeadlineTests(unittest.TestCase):
    def test_current_window_describes_today_then_later_european_low(self):
        days = _days_from_weather_json()
        self.assertGreaterEqual(len(days), 4)
        report = eu.analyze_daily_window(days)
        headline = report["headline"]
        self.assertEqual(report["days"][0]["eu_pill"], "NÖTR")
        self.assertEqual(report["days"][0]["tr_pill"], "AB")
        self.assertNotEqual(report["regime_badge"]["label"], "YB Blokajı")
        self.assertIn("Avrupa'da basınç şimdilik nötr", headline)
        self.assertIn("Afyon ise alçak basıncın etkisinde", headline)
        self.assertIn("yağışlı", headline)
        self.assertNotIn("yüksek basınç hakim", headline.split(".")[0])
        first_low = next(day for day in report["days"] if day["eu_pill"] == "AB")
        self.assertIn(first_low["date"][8:10] + "." + first_low["date"][5:7], headline)
        self.assertIn("Türkiye'ye ulaşması beklenmiyor", headline)
        self.assertLess(headline.find("nötr"), headline.find("yüksek basınç"))
        if report["arrival_window"] is None:
            self.assertNotIn("ulaşması bekleniyor", headline)


def weather_main_hourly():
    import pandas as pd

    start = datetime(2026, 12, 26, 0, 0)
    times = [start + timedelta(hours=i) for i in range(24)]
    return pd.DataFrame({
        "time": times,
        "temp": [3.0] * 24,
        "precip": [0.0] * 24,
        "rain": [0.0] * 24,
        "snow": [0.0] * 24,
        "wind": [8.0] * 24,
        "wind_dir": [320.0] * 24,
        "humidity": [70.0] * 24,
        "dew_point": [1.0] * 24,
        "gust": [12.0] * 24,
        "freezing_level": [1800.0] * 24,
        "pressure": [900.0] * 24,
        "pressure_msl": [1018.0] * 24,
    })


if __name__ == "__main__":
    unittest.main()
