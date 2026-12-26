import unittest
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from analyzer import (
    MODEL_WEIGHTS,
    analyze_location,
    build_snowline_comparison,
    circular_mean_deg,
    classify_phase_by_elevation,
    describe_pressure_trend,
    detect_model_divergence,
    generate_synoptic_commentary,
    generate_synoptic_report,
    _classify_front_short,
)


def _hours(n=120, start=None):
    start = start or datetime(2026, 12, 26, 0, 0)
    return [start + timedelta(hours=i) for i in range(n)]


def _hourly_frame(
    n=120,
    start=None,
    temp=4.0,
    precip=0.0,
    snow=0.0,
    rain=0.0,
    wind=6.0,
    wind_dir=320.0,
    pressure=900.0,
    pressure_msl=1018.0,
    freezing=2100.0,
    humidity=70.0,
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
        "pressure": [pressure] * n,
        "pressure_msl": [pressure_msl] * n,
        "freezing_level": [freezing] * n,
        "humidity": [humidity] * n,
        "dew_point": [dew_point] * n,
        "gust": [gust] * n,
    })
    if hour_overrides:
        for idx, values in hour_overrides.items():
            for col, val in values.items():
                df.at[idx, col] = val
    return df


def _raw_models(n=120, start=None, precip_by_model=None, temp_by_model=None):
    times = _hours(n, start=start)
    df = pd.DataFrame({"time": times})
    precip_by_model = precip_by_model or {}
    temp_by_model = temp_by_model or {}
    for model in MODEL_WEIGHTS:
        df[f"precipitation_{model}"] = precip_by_model.get(model, 0.0)
        df[f"temperature_2m_{model}"] = temp_by_model.get(model, 4.0)
    return df


def _all_results(hourly_by_loc, consensus=82, raw=None):
    results = {}
    for loc, hourly in hourly_by_loc.items():
        results[loc] = {
            "hourly": hourly,
            "consensus_pct": consensus,
            "raw": raw,
            "daily": [],
        }
    return results


class CircularWindTests(unittest.TestCase):
    def test_mean_across_zero_is_north_not_south(self):
        mean = circular_mean_deg([350.0, 10.0])
        self.assertTrue(mean <= 1.0 or mean >= 359.0)
        self.assertGreater(abs(mean - 180.0), 90.0)

    def test_front_classifier_uses_circular_mean_for_cold_front(self):
        n = 24
        df = _hourly_frame(n=n, wind_dir=180.0, temp=6.0, pressure=905.0)
        # Second half sits on the 0/360 wrap: arithmetic mean would be ~180° (south).
        for i in range(12, 24):
            df.at[i, "wind_dir"] = 350.0 if i % 2 == 0 else 10.0
            df.at[i, "temp"] = 5.2
            df.at[i, "pressure"] = 905.4
        label = _classify_front_short(df, list(range(6, 18)))
        self.assertIn("soğuk cephe", label)
        self.assertNotIn("siklonik cephe", label)


class PressureTrendTests(unittest.TestCase):
    def test_mid_window_trough_is_not_reported_as_flat(self):
        days = [
            {"label": "26.12 (Cmt)", "pressure_msl": 1020.0},
            {"label": "27.12 (Paz)", "pressure_msl": 1018.0},
            {"label": "28.12 (Pzt)", "pressure_msl": 1011.0},
            {"label": "29.12 (Sal)", "pressure_msl": 1016.4},
            {"label": "30.12 (Çar)", "pressure_msl": 1021.0},
        ]
        info = describe_pressure_trend(days)
        self.assertEqual(info["kind"], "trough")
        self.assertTrue(info["mid_trough"])
        self.assertEqual(info["msl_min_day"], "28.12 (Pzt)")
        self.assertIn("oluğu", info["text"])
        self.assertIn("toparlanma", info["text"])
        self.assertNotIn("yatay/kararlı", info["text"])

    def test_mid_window_ridge_is_detected(self):
        days = [
            {"label": "26.12 (Cmt)", "pressure_msl": 1012.0},
            {"label": "27.12 (Paz)", "pressure_msl": 1014.0},
            {"label": "28.12 (Pzt)", "pressure_msl": 1022.0},
            {"label": "29.12 (Sal)", "pressure_msl": 1018.0},
            {"label": "30.12 (Çar)", "pressure_msl": 1013.0},
        ]
        info = describe_pressure_trend(days)
        self.assertEqual(info["kind"], "ridge")
        self.assertTrue(info["mid_ridge"])
        self.assertEqual(info["msl_max_day"], "28.12 (Pzt)")


class ModelDivergenceTests(unittest.TestCase):
    def test_precip_split_between_wet_and_dry_models(self):
        raw = _raw_models(
            n=24,
            precip_by_model={
                "ecmwf_ifs025": 0.20,  # 4.8 mm/day
                "ecmwf_aifs025": 0.18,
                "icon_seamless": 0.0,
                "meteofrance_arpege_europe": 0.0,
                "gfs_seamless": 0.01,
            },
        )
        notes = detect_model_divergence(raw, ["26.12 (Cmt)"])
        self.assertTrue(notes)
        self.assertIn("yağış", notes[0]["detail"])
        self.assertIn("IFS", notes[0]["detail"])

    def test_temperature_spread_is_flagged(self):
        raw = _raw_models(
            n=24,
            temp_by_model={
                "ecmwf_ifs025": 2.0,
                "ecmwf_aifs025": 2.4,
                "icon_seamless": 7.2,
                "meteofrance_arpege_europe": 6.8,
                "gfs_seamless": 3.0,
            },
        )
        notes = detect_model_divergence(raw, ["26.12 (Cmt)"])
        self.assertTrue(any("sıcaklık" in n["detail"] for n in notes))


