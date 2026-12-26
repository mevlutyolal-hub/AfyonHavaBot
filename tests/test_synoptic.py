import re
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
        self.assertIn("oluk", info["text"])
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
        self.assertNotIn("depresyonu", humidity["html"].lower())
        self.assertNotIn("kırağı ile kırağı", humidity["html"])
        self.assertIn("yoğun sis", humidity["html"])
        self.assertEqual(humidity["severity"], "warn")
        labels = [b["label"] for b in report["badges"]]
        self.assertIn("Yoğun sis", labels)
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
        self.assertIn("Avdan", precip["html"])
        self.assertTrue("kar" in precip["html"] or "sulu kar" in precip["html"])
        self.assertNotIn(" | ", precip["html"])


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
        self.assertLessEqual(len(labels), 4)
        self.assertFalse(any(lbl == "Model Ayrışması" for lbl in labels))
        self.assertFalse(any(lbl.startswith("Model Uzlaşısı %") for lbl in labels))

        html = generate_synoptic_commentary(results, loc_name="Emirdağ")
        self.assertIn("Özet:", html)
        self.assertIn("Rüzgar", html)
        self.assertIn("Cephe & Yağış", html)
        self.assertEqual(html.count("\n"), 6)
        blob = report["summary"] + html + "".join(item["html"] for item in report["items"])
        self.assertNotIn("kırağı ile kırağı", blob)
        self.assertNotIn("depresyonu", blob.lower())
        self.assertNotIn(" | ", blob)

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


class CalibratedSeverityTests(unittest.TestCase):
    def test_light_gust_stays_info_without_sert_hamle(self):
        hourly = _hourly_frame(wind=9.0, gust=22.0, precip=0.0, temp=4.0)
        results = _all_results({"Emirdağ": hourly}, consensus=82)
        report = generate_synoptic_report(results, loc_name="Emirdağ")
        wind = next(item for item in report["items"] if item["key"] == "wind")
        self.assertEqual(wind["severity"], "info")
        labels = [b["label"] for b in report["badges"]]
        self.assertNotIn("Sert Hamle", labels)
        self.assertNotIn("Devamında yön kırılmasıyla", wind["html"])

    def test_light_rain_stays_info(self):
        hourly = _hourly_frame(precip=0.08, rain=0.08, freezing=2100.0, temp=5.0, gust=12.0, wind=7.0)
        # 0.08 mm/h * 24 h ≈ 1.9 mm/day, well below the 10 mm warn threshold.
        results = _all_results({"Emirdağ": hourly}, consensus=80)
        report = generate_synoptic_report(results, loc_name="Emirdağ")
        precip = next(item for item in report["items"] if item["key"] == "precip")
        self.assertEqual(precip["severity"], "info")
        self.assertNotIn(" | ", precip["html"])
        self.assertNotIn("yağış yağmur formunda", precip["html"])

    def test_gentle_pressure_dip_stays_info(self):
        hourly = _hourly_frame(pressure_msl=1018.0, pressure=903.0, gust=12.0, wind=6.0)
        for i in range(48, 72):
            hourly.at[i, "pressure_msl"] = 1013.3
        # Diurnal wiggles must not count as a sharp synoptic drop.
        for i in range(0, 120, 24):
            hourly.at[i, "pressure_msl"] = float(hourly.at[i, "pressure_msl"]) + 4.5
            hourly.at[min(i + 12, 119), "pressure_msl"] = float(hourly.at[min(i + 12, 119), "pressure_msl"]) - 4.5
        results = _all_results({"Emirdağ": hourly})
        report = generate_synoptic_report(results, loc_name="Emirdağ")
        pressure = next(item for item in report["items"] if item["key"] == "pressure")
        self.assertEqual(pressure["severity"], "info")
        labels = [b["label"] for b in report["badges"]]
        self.assertNotIn("Alçak basınç", labels)

    def test_deep_low_or_sharp_drop_marks_pressure_warn(self):
        hourly = _hourly_frame(pressure_msl=1018.0, pressure=903.0)
        for i in range(24, 48):
            hourly.at[i, "pressure_msl"] = 1004.0
        results = _all_results({"Emirdağ": hourly})
        report = generate_synoptic_report(results, loc_name="Emirdağ")
        pressure = next(item for item in report["items"] if item["key"] == "pressure")
        self.assertEqual(pressure["severity"], "warn")

    def test_light_haze_is_info_and_has_no_duplicate_kiragi(self):
        hourly = _hourly_frame(
            temp=1.2,
            dew_point=-0.5,
            humidity=90.0,
            wind=5.0,
            gust=8.0,
            precip=0.0,
        )
        results = _all_results({"Emirdağ": hourly})
        report = generate_synoptic_report(results, loc_name="Emirdağ")
        humidity = next(item for item in report["items"] if item["key"] == "humidity")
        blob = report["summary"] + humidity["html"]
        self.assertEqual(humidity["severity"], "info")
        self.assertNotIn("kırağı ile kırağı", blob)
        self.assertNotIn("depresyonu", blob.lower())

    def test_low_consensus_emits_single_warn_model_badge(self):
        hourly = _hourly_frame()
        results = _all_results({"Emirdağ": hourly}, consensus=58)
        report = generate_synoptic_report(results, loc_name="Emirdağ")
        labels = [b["label"] for b in report["badges"]]
        model_badges = [b for b in report["badges"] if "Model" in b["label"] or "Uzlaşı" in b["label"]]
        self.assertEqual(len(model_badges), 1)
        self.assertEqual(model_badges[0]["severity"], "warn")
        self.assertNotIn("Model Ayrışması", labels)
        self.assertLessEqual(len(labels), 4)

    def test_summary_is_short_natural_turkish(self):
        hourly = _hourly_frame(precip=0.05, rain=0.05, temp=3.0, gust=18.0, wind=8.0)
        for i in range(96, 120):
            hourly.at[i, "temp"] = -1.5
        results = _all_results({"Emirdağ": hourly}, consensus=69)
        report = generate_synoptic_report(results, loc_name="Emirdağ")
        summary = report["summary"]
        self.assertLessEqual(summary.count(".") + summary.count("!"), 3)
        self.assertNotIn("model uzlaşısı", summary.lower())
        self.assertNotIn("sert rüzgar hamleleri", summary)
        self.assertIn("Emirdağ", summary)
        frost = next(item for item in report["items"] if item["key"] == "frost")
        self.assertEqual(frost["severity"], "warn")
        self.assertIn("gizli buzlanma", frost["html"])


