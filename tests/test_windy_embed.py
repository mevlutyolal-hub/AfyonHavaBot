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

const rainUrl = windyEmbedUrl(39.0197, 31.15, 'rain');
const defaultUrl = windyEmbedUrl(39.0197, 31.15);
const satUrl = windyEmbedUrl(38.7111, 31.0486, 'satellite');
const payload = {
  rainUrl,
  defaultUrl,
  satUrl,
  rainHasRadar: rainUrl.includes('overlay=radar') || defaultUrl.includes('overlay=radar'),
  satHasRadar: satUrl.includes('overlay=radar'),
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

    def test_windy_default_url_uses_rain_overlay(self):
        rain_url = self.payload["rainUrl"]
        default_url = self.payload["defaultUrl"]
        self.assertIn("overlay=rain", rain_url)
        self.assertIn("overlay=rain", default_url)
        self.assertIn("product=ecmwf", rain_url)
        self.assertIn("zoom=8", rain_url)
        self.assertNotIn("overlay=radar", rain_url)
        self.assertNotIn("overlay=satellite", rain_url)
        self.assertFalse(self.payload["rainHasRadar"])

    def test_windy_satellite_url_uses_satellite_overlay(self):
        sat_url = self.payload["satUrl"]
        self.assertIn("overlay=satellite", sat_url)
        self.assertIn("zoom=6", sat_url)
        self.assertNotIn("overlay=radar", sat_url)
        self.assertNotIn("overlay=rain", sat_url)
        self.assertFalse(self.payload["satHasRadar"])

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
