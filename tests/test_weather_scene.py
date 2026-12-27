import json
import os
import subprocess
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX_HTML = os.path.join(ROOT, "docs", "index.html")
SCENE_JS = os.path.join(ROOT, "docs", "weather_scene.js")
SOLAR_JS = os.path.join(ROOT, "docs", "solar.js")
SW_JS = os.path.join(ROOT, "docs", "sw.js")
WEATHER_JSON = os.path.join(ROOT, "docs", "weather_data.json")


def node_eval(script):
    out = subprocess.check_output(["node", "-e", script], cwd=ROOT, text=True)
    return json.loads(out)


def scene_payload():
    script = r"""
const Scene = require(%s);
const Solar = require(%s);
const night = Scene.resolveWeatherScene({
  hadise: 'HY',
  conditionText: 'Hafif yağmurlu',
  livePrecip: 2.2,
  elevation: -18
});
const textRain = Scene.resolveWeatherScene({
  conditionText: 'Hafif yağmurlu',
  elevation: -12
});
const snowDay = Scene.resolveWeatherScene({
  conditionText: 'Karlı',
  hadise: 'K',
  elevation: 22
});
const clearDay = Scene.resolveWeatherScene({
  hadise: 'A',
  conditionText: 'Açık',
  elevation: 24
});
const fog = Scene.resolveWeatherScene({ conditionText: 'Puslu', elevation: -8 });
const storm = Scene.resolveWeatherScene({ conditionText: 'Gök gürültülü sağanak', wmo: 95, elevation: 3 });
const wmoSnow = Scene.kindFromWmo(73);
const twilight = Scene.timeOfDayFromElevation(2);
const day = Scene.timeOfDayFromElevation(6.1);
const nightTod = Scene.timeOfDayFromElevation(-4.1);
const horizonDay = Scene.timeOfDayFromElevation(3.1);
const justAboveHorizon = Scene.timeOfDayFromElevation(0.2);
const deepNight = Scene.timeOfDayFromElevation(-3.1);

const bolvadinLat = 38.7111, bolvadinLon = 31.0486;
const bolvadinMinutes = 8 * 60 + 46;
const bolvadinSun = Solar.computeDay(bolvadinLat, bolvadinLon, 2026, 12, 27, 3);
const bolvadinPos = Solar.positionAtLocal(bolvadinLat, bolvadinLon, 2026, 12, 27, bolvadinMinutes, 3);
const bolvadinMorning = Scene.resolveWeatherScene({
  conditionText: 'Hafif yağmurlu',
  elevation: bolvadinPos.elevation
});
const rainDay = Scene.resolveWeatherScene({ conditionText: 'Yağmurlu', elevation: 18 });
const cloudyDay = Scene.resolveWeatherScene({ conditionText: 'Çok bulutlu', elevation: 18 });
const snowNight = Scene.resolveWeatherScene({ conditionText: 'Karlı', hadise: 'K', elevation: -16 });
const rainNight = Scene.resolveWeatherScene({ conditionText: 'Yağmurlu', elevation: -16 });
const cloudyNight = Scene.resolveWeatherScene({ conditionText: 'Çok bulutlu', elevation: -16 });
const clearNight = Scene.resolveWeatherScene({ hadise: 'A', conditionText: 'Açık', elevation: -16 });

const lat = 39.0197, lon = 31.15;
const hours = ['00:00', '01:00', '02:00', '03:00', '12:00'].map(time => {
  const stamp = Scene.parseHourStamp({ time, day: '27.12' }, 2026);
  const sun = Solar.computeDay(lat, lon, stamp.year, stamp.month, stamp.day, 3);
  const isNight = Scene.isNightBySun(stamp.minutes, sun.sunriseLocal, sun.sunsetLocal);
  return {
    time,
    isNight,
    icon: Scene.hourlyWeatherIcon({ phase: 'NONE', temp: 3.6, humidity: 96, isNight }),
    rainIcon: Scene.hourlyWeatherIcon({ phase: 'RAIN', temp: 3.6, humidity: 96, isNight }),
    snowIcon: Scene.hourlyWeatherIcon({ phase: 'SNOW', temp: -1, humidity: 96, isNight })
  };
});
const nightClear = Scene.hourlyWeatherIcon({ phase: 'NONE', temp: 4, humidity: 50, isNight: true });
const nightCloudy = Scene.hourlyWeatherIcon({ phase: 'NONE', temp: 4, humidity: 90, isNight: true });
const dayClear = Scene.hourlyWeatherIcon({ phase: 'NONE', temp: 8, humidity: 50, isNight: false });

function lum(scene) {
  return Scene.paletteLuminance(scene.palette);
}

process.stdout.write(JSON.stringify({
  night, textRain, snowDay, clearDay, fog, storm, wmoSnow, twilight, day, nightTod,
  horizonDay, justAboveHorizon, deepNight,
  hours, nightClear, nightCloudy, dayClear,
  drizzleCount: night.particleCount,
  bolvadin: {
    sunrise: Solar.formatHM(bolvadinSun.sunriseLocal),
    sunriseMin: bolvadinSun.sunriseLocal,
    elevation: bolvadinPos.elevation,
    scene: bolvadinMorning
  },
  nightPalettesDark: [night, snowNight, rainNight, cloudyNight, clearNight].every(s => lum(s) < 40),
  dayVsNight: {
    rain: { day: lum(rainDay), night: lum(rainNight) },
    cloudy: { day: lum(cloudyDay), night: lum(cloudyNight) },
    clear: { day: lum(clearDay), night: lum(clearNight) },
    snow: { day: lum(snowDay), night: lum(snowNight) },
    drizzleMorning: { day: lum(bolvadinMorning), night: lum(night) }
  },
  dayPaletteTops: {
    rain: rainDay.palette.top,
    cloudy: cloudyDay.palette.top,
    clear: clearDay.palette.top,
    snow: snowDay.palette.top,
    drizzle: bolvadinMorning.palette.top
  }
}));
""" % (json.dumps(SCENE_JS), json.dumps(SOLAR_JS))
    return node_eval(script)


class WeatherSceneResolverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = scene_payload()

    def test_emirdag_light_rain_at_night_is_drizzle_night(self):
        scene = self.data["night"]
        self.assertEqual(scene["kind"], "drizzle")
        self.assertEqual(scene["timeOfDay"], "night")
        self.assertEqual(scene["effect"], "rain")
        self.assertGreaterEqual(scene["particleCount"], 45)
        self.assertLessEqual(scene["particleCount"], 90)
        self.assertEqual(self.data["textRain"]["kind"], "drizzle")
        self.assertEqual(self.data["textRain"]["timeOfDay"], "night")

    def test_time_of_day_thresholds_follow_solar_elevation(self):
        self.assertEqual(self.data["nightTod"], "night")
        self.assertEqual(self.data["deepNight"], "night")
        self.assertEqual(self.data["twilight"], "twilight")
        self.assertEqual(self.data["justAboveHorizon"], "twilight")
        self.assertEqual(self.data["horizonDay"], "day")
        self.assertEqual(self.data["day"], "day")

    def test_bolvadin_27_dec_0846_istanbul_is_daytime_drizzle(self):
        morning = self.data["bolvadin"]
        rise_h, rise_m = map(int, morning["sunrise"].split(":"))
        rise_total = rise_h * 60 + rise_m
        self.assertGreaterEqual(rise_total, 8 * 60 + 5)
        self.assertLessEqual(rise_total, 8 * 60 + 20)
        self.assertGreater(morning["elevation"], 3)
        self.assertLess(morning["elevation"], 8)
        scene = morning["scene"]
        self.assertEqual(scene["kind"], "drizzle")
        self.assertEqual(scene["timeOfDay"], "day")
        self.assertEqual(scene["effect"], "rain")
        self.assertEqual(scene["palette"]["top"], "#475f78")
        self.assertNotEqual(scene["timeOfDay"], "night")
        self.assertNotEqual(scene["timeOfDay"], "twilight")

    def test_snow_fog_storm_and_wmo_mapping(self):
        self.assertEqual(self.data["snowDay"]["kind"], "snow")
        self.assertEqual(self.data["snowDay"]["timeOfDay"], "day")
        self.assertEqual(self.data["clearDay"]["kind"], "clear")
        self.assertEqual(self.data["clearDay"]["effect"], "sun")
        self.assertEqual(self.data["fog"]["kind"], "fog")
        self.assertEqual(self.data["storm"]["kind"], "storm")
        self.assertEqual(self.data["wmoSnow"], "snow")

    def test_night_palettes_stay_dark_and_day_palettes_are_brighter(self):
        self.assertTrue(self.data["nightPalettesDark"])
        for kind, pair in self.data["dayVsNight"].items():
            self.assertGreater(pair["day"], pair["night"] + 40, kind)
            self.assertGreater(pair["day"], 70, kind)
        tops = self.data["dayPaletteTops"]
        self.assertEqual(tops["clear"], "#2d74c4")
        self.assertEqual(tops["cloudy"], "#556c82")
        self.assertEqual(tops["rain"], "#475f78")
        self.assertEqual(tops["snow"], "#62798f")
        self.assertEqual(tops["drizzle"], "#475f78")


class NightHourlyIconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = scene_payload()

    def test_midnight_hours_use_night_icons_without_sun(self):
        sun_marks = ("☀", "🌞", "🌤", "⛅")
        for hour in self.data["hours"]:
            if hour["time"] == "12:00":
                self.assertFalse(hour["isNight"], hour)
                self.assertEqual(hour["icon"], "⛅")
                continue
            self.assertTrue(hour["isNight"], hour)
            self.assertIn(hour["icon"], ("🌙", "☁️"))
            for mark in sun_marks:
                self.assertNotIn(mark, hour["icon"])
            self.assertEqual(hour["rainIcon"], "🌧")
            self.assertEqual(hour["snowIcon"], "❄️")

    def test_clear_and_partly_cloudy_night_icons(self):
        self.assertEqual(self.data["nightClear"], "🌙")
        self.assertEqual(self.data["nightCloudy"], "☁️")
        self.assertEqual(self.data["dayClear"], "⛅")


class WeatherBackgroundUiContractTests(unittest.TestCase):
    def test_index_mounts_canvas_and_live_scene_hooks(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        self.assertIn('id="weatherBgCanvas"', html)
        self.assertIn('src="./weather_scene.js"', html)
        self.assertIn("applyLiveWeatherBackground", html)
        self.assertIn("prefers-reduced-motion: reduce", html)
        self.assertIn("document.hidden", html)
        self.assertIn("Math.min(window.devicePixelRatio || 1, 2)", html)
        self.assertIn("hourIsNight", html)
        self.assertIn("phaseIcon(h.phase, h.temp, h)", html)
        canvas_css = html[html.find("#weatherBgCanvas"):html.find("#weatherBgCanvas") + 220]
        self.assertIn("position: fixed", canvas_css)
        self.assertIn("pointer-events: none", canvas_css)
        self.assertIn("z-index: 0", canvas_css)
        self.assertIn("z-index: 1", html)
        self.assertIn('body[data-wx-tod="day"]', html)
        self.assertIn("rgba(15, 28, 45, 0.36)", html)
        self.assertIn("text-shadow:", html)

    def test_service_worker_caches_scene_module_as_v23(self):
        with open(SW_JS, encoding="utf-8") as f:
            sw = f.read()
        self.assertIn("afyonhava-v29", sw)
        self.assertNotIn("afyonhava-v28", sw)
        self.assertNotIn("afyonhava-v27", sw)
        self.assertNotIn("afyonhava-v26", sw)
        self.assertNotIn("afyonhava-v23", sw)
        self.assertNotIn("afyonhava-v22", sw)
        self.assertNotIn("afyonhava-v21", sw)
        self.assertNotIn("afyonhava-v20", sw)
        self.assertNotIn("afyonhava-v19", sw)
        self.assertNotIn("afyonhava-v18", sw)
        self.assertNotIn("afyonhava-v17", sw)
        self.assertIn("./weather_scene.js", sw)

    def test_live_json_still_describes_emirdag_without_being_required_for_resolver(self):
        with open(WEATHER_JSON, encoding="utf-8") as f:
            data = json.load(f)
        live = data["live_mgm"]["Emirdağ"]
        self.assertIn("hadise", live)
        self.assertIn("precip", live)


if __name__ == "__main__":
    unittest.main()
