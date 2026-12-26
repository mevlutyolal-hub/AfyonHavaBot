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

process.stdout.write(JSON.stringify({
  night, textRain, snowDay, clearDay, fog, storm, wmoSnow, twilight, day, nightTod,
  hours, nightClear, nightCloudy, dayClear,
  drizzleCount: night.particleCount,
  palettesDark: [night, snowDay, clearDay].every(s => {
    const hex = s.palette.top.replace('#','');
    const r = parseInt(hex.slice(0,2), 16);
    const g = parseInt(hex.slice(2,4), 16);
    const b = parseInt(hex.slice(4,6), 16);
    return (r * 0.2126 + g * 0.7152 + b * 0.0722) < 90;
  })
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
        self.assertEqual(self.data["twilight"], "twilight")
        self.assertEqual(self.data["day"], "day")

    def test_snow_fog_storm_and_wmo_mapping(self):
        self.assertEqual(self.data["snowDay"]["kind"], "snow")
        self.assertEqual(self.data["snowDay"]["timeOfDay"], "day")
        self.assertEqual(self.data["clearDay"]["kind"], "clear")
        self.assertEqual(self.data["clearDay"]["effect"], "sun")
        self.assertEqual(self.data["fog"]["kind"], "fog")
        self.assertEqual(self.data["storm"]["kind"], "storm")
        self.assertEqual(self.data["wmoSnow"], "snow")

    def test_palettes_stay_dark_enough_for_white_glass(self):
        self.assertTrue(self.data["palettesDark"])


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

    def test_service_worker_caches_scene_module_as_v16(self):
        with open(SW_JS, encoding="utf-8") as f:
            sw = f.read()
        self.assertIn("afyonhava-v16", sw)
        self.assertIn("./weather_scene.js", sw)

    def test_live_json_still_describes_emirdag_without_being_required_for_resolver(self):
        with open(WEATHER_JSON, encoding="utf-8") as f:
            data = json.load(f)
        live = data["live_mgm"]["Emirdağ"]
        self.assertIn("hadise", live)
        self.assertIn("precip", live)


if __name__ == "__main__":
    unittest.main()