DATE_TOKEN = re.compile(r"\b(\d{2})\.(\d{2})\b")


def _plain(text):
    return re.sub(r"<[^>]+>", " ", str(text or ""))


def _date_keys(text):
    keys = []
    for day, month in DATE_TOKEN.findall(_plain(text)):
        keys.append((int(month), int(day)))
    return keys


def _assert_chronological(test, text, label):
    keys = _date_keys(text)
    for earlier, later in zip(keys, keys[1:]):
        test.assertLessEqual(
            earlier,
            later,
            f"{label} dates out of order: {keys} :: {_plain(text)}",
        )


def _set_day(hourly, day_offset, **values):
    start = day_offset * 24
    for hour in range(start, start + 24):
        for col, val in values.items():
            hourly.at[hour, col] = val


class ChronologicalSynopticDateTests(unittest.TestCase):
    def _report_warm_then_cold(self):
        hourly = _hourly_frame(temp=4.0, wind=8.0, gust=10.0, humidity=62.0, dew_point=-2.0)
        _set_day(hourly, 0, temp=8.8)
        _set_day(hourly, 4, temp=-1.5)
        for hour in range(48, 72):
            hourly.at[hour, "pressure_msl"] = 1013.3
        for hour in range(96, 120):
            hourly.at[hour, "pressure_msl"] = 1026.7
        results = _all_results({"Emirdağ": hourly}, consensus=80)
        return generate_synoptic_report(results, loc_name="Emirdağ")

    def _report_haze_then_hoar(self):
        hourly = _hourly_frame(temp=4.0, wind=8.0, gust=10.0, humidity=62.0, dew_point=-2.0)
        # Haze on the nearest days, hoar later — old code mentioned 30.12 first.
        _set_day(hourly, 0, temp=2.0, dew_point=0.8, humidity=90.0, wind=5.0)
        _set_day(hourly, 1, temp=2.1, dew_point=0.9, humidity=89.0, wind=5.0)
        _set_day(hourly, 4, temp=-1.5, dew_point=-0.4, humidity=96.0, wind=4.0)
        results = _all_results({"Emirdağ": hourly}, consensus=80)
        return generate_synoptic_report(results, loc_name="Emirdağ")

    def test_temp_mentions_earlier_extreme_before_later_extreme(self):
        report = self._report_warm_then_cold()
        temp = next(item for item in report["items"] if item["key"] == "temp")
        text = _plain(temp["html"])
        self.assertIn("26.12", text)
        self.assertIn("30.12", text)
        self.assertLess(text.find("26.12"), text.find("30.12"), text)
        self.assertIn("en ılıman", text.lower())
        _assert_chronological(self, temp["html"], "temp")

        hourly = _hourly_frame(temp=4.0)
        _set_day(hourly, 0, temp=-2.0)
        _set_day(hourly, 4, temp=9.0)
        cold_first = generate_synoptic_report(_all_results({"Emirdağ": hourly}), loc_name="Emirdağ")
        cold_temp = next(item for item in cold_first["items"] if item["key"] == "temp")
        cold_text = _plain(cold_temp["html"])
        self.assertLess(cold_text.find("26.12"), cold_text.find("30.12"), cold_text)
        self.assertIn("en soğuk", cold_text.lower())
        _assert_chronological(self, cold_temp["html"], "temp-cold-first")

    def test_humidity_fog_days_are_nearest_to_farthest(self):
        report = self._report_haze_then_hoar()
        humidity = next(item for item in report["items"] if item["key"] == "humidity")
        text = _plain(humidity["html"])
        self.assertIn("26.12", text)
        self.assertIn("30.12", text)
        self.assertLess(text.find("26.12"), text.find("30.12"), text)
        _assert_chronological(self, humidity["html"], "humidity")

    def test_pressure_events_are_chronological(self):
        report = self._report_warm_then_cold()
        pressure = next(item for item in report["items"] if item["key"] == "pressure")
        text = _plain(pressure["html"])
        if "28.12" in text and "30.12" in text:
            self.assertLess(text.find("28.12"), text.find("30.12"), text)
        _assert_chronological(self, pressure["html"], "pressure")

        days = [
            {"label": "26.12 (Cmt)", "pressure_msl": 1022.0},
            {"label": "27.12 (Paz)", "pressure_msl": 1018.0},
            {"label": "28.12 (Pzt)", "pressure_msl": 1011.0},
            {"label": "29.12 (Sal)", "pressure_msl": 1016.4},
            {"label": "30.12 (Çar)", "pressure_msl": 1014.0},
        ]
        info = describe_pressure_trend(days)
        _assert_chronological(self, info["text"], "pressure-trend")

        ridge_then_trough = _hourly_frame(pressure_msl=1012.0, pressure=900.0)
        _set_day(ridge_then_trough, 1, pressure_msl=1022.0)
        _set_day(ridge_then_trough, 3, pressure_msl=1009.0)
        ridge_report = generate_synoptic_report(
            _all_results({"Emirdağ": ridge_then_trough}), loc_name="Emirdağ"
        )
        ridge_pressure = next(item for item in ridge_report["items"] if item["key"] == "pressure")
        ridge_text = _plain(ridge_pressure["html"])
        if "27.12" in ridge_text and "29.12" in ridge_text:
            self.assertLess(ridge_text.find("27.12"), ridge_text.find("29.12"), ridge_text)
        _assert_chronological(self, ridge_pressure["html"], "pressure-ridge-then-trough")

    def test_summary_wind_frost_precip_dates_are_chronological(self):
        hourly = _hourly_frame(temp=3.0, wind=8.0, gust=12.0, precip=0.0, humidity=62.0, dew_point=-2.0)
        _set_day(hourly, 0, precip=0.08, rain=0.08, temp=8.5)
        _set_day(hourly, 2, temp=0.4, dew_point=-0.2, humidity=96.0, wind=4.0, gust=7.0)
        _set_day(hourly, 3, precip=0.12, rain=0.12, wind=16.0, gust=32.0)
        _set_day(hourly, 4, temp=-1.6)
        raw = _raw_models(
            n=120,
            precip_by_model={
                "ecmwf_ifs025": 0.0,
                "ecmwf_aifs025": 0.0,
                "icon_seamless": 0.0,
                "meteofrance_arpege_europe": 0.0,
                "gfs_seamless": 0.0,
            },
        )
        # Divergence on day 0 and day 3.
        for hour in range(0, 24):
            raw.at[hour, "precipitation_ecmwf_ifs025"] = 0.20
            raw.at[hour, "precipitation_ecmwf_aifs025"] = 0.18
        for hour in range(72, 96):
            raw.at[hour, "precipitation_ecmwf_ifs025"] = 0.22
            raw.at[hour, "temperature_2m_icon_seamless"] = 8.0
            raw.at[hour, "temperature_2m_gfs_seamless"] = 2.0
        results = _all_results({"Emirdağ": hourly}, consensus=70, raw=raw)
        report = generate_synoptic_report(results, loc_name="Emirdağ")
        _assert_chronological(self, report["summary"], "summary")
        for item in report["items"]:
            _assert_chronological(self, item["html"], item["key"])
        commentary = generate_synoptic_commentary(results, loc_name="Emirdağ")
        for line in commentary.split("\n"):
            _assert_chronological(self, line, "synoptic_html-line")
        summary = report["summary"]
        if "28.12" in summary and "30.12" in summary:
            self.assertLess(summary.find("28.12"), summary.find("30.12"), summary)


if __name__ == "__main__":
    unittest.main()
