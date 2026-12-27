import json
import os
import subprocess
import unittest
from datetime import datetime, timedelta


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGRI_JS = os.path.join(ROOT, "docs", "agri.js")
FORECAST_JS = os.path.join(ROOT, "docs", "forecast_now.js")
INDEX_HTML = os.path.join(ROOT, "docs", "index.html")
SW_JS = os.path.join(ROOT, "docs", "sw.js")
WEATHER_JSON = os.path.join(ROOT, "docs", "weather_data.json")


def _hours(start, count, **overrides):
    rows = []
    cursor = start
    for _ in range(count):
        row = {
            "time": cursor.strftime("%H:%M"),
            "day": cursor.strftime("%d.%m"),
            "temp": 8.0,
            "precip": 0.0,
            "snow": 0.0,
            "wind": 6.0,
            "gust": 10.0,
            "humidity": 60.0,
            "phase": "NONE",
        }
        row.update(overrides)
        rows.append(row)
        cursor += timedelta(hours=1)
    return rows


def _run_agri(script, extra=None):
    payload = extra or {}
    node = r"""
const Agri = require(process.argv[1]);
const Forecast = require(process.argv[2]);
global.AfyonForecastNow = Forecast;
const input = JSON.parse(process.argv[3]);
""" + script
    result = subprocess.run(
        ["node", "-e", node, AGRI_JS, FORECAST_JS, json.dumps(payload)],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


class AgriLogicTests(unittest.TestCase):
    def test_station_crop_lists_match_regional_production(self):
        payload = _run_agri(
            """
const out = {
  emirdag: Agri.cropsForStation('Emirdağ').map(c => c.id),
  bolvadin: Agri.cropsForStation('Bolvadin').map(c => c.id),
  bayat: Agri.cropsForStation('Bayat').map(c => c.id),
  kemerkaya: Agri.cropsForStation('Kemerkaya').map(c => c.id),
  avdan: Agri.cropsForStation('Avdan (Kemerkaya)').map(c => c.id),
};
process.stdout.write(JSON.stringify(out));
"""
        )
        self.assertEqual(payload["emirdag"], ["bugday", "arpa", "pancar", "patates", "aycicegi", "hashas", "misir"])
        self.assertIn("pancar", payload["bolvadin"])
        self.assertIn("hashas", payload["bolvadin"])
        self.assertIn("misir", payload["bolvadin"])
        self.assertEqual(payload["bayat"][0], "bugday")
        self.assertIn("visne", payload["bayat"])
        self.assertIn("misir", payload["bayat"])
        self.assertEqual(payload["kemerkaya"], payload["bolvadin"])
        self.assertEqual(payload["avdan"], payload["bolvadin"])
        for station in ("emirdag", "bolvadin", "bayat", "kemerkaya", "avdan"):
            self.assertIn("misir", payload[station])

    def test_december_stages_are_winter_for_cereals_and_poppy(self):
        payload = _run_agri(
            """
process.stdout.write(JSON.stringify({
  bugday: Agri.cropStage('bugday', 12),
  arpa: Agri.cropStage('arpa', 12),
  hashas: Agri.cropStage('hashas', 12),
  pancar: Agri.cropStage('pancar', 12),
  patates: Agri.cropStage('patates', 12),
  aycicegi: Agri.cropStage('aycicegi', 12),
  misir: Agri.cropStage('misir', 12),
  visne: Agri.cropStage('visne', 12),
  visneApril: Agri.cropStage('visne', 4),
  bugdayJuly: Agri.cropStage('bugday', 7),
}));
"""
        )
        self.assertEqual(payload["bugday"]["id"], "kis")
        self.assertEqual(payload["arpa"]["id"], "kis")
        self.assertEqual(payload["hashas"]["id"], "kis")
        self.assertEqual(payload["pancar"]["id"], "gec")
        self.assertEqual(payload["pancar"]["label"], "Geç hasat")
        self.assertEqual(payload["patates"]["id"], "sonrasi")
        self.assertEqual(payload["aycicegi"]["id"], "sonrasi")
        self.assertEqual(payload["misir"]["id"], "gec")
        self.assertEqual(payload["visne"]["id"], "dinlenme")
        self.assertEqual(payload["visneApril"]["id"], "cicek")
        self.assertEqual(payload["bugdayJuly"]["id"], "hasat")

    def test_report_uses_istanbul_month_and_remaining_hours(self):
        start = datetime(2026, 12, 27, 16, 0)
        hours = _hours(start, 48, temp=4.0, humidity=70.0, precip=0.0, phase="NONE")
        hours[20]["temp"] = -1.2
        payload = _run_agri(
            """
const report = Agri.buildReport({
  station: 'Emirdağ',
  nowParts: { year: 2026, month: 12, day: 27, hour: 16, minute: 0, second: 0 },
  hours: input.hours,
  locData: {
    hourly_48h: input.hours,
    daily: [
      { total_precip: 5.7, total_snow: 0.3 },
      { total_precip: 0.7, total_snow: 0.0 },
      { total_precip: 1.3, total_snow: 0.2 },
      { total_precip: 0.0, total_snow: 0.0 },
      { total_precip: 0.0, total_snow: 0.0 }
    ],
    precip_stats: { today_mm: 3.8, week_mm: 7.0 }
  },
  liveEntry: { temp: 6.0, humidity: 98, precip: 3.8 },
  displayFeels: 3.8
});
process.stdout.write(JSON.stringify({
  month: report.month,
  summary: report.summary,
  frost: report.frost,
  spray: report.spray,
  field: report.field,
  irrigation: report.irrigation,
  moisture: report.moisture,
  crops: report.crops.map(c => ({ id: c.id, stageId: c.stageId, advice: c.advice })),
  feelsLine: report.feelsLine,
  disclaimer: report.disclaimer
}));
""",
            {"hours": hours},
        )
        self.assertEqual(payload["month"], 12)
        self.assertNotIn("Don bekleniyor", payload["summary"])
        self.assertLessEqual(len(payload["summary"]), 36)
        self.assertEqual(payload["frost"]["level"], "hafif")
        self.assertFalse(payload["spray"]["suitable"])
        self.assertIn("soğuk", payload["spray"]["reason"].lower())
        self.assertIn(payload["field"]["level"], ("sinirli", "uygun"))
        self.assertTrue(payload["crops"])
        self.assertEqual(payload["crops"][0]["stageId"], "kis")
        self.assertIn("kış", payload["crops"][0]["advice"].lower())
        self.assertEqual(payload["feelsLine"], "Hissedilen 3.8°C")
        self.assertEqual(payload["disclaimer"], "Genel bilgidir; ilaç önerisi içermez.")

    def test_april_sour_cherry_frost_is_alert(self):
        start = datetime(2026, 4, 12, 8, 0)
        hours = _hours(start, 48, temp=6.0, humidity=70.0)
        hours[16]["temp"] = -1.5
        payload = _run_agri(
            """
const report = Agri.buildReport({
  station: 'Bayat',
  nowParts: { year: 2026, month: 4, day: 12, hour: 8, minute: 0, second: 0 },
  hours: input.hours,
  locData: { hourly_48h: input.hours, daily: [{ total_precip: 0, total_snow: 0 }], precip_stats: { week_mm: 2 } },
  displayFeels: 5.0
});
const visne = report.crops.find(c => c.id === 'visne');
process.stdout.write(JSON.stringify({ visne, frost: report.frost.level }));
""",
            {"hours": hours},
        )
        self.assertEqual(payload["frost"], "hafif")
        self.assertEqual(payload["visne"]["stageId"], "cicek")
        self.assertEqual(payload["visne"]["tone"], "alert")
        self.assertIn("don", payload["visne"]["advice"].lower())

    def test_july_harvest_rain_warns_wheat(self):
        start = datetime(2026, 7, 18, 9, 0)
        hours = _hours(start, 48, temp=24.0, humidity=55.0, precip=0.0)
        for i in range(6, 12):
            hours[i]["precip"] = 1.2
            hours[i]["phase"] = "RAIN"
        payload = _run_agri(
            """
const report = Agri.buildReport({
  station: 'Emirdağ',
  nowParts: { year: 2026, month: 7, day: 18, hour: 9, minute: 0, second: 0 },
  hours: input.hours,
  locData: {
    hourly_48h: input.hours,
    daily: [{ total_precip: 7.2, total_snow: 0 }, { total_precip: 0, total_snow: 0 }],
    precip_stats: { week_mm: 8 }
  },
  displayFeels: 24
});
const bugday = report.crops.find(c => c.id === 'bugday');
process.stdout.write(JSON.stringify({ bugday, field: report.field }));
""",
            {"hours": hours},
        )
        self.assertEqual(payload["bugday"]["stageId"], "hasat")
        self.assertIn("yağış", payload["bugday"]["advice"].lower())
        self.assertEqual(payload["field"]["level"], "uygun-degil")

    def test_summer_dry_heat_asks_for_irrigation_watch(self):
        start = datetime(2026, 8, 10, 10, 0)
        hours = _hours(start, 48, temp=31.0, humidity=32.0, wind=8.0)
        payload = _run_agri(
            """
const report = Agri.buildReport({
  station: 'Bolvadin',
  nowParts: { year: 2026, month: 8, day: 10, hour: 10, minute: 0, second: 0 },
  hours: input.hours,
  locData: {
    hourly_48h: input.hours,
    daily: [
      { total_precip: 0, total_snow: 0 },
      { total_precip: 0, total_snow: 0 },
      { total_precip: 0, total_snow: 0 },
      { total_precip: 0, total_snow: 0 },
      { total_precip: 0, total_snow: 0 }
    ],
    precip_stats: { week_mm: 1.0, today_mm: 0 }
  },
  displayFeels: 33
});
process.stdout.write(JSON.stringify({
  irrigation: report.irrigation,
  pancar: report.crops.find(c => c.id === 'pancar')
}));
""",
            {"hours": hours},
        )
        self.assertIn(payload["irrigation"]["level"], ("gerekli", "izleyin"))
        self.assertEqual(payload["pancar"]["stageId"], "kok")
        self.assertTrue(
            "su" in payload["pancar"]["advice"].lower() or "nem" in payload["pancar"]["advice"].lower()
        )

    def test_frontend_falls_back_without_new_backend_fields(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        self.assertIn("AfyonAgri.buildReport", html)
        self.assertIn("fallbackAgri(locData)", html)
        self.assertIn("activeHourly(locData)", html)
        with open(WEATHER_JSON, encoding="utf-8") as f:
            data = json.load(f)
        loc = data["locations"]["Emirdağ"]
        self.assertIn("hourly_48h", loc)
        self.assertIn("daily", loc)
        report = _run_agri(
            """
const report = Agri.buildReport({
  station: 'Emirdağ',
  nowParts: { year: 2026, month: 12, day: 27, hour: 19, minute: 0, second: 0 },
  locData: input.loc,
  liveEntry: input.live,
  displayFeels: 3.8
});
process.stdout.write(JSON.stringify({
  ok: !!report,
  crops: report.crops.length,
  summary: report.summary
}));
""",
            {"loc": loc, "live": data["live_mgm"]["Emirdağ"]},
        )
        self.assertTrue(report["ok"])
        self.assertGreaterEqual(report["crops"], 7)
        self.assertTrue(report["summary"])

    def test_null_live_fields_are_missing_not_zero(self):
        start = datetime(2026, 12, 27, 19, 0)
        hours = _hours(start, 48, temp=3.4, humidity=88.0, precip=0.0)
        payload = _run_agri(
            """
process.stdout.write(JSON.stringify({
  none: Agri.finite(null),
  undef: Agri.finite(undefined),
  empty: Agri.finite(''),
  blank: Agri.finite('  '),
  zero: Agri.finite(0),
  wxMissingLive: Agri.buildWeatherContext({
    nowParts: { year: 2026, month: 12, day: 27, hour: 19, minute: 0, second: 0 },
    hours: input.hours,
    locData: { hourly_48h: input.hours, daily: [{ t_min: 1, t_max: 5, total_precip: 5.6, total_snow: 0 }], precip_stats: { today_mm: 5.6, week_mm: 8.1 } },
    liveEntry: null
  }),
  wxNullFields: Agri.buildWeatherContext({
    nowParts: { year: 2026, month: 12, day: 27, hour: 19, minute: 0, second: 0 },
    hours: input.hours,
    locData: { hourly_48h: input.hours, daily: [{ t_min: 1, t_max: 5, total_precip: 1.0, total_snow: 0 }], precip_stats: { today_mm: 1.2, week_mm: 2.0 } },
    liveEntry: { temp: null, humidity: null, precip: null }
  })
}));
""",
            {"hours": hours},
        )
        self.assertIsNone(payload["none"])
        self.assertIsNone(payload["undef"])
        self.assertIsNone(payload["empty"])
        self.assertIsNone(payload["blank"])
        self.assertEqual(payload["zero"], 0)
        self.assertEqual(payload["wxMissingLive"]["currentTemp"], 3.4)
        self.assertEqual(payload["wxMissingLive"]["currentHum"], 88)
        self.assertEqual(payload["wxMissingLive"]["todayMm"], 5.6)
        self.assertEqual(payload["wxNullFields"]["currentTemp"], 3.4)
        self.assertEqual(payload["wxNullFields"]["currentHum"], 88)
        self.assertEqual(payload["wxNullFields"]["todayMm"], 1.2)
        self.assertNotEqual(payload["wxMissingLive"]["currentTemp"], 0)
        self.assertNotEqual(payload["wxNullFields"]["todayMm"], 0)

    def test_avdan_without_live_obs_uses_forecast_not_zero(self):
        with open(WEATHER_JSON, encoding="utf-8") as f:
            data = json.load(f)
        self.assertNotIn("Avdan (Kemerkaya)", data.get("live_mgm") or {})
        loc = data["locations"]["Avdan (Kemerkaya)"]
        report = _run_agri(
            """
const wx = Agri.buildWeatherContext({
  station: 'Avdan (Kemerkaya)',
  nowParts: { year: 2026, month: 12, day: 27, hour: 19, minute: 0, second: 0 },
  locData: input.loc,
  liveEntry: null
});
const report = Agri.buildReport({
  station: 'Avdan (Kemerkaya)',
  nowParts: { year: 2026, month: 12, day: 27, hour: 19, minute: 0, second: 0 },
  locData: input.loc,
  liveEntry: null,
  displayFeels: null
});
process.stdout.write(JSON.stringify({
  currentTemp: wx.currentTemp,
  currentHum: wx.currentHum,
  todayMm: wx.todayMm,
  firstTemp: input.loc.hourly_48h[0].temp,
  firstHum: input.loc.hourly_48h[0].humidity,
  statsToday: input.loc.precip_stats.today_mm,
  feelsLine: report.feelsLine,
  summary: report.summary
}));
""",
            {"loc": loc},
        )
        self.assertEqual(report["currentTemp"], report["firstTemp"])
        self.assertEqual(report["currentHum"], report["firstHum"])
        self.assertEqual(report["todayMm"], report["statsToday"])
        self.assertNotEqual(report["currentTemp"], 0)
        self.assertNotEqual(report["currentHum"], 0)
        self.assertEqual(report["feelsLine"], "")

    def test_trace_drizzle_does_not_trigger_waterlogging(self):
        start = datetime(2026, 12, 27, 19, 0)
        hours = _hours(start, 48, temp=5.0, humidity=91.0, precip=0.0, phase="NONE")
        for i in range(6):
            hours[i]["precip"] = 0.25
            hours[i]["phase"] = "RAIN"
        payload = _run_agri(
            """
const report = Agri.buildReport({
  station: 'Bolvadin',
  nowParts: { year: 2026, month: 12, day: 27, hour: 19, minute: 0, second: 0 },
  hours: input.hours,
  locData: {
    hourly_48h: input.hours,
    daily: [
      { t_min: 4, t_max: 6, total_precip: 1.5, total_snow: 0 },
      { t_min: 3, t_max: 7, total_precip: 0.4, total_snow: 0 },
      { t_min: 0, t_max: 6, total_precip: 0.2, total_snow: 0 },
      { t_min: -1, t_max: 5, total_precip: 0, total_snow: 0 },
      { t_min: -2, t_max: 6, total_precip: 0, total_snow: 0 }
    ],
    precip_stats: { today_mm: 0.2, week_mm: 0.3 }
  },
  liveEntry: { temp: 5.5, humidity: 91, precip: 0.2 }
});
process.stdout.write(JSON.stringify({
  field: report.field,
  moisture: report.moisture,
  crops: report.crops.map(c => c.advice),
  wetSoil: report.weather.wetSoil
}));
""",
            {"hours": hours},
        )
        self.assertFalse(payload["wetSoil"])
        self.assertNotEqual(payload["field"]["level"], "uygun-degil")
        joined = " ".join(payload["crops"]).lower()
        self.assertNotIn("su altında", joined)
        self.assertNotIn("su uzun süre", joined)
        self.assertNotIn("su birike", joined)
        self.assertNotEqual(payload["moisture"]["level"], "yuksek")

    def test_bolvadin_light_drizzle_is_not_waterlogging(self):
        with open(WEATHER_JSON, encoding="utf-8") as f:
            data = json.load(f)
        loc = data["locations"]["Bolvadin"]
        live = data["live_mgm"]["Bolvadin"]
        payload = _run_agri(
            """
const report = Agri.buildReport({
  station: 'Bolvadin',
  nowParts: { year: 2026, month: 12, day: 27, hour: 19, minute: 0, second: 0 },
  locData: input.loc,
  liveEntry: input.live,
  displayFeels: 4.0
});
process.stdout.write(JSON.stringify({
  field: report.field,
  moisture: report.moisture,
  crops: report.crops.map(c => c.advice),
  week: input.loc.precip_stats.week_mm,
  today: input.live.precip
}));
""",
            {"loc": loc, "live": live},
        )
        self.assertLessEqual(payload["today"], 0.5)
        self.assertLessEqual(payload["week"], 1.0)
        self.assertNotEqual(payload["field"]["level"], "uygun-degil")
        joined = " ".join(payload["crops"]).lower()
        self.assertNotIn("su altında", joined)
        self.assertNotIn("su uzun süre", joined)
        self.assertNotIn("su birike", joined)
        self.assertNotEqual(payload["moisture"]["level"], "yuksek")

    def test_wheat_and_barley_advice_differ_and_match_stage(self):
        payload = _run_agri(
            """
const winter = { min5d: -5.2, max5d: 6, precip24: 1.2, precip48: 2.0, precip5d: 6, accumMm: 8, recentMm: 6, lightRain: true, wetSoil: false, moistSoil: true, snow: false, humid: true, humidity24: 90, heat: false, windy: false, maxWind: 12, currentTemp: 4 };
const sapa = Object.assign({}, winter, { lightRain: false, moistSoil: false });
process.stdout.write(JSON.stringify({
  wheatWinter: Agri.buildReport({ station: 'Emirdağ', nowParts: { year: 2026, month: 12, day: 27, hour: 10, minute: 0, second: 0 }, hours: input.hours, locData: { hourly_48h: input.hours, daily: input.daily, precip_stats: { week_mm: 6, today_mm: 1 } } }).crops.find(c => c.id === 'bugday'),
  barleyWinter: Agri.buildReport({ station: 'Emirdağ', nowParts: { year: 2026, month: 12, day: 27, hour: 10, minute: 0, second: 0 }, hours: input.hours, locData: { hourly_48h: input.hours, daily: input.daily, precip_stats: { week_mm: 6, today_mm: 1 } } }).crops.find(c => c.id === 'arpa'),
  wheatApril: Agri.cropStage('bugday', 4),
  barleyApril: Agri.cropStage('arpa', 4),
  barleyMay: Agri.cropStage('arpa', 5),
  wheatJune: Agri.cropStage('bugday', 6),
  barleyJune: Agri.cropStage('arpa', 6),
  barleyJuly: Agri.cropStage('arpa', 7),
  sunflowerJuly: Agri.cropStage('aycicegi', 7)
}));
""",
            {
                "hours": _hours(datetime(2026, 12, 27, 10, 0), 48, temp=4.0, humidity=80.0),
                "daily": [
                    {"t_min": -5.2, "t_max": 6, "total_precip": 1.2, "total_snow": 0},
                    {"t_min": -4.0, "t_max": 5, "total_precip": 0.4, "total_snow": 0},
                    {"t_min": -3.0, "t_max": 5, "total_precip": 0, "total_snow": 0},
                    {"t_min": -2.0, "t_max": 6, "total_precip": 0, "total_snow": 0},
                    {"t_min": -1.0, "t_max": 7, "total_precip": 0, "total_snow": 0},
                ],
            },
        )
        self.assertNotEqual(payload["wheatWinter"]["advice"], payload["barleyWinter"]["advice"])
        self.assertIn("buğday", payload["wheatWinter"]["advice"].lower())
        self.assertIn("arpa", payload["barleyWinter"]["advice"].lower())
        self.assertNotIn("zarar", payload["wheatWinter"]["advice"].lower())
        self.assertEqual(payload["wheatApril"]["id"], "sapa")
        self.assertEqual(payload["barleyApril"]["id"], "sapa")
        self.assertEqual(payload["barleyMay"]["id"], "basak")
        self.assertEqual(payload["wheatJune"]["id"], "dane")
        self.assertEqual(payload["barleyJune"]["id"], "dane")
        self.assertEqual(payload["barleyJuly"]["id"], "hasat")
        self.assertEqual(payload["sunflowerJuly"]["id"], "cicek")

    def test_offseason_winter_advice_uses_current_weather(self):
        payload = _run_agri(
            """
const report = Agri.buildReport({
  station: 'Emirdağ',
  nowParts: { year: 2026, month: 12, day: 27, hour: 10, minute: 0, second: 0 },
  hours: input.hours,
  locData: { hourly_48h: input.hours, daily: input.daily, precip_stats: { week_mm: 7, today_mm: 3 } },
  liveEntry: { temp: 5.5, humidity: 80, precip: 3 }
});
process.stdout.write(JSON.stringify({
  pancar: report.crops.find(c => c.id === 'pancar').advice,
  patates: report.crops.find(c => c.id === 'patates').advice,
  aycicegi: report.crops.find(c => c.id === 'aycicegi').advice
}));
""",
            {
                "hours": _hours(datetime(2026, 12, 27, 10, 0), 48, temp=5.0),
                "daily": [
                    {"t_min": 1, "t_max": 6, "total_precip": 5.0, "total_snow": 0.2},
                    {"t_min": 0, "t_max": 5, "total_precip": 1.0, "total_snow": 0},
                    {"t_min": -1, "t_max": 5, "total_precip": 0, "total_snow": 0},
                    {"t_min": -2, "t_max": 4, "total_precip": 0, "total_snow": 0},
                    {"t_min": -2, "t_max": 5, "total_precip": 0, "total_snow": 0},
                ],
            },
        )
        self.assertIn("sökülmemiş", payload["pancar"].lower())
        self.assertNotIn("hasat döneminde", payload["pancar"].lower())
        self.assertNotIn("tarlada yok", payload["pancar"].lower())
        self.assertNotIn("tarla boş", payload["aycicegi"].lower())
        self.assertNotIn("tarlada yok", payload["aycicegi"].lower())
        self.assertNotEqual(payload["pancar"], payload["aycicegi"])
        self.assertIn("pancar", payload["pancar"].lower())
        self.assertIn("ayçiçeği", payload["aycicegi"].lower())
        self.assertTrue("yağış" in payload["aycicegi"].lower() or "nem" in payload["aycicegi"].lower())
        self.assertIn("hasadı", payload["patates"].lower())
        self.assertNotIn("patates depoda", payload["patates"].lower())
        self.assertNotIn("ilkbahar", payload["patates"].lower())

    def test_stage_wording_matches_sunflower_and_cereal_stages(self):
        payload = _run_agri(
            """
const dryWxHours = input.hours;
function report(month) {
  return Agri.buildReport({
    station: 'Emirdağ',
    nowParts: { year: 2026, month, day: 12, hour: 10, minute: 0, second: 0 },
    hours: dryWxHours,
    locData: {
      hourly_48h: dryWxHours,
      daily: [
        { t_min: 12, t_max: 24, total_precip: 0, total_snow: 0 },
        { t_min: 13, t_max: 25, total_precip: 0, total_snow: 0 },
        { t_min: 12, t_max: 26, total_precip: 0, total_snow: 0 },
        { t_min: 11, t_max: 25, total_precip: 0, total_snow: 0 },
        { t_min: 12, t_max: 24, total_precip: 0, total_snow: 0 }
      ],
      precip_stats: { week_mm: 1, today_mm: 0 }
    }
  });
}
const april = report(4);
const july = report(7);
process.stdout.write(JSON.stringify({
  wheatApril: april.crops.find(c => c.id === 'bugday'),
  sunflowerJuly: july.crops.find(c => c.id === 'aycicegi')
}));
""",
            {"hours": _hours(datetime(2026, 4, 12, 10, 0), 48, temp=16.0, humidity=50.0)},
        )
        wheat = payload["wheatApril"]["advice"].lower()
        sunflower = payload["sunflowerJuly"]["advice"].lower()
        self.assertEqual(payload["wheatApril"]["stageId"], "sapa")
        self.assertIn("sapa", wheat)
        self.assertNotIn("başak döneminde", wheat)
        self.assertEqual(payload["sunflowerJuly"]["stageId"], "cicek")
        self.assertIn("çiçek", sunflower)
        self.assertNotIn("çiçeklenme öncesi", sunflower)
        self.assertNotIn("boylanma", sunflower)

    def test_later_five_day_frost_is_named_in_section_but_mild_winter_frost_does_not_dominate_summary(self):
        start = datetime(2026, 12, 27, 19, 0)
        hours = _hours(start, 48, temp=4.0, humidity=70.0)
        payload = _run_agri(
            """
const report = Agri.buildReport({
  station: 'Emirdağ',
  nowParts: { year: 2026, month: 12, day: 27, hour: 19, minute: 0, second: 0 },
  hours: input.hours,
  locData: {
    hourly_48h: input.hours,
    daily: [
      { date: '27.12 (Sun)', t_min: 3, t_max: 7, total_precip: 1.5, total_snow: 0 },
      { date: '28.12 (Mon)', t_min: 2, t_max: 5, total_precip: 0.4, total_snow: 0 },
      { date: '29.12 (Tue)', t_min: 1, t_max: 5, total_precip: 0, total_snow: 0 },
      { date: '30.12 (Wed)', t_min: 0.4, t_max: 5, total_precip: 0, total_snow: 0 },
      { date: '31.12 (Thu)', t_min: -2.0, t_max: 6, total_precip: 0, total_snow: 0 }
    ],
    precip_stats: { today_mm: 0.4, week_mm: 2.0 }
  },
  liveEntry: { temp: 5.0, humidity: 70, precip: 0.4 }
});
process.stdout.write(JSON.stringify({
  summary: report.summary,
  guidance: report.frost.guidance,
  level: report.frost.level
}));
""",
            {"hours": hours},
        )
        self.assertEqual(payload["level"], "yok")
        self.assertIn("48 saatte don yok", payload["guidance"])
        self.assertIn("Sonrasında don bekleniyor: 31.12 (-2.0°C).", payload["guidance"])
        self.assertNotIn("31.12'de", payload["guidance"])
        self.assertNotIn("31.12'te", payload["guidance"])
        self.assertNotIn("Don bekleniyor", payload["summary"])
        self.assertNotIn("5 günde don", payload["summary"])

    def test_sensitive_crop_frost_summary_names_the_day(self):
        start = datetime(2026, 4, 12, 8, 0)
        hours = _hours(start, 48, temp=6.0, humidity=70.0)
        hours[16]["temp"] = -1.5
        hours[16]["day"] = "12.04"
        payload = _run_agri(
            """
const report = Agri.buildReport({
  station: 'Bayat',
  nowParts: { year: 2026, month: 4, day: 12, hour: 8, minute: 0, second: 0 },
  hours: input.hours,
  locData: {
    hourly_48h: input.hours,
    daily: [{ date: '12.04 (Sun)', t_min: -1.5, t_max: 8, total_precip: 0, total_snow: 0 }],
    precip_stats: { week_mm: 2 }
  }
});
process.stdout.write(JSON.stringify({ summary: report.summary, date: report.frost.date }));
""",
            {"hours": hours},
        )
        self.assertIn("Don bekleniyor:", payload["summary"])
        self.assertIn("-1.5°C", payload["summary"])
        self.assertIn("12.04", payload["summary"])

    def test_october_poppy_sowing_does_not_wait_for_warm_soil(self):
        payload = _run_agri(
            """
const report = Agri.buildReport({
  station: 'Bolvadin',
  nowParts: { year: 2026, month: 10, day: 8, hour: 10, minute: 0, second: 0 },
  hours: input.hours,
  locData: {
    hourly_48h: input.hours,
    daily: [{ date: '08.10 (Thu)', t_min: 4, t_max: 16, total_precip: 0, total_snow: 0 }],
    precip_stats: { week_mm: 3, today_mm: 0 }
  }
});
const hashas = report.crops.find(c => c.id === 'hashas');
process.stdout.write(JSON.stringify(hashas));
""",
            {"hours": _hours(datetime(2026, 10, 8, 10, 0), 48, temp=12.0, humidity=55.0)},
        )
        self.assertEqual(payload["stageId"], "ekim")
        text = payload["advice"].lower()
        self.assertNotIn("toprak ısınmadan", text)
        self.assertNotIn("toprak ısınınca", text)
        self.assertIn("kışlık", text)

    def test_awkward_phrases_are_gone(self):
        with open(os.path.join(ROOT, "docs", "agri.js"), encoding="utf-8") as f:
            src = f.read()
        for phrase in (
            "çiğnenmiş yerlere dikkat edin",
            "geç don sapı yakabilir",
            "tarla sınırlı",
            "dane ıslanmadan biçin",
        ):
            self.assertNotIn(phrase, src)

    def test_misir_stages_and_weather_advice(self):
        payload = _run_agri(
            """
function report(month, hours, daily, stats) {
  return Agri.buildReport({
    station: 'Emirdağ',
    nowParts: { year: 2026, month, day: 12, hour: 10, minute: 0, second: 0 },
    hours,
    locData: { hourly_48h: hours, daily, precip_stats: stats }
  }).crops.find(c => c.id === 'misir');
}
process.stdout.write(JSON.stringify({
  april: Agri.cropStage('misir', 4),
  may: Agri.cropStage('misir', 5),
  june: Agri.cropStage('misir', 6),
  july: Agri.cropStage('misir', 7),
  august: Agri.cropStage('misir', 8),
  september: Agri.cropStage('misir', 9),
  december: Agri.cropStage('misir', 12),
  january: Agri.cropStage('misir', 1),
  february: Agri.cropStage('misir', 2),
  november: Agri.cropStage('misir', 11),
  mayFrost: report(5, input.frostHours, input.frostDaily, { week_mm: 2, today_mm: 0 }),
  julyDry: report(7, input.dryHours, input.dryDaily, { week_mm: 1, today_mm: 0 }),
  augustHeat: report(8, input.heatHours, input.heatDaily, { week_mm: 10, today_mm: 0 }),
  juneWind: report(6, input.windHours, input.windDaily, { week_mm: 10, today_mm: 0 }),
  septemberWet: report(9, input.wetHours, input.wetDaily, { week_mm: 8, today_mm: 2 }),
  decemberWet: report(12, input.winterHours, input.winterDaily, { week_mm: 7, today_mm: 3 }),
  note: Agri.buildReport({
    station: 'Emirdağ',
    nowParts: { year: 2026, month: 12, day: 27, hour: 10, minute: 0, second: 0 },
    hours: input.winterHours,
    locData: { hourly_48h: input.winterHours, daily: input.winterDaily, precip_stats: { week_mm: 7, today_mm: 3 } }
  }).regionNote
}));
""",
            {
                "frostHours": _hours(datetime(2026, 5, 12, 10, 0), 48, temp=6.0, humidity=60.0),
                "frostDaily": [{"date": "12.05 (Tue)", "t_min": -1.0, "t_max": 12, "total_precip": 0, "total_snow": 0}],
                "dryHours": _hours(datetime(2026, 7, 12, 10, 0), 48, temp=28.0, humidity=35.0),
                "dryDaily": [
                    {"date": "12.07 (Sun)", "t_min": 16, "t_max": 30, "total_precip": 0, "total_snow": 0},
                    {"date": "13.07 (Mon)", "t_min": 17, "t_max": 31, "total_precip": 0, "total_snow": 0},
                    {"date": "14.07 (Tue)", "t_min": 16, "t_max": 30, "total_precip": 0, "total_snow": 0},
                    {"date": "15.07 (Wed)", "t_min": 15, "t_max": 29, "total_precip": 0, "total_snow": 0},
                    {"date": "16.07 (Thu)", "t_min": 16, "t_max": 30, "total_precip": 0, "total_snow": 0},
                ],
                "heatHours": _hours(datetime(2026, 8, 12, 10, 0), 48, temp=33.0, humidity=30.0),
                "heatDaily": [{"date": "12.08 (Wed)", "t_min": 18, "t_max": 34, "total_precip": 3, "total_snow": 0}],
                "windHours": _hours(datetime(2026, 6, 12, 10, 0), 48, temp=22.0, humidity=45.0, wind=34.0, gust=42.0),
                "windDaily": [{"date": "12.06 (Fri)", "t_min": 12, "t_max": 24, "total_precip": 3, "total_snow": 0}],
                "wetHours": _hours(datetime(2026, 9, 12, 10, 0), 48, temp=18.0, humidity=88.0, precip=0.4, phase="RAIN"),
                "wetDaily": [{"date": "12.09 (Sat)", "t_min": 10, "t_max": 20, "total_precip": 6, "total_snow": 0}],
                "winterHours": _hours(datetime(2026, 12, 27, 10, 0), 48, temp=4.0, humidity=80.0),
                "winterDaily": [{"date": "27.12 (Sun)", "t_min": 1, "t_max": 6, "total_precip": 5, "total_snow": 0}],
            },
        )
        # frost hours need a cold night
        self.assertEqual(payload["april"]["id"], "ekim")
        self.assertEqual(payload["may"]["id"], "cikis")
        self.assertEqual(payload["june"]["id"], "gelisim")
        self.assertEqual(payload["july"]["id"], "tepe")
        self.assertEqual(payload["august"]["id"], "dane")
        self.assertEqual(payload["september"]["id"], "hasat")
        self.assertEqual(payload["december"]["id"], "gec")
        self.assertEqual(payload["february"]["id"], "hazirlik")
        self.assertIn("don", payload["mayFrost"]["advice"].lower())
        self.assertIn("su", payload["julyDry"]["advice"].lower())
        self.assertTrue("sıcak" in payload["augustHeat"]["advice"].lower() or "sicak" in payload["augustHeat"]["advice"].lower())
        self.assertIn("rüzgâr", payload["juneWind"]["advice"].lower())
        self.assertTrue("nem" in payload["septemberWet"]["advice"].lower() or "yağış" in payload["septemberWet"]["advice"].lower())
        self.assertEqual(payload["november"]["id"], "gec")
        self.assertEqual(payload["january"]["id"], "gec")
        december_advice = payload["decemberWet"]["advice"].lower()
        self.assertNotIn("tarlada yok", december_advice)
        self.assertNotIn("tarla boş", december_advice)
        self.assertNotIn("bazı tarlalar", december_advice)
        self.assertNotIn("yağış veya kar", december_advice)
        self.assertIn("hasat edilmemiş mısır varsa", december_advice)
        self.assertTrue("nem" in december_advice or "yağış" in december_advice or "kar" in december_advice)
        self.assertIn("mısır", payload["note"].lower())

    def test_service_worker_caches_agri_js_as_v29(self):
        with open(SW_JS, encoding="utf-8") as f:
            sw = f.read()
        self.assertIn("afyonhava-v29", sw)
        self.assertIn("./agri.js", sw)
        self.assertNotIn("afyonhava-v28", sw)
        self.assertNotIn("afyonhava-v27", sw)
        self.assertNotIn("afyonhava-v26", sw)


if __name__ == "__main__":
    unittest.main()
