import json
import os
import unittest

from scraper_models import LOCATIONS


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX_HTML = os.path.join(ROOT, "docs", "index.html")
SW_JS = os.path.join(ROOT, "docs", "sw.js")

EXPECTED = {
    "Emirdağ": {"lat": 39.0197, "lon": 31.1500, "elev": 980},
    "Bolvadin": {"lat": 38.7111, "lon": 31.0486, "elev": 1015},
    "Bayat": {"lat": 38.9831, "lon": 30.9250, "elev": 1060},
    "Kemerkaya": {"lat": 38.8898, "lon": 31.0643, "elev": 1150},
    "Avdan (Kemerkaya)": {"lat": 38.8612, "lon": 31.0720, "elev": 1350},
}


class StationCoordinateTests(unittest.TestCase):
    def test_locations_match_verified_coordinates(self):
        self.assertEqual(set(LOCATIONS), set(EXPECTED))
        for name, expected in EXPECTED.items():
            self.assertEqual(LOCATIONS[name]["lat"], expected["lat"], name)
            self.assertEqual(LOCATIONS[name]["lon"], expected["lon"], name)
            self.assertEqual(LOCATIONS[name]["elev"], expected["elev"], name)

    def test_kemerkaya_is_north_of_avdan(self):
        self.assertGreater(LOCATIONS["Kemerkaya"]["lat"], LOCATIONS["Avdan (Kemerkaya)"]["lat"])
        self.assertGreater(LOCATIONS["Avdan (Kemerkaya)"]["elev"], LOCATIONS["Kemerkaya"]["elev"])

    def test_index_html_uses_same_fallback_coordinates(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        self.assertIn("'Kemerkaya': { lat: 38.8898, lon: 31.0643, elev: 1150 }", html)
        self.assertIn("'Avdan (Kemerkaya)': { lat: 38.8612, lon: 31.0720, elev: 1350 }", html)
        self.assertIn("'Emirdağ': { lat: 39.0197, lon: 31.1500, elev: 980 }", html)
        self.assertIn("'Bolvadin': { lat: 38.7111, lon: 31.0486, elev: 1015 }", html)
        self.assertIn("'Bayat': { lat: 38.9831, lon: 30.9250, elev: 1060 }", html)
        self.assertNotIn("38.8542", html)
        self.assertNotIn("38.8850", html)
        self.assertNotIn("31.0156", html)
        self.assertNotIn("31.0280", html)

    def test_index_html_reads_exported_station_coords(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        self.assertIn("station_coords", html)
        self.assertIn("applyExportedStationCoords", html)

    def test_radar_card_uses_mgm_and_windy_tabs(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        self.assertIn("MGM Afyon Radarı", html)
        self.assertIn("Etkileşimli Harita", html)
        self.assertIn("https://www.mgm.gov.tr/FTPDATA/uzal/radar", html)
        self.assertIn("embed.windy.com/embed.html", html)
        self.assertIn("referrerpolicy=\"no-referrer\"", html)
        self.assertIn("overlay=radar", html)
        self.assertIn("product=radar", html)
        self.assertIn("zoom=9", html)
        self.assertIn("Kaynak: <a href=\"https://www.windy.com/\" target=\"_blank\" rel=\"noopener\">Windy</a> • seçili istasyon merkezli etkileşimli radar", html)
        self.assertIn("radarStatusBadge').textContent = 'Windy'", html)
        self.assertNotIn("Yağış Haritası", html)
        self.assertNotIn("Canlı Uydu", html)
        self.assertNotIn("windyLayer", html)
        self.assertNotIn("overlay=rain", html)
        self.assertNotIn("overlay=satellite", html)
        self.assertNotIn("product=ecmwf", html)
        self.assertNotIn("yağış ve canlı uydu haritası", html)
        self.assertNotIn("rainviewer", html.lower())
        self.assertNotIn("leaflet", html.lower())
        self.assertNotIn("unpkg.com", html)
        frame_idx = html.find('id="radarWindyFrame"')
        self.assertGreater(frame_idx, 0)
        frame_tag = html[frame_idx:html.find(">", frame_idx)]
        self.assertNotIn("src=", frame_tag)
        self.assertIn('loading="lazy"', html[frame_idx - 80:frame_idx + 180])

    def test_service_worker_cache_bumped(self):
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
        self.assertNotIn("afyonhava-v15", sw)
        self.assertNotIn("afyonhava-v13", sw)
        self.assertNotIn("afyonhava-v12", sw)
        self.assertNotIn("rainviewer", sw.lower())


class WeatherJsonCoordinateExportTests(unittest.TestCase):
    def test_repo_weather_json_has_corrected_coords_when_present(self):
        path = os.path.join(ROOT, "docs", "weather_data.json")
        with open(path, encoding="utf-8") as f:
            payload = json.load(f)
        coords = payload.get("station_coords") or {}
        if not coords:
            self.skipTest("station_coords henüz dışa aktarılmamış")
        self.assertEqual(coords["Kemerkaya"]["lat"], 38.8898)
        self.assertEqual(coords["Kemerkaya"]["lon"], 31.0643)
        self.assertEqual(coords["Avdan (Kemerkaya)"]["lat"], 38.8612)
        self.assertEqual(coords["Avdan (Kemerkaya)"]["lon"], 31.0720)
        self.assertGreater(coords["Kemerkaya"]["lat"], coords["Avdan (Kemerkaya)"]["lat"])


if __name__ == "__main__":
    unittest.main()
