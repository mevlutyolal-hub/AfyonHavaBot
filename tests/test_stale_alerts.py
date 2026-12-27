import json
import os
import subprocess
import unittest
from datetime import datetime, timedelta

import pandas as pd
import pytz

import main as weather_main
from station_alerts import (
    build_station_alerts_from_hours,
    remaining_hourly_entries,
    resolve_hour_datetime,
)


TZ = pytz.timezone("Europe/Istanbul")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX_HTML = os.path.join(ROOT, "docs", "index.html")
SW_JS = os.path.join(ROOT, "docs", "sw.js")
FORECAST_JS = os.path.join(ROOT, "docs", "forecast_now.js")
WEATHER_JSON = os.path.join(ROOT, "docs", "weather_data.json")


def _hour(time, day, temp=6.0, precip=0.0, snow=0.0, wind=8, wind_dir="D", phase=None):
    if phase is None:
        if precip >= 0.15:
            phase = "SNOW" if snow >= 0.05 and temp < 0.8 else ("MIX" if snow >= 0.05 else "RAIN")
        else:
            phase = "NONE"
    return {
        "time": time,
        "day": day,
        "temp": temp,
        "precip": precip,
        "snow": snow,
        "wind": wind,
        "wind_dir": wind_dir,
        "phase": phase,
    }


def _emirdag_like_hours():
    hours = [
        _hour("17:00", "27.12", temp=6.6, precip=0.4, phase="RAIN"),
        _hour("18:00", "27.12", temp=6.2, precip=0.4, phase="RAIN"),
        _hour("19:00", "27.12", temp=6.0, precip=0.3, phase="RAIN"),
        _hour("20:00", "27.12", temp=5.8, precip=0.3, phase="RAIN"),
        _hour("21:00", "27.12", temp=5.6, precip=0.3, phase="RAIN"),
        _hour("22:00", "27.12", temp=5.3, precip=0.0, phase="NONE"),
        _hour("23:00", "27.12", temp=4.8, precip=0.1, phase="NONE"),
        _hour("00:00", "28.12", temp=4.1, precip=0.0, phase="NONE"),
    ]
    return hours


def _node_eval(script):
    out = subprocess.check_output(["node", "-e", script], cwd=ROOT, text=True)
    return json.loads(out)


class RemainingHourTests(unittest.TestCase):
    def test_drops_past_hour_after_forecast_run(self):
        now = TZ.localize(datetime(2026, 12, 27, 18, 14))
        remaining = remaining_hourly_entries(_emirdag_like_hours(), now)
        self.assertEqual(remaining[0]["time"], "18:00")
        self.assertNotIn("17:00", [h["time"] for h in remaining])

    def test_midnight_rollover_keeps_new_day_hours(self):
        hours = [
            _hour("23:00", "27.12", precip=0.4, phase="RAIN"),
            _hour("00:00", "28.12", precip=0.3, phase="RAIN"),
            _hour("01:00", "28.12", precip=0.0, phase="NONE"),
        ]
        now = TZ.localize(datetime(2026, 12, 28, 0, 12))
        remaining = remaining_hourly_entries(hours, now)
        self.assertEqual([h["time"] for h in remaining], ["00:00", "01:00"])
        self.assertEqual(remaining[0]["day"], "28.12")

    def test_year_boundary_resolves_december_and_january(self):
        now = datetime(2027, 1, 1, 0, 20)
        dec = resolve_hour_datetime(_hour("23:00", "31.12"), now)
        jan = resolve_hour_datetime(_hour("00:00", "01.01"), now)
        self.assertEqual(dec, datetime(2026, 12, 31, 23, 0))
        self.assertEqual(jan, datetime(2027, 1, 1, 0, 0))
        remaining = remaining_hourly_entries(
            [_hour("23:00", "31.12"), _hour("00:00", "01.01"), _hour("01:00", "01.01")],
            TZ.localize(now),
        )
        self.assertEqual([h["day"] + " " + h["time"] for h in remaining], ["01.01 00:00", "01.01 01:00"])

    def test_month_boundary_without_year_change(self):
        now = TZ.localize(datetime(2026, 12, 1, 0, 5))
        remaining = remaining_hourly_entries(
            [_hour("23:00", "30.11"), _hour("00:00", "01.12"), _hour("01:00", "01.12")],
            now,
        )
        self.assertEqual([h["time"] for h in remaining], ["00:00", "01:00"])


