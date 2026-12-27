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
            gen = kwargs["json"]["generationConfig"]
            self.assertEqual(gen["maxOutputTokens"], ai.MAX_OUTPUT_TOKENS)
            self.assertGreaterEqual(gen["maxOutputTokens"], 8192)
            self.assertEqual(gen["responseMimeType"], "application/json")
            self.assertEqual(gen["thinkingConfig"]["thinkingLevel"], "MINIMAL")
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
                first_stations, first_europe = ai.enhance_synoptic_texts(
                    stations, europe, now=now, cache_path=cache_path, session=session
                )
                second_stations, second_europe = ai.enhance_synoptic_texts(
                    stations, europe, now=now, cache_path=cache_path, session=session
                )
        self.assertEqual(session.post.call_count, 1)
        self.assertEqual(first_europe["headline"], second_europe["headline"])
        self.assertEqual(
            first_stations["Emirdağ"]["items"][0]["html"],
            second_stations["Emirdağ"]["items"][0]["html"],
        )
        self.assertNotIn("&amp;#x27;", second_europe.get("afyon_rain_signal") or "")
        self.assertNotIn("&amp;quot;", json.dumps(second_stations, ensure_ascii=False))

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
        self.assertIn("Neden:", logged)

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
        cleaned, reasons = ai.validate_ai_payload(payload, stations, europe)
        self.assertIsNotNone(cleaned)
        self.assertFalse((cleaned.get("europe") or {}).get("headline"))
        self.assertTrue(any("alçak" in reason for reason in reasons))


def _load_live_fixture():
    path = os.path.join(os.path.dirname(__file__), "..", "docs", "weather_data.json")
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    stations = {}
    for loc, block in (data.get("locations") or {}).items():
        stations[loc] = block.get("synoptic") or {}
    return stations, data.get("europe_synoptic") or {}


def _fixed_station_report(name, precip_html):
    items = []
    for key, title, html in (
        ("wind", "Rüzgar", f"{name} için rüzgar <b>27.12</b> günü 12 km/s civarında kalır."),
        ("temp", "Sıcaklık & Genlik", f"{name} için <b>27.12</b> gündüz 6.9°C, gece 3.2°C beklenir."),
        ("pressure", "Basınç", f"{name} basıncı 1019.6 hPa ile ılımlı yüksek basınç etkisindedir."),
        ("humidity", "Nem & Sis", f"{name} sabah nemi yüksektir; <b>27.12</b> pus görülebilir."),
        ("frost", "Don & Buzlanma", f"{name} için <b>31.12</b> gecesi -2.2°C ile don riski vardır."),
        ("precip", "Cephe & Yağış", precip_html),
    ):
        items.append({
            "key": key,
            "title": title,
            "icon": "•",
            "severity": "info",
            "html": html,
        })
    return {
        "summary": f"{name} için 5 günlük kural özeti: yağış geçişleri ve serin sabahlar beklenir.",
        "badges": [{"label": "Don riski", "severity": "warn"}],
        "items": items,
    }


