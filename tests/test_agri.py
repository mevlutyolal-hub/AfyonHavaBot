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
        self.assertEqual(payload["emirdag"], ["bugday", "arpa", "pancar", "patates", "aycicegi", "hashas"])
        self.assertIn("pancar", payload["bolvadin"])
        self.assertIn("hashas", payload["bolvadin"])
        self.assertEqual(payload["bayat"][0], "bugday")
        self.assertIn("visne", payload["bayat"])
        self.assertEqual(payload["kemerkaya"], payload["bolvadin"])
        self.assertEqual(payload["avdan"], payload["bolvadin"])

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
  visne: Agri.cropStage('visne', 12),
  visneApril: Agri.cropStage('visne', 4),
  bugdayJuly: Agri.cropStage('bugday', 7),
}));
"""
        )
        self.assertEqual(payload["bugday"]["id"], "kis")
        self.assertEqual(payload["arpa"]["id"], "kis")
        self.assertEqual(payload["hashas"]["id"], "kis")
        self.assertEqual(payload["pancar"]["id"], "bos")
        self.assertEqual(payload["patates"]["id"], "depo")
        self.assertEqual(payload["aycicegi"]["id"], "bos")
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
        self.assertIn("Zirai don", payload["summary"])
        self.assertEqual(payload["frost"]["level"], "hafif")
        self.assertFalse(payload["spray"]["suitable"])
        self.assertIn("soğuk", payload["spray"]["reason"].lower())
        self.assertEqual(payload["field"]["level"], "sinirli")
        self.assertTrue(payload["crops"])
        self.assertEqual(payload["crops"][0]["stageId"], "kis")
        self.assertIn("kış", payload["crops"][0]["advice"].lower())
        self.assertIn("3.8°C", payload["feelsLine"])
        self.assertIn("ilaç adı veya doz", payload["disclaimer"])
        self.assertNotIn("dozaj", payload["disclaimer"].lower())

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
        self.assertGreaterEqual(report["crops"], 6)
        self.assertTrue(report["summary"])

    def test_service_worker_caches_agri_js_as_v27(self):
        with open(SW_JS, encoding="utf-8") as f:
            sw = f.read()
        self.assertIn("afyonhava-v27", sw)
        self.assertIn("./agri.js", sw)
        self.assertNotIn("afyonhava-v26", sw)


if __name__ == "__main__":
    unittest.main()
