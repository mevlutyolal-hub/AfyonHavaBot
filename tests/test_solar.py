import json
import os
import subprocess
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX_HTML = os.path.join(ROOT, "docs", "index.html")
SOLAR_JS = os.path.join(ROOT, "docs", "solar.js")
SW_JS = os.path.join(ROOT, "docs", "sw.js")


def node_solar_payload():
    script = r"""
const S = require(%s);
const lat = 39.0197, lon = 31.1500;
const bundle = S.dayBundle(lat, lon, 2026, 12, 26, 3);
const noon = S.positionAtLocal(lat, lon, 2026, 12, 26, bundle.today.noonLocal, 3);
const day = S.positionAtLocal(lat, lon, 2026, 12, 26, 11 * 60 + 30, 3);
const night = S.positionAtLocal(lat, lon, 2026, 12, 26, 20 * 60, 3);
const payload = {
  sunrise: S.formatHM(bundle.today.sunriseLocal),
  sunset: S.formatHM(bundle.today.sunsetLocal),
  noon: S.formatHM(bundle.today.noonLocal),
  sunriseMin: bundle.today.sunriseLocal,
  sunsetMin: bundle.today.sunsetLocal,
  daylightMin: bundle.today.daylightMinutes,
  daylightText: S.formatDaylight(bundle.today.daylightMinutes),
  noonElev: bundle.today.noonElevation,
  noonElevAtNoon: noon.elevation,
  yesterdayDaylightMin: bundle.yesterday.daylightMinutes,
  deltaSeconds: bundle.deltaSeconds,
  deltaText: S.formatDelta(bundle.deltaSeconds).text,
  dayElev: day.elevation,
  dayAz: day.azimuth,
  nightElev: night.elevation,
  remainDay: S.remainingDaylight(bundle, 11 * 60 + 30).label,
  remainNight: S.remainingDaylight(bundle, 20 * 60).label,
  compass: S.formatAzimuth(162),
  refractionZenith: S.SUNRISE_ZENITH
};
process.stdout.write(JSON.stringify(payload));
""" % json.dumps(SOLAR_JS)
    out = subprocess.check_output(["node", "-e", script], cwd=ROOT, text=True)
    return json.loads(out)


class SolarCalculationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node_solar_payload()

    def test_emirdag_26_dec_2026_rise_set_window(self):
        rise_h, rise_m = map(int, self.data["sunrise"].split(":"))
        set_h, set_m = map(int, self.data["sunset"].split(":"))
        rise_total = rise_h * 60 + rise_m
        set_total = set_h * 60 + set_m
        self.assertGreaterEqual(rise_total, 8 * 60 + 5)
        self.assertLessEqual(rise_total, 8 * 60 + 15)
        self.assertGreaterEqual(set_total, 17 * 60 + 30)
        self.assertLessEqual(set_total, 17 * 60 + 40)

    def test_emirdag_daylight_lengthens_after_solstice(self):
        daylight = self.data["daylightMin"]
        self.assertGreaterEqual(daylight, 9 * 60 + 20)
        self.assertLessEqual(daylight, 9 * 60 + 32)
        self.assertEqual(self.data["daylightText"], "9s 26dk")
        self.assertGreater(self.data["daylightMin"], self.data["yesterdayDaylightMin"])
        self.assertGreater(self.data["deltaSeconds"], 0)
        self.assertIn("uzadı", self.data["deltaText"])
        self.assertRegex(self.data["deltaText"], r"^\+\d+ dk \d+ sn uzadı$")

    def test_emirdag_noon_elevation(self):
        self.assertAlmostEqual(self.data["noonElev"], 27.6, delta=0.25)
        self.assertAlmostEqual(self.data["noonElevAtNoon"], self.data["noonElev"], delta=0.05)
        noon_h, noon_m = map(int, self.data["noon"].split(":"))
        self.assertEqual(noon_h, 12)
        self.assertGreaterEqual(noon_m, 50)
        self.assertLessEqual(noon_m, 59)

    def test_live_position_and_turkish_labels(self):
        self.assertGreater(self.data["dayElev"], 20)
        self.assertLess(self.data["dayElev"], 28)
        self.assertLess(self.data["nightElev"], 0)
        self.assertTrue(self.data["remainDay"].startswith("Batıma "))
        self.assertTrue(self.data["remainNight"].startswith("Doğuma "))
        self.assertEqual(self.data["compass"], "162° GGD")
        self.assertEqual(self.data["refractionZenith"], 90.833)


class SolarUiContractTests(unittest.TestCase):
    def test_index_contains_solar_card_and_controls(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        self.assertIn('id="solarCard"', html)
        self.assertIn("☀️ Güneş & Ay", html)
        self.assertIn('id="moonRise"', html)
        self.assertIn('id="moonSet"', html)
        self.assertIn('id="moonPhaseName"', html)
        self.assertIn('id="moonPhaseIcon"', html)
        self.assertIn('id="moonIllumination"', html)
        self.assertIn('id="moonElevNow"', html)
        self.assertIn("Ay Doğumu", html)
        self.assertIn("Ay Batımı", html)
        self.assertNotIn("Ay Gökyüzü", html)
        self.assertIn("moonCycleAt", html)
        self.assertIn("moonPhaseMarkup", html)
        self.assertIn("cachedSkyElevations", html)
        self.assertIn('id="moonSvg"', html)
        self.assertIn("Güneşin gün içindeki gökyüzü yayı", html)
        self.assertIn("renderMoonSvg", html)
        self.assertNotIn("solar-legend", html)
        self.assertNotIn("Bu geçiş", html)
        self.assertIn('src="./solar.js"', html)
        self.assertIn('id="solarScrubber"', html)
        self.assertIn('type="range"', html)
        self.assertIn('min="0"', html)
        self.assertIn('max="1439"', html)
        self.assertIn('id="solarLiveBtn"', html)
        self.assertIn('id="solarPlayBtn"', html)
        self.assertIn("getStationLatLon(selectedLoc)", html)
        self.assertIn("Europe/Istanbul", html)
        solar = html.find('id="solarCard"')
        radar = html.find('id="radarCard"')
        agri = html.find('id="agriCard"')
        self.assertGreater(radar, solar)
        self.assertGreater(agri, radar)

    def test_solar_js_uses_noaa_julian_equations(self):
        with open(SOLAR_JS, encoding="utf-8") as f:
            src = f.read()
        self.assertIn("julianDay", src)
        self.assertIn("equationOfTime", src)
        self.assertIn("sunDeclination", src)
        self.assertIn("90.833", src)
        self.assertIn("hourAngle", src)
        self.assertNotIn("sunrise-sunset.org", src)
        self.assertNotIn("api.", src)

    def test_service_worker_caches_solar_js(self):
        with open(SW_JS, encoding="utf-8") as f:
            sw = f.read()
        self.assertIn("afyonhava-v25", sw)
        self.assertIn("./solar.js", sw)
        self.assertNotIn("afyonhava-v24", sw)
        self.assertNotIn("afyonhava-v23", sw)
        self.assertNotIn("afyonhava-v22", sw)


if __name__ == "__main__":
    unittest.main()
