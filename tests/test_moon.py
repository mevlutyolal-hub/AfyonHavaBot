import json
import os
import subprocess
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX_HTML = os.path.join(ROOT, "docs", "index.html")
SOLAR_JS = os.path.join(ROOT, "docs", "solar.js")
SW_JS = os.path.join(ROOT, "docs", "sw.js")

# Afyonkarahisar city coordinates used with USNO / timeanddate references.
AFYON_LAT = 38.7569
AFYON_LON = 30.5387
EMIRDAG_LAT = 39.0197
EMIRDAG_LON = 31.1500


def hm_to_minutes(text):
    hour, minute = map(int, text.split(":"))
    return hour * 60 + minute


def node_moon_payload():
    script = r"""
const S = require(%s);
function pack(lat, lon, year, month, day, minutes) {
  const events = S.moonDayEvents(lat, lon, year, month, day, 3);
  const cycle = S.moonCycleAt(lat, lon, year, month, day, minutes, 3);
  return {
    rises: events.rises.map(S.formatHM),
    sets: events.sets.map(S.formatHM),
    riseMin: events.rises,
    setMin: events.sets,
    riseText: cycle.riseText,
    setText: cycle.setText,
    notes: cycle.notes,
    phase: cycle.position.phaseName,
    illum: cycle.position.illuminationPct,
    elev: cycle.position.elevation,
    az: cycle.position.azimuth,
    above: cycle.aboveHorizon,
    remain: cycle.remain.label,
    remainTile: cycle.remain.tile,
    waxing: cycle.position.waxing,
    illumText: S.formatIllumination(cycle.position.illuminationPct)
  };
}
const payload = {
  afyonDec16: pack(%s, %s, 2026, 12, 16, 15 * 60),
  afyonDec27eve: pack(%s, %s, 2026, 12, 27, 18 * 60 + 25),
  afyonDec27morn: pack(%s, %s, 2026, 12, 27, 8 * 60),
  afyonDec29: pack(%s, %s, 2026, 12, 29, 12 * 60),
  afyonDec30: pack(%s, %s, 2026, 12, 30, 60),
  emirdagDec27: pack(%s, %s, 2026, 12, 27, 18 * 60 + 25),
  emirdagDec27morn: pack(%s, %s, 2026, 12, 27, 8 * 60),
  cacheSame: S.moonDayEvents(%s, %s, 2026, 12, 27, 3) === S.moonDayEvents(%s, %s, 2026, 12, 27, 3),
  transitIllum: S.moonPositionAtLocal(%s, %s, 2026, 12, 27, 3 * 60 + 54, 3).illuminationPct,
  transitElev: S.moonPositionAtLocal(%s, %s, 2026, 12, 27, 3 * 60 + 54, 3).elevation,
  fullIllum: S.moonPositionAtLocal(%s, %s, 2026, 12, 24, 4 * 60 + 28, 3).illuminationPct,
  newIllum: S.moonPositionAtLocal(%s, %s, 2026, 12, 9, 3 * 60 + 52, 3).illuminationPct,
  firstQuarter: S.moonPositionAtLocal(%s, %s, 2026, 12, 17, 8 * 60 + 42, 3),
  lastQuarter: S.moonPositionAtLocal(%s, %s, 2026, 12, 30, 21 * 60 + 59, 3),
  phaseNames: [
    S.moonPhaseNameTR(0.01, true),
    S.moonPhaseNameTR(0.25, true),
    S.moonPhaseNameTR(0.50, true),
    S.moonPhaseNameTR(0.75, true),
    S.moonPhaseNameTR(0.99, false),
    S.moonPhaseNameTR(0.75, false),
    S.moonPhaseNameTR(0.50, false),
    S.moonPhaseNameTR(0.25, false)
  ]
};
process.stdout.write(JSON.stringify(payload));
""" % (
        json.dumps(SOLAR_JS),
        AFYON_LAT, AFYON_LON,
        AFYON_LAT, AFYON_LON,
        AFYON_LAT, AFYON_LON,
        AFYON_LAT, AFYON_LON,
        AFYON_LAT, AFYON_LON,
        EMIRDAG_LAT, EMIRDAG_LON,
        EMIRDAG_LAT, EMIRDAG_LON,
        EMIRDAG_LAT, EMIRDAG_LON,
        EMIRDAG_LAT, EMIRDAG_LON,
        AFYON_LAT, AFYON_LON,
        AFYON_LAT, AFYON_LON,
        AFYON_LAT, AFYON_LON,
        AFYON_LAT, AFYON_LON,
        AFYON_LAT, AFYON_LON,
        AFYON_LAT, AFYON_LON,
    )
    out = subprocess.check_output(["node", "-e", script], cwd=ROOT, text=True)
    data = json.loads(out)
    data["firstQuarter"] = {
        "illum": data["firstQuarter"]["illuminationPct"],
        "phase": data["firstQuarter"]["phaseName"],
        "waxing": data["firstQuarter"]["waxing"],
    }
    data["lastQuarter"] = {
        "illum": data["lastQuarter"]["illuminationPct"],
        "phase": data["lastQuarter"]["phaseName"],
        "waxing": data["lastQuarter"]["waxing"],
    }
    return data


class MoonCalculationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node_moon_payload()

    def assertMinutesClose(self, actual_list, expected_hm, delta=3):
        self.assertEqual(len(actual_list), 1, actual_list)
        actual = hm_to_minutes(actual_list[0])
        expected = hm_to_minutes(expected_hm)
        self.assertLessEqual(abs(actual - expected), delta, (actual_list[0], expected_hm))

    def test_afyon_27_dec_2026_matches_usno_and_timeanddate(self):
        # USNO: rise 21:56, set 10:56. timeanddate: rise 21:55, set 10:55.
        day = self.data["afyonDec27eve"]
        self.assertMinutesClose(day["rises"], "21:56")
        self.assertMinutesClose(day["sets"], "10:56")
        self.assertEqual(day["riseText"], day["rises"][0])
        self.assertTrue(day["setText"].endswith(" yarın"))
        self.assertEqual(day["phase"], "Küçülen Şişkin Ay")
        self.assertFalse(day["waxing"])
        self.assertAlmostEqual(day["illum"], 82.2, delta=1.5)
        self.assertEqual(day["illumText"], "%82")
        self.assertAlmostEqual(day["elev"], -32.4, delta=0.6)
        self.assertAlmostEqual(day["az"], 35.0, delta=2.0)
        self.assertFalse(day["above"])
        self.assertIn("ufuk altında", " ".join(day["notes"]))
        self.assertTrue(day["remain"].startswith("Doğuma "))
        self.assertEqual(day["remainTile"], "rise")

    def test_emirdag_27_dec_2026_matches_usno(self):
        day = self.data["emirdagDec27"]
        self.assertMinutesClose(day["rises"], "21:53")
        self.assertMinutesClose(day["sets"], "10:54")
        self.assertEqual(day["riseText"], "21:53")
        self.assertEqual(day["setText"], "11:23 yarın")

    def test_coherent_pass_when_moon_is_up_or_down(self):
        evening = self.data["emirdagDec27"]
        morning = self.data["emirdagDec27morn"]
        self.assertFalse(evening["above"])
        self.assertEqual(evening["riseText"], "21:53")
        self.assertEqual(evening["setText"], "11:23 yarın")
        self.assertTrue(morning["above"])
        self.assertEqual(morning["riseText"], "20:37 dün")
        self.assertEqual(morning["setText"], "10:54")
        self.assertEqual(morning["remainTile"], "set")
        self.assertTrue(self.data["cacheSame"])

    def test_lunar_noon_illumination_matches_timeanddate(self):
        self.assertAlmostEqual(self.data["transitIllum"], 87.3, delta=1.5)
        self.assertAlmostEqual(self.data["transitElev"], 66.9, delta=0.8)

    def test_missing_moonset_and_moonrise_days(self):
        no_set = self.data["afyonDec16"]
        self.assertMinutesClose(no_set["rises"], "12:32")
        self.assertEqual(no_set["sets"], [])
        self.assertEqual(no_set["setText"], "00:34 yarın")
        self.assertIn("Bugün ay batımı yok", no_set["notes"])

        no_rise = self.data["afyonDec29"]
        self.assertEqual(no_rise["rises"], [])
        self.assertMinutesClose(no_rise["sets"], "11:51")
        self.assertEqual(no_rise["riseText"], "00:15 yarın")
        self.assertEqual(no_rise["setText"], "12:15 yarın")
        self.assertIn("Bugün ay doğumu yok", no_rise["notes"])
        self.assertFalse(no_rise["above"])

    def test_morning_moon_above_horizon_after_previous_evening_rise(self):
        morning = self.data["afyonDec27morn"]
        self.assertTrue(morning["above"])
        self.assertGreater(morning["elev"], 0)
        self.assertTrue(morning["remain"].startswith("Batıma "))

    def test_primary_phases_match_usno_2026(self):
        self.assertGreater(self.data["fullIllum"], 97)
        self.assertLess(self.data["newIllum"], 3)
        self.assertAlmostEqual(self.data["firstQuarter"]["illum"], 50, delta=3)
        self.assertTrue(self.data["firstQuarter"]["waxing"])
        self.assertAlmostEqual(self.data["lastQuarter"]["illum"], 50, delta=3)
        self.assertFalse(self.data["lastQuarter"]["waxing"])
        self.assertEqual(
            self.data["phaseNames"],
            [
                "Yeni Ay",
                "Büyüyen Hilal",
                "İlk Dördün",
                "Büyüyen Şişkin Ay",
                "Dolunay",
                "Küçülen Şişkin Ay",
                "Son Dördün",
                "Küçülen Hilal",
            ],
        )

    def test_moon_js_stays_local_and_card_keeps_home_order(self):
        with open(SOLAR_JS, encoding="utf-8") as f:
            src = f.read()
        self.assertIn("moonCycleAt", src)
        self.assertIn("Küçülen Şişkin Ay", src)
        self.assertNotIn("api.", src)
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        self.assertIn('id="solarCard"', html)
        self.assertIn('id="moonPhaseIcon"', html)
        self.assertNotIn('id="moonCard"', html)
        self.assertNotIn('id="moonSkyState"', html)
        self.assertIn('id="moonSvg"', html)
        self.assertNotIn("Bu geçiş", html)
        self.assertNotIn("solar-legend", html)
        solar = html.find('id="solarCard"')
        radar = html.find('id="radarCard"')
        self.assertGreater(radar, solar)
        with open(SW_JS, encoding="utf-8") as f:
            sw = f.read()
        self.assertIn("afyonhava-v25", sw)
        self.assertIn("./solar.js", sw)


if __name__ == "__main__":
    unittest.main()
