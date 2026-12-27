import json
import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

import pytz

import synoptic_ai as ai


TZ = pytz.timezone("Europe/Istanbul")
SECRET = "test-gemini-secret-key-do-not-leak"


def _station_report(summary="Emirdağ'da 27.12 günü hafif yağış var."):
    items = []
    for key, title in (
        ("wind", "Rüzgar"),
        ("temp", "Sıcaklık & Genlik"),
        ("pressure", "Basınç"),
        ("humidity", "Nem & Sis"),
        ("frost", "Don & Buzlanma"),
        ("precip", "Cephe & Yağış"),
    ):
        items.append({
            "key": key,
            "title": title,
            "icon": "•",
            "severity": "info",
            "html": f"{title} için 27.12 özeti 1.2 mm.",
        })
    return {
        "summary": summary,
        "badges": [{"label": "Don riski", "severity": "warn"}],
        "items": items,
    }


def _europe_block():
    days = []
    pills = [
        ("2026-12-27", "Bugün Paz", "NÖTR", "AB", 5.7),
        ("2026-12-28", "28.12 Pzt", "NÖTR", "AB", 1.1),
        ("2026-12-29", "29.12 Sal", "YB", "AB", 1.1),
        ("2026-12-30", "30.12 Çar", "YB", "YB", 0.0),
        ("2026-12-31", "31.12 Per", "AB", "YB", 0.0),
    ]
    for idx, (date, label, eu, tr, precip) in enumerate(pills):
        days.append({
            "date": date,
            "day_label": label,
            "day_index": idx + 1,
            "eu_pill": eu,
            "tr_pill": tr,
            "tr_precip": precip,
            "eu_msl": 1018.0,
            "tr_msl": 1014.0,
            "tr_t850": 2.0,
        })
    return {
        "headline": (
            "Avrupa'da basınç şimdilik nötr, Afyon ise alçak basıncın etkisinde ve yağışlı. "
            "Salı günü Avrupa'ya, Çarşamba günü Afyon'a yüksek basınç yerleşiyor. "
            "31.12 itibarıyla Avrupa'da oluşan alçak basıncın Türkiye'ye ulaşması beklenmiyor."
        ),
        "regime_badge": {"label": "Dengeli", "severity": "neutral"},
        "east_block_status": "Doğu/Rusya basıncı 1022 hPa; doğu sırtı orta kuvvette.",
        "afyon_rain_signal": "Afyon'da Bugün Paz 5.7 mm yağış görünüyor.",
        "arrival_window": None,
        "days": days,
        "confidence_note": "İlk 6 gün için güven orta-yüksek.",
    }


def _valid_ai_payload():
    stations = {}
    for loc in ("Emirdağ", "Bolvadin"):
        stations[loc] = {
            "summary": f"{loc} için 27.12 günü hafif yağış var.",
            "items": {
                "wind": "Rüzgar 27.12 günü sakin.",
                "temp": "Sıcaklık 27.12 günü ılıman.",
                "pressure": "Basınç 27.12 günü dengeli.",
                "humidity": "Nem 27.12 günü normal.",
                "frost": "Don 27.12 için belirgin değil.",
                "precip": "Yağış 27.12 günü 1.2 mm.",
            },
        }
    return {
        "stations": stations,
        "europe": {
            "headline": (
                "Avrupa'da basınç şimdilik nötr, Afyon yağışlı. "
                "31.12 itibarıyla Avrupa'da oluşan alçak basıncın Türkiye'ye ulaşması beklenmiyor."
            ),
            "east_block_status": "Doğu/Rusya basıncı 1022 hPa.",
            "afyon_rain_signal": "Afyon'da Bugün Paz 5.7 mm yağış görünüyor.",
        },
    }


def _gemini_response(payload, status=200):
    response = Mock()
    response.status_code = status
    response.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": json.dumps(payload, ensure_ascii=False)}]}}]
    }
    return response