class StationAlertLogicTests(unittest.TestCase):
    def test_emirdag_at_1814_reports_ongoing_rain_until_22(self):
        now = TZ.localize(datetime(2026, 12, 27, 18, 14))
        live = {"hadise": "Y", "temp": 6.7, "precip": 2.2}
        alerts = build_station_alerts_from_hours("Emirdağ", _emirdag_like_hours(), live, now)
        self.assertTrue(alerts)
        rain = alerts[0]
        self.assertEqual(rain["title"], "Yağış Sürüyor")
        self.assertIn("22:00", rain["detail"])
        self.assertNotIn("17:00", rain["detail"])
        self.assertNotIn("Başlamak", rain["title"])

    def test_upcoming_rain_uses_future_hour_not_past(self):
        hours = [
            _hour("17:00", "27.12", precip=0.0, phase="NONE"),
            _hour("18:00", "27.12", precip=0.0, phase="NONE"),
            _hour("19:00", "27.12", precip=0.4, phase="RAIN"),
            _hour("20:00", "27.12", precip=0.3, phase="RAIN"),
        ]
        now = TZ.localize(datetime(2026, 12, 27, 18, 14))
        alerts = build_station_alerts_from_hours("Emirdağ", hours, {"hadise": "CB", "temp": 7.0}, now)
        self.assertEqual(alerts[0]["title"], "Yağış Beklentisi")
        self.assertIn("modeller önümüzdeki saatlerde", alerts[0]["detail"])
        self.assertNotIn("17:00", alerts[0]["detail"])
        self.assertNotIn("18:00", alerts[0]["detail"])
        self.assertNotIn("Sürüyor", alerts[0]["title"])

    def test_upcoming_rain_without_live_obs_keeps_future_hour(self):
        hours = [
            _hour("18:00", "27.12", precip=0.0, phase="NONE"),
            _hour("19:00", "27.12", precip=0.4, phase="RAIN"),
        ]
        now = TZ.localize(datetime(2026, 12, 27, 18, 14))
        alerts = build_station_alerts_from_hours("Emirdağ", hours, None, now)
        self.assertEqual(alerts[0]["title"], "Yağış Başlamak Üzere")
        self.assertIn("19:00", alerts[0]["detail"])

    def test_current_forecast_hour_rain_is_ongoing_without_live_obs(self):
        now = TZ.localize(datetime(2026, 12, 27, 18, 14))
        alerts = build_station_alerts_from_hours("Emirdağ", _emirdag_like_hours(), None, now)
        self.assertEqual(alerts[0]["title"], "Yağış Sürüyor")
        self.assertIn("22:00", alerts[0]["detail"])

    def test_snow_and_mix_use_ongoing_wording(self):
        now = TZ.localize(datetime(2026, 12, 27, 18, 14))
        snow_hours = [
            _hour("17:00", "27.12", temp=-1.0, precip=0.4, snow=0.4, phase="SNOW"),
            _hour("18:00", "27.12", temp=-1.2, precip=0.3, snow=0.3, phase="SNOW"),
            _hour("19:00", "27.12", temp=-1.0, precip=0.0, snow=0.0, phase="NONE"),
        ]
        snow_alerts = build_station_alerts_from_hours("Bayat", snow_hours, {"hadise": "K"}, now)
        self.assertEqual(snow_alerts[0]["title"], "Kar Yağışı Sürüyor")
        self.assertIn("19:00", snow_alerts[0]["detail"])

        mix_hours = [
            _hour("18:00", "27.12", temp=1.2, precip=0.4, snow=0.2, phase="MIX"),
            _hour("19:00", "27.12", temp=1.4, precip=0.0, snow=0.0, phase="NONE"),
        ]
        mix_alerts = build_station_alerts_from_hours("Bayat", mix_hours, {"hadise": "YKY"}, now)
        self.assertEqual(mix_alerts[0]["title"], "Karla Karışık Yağış Sürüyor")
        self.assertIn("19:00", mix_alerts[0]["detail"])

    def test_frost_and_wind_ignore_past_hours(self):
        hours = [
            _hour("16:00", "27.12", temp=-6.0, wind=42, wind_dir="K", phase="NONE"),
            _hour("17:00", "27.12", temp=-5.0, wind=36, wind_dir="K", phase="NONE"),
            _hour("18:00", "27.12", temp=1.5, wind=10, wind_dir="D", phase="NONE"),
            _hour("19:00", "27.12", temp=1.2, wind=9, wind_dir="D", phase="NONE"),
        ]
        now = TZ.localize(datetime(2026, 12, 27, 18, 14))
        alerts = build_station_alerts_from_hours("Emirdağ", hours, {"hadise": "A", "temp": 1.6}, now)
        titles = [a["title"] for a in alerts]
        self.assertFalse(any("Don" in t or "Rüzgar" in t for t in titles))

    def test_build_station_alerts_from_dataframe_skips_past_upcoming_hour(self):
        start = datetime(2026, 12, 27, 17, 0)
        times = [start + timedelta(hours=i) for i in range(8)]
        df = pd.DataFrame({
            "time": times,
            "temp": [6.0] * 8,
            "precip": [0.4, 0.4, 0.3, 0.3, 0.3, 0.0, 0.1, 0.0],
            "rain": [0.4, 0.4, 0.3, 0.3, 0.3, 0.0, 0.1, 0.0],
            "snow": [0.0] * 8,
            "wind": [12.0] * 8,
            "wind_dir": [90.0] * 8,
        })
        now = TZ.localize(datetime(2026, 12, 27, 18, 14))
        alerts = weather_main.build_station_alerts("Emirdağ", {"hourly": df}, {"hadise": "Y", "temp": 6.7}, now)
        self.assertEqual(alerts[0]["title"], "Yağış Sürüyor")
        self.assertNotIn("17:00", alerts[0]["detail"])

    def _bolvadin_hours(self):
        return [
            _hour("18:00", "27.12", temp=6.0, precip=0.4, phase="RAIN"),
            _hour("19:00", "27.12", temp=5.7, precip=0.3, phase="RAIN"),
            _hour("20:00", "27.12", temp=5.5, precip=0.3, phase="RAIN"),
            _hour("21:00", "27.12", temp=5.2, precip=0.2, phase="RAIN"),
            _hour("22:00", "27.12", temp=4.9, precip=0.1, phase="NONE"),
            _hour("23:00", "27.12", temp=4.6, precip=0.1, phase="RAIN"),
            _hour("00:00", "28.12", temp=4.4, precip=0.1, phase="NONE"),
            _hour("01:00", "28.12", temp=4.1, precip=0.0, phase="NONE"),
        ]

    def test_bolvadin_fresh_clear_obs_does_not_claim_ongoing_rain(self):
        now = TZ.localize(datetime(2026, 12, 27, 19, 3))
        live = {
            "hadise": "A",
            "temp": 6.4,
            "precip": 0.2,
            "obs_iso": "2026-12-27T18:58:00+03:00",
            "obs_clock": "18:58",
        }
        alerts = build_station_alerts_from_hours("Bolvadin", self._bolvadin_hours(), live, now)
        self.assertTrue(alerts)
        rain = alerts[0]
        self.assertEqual(rain["title"], "Yağış Beklentisi")
        self.assertEqual(
            rain["detail"],
            "Canlı gözlem yağış göstermiyor; modeller önümüzdeki saatlerde hafif yağmur bekliyor.",
        )
        self.assertNotIn("Sürüyor", rain["title"])
        self.assertNotIn("devam ediyor", rain["detail"])
        self.assertNotIn("19:00", rain["detail"])
        self.assertNotIn("22:00", rain["detail"])

    def test_stale_clear_obs_falls_back_to_forecast_ongoing(self):
        now = TZ.localize(datetime(2026, 12, 27, 19, 3))
        live = {
            "hadise": "A",
            "temp": 6.4,
            "obs_iso": "2026-12-27T17:00:00+03:00",
        }
        alerts = build_station_alerts_from_hours("Bolvadin", self._bolvadin_hours(), live, now)
        self.assertEqual(alerts[0]["title"], "Yağış Sürüyor")
        self.assertIn("01:00", alerts[0]["detail"])
        self.assertNotIn("22:00", alerts[0]["detail"])

    def test_avdan_without_live_sensor_keeps_forecast_ongoing(self):
        now = TZ.localize(datetime(2026, 12, 27, 19, 3))
        alerts = build_station_alerts_from_hours("Avdan (Kemerkaya)", self._bolvadin_hours(), None, now)
        self.assertEqual(alerts[0]["title"], "Yağış Sürüyor")
        self.assertIn("01:00", alerts[0]["detail"])