def _fixed_rule_fixture():
    precip = (
        "<b>27.12</b> Paz günü yaklaşık 5.6 mm yağış bekleniyor, yer yer kar veya sulu kar görülebilir. "
        "<b>28.12</b> Pzt günü yaklaşık 0.7 mm, <b>29.12</b> Sal günü yaklaşık 1.2 mm yağış bekleniyor; "
        "yükseklerde ayrışma sürer. Emirdağ 980 m yağmur, Avdan 1350 m sulu kar alabilir. "
        "Cephe geçişi sırasında rüzgar zaman zaman 25 km/s değerine yaklaşabilir ve görüş mesafesi "
        "kısa süreli düşebilir. Yağışın büyük bölümü öğleden sonra ve akşam saatlerinde toplanır; "
        "geceye doğru sağanak aralıkları seyrekleşir. <b>30.12</b> Çar günü yağış ihtimali azalır, "
        "ancak zemindeki ıslaklık ve yer yer buzlanma sabah saatlerinde devam edebilir. "
        "Bu metin doğrulama testi için sabitlenmiş uzun kural çıktısıdır ve canlı weather_data.json "
        "dosyasındaki günlük kısalmalardan etkilenmez."
    )
    stations = {
        name: _fixed_station_report(name, precip)
        for name in ("Emirdağ", "Bolvadin", "Bayat", "Kemerkaya", "Avdan (Kemerkaya)")
    }
    europe = {
        "headline": (
            "Avrupa'da basınç şimdilik nötr, Afyon ise alçak basıncın etkisinde ve yağışlı. "
            "Salı günü Avrupa'ya, Çarşamba günü Afyon'a yüksek basınç yerleşiyor. "
            "31.12 itibarıyla Avrupa'da oluşan alçak basıncın Türkiye'ye ulaşması beklenmiyor."
        ),
        "east_block_status": "Doğu/Rusya basıncı 1022 hPa; doğu sırtı orta kuvvette.",
        "afyon_rain_signal": "Afyon'da Bugün Paz 5.7 mm yağış görünüyor.",
        "days": [
            {"date": "2026-12-27", "eu_pill": "AB", "tr_pill": "AB"},
            {"date": "2026-12-28", "eu_pill": "NÖTR", "tr_pill": "AB"},
            {"date": "2026-12-29", "eu_pill": "YB", "tr_pill": "AB"},
        ],
    }
    return stations, europe


def _rule_payload(stations, europe):
    payload = {"stations": {}, "europe": None}
    for loc, report in stations.items():
        payload["stations"][loc] = {
            "summary": report.get("summary"),
            "items": {item.get("key"): item.get("html") for item in (report.get("items") or [])},
        }
    if europe:
        payload["europe"] = {
            "headline": europe.get("headline"),
            "east_block_status": europe.get("east_block_status"),
            "afyon_rain_signal": europe.get("afyon_rain_signal"),
        }
    return payload


