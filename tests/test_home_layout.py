import os
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX_HTML = os.path.join(ROOT, "docs", "index.html")
SW_JS = os.path.join(ROOT, "docs", "sw.js")

CARD_MARKERS = [
    'id="liveObsCard"',
    'id="hourlyCard"',
    'id="chart48Card"',
    'id="dailyForecastCard"',
    'id="solarCard"',
    'id="radarCard"',
    'id="synopticCard"',
    'id="agriCard"',
    'id="modelBreakdownCard"',
    'id="modelScorecardCard"',
    'id="precipArchiveCard"',
    'id="europeSynopticCard"',
]


class HomeLayoutTests(unittest.TestCase):
    def test_home_cards_follow_requested_order(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        positions = [html.find(marker) for marker in CARD_MARKERS]
        for marker, pos in zip(CARD_MARKERS, positions):
            self.assertGreater(pos, 0, marker)
        self.assertEqual(positions, sorted(positions), positions)

    def test_scorecard_is_collapsible_and_starts_closed(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        self.assertIn('id="scorecardToggle"', html)
        self.assertIn("Karneyi Göster", html)
        self.assertIn('id="scorecardPanel"', html)
        self.assertIn("let scorecardOpen = false;", html)
        self.assertIn("applyScorecardCollapse", html)
        panel_idx = html.find('id="scorecardPanel"')
        self.assertGreater(panel_idx, 0)
        self.assertNotIn('id="scorecardPanel" class="detail-panel open"', html)

    def test_agri_card_is_collapsible_and_starts_closed(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            html = f.read()
        self.assertIn("Tarım ve Hava", html)
        self.assertNotIn("Hissedilen & Tarım / Açık Hava", html)
        self.assertIn('id="agriToggle"', html)
        self.assertIn("Ayrıntıları Göster", html)
        self.assertNotIn("Tarımı Göster", html)
        self.assertIn('id="agriPanel"', html)
        self.assertIn('id="agriSummary"', html)
        self.assertIn("let agriOpen = false;", html)
        self.assertIn("applyAgriCollapse", html)
        self.assertIn('src="./agri.js"', html)
        self.assertNotIn('id="agriPanel" class="detail-panel open"', html)
        synoptic = html.find('id="synopticCard"')
        agri = html.find('id="agriCard"')
        models = html.find('id="modelBreakdownCard"')
        self.assertGreater(agri, synoptic)
        self.assertGreater(models, agri)

    def test_service_worker_cache_is_v29(self):
        with open(SW_JS, encoding="utf-8") as f:
            sw = f.read()
        self.assertIn("afyonhava-v29", sw)
        self.assertIn("./agri.js", sw)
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


if __name__ == "__main__":
    unittest.main()