class FrontendForecastNowTests(unittest.TestCase):
    def test_index_uses_current_hour_helpers(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        self.assertIn("./forecast_now.js", html)
        self.assertIn("function activeHourly(locData)", html)
        self.assertIn("AfyonForecastNow.buildStationAlerts", html)
        self.assertIn("hoursNow.slice(0, 24)", html)
        self.assertIn("activeHourly(locData).slice(0, 48)", html)
        self.assertNotIn("locData.hourly_48h.slice(0, 24)", html)

    def test_service_worker_caches_forecast_now_as_v29(self):
        with open(SW_JS, encoding="utf-8") as f:
            sw = f.read()
        self.assertIn("afyonhava-v29", sw)
        self.assertIn("./forecast_now.js", sw)
        self.assertIn("./agri.js", sw)
        self.assertNotIn("afyonhava-v28", sw)
        self.assertNotIn("afyonhava-v27", sw)
        self.assertNotIn("afyonhava-v26", sw)
        self.assertNotIn("afyonhava-v23", sw)
        self.assertNotIn("afyonhava-v22", sw)
        self.assertNotIn("afyonhava-v21", sw)

    def test_js_remaining_hours_and_emirdag_banner(self):
        script = r"""
const Forecast = require(%s);
const hours = %s;
const now = { year: 2026, month: 12, day: 27, hour: 18, minute: 14, second: 0 };
const remaining = Forecast.remainingHourly(hours, now);
const alerts = Forecast.buildStationAlerts('Emirdağ', hours, { hadise: 'Y', temp: 6.7 }, now);
const midnight = Forecast.remainingHourly([
  { time: '23:00', day: '31.12', precip: 0.2, phase: 'RAIN' },
  { time: '00:00', day: '01.01', precip: 0.2, phase: 'RAIN' },
  { time: '01:00', day: '01.01', precip: 0.0, phase: 'NONE' }
], { year: 2027, month: 1, day: 1, hour: 0, minute: 12, second: 0 });
const upcoming = Forecast.buildStationAlerts('Emirdağ', [
  { time: '17:00', day: '27.12', precip: 0.0, phase: 'NONE', temp: 7, wind: 8, wind_dir: 'D' },
  { time: '18:00', day: '27.12', precip: 0.0, phase: 'NONE', temp: 7, wind: 8, wind_dir: 'D' },
  { time: '19:00', day: '27.12', precip: 0.4, phase: 'RAIN', temp: 6, wind: 8, wind_dir: 'D' }
], { hadise: 'CB' }, now);
process.stdout.write(JSON.stringify({
  first: remaining[0] && remaining[0].time,
  titles: alerts.map(a => a.title),
  detail: alerts[0] && alerts[0].detail,
  midnight: midnight.map(h => h.day + ' ' + h.time),
  upcomingTitle: upcoming[0] && upcoming[0].title,
  upcomingDetail: upcoming[0] && upcoming[0].detail
}));
""" % (json.dumps(FORECAST_JS), json.dumps(_emirdag_like_hours()))
        data = _node_eval(script)
        self.assertEqual(data["first"], "18:00")
        self.assertEqual(data["titles"][0], "Yağış Sürüyor")
        self.assertIn("22:00", data["detail"])
        self.assertNotIn("17:00", data["detail"])
        self.assertEqual(data["midnight"], ["01.01 00:00", "01.01 01:00"])
        self.assertEqual(data["upcomingTitle"], "Yağış Beklentisi")
        self.assertIn("hafif yağmur", data["upcomingDetail"])
        self.assertNotIn("19:00", data["upcomingDetail"])

    def test_live_json_emirdag_banner_does_not_announce_a_past_hour(self):
        with open(WEATHER_JSON, encoding="utf-8") as f:
            payload = json.load(f)
        loc = payload["locations"]["Emirdağ"]
        live = payload.get("live_mgm", {}).get("Emirdağ")
        now = TZ.localize(datetime(2026, 12, 27, 18, 14))
        remaining = remaining_hourly_entries(loc["hourly_48h"], now)
        if not remaining:
            self.skipTest("Emirdağ hourly fixture is older than 18:14 on 27.12.2026")
        remaining_keys = {(h.get("day"), h.get("time")) for h in remaining}
        self.assertNotIn(("27.12", "17:00"), remaining_keys)
        alerts = build_station_alerts_from_hours("Emirdağ", loc["hourly_48h"], live, now)
        for alert in alerts:
            self.assertNotIn("17:00 itibarıyla", alert.get("detail") or "")

    def test_js_bolvadin_clear_obs_uses_forecast_possibility(self):
        hours = [
            {"time": "19:00", "day": "27.12", "precip": 0.3, "phase": "RAIN", "temp": 5.7, "wind": 14, "wind_dir": "D"},
            {"time": "20:00", "day": "27.12", "precip": 0.3, "phase": "RAIN", "temp": 5.5, "wind": 14, "wind_dir": "D"},
            {"time": "21:00", "day": "27.12", "precip": 0.2, "phase": "RAIN", "temp": 5.2, "wind": 14, "wind_dir": "D"},
            {"time": "22:00", "day": "27.12", "precip": 0.1, "phase": "NONE", "temp": 4.9, "wind": 13, "wind_dir": "D"},
            {"time": "23:00", "day": "27.12", "precip": 0.1, "phase": "RAIN", "temp": 4.6, "wind": 12, "wind_dir": "D"},
            {"time": "00:00", "day": "28.12", "precip": 0.1, "phase": "NONE", "temp": 4.4, "wind": 10, "wind_dir": "D"},
            {"time": "01:00", "day": "28.12", "precip": 0.0, "phase": "NONE", "temp": 4.1, "wind": 7, "wind_dir": "D"},
        ]
        script = r"""
const Forecast = require(%s);
const hours = %s;
const now = { year: 2026, month: 12, day: 27, hour: 19, minute: 3, second: 0 };
const live = { hadise: 'A', temp: 6.4, precip: 0.2, obs_iso: '2026-12-27T18:58:00+03:00' };
const alerts = Forecast.buildStationAlerts('Bolvadin', hours, live, now);
const raining = Forecast.buildStationAlerts('Bolvadin', hours, { hadise: 'Y', obs_iso: '2026-12-27T18:58:00+03:00' }, now);
process.stdout.write(JSON.stringify({
  title: alerts[0] && alerts[0].title,
  detail: alerts[0] && alerts[0].detail,
  rainTitle: raining[0] && raining[0].title,
  rainDetail: raining[0] && raining[0].detail
}));
""" % (json.dumps(FORECAST_JS), json.dumps(hours))
        data = _node_eval(script)
        self.assertEqual(data["title"], "Yağış Beklentisi")
        self.assertIn("hafif yağmur", data["detail"])
        self.assertNotIn("devam ediyor", data["detail"])
        self.assertEqual(data["rainTitle"], "Yağış Sürüyor")
        self.assertIn("01:00", data["rainDetail"])
        self.assertNotIn("22:00", data["rainDetail"])


if __name__ == "__main__":
    unittest.main()
