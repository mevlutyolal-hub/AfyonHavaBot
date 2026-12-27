import json
import os
import subprocess
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX_HTML = os.path.join(ROOT, "docs", "index.html")

NODE_SCRIPT = r"""
const fs = require('fs');
const html = fs.readFileSync(process.argv[1], 'utf8');

function extract(name) {
  const start = html.indexOf('function ' + name + '(');
  if (start < 0) throw new Error('missing ' + name);
  let i = html.indexOf('{', start);
  let depth = 0;
  for (; i < html.length; i += 1) {
    if (html[i] === '{') depth += 1;
    else if (html[i] === '}') {
      depth -= 1;
      if (depth === 0) return html.slice(start, i + 1);
    }
  }
  throw new Error('unclosed ' + name);
}

eval(extract('roundCelsius'));
eval(extract('formatTempC'));
eval(extract('sanitizeSignedZeroText'));
eval(extract('frostGuidance'));
eval(extract('windyEmbedUrl'));

const defaultUrl = windyEmbedUrl(39.0197, 31.15);
const otherStationUrl = windyEmbedUrl(38.7111, 31.0486);
const payload = {
  defaultUrl,
  otherStationUrl,
  hasRadar: defaultUrl.includes('overlay=radar') && otherStationUrl.includes('overlay=radar'),
  hasRain: defaultUrl.includes('overlay=rain') || otherStationUrl.includes('overlay=rain'),
  hasSatellite: defaultUrl.includes('overlay=satellite') || otherStationUrl.includes('overlay=satellite'),
  hasForecastToggle: html.includes('Yağış Haritası') || html.includes('Canlı Uydu') || html.includes('windyLayer'),
  minusHundredth: formatTempC(-0.01),
  minusZero: formatTempC(-0.0),
  frostMinusHundredth: frostGuidance('hafif', -0.01),
  frostMinusZero: frostGuidance('hafif', -0.0),
  sanitized: sanitizeSignedZeroText('Hafif don/kırağı riski var (-0.0°C)'),
};
process.stdout.write(JSON.stringify(payload));
"""


class WindyEmbedAndFrostFormatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = subprocess.run(
            ["node", "-e", NODE_SCRIPT, INDEX_HTML],
            check=True,
            capture_output=True,
            text=True,
        )
        cls.payload = json.loads(result.stdout)

    def test_windy_embed_uses_radar_overlay(self):
        default_url = self.payload["defaultUrl"]
        other_url = self.payload["otherStationUrl"]
        self.assertIn("overlay=radar", default_url)
        self.assertIn("overlay=radar", other_url)
        self.assertIn("product=radar", default_url)
        self.assertIn("zoom=9", default_url)
        self.assertIn("lat=39.0197", default_url)
        self.assertIn("lon=31.15", default_url)
        self.assertIn("lat=38.7111", other_url)
        self.assertTrue(self.payload["hasRadar"])
        self.assertFalse(self.payload["hasRain"])
        self.assertFalse(self.payload["hasSatellite"])
        self.assertNotIn("overlay=rain", default_url)
        self.assertNotIn("overlay=satellite", default_url)
        self.assertNotIn("product=ecmwf", default_url)

    def test_windy_tab_has_no_rain_or_satellite_forecast_toggle(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        self.assertFalse(self.payload["hasForecastToggle"])
        self.assertNotIn("Yağış Haritası", html)
        self.assertNotIn("Canlı Uydu", html)
        self.assertNotIn("windyLayerRain", html)
        self.assertNotIn("windyLayerSatellite", html)
        self.assertNotIn("setWindyLayer", html)
        self.assertIn("Etkileşimli Harita", html)
        self.assertIn("MGM Afyon Radarı", html)

    def test_js_negative_zero_formats_as_positive_zero(self):
        self.assertEqual(self.payload["minusHundredth"], "0.0°C")
        self.assertEqual(self.payload["minusZero"], "0.0°C")
        self.assertNotIn("-0.0°C", self.payload["frostMinusHundredth"])
        self.assertNotIn("-0.0°C", self.payload["frostMinusZero"])
        self.assertIn("0.0°C", self.payload["frostMinusHundredth"])
        self.assertEqual(
            self.payload["sanitized"],
            "Hafif don/kırağı riski var (0.0°C)",
        )


if __name__ == "__main__":
    unittest.main()