class DewPointFogFrostTests(unittest.TestCase):
    def test_narrow_dewpoint_depression_triggers_fog_and_hoarfrost(self):
        hourly = _hourly_frame(
            temp=0.4,
            dew_point=-0.2,
            humidity=96.0,
            wind=4.0,
            precip=0.0,
            gust=7.0,
        )
        results = _all_results({"Bolvadin": hourly}, consensus=80)
        report = generate_synoptic_report(results, loc_name="Bolvadin")
        humidity = next(item for item in report["items"] if item["key"] == "humidity")
        frost = next(item for item in report["items"] if item["key"] == "frost")
        self.assertIn("Çiğ noktası depresyonu", humidity["html"])
        self.assertEqual(humidity["severity"], "warn")
        labels = [b["label"] for b in report["badges"]]
        self.assertIn("Sis/Kırağı", labels)
        self.assertTrue("kırağı" in frost["html"] or "Don" in frost["title"] or frost["severity"] in ("warn", "alert", "info"))

    def test_missing_dew_and_gust_columns_still_builds_report(self):
        hourly = _hourly_frame()
        hourly = hourly.drop(columns=["dew_point", "gust", "humidity"])
        results = _all_results({"Emirdağ": hourly})
        report = generate_synoptic_report(results, loc_name="Emirdağ")
        self.assertEqual(len(report["items"]), 6)
        self.assertTrue(report["summary"])


class SnowLineComparisonTests(unittest.TestCase):
    def test_lower_stations_rain_while_high_elevations_turn_to_snow(self):
        freeze = 1200.0
        hourly_by_loc = {}
        for loc in ["Emirdağ", "Bolvadin", "Bayat", "Kemerkaya", "Avdan (Kemerkaya)"]:
            hourly = _hourly_frame(precip=0.3, rain=0.3, freezing=freeze, temp=2.5)
            # Force a rainy day total above the synoptic threshold.
            hourly["precip"] = 0.3
            hourly_by_loc[loc] = hourly
        results = _all_results(hourly_by_loc)
        text, mixed, approaching = build_snowline_comparison(results, "26.12 (Cmt)", fallback_freeze=freeze)
        self.assertTrue(mixed)
        self.assertTrue(approaching)
        self.assertIn("Emirdağ", text)
        self.assertIn("yağmur", text)
        self.assertIn("Avdan", text)
        self.assertIn("kar", text)
        self.assertEqual(classify_phase_by_elevation(1200, 980), "yağmur")
        self.assertEqual(classify_phase_by_elevation(1200, 1150), "sulu kar")
        self.assertEqual(classify_phase_by_elevation(1200, 1350), "kar")

        report = generate_synoptic_report(results, loc_name="Emirdağ")
        precip = next(item for item in report["items"] if item["key"] == "precip")
        self.assertIn("Rakım kuşağı", precip["html"])
        self.assertIn("Avdan", precip["html"])


class StructuredSynopticOutputTests(unittest.TestCase):
    def test_report_has_summary_badges_and_six_items(self):
        hourly = _hourly_frame(precip=0.0, gust=28.0, wind=16.0)
        raw = _raw_models(n=120)
        results = _all_results({"Emirdağ": hourly}, consensus=67, raw=raw)
        report = generate_synoptic_report(results, loc_name="Emirdağ")
        self.assertIsInstance(report["summary"], str)
        self.assertGreater(len(report["summary"]), 20)
        self.assertEqual([item["key"] for item in report["items"]], [
            "wind", "temp", "pressure", "humidity", "frost", "precip"
        ])
        for item in report["items"]:
            self.assertIn(item["severity"], ("info", "warn", "alert"))
            self.assertTrue(item["title"])
            self.assertTrue(item["html"])
        labels = [b["label"] for b in report["badges"]]
        self.assertTrue(any(lbl.startswith("Model Uzlaşısı %") for lbl in labels))

        html = generate_synoptic_commentary(results, loc_name="Emirdağ")
        self.assertIn("Özet:", html)
        self.assertIn("Rüzgar", html)
        self.assertIn("Cephe & Yağış", html)
        self.assertEqual(html.count("\n"), 6)

    def test_analyze_location_accepts_missing_optional_columns(self):
        start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        n = 48
        times = [start + timedelta(hours=i) for i in range(n)]
        df = pd.DataFrame({"time": times})
        for model in MODEL_WEIGHTS:
            df[f"temperature_2m_{model}"] = 3.0
            df[f"precipitation_{model}"] = 0.0
            df[f"rain_{model}"] = 0.0
            df[f"snowfall_{model}"] = 0.0
            df[f"wind_speed_10m_{model}"] = 5.0
            df[f"wind_direction_10m_{model}"] = 350.0 if model.endswith("025") else 10.0
            df[f"surface_pressure_{model}"] = 900.0
            df[f"pressure_msl_{model}"] = 1018.0
            df[f"freezing_level_height_{model}"] = 2000.0
        result = analyze_location(df)
        self.assertIn("dew_point", result["hourly"].columns)
        self.assertTrue(result["hourly"]["dew_point"].isna().all())
        self.assertTrue(result["hourly"]["gust"].isna().all())
        self.assertIn("raw", result)
        mean_dir = circular_mean_deg(result["hourly"]["wind_dir"])
        self.assertTrue(mean_dir <= 20.0 or mean_dir >= 340.0)


if __name__ == "__main__":
    unittest.main()