class RealDataHardeningTests(unittest.TestCase):
    def test_live_rule_texts_pass_validation_and_keep_emphasis(self):
        stations, europe = _fixed_rule_fixture()
        self.assertGreaterEqual(len(stations), 5)
        precip = next(item for item in stations["Emirdağ"]["items"] if item["key"] == "precip")
        self.assertGreater(ai._plain_len(precip["html"]), 520)

        cleaned, reasons = ai.validate_ai_payload(_rule_payload(stations, europe), stations, europe)
        self.assertIsNotNone(cleaned, reasons)
        self.assertEqual(reasons, [])
        self.assertIn("<b>", cleaned["stations"]["Emirdağ"]["items"]["precip"])
        self.assertEqual(
            ai._plain_len(cleaned["stations"]["Emirdağ"]["items"]["precip"]),
            ai._plain_len(precip["html"]),
        )

        prompt = ai.build_grounding_prompt(stations, europe, "2026-12-27")
        self.assertIn("max_chars", prompt)
        self.assertIn(str(ai.ITEM_LEN_CAP), prompt)
        self.assertIn("<b>", prompt)

    def test_partial_field_fallback_keeps_valid_ai_text(self):
        stations, europe = _load_live_fixture()
        payload = _rule_payload(stations, europe)
        payload["stations"]["Emirdağ"]["items"]["precip"] = "02.01 tarihinde 99.9 mm uydurma yağış."
        payload["europe"]["headline"] = "Avrupa'da basınç şimdilik nötr, Afyon yağışlı."
        cleaned, reasons = ai.validate_ai_payload(payload, stations, europe)
        self.assertTrue(any("Emirdağ.precip" in reason for reason in reasons))
        self.assertNotIn("precip", cleaned["stations"]["Emirdağ"]["items"])
        self.assertIn("wind", cleaned["stations"]["Emirdağ"]["items"])

        out_stations, out_europe = ai.apply_ai_payload(stations, europe, cleaned)
        original_precip = next(item["html"] for item in stations["Emirdağ"]["items"] if item["key"] == "precip")
        new_precip = next(item["html"] for item in out_stations["Emirdağ"]["items"] if item["key"] == "precip")
        self.assertEqual(new_precip, original_precip)
        self.assertTrue(out_stations["Emirdağ"]["ai_assisted"])
        self.assertEqual(out_europe["headline"], payload["europe"]["headline"])
        self.assertTrue(out_europe["ai_assisted"])

    def test_cache_reuse_does_not_double_escape_apostrophes(self):
        stations = {"Emirdağ": _station_report("Afyon'da 27.12 yağış var.")}
        europe = _europe_block()
        payload = {
            "stations": {
                "Emirdağ": {
                    "summary": "Afyon'da 27.12 yağış var.",
                    "items": {
                        "wind": "Rüzgar 27.12 günü sakin.",
                        "temp": "Sıcaklık 27.12 günü ılıman.",
                        "pressure": "Basınç 27.12 günü dengeli.",
                        "humidity": "Nem 27.12 günü normal.",
                        "frost": "Don 27.12 için belirgin değil.",
                        "precip": "Yağış 27.12 günü 1.2 mm.",
                    },
                }
            },
            "europe": {
                "headline": europe["headline"],
                "east_block_status": europe["east_block_status"],
                "afyon_rain_signal": "Afyon'da Bugün Paz 5.7 mm yağış görünüyor.",
            },
        }
        session = Mock()
        session.post.return_value = _gemini_response(payload)
        now = TZ.localize(datetime(2026, 12, 27, 12, 0))
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = os.path.join(tmp, "cache.json")
            with patch.dict(os.environ, {"GEMINI_API_KEY": SECRET}, clear=False):
                first_stations, first_europe = ai.enhance_synoptic_texts(
                    stations, europe, now=now, cache_path=cache_path, session=session
                )
                second_stations, second_europe = ai.enhance_synoptic_texts(
                    stations, europe, now=now, cache_path=cache_path, session=session
                )
        self.assertEqual(session.post.call_count, 1)
        self.assertEqual(first_europe["afyon_rain_signal"], second_europe["afyon_rain_signal"])
        self.assertIn("Afyon'da", second_europe["afyon_rain_signal"])
        self.assertNotIn("&amp;", second_europe["afyon_rain_signal"])
        self.assertEqual(first_stations["Emirdağ"]["summary"], second_stations["Emirdağ"]["summary"])

    def test_plain_ai_items_regain_bold_dates_and_values(self):
        restored = ai.restore_emphasis("27.12 (Paz) günü 5.6 mm yağış ve 25 km/s rüzgar var.")
        self.assertIn("<b>27.12 (Paz)</b>", restored)
        self.assertIn("<b>5.6 mm</b>", restored)
        self.assertIn("<b>25 km/s</b>", restored)

    def test_truncated_response_is_logged_and_falls_back(self):
        stations = {"Emirdağ": _station_report(), "Bolvadin": _station_report("Bolvadin özeti 27.12.")}
        europe = _europe_block()
        session = Mock()
        truncated = Mock()
        truncated.status_code = 200
        truncated.json.return_value = {
            "candidates": [{
                "finishReason": "MAX_TOKENS",
                "content": {"parts": [{"text": '{"stations":'}]},
            }]
        }
        session.post.return_value = truncated
        with patch.dict(os.environ, {"GEMINI_API_KEY": SECRET}, clear=False):
            with patch("builtins.print") as printer:
                out_stations, out_europe = ai.enhance_synoptic_texts(
                    stations,
                    europe,
                    now=TZ.localize(datetime(2026, 12, 27, 12, 0)),
                    session=session,
                    cache_path=os.path.join(tempfile.gettempdir(), "no-cache-trunc.json"),
                )
        logged = " ".join(str(call) for call in printer.call_args_list)
        self.assertIn("MAX_TOKENS", logged)
        self.assertNotIn(SECRET, logged)
        self.assertEqual(out_europe["headline"], europe["headline"])
        self.assertFalse(out_stations["Emirdağ"].get("ai_assisted"))

    def test_flash_fallback_uses_low_thinking_not_minimal(self):
        self.assertEqual(ai.thinking_level_for("gemini-3.5-flash-lite"), "MINIMAL")
        self.assertEqual(ai.thinking_level_for("gemini-3.8-flash"), "LOW")
        config = ai.generation_config_for("gemini-3.8-flash")
        self.assertEqual(config["thinkingConfig"]["thinkingLevel"], "LOW")
        self.assertEqual(config["maxOutputTokens"], 16384)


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