class GeminiClientTests(unittest.TestCase):
    def test_missing_key_skips_network_and_keeps_rule_text(self):
        stations = {"Emirdağ": _station_report()}
        europe = _europe_block()
        session = Mock()
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
            out_stations, out_europe = ai.enhance_synoptic_texts(
                stations, europe, now=TZ.localize(datetime(2026, 12, 27, 12, 0)), session=session
            )
        session.post.assert_not_called()
        self.assertEqual(out_stations["Emirdağ"]["summary"], stations["Emirdağ"]["summary"])
        self.assertFalse(out_stations["Emirdağ"].get("ai_assisted"))
        self.assertEqual(out_europe["headline"], europe["headline"])

    def test_successful_batch_uses_header_not_url_and_one_request(self):
        stations = {"Emirdağ": _station_report(), "Bolvadin": _station_report("Bolvadin özeti 27.12.")}
        europe = _europe_block()
        session = Mock()
        session.post.return_value = _gemini_response(_valid_ai_payload())
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = os.path.join(tmp, "cache.json")
            with patch.dict(os.environ, {"GEMINI_API_KEY": SECRET, "GEMINI_MODEL": ""}, clear=False):
                out_stations, out_europe = ai.enhance_synoptic_texts(
                    stations,
                    europe,
                    now=TZ.localize(datetime(2026, 12, 27, 12, 0)),
                    cache_path=cache_path,
                    session=session,
                )
            self.assertEqual(session.post.call_count, 1)
            args, kwargs = session.post.call_args
            url = args[0]
            self.assertIn("gemini-3.5-flash-lite", url)
            self.assertNotIn(SECRET, url)
            self.assertNotIn("key=", url)
            self.assertEqual(kwargs["headers"]["x-goog-api-key"], SECRET)
            self.assertEqual(kwargs["timeout"], ai.REQUEST_TIMEOUT)
            self.assertTrue(out_stations["Emirdağ"]["ai_assisted"])
            self.assertTrue(out_europe["ai_assisted"])
            self.assertIn("nötr", out_europe["headline"])
            self.assertEqual(out_stations["Emirdağ"]["items"][0]["key"], "wind")
            with open(cache_path, encoding="utf-8") as handle:
                cached = json.load(handle)
            self.assertEqual(cached["forecast_date"], "2026-12-27")
            self.assertNotIn(SECRET, json.dumps(cached))

    def test_cache_reuses_unchanged_forecast_and_skips_second_call(self):
        stations = {"Emirdağ": _station_report(), "Bolvadin": _station_report("Bolvadin özeti 27.12.")}
        europe = _europe_block()
        session = Mock()
        session.post.return_value = _gemini_response(_valid_ai_payload())
        now = TZ.localize(datetime(2026, 12, 27, 12, 0))
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = os.path.join(tmp, "cache.json")
            with patch.dict(os.environ, {"GEMINI_API_KEY": SECRET}, clear=False):
                ai.enhance_synoptic_texts(stations, europe, now=now, cache_path=cache_path, session=session)
                ai.enhance_synoptic_texts(stations, europe, now=now, cache_path=cache_path, session=session)
        self.assertEqual(session.post.call_count, 1)

    def test_day_rollover_and_changed_pills_invalidate_cache(self):
        stations = {"Emirdağ": _station_report(), "Bolvadin": _station_report("Bolvadin özeti 27.12.")}
        europe = _europe_block()
        session = Mock()
        session.post.return_value = _gemini_response(_valid_ai_payload())
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = os.path.join(tmp, "cache.json")
            with patch.dict(os.environ, {"GEMINI_API_KEY": SECRET}, clear=False):
                ai.enhance_synoptic_texts(
                    stations, europe, now=TZ.localize(datetime(2026, 12, 27, 12, 0)),
                    cache_path=cache_path, session=session,
                )
                ai.enhance_synoptic_texts(
                    stations, europe, now=TZ.localize(datetime(2026, 12, 28, 0, 10)),
                    cache_path=cache_path, session=session,
                )
                changed = _europe_block()
                changed["days"][0]["eu_pill"] = "YB"
                changed["headline"] = "Avrupa'da yüksek basınç hakim."
                session.post.return_value = _gemini_response(_valid_ai_payload())
                ai.enhance_synoptic_texts(
                    stations, changed, now=TZ.localize(datetime(2026, 12, 28, 1, 10)),
                    cache_path=cache_path, session=session,
                )
        self.assertEqual(session.post.call_count, 3)

    def test_timeout_quota_and_invalid_output_fall_back_silently(self):
        stations = {"Emirdağ": _station_report(), "Bolvadin": _station_report("Bolvadin özeti 27.12.")}
        europe = _europe_block()
        now = TZ.localize(datetime(2026, 12, 27, 12, 0))

        timeout_session = Mock()
        timeout_session.post.side_effect = ai.requests.Timeout()
        with patch.dict(os.environ, {"GEMINI_API_KEY": SECRET}, clear=False):
            out_stations, out_europe = ai.enhance_synoptic_texts(
                stations, europe, now=now, cache_path=os.path.join(tempfile.gettempdir(), "no-cache.json"),
                session=timeout_session,
            )
        self.assertEqual(out_europe["headline"], europe["headline"])
        self.assertFalse(out_stations["Emirdağ"].get("ai_assisted"))

        quota_session = Mock()
        quota_session.post.return_value = _gemini_response({}, status=429)
        with patch.dict(os.environ, {"GEMINI_API_KEY": SECRET}, clear=False):
            _, out_europe = ai.enhance_synoptic_texts(
                stations, europe, now=now, session=quota_session,
                cache_path=os.path.join(tempfile.gettempdir(), "no-cache-2.json"),
            )
        self.assertEqual(out_europe["headline"], europe["headline"])
        self.assertGreaterEqual(quota_session.post.call_count, 1)

        bad = _valid_ai_payload()
        bad["europe"]["headline"] = "02.01 tarihinde 99.9 mm kar bekleniyor."
        bad_session = Mock()
        bad_session.post.return_value = _gemini_response(bad)
        with patch.dict(os.environ, {"GEMINI_API_KEY": SECRET}, clear=False):
            _, out_europe = ai.enhance_synoptic_texts(
                stations, europe, now=now, session=bad_session,
                cache_path=os.path.join(tempfile.gettempdir(), "no-cache-3.json"),
            )
        self.assertEqual(out_europe["headline"], europe["headline"])

    def test_fallback_model_is_tried_when_primary_is_unavailable(self):
        session = Mock()
        session.post.side_effect = [
            _gemini_response({}, status=404),
            _gemini_response(_valid_ai_payload()),
        ]
        payload, model = ai.call_gemini("{}", SECRET, models=["gemini-3.5-flash-lite", "gemini-3.8-flash"], session=session)
        self.assertEqual(model, "gemini-3.8-flash")
        self.assertIn("stations", payload)
        first_url = session.post.call_args_list[0].args[0]
        second_url = session.post.call_args_list[1].args[0]
        self.assertIn("gemini-3.5-flash-lite", first_url)
        self.assertIn("gemini-3.8-flash", second_url)
        self.assertNotIn(SECRET, first_url + second_url)

    def test_html_is_escaped_and_key_never_appears_in_logs(self):
        dirty = '<img src=x onerror=alert(1)> 27.12 <b>yağış</b>'
        cleaned = ai.sanitize_ai_html(dirty)
        self.assertNotIn("<img", cleaned)
        self.assertNotIn("onerror", cleaned)
        self.assertIn("<b>yağış</b>", cleaned)
        self.assertIn("27.12", cleaned)

        stations = {"Emirdağ": _station_report(), "Bolvadin": _station_report("Bolvadin özeti 27.12.")}
        europe = _europe_block()
        session = Mock()
        session.post.side_effect = RuntimeError(f"boom {SECRET}")
        with patch.dict(os.environ, {"GEMINI_API_KEY": SECRET}, clear=False):
            with patch("builtins.print") as printer:
                ai.enhance_synoptic_texts(
                    stations, europe, now=TZ.localize(datetime(2026, 12, 27, 12, 0)),
                    session=session, cache_path=os.path.join(tempfile.gettempdir(), "no-cache-4.json"),
                )
        logged = " ".join(str(call) for call in printer.call_args_list)
        self.assertNotIn(SECRET, logged)

    def test_invented_european_low_is_rejected_when_days_have_none(self):
        stations = {"Emirdağ": _station_report()}
        europe = _europe_block()
        for day in europe["days"]:
            day["eu_pill"] = "YB"
        payload = {
            "stations": {
                "Emirdağ": _valid_ai_payload()["stations"]["Emirdağ"],
            },
            "europe": {
                "headline": "Avrupa'daki alçak basınç Türkiye'ye geliyor.",
                "east_block_status": europe["east_block_status"],
                "afyon_rain_signal": europe["afyon_rain_signal"],
            },
        }
        self.assertIsNone(ai.validate_ai_payload(payload, stations, europe))


class WorkflowSecretTests(unittest.TestCase):
    def test_weather_cron_reads_gemini_secret_and_commits_cache(self):
        path = os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", "weather_cron.yml")
        with open(path, encoding="utf-8") as handle:
            workflow = handle.read()
        self.assertIn("GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}", workflow)
        self.assertIn("synoptic_ai.py", workflow)
        self.assertIn("synoptic_ai_cache.json", workflow)
        self.assertNotIn("models.github.ai", workflow)
        self.assertNotIn("GITHUB_MODELS", workflow)


if __name__ == "__main__":
    unittest.main()
