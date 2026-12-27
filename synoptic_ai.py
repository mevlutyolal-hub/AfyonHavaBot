"""Optional Gemini rewriting for synoptic commentary.

The weather update must keep working when the key is missing or the API fails.
The API key is read from GEMINI_API_KEY and sent only in a request header.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
from datetime import datetime

import requests

CACHE_FILE = "synoptic_ai_cache.json"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODELS = ("gemini-3.8-flash",)
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
REQUEST_TIMEOUT = (8, 25)
ITEM_KEYS = ("wind", "temp", "pressure", "humidity", "frost", "precip")
MAX_SUMMARY_LEN = 320
MAX_ITEM_LEN = 520
MAX_HEADLINE_LEN = 360
MAX_NOTE_LEN = 280
DATE_TOKEN = re.compile(r"\b(\d{1,2})\.(\d{1,2})\b")
NUMBER_TOKEN = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?)")
TAG_RE = re.compile(r"</?([a-zA-Z0-9]+)(?:\s[^>]*)?>")
ALLOWED_TAGS = {"b"}


def gemini_api_key():
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    return key or None


def configured_models():
    override = (os.environ.get("GEMINI_MODEL") or "").strip()
    models = []
    if override:
        models.append(override)
    for name in (DEFAULT_MODEL,) + FALLBACK_MODELS:
        if name not in models:
            models.append(name)
    return models


def _plain(text):
    return re.sub(r"<[^>]+>", " ", str(text or ""))


def _date_keys(text):
    keys = []
    for day, month in DATE_TOKEN.findall(_plain(text)):
        keys.append(f"{int(day):02d}.{int(month):02d}")
    return keys


def _numbers(text):
    cleaned = DATE_TOKEN.sub(" ", _plain(text).replace(",", "."))
    values = []
    for raw in NUMBER_TOKEN.findall(cleaned):
        try:
            values.append(round(float(raw), 1))
        except ValueError:
            continue
    return values


def sanitize_ai_html(text):
    raw = str(text or "").strip()
    if not raw:
        return ""
    parts = []
    last = 0
    for match in TAG_RE.finditer(raw):
        parts.append(html.escape(raw[last:match.start()]))
        tag = match.group(1).lower()
        if tag in ALLOWED_TAGS:
            parts.append(f"</{tag}>" if match.group(0).startswith("</") else f"<{tag}>")
        last = match.end()
    parts.append(html.escape(raw[last:]))
    cleaned = "".join(parts)
    cleaned = cleaned.replace("**", "")
    return re.sub(r"\s+", " ", cleaned).strip()


def sanitize_ai_text(text):
    return html.unescape(sanitize_ai_html(text)).replace("<b>", "").replace("</b>", "").strip()


def _collect_allowed_facts(stations, europe_block):
    dates = set()
    numbers = set()
    blobs = []

    def absorb(value):
        if value is None:
            return
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            numbers.add(round(float(value), 1))
            numbers.add(round(float(value)))
            blobs.append(str(value))
            return
        text = str(value)
        blobs.append(text)
        dates.update(_date_keys(text))
        numbers.update(_numbers(text))

    for report in (stations or {}).values():
        absorb(report.get("summary"))
        for item in report.get("items") or []:
            absorb(item.get("html"))
            absorb(item.get("title"))
        for badge in report.get("badges") or []:
            absorb(badge.get("label"))

    if isinstance(europe_block, dict):
        for field in (
            "headline",
            "east_block_status",
            "afyon_rain_signal",
            "confidence_note",
        ):
            absorb(europe_block.get(field))
        arrival = europe_block.get("arrival_window") or {}
        absorb(arrival.get("day_label"))
        absorb(arrival.get("date"))
        absorb(arrival.get("label"))
        for day in europe_block.get("days") or []:
            absorb(day.get("date"))
            absorb(day.get("day_label"))
            absorb(day.get("tr_precip"))
            absorb(day.get("eu_pill"))
            absorb(day.get("tr_pill"))
            absorb(day.get("eu_msl"))
            absorb(day.get("tr_msl"))
            absorb(day.get("tr_t850"))
            date = str(day.get("date") or "")
            if len(date) >= 10:
                dates.add(f"{date[8:10]}.{date[5:7]}")
    blob = " ".join(blobs)
    dates.update(_date_keys(blob))
    numbers.update(_numbers(blob))
    return dates, numbers


def _fingerprint_payload(stations, europe_block, forecast_date):
    payload = {
        "date": forecast_date,
        "stations": {},
        "europe": None,
    }
    for loc, report in sorted((stations or {}).items()):
        payload["stations"][loc] = {
            "summary": report.get("summary"),
            "items": [
                {"key": item.get("key"), "html": item.get("html"), "severity": item.get("severity")}
                for item in (report.get("items") or [])
            ],
            "badges": report.get("badges") or [],
        }
    if isinstance(europe_block, dict):
        payload["europe"] = {
            "headline": europe_block.get("headline"),
            "badge": europe_block.get("regime_badge"),
            "east": europe_block.get("east_block_status"),
            "rain": europe_block.get("afyon_rain_signal"),
            "arrival": europe_block.get("arrival_window"),
            "days": [
                {
                    "date": day.get("date"),
                    "eu_pill": day.get("eu_pill"),
                    "tr_pill": day.get("tr_pill"),
                    "tr_precip": day.get("tr_precip"),
                }
                for day in (europe_block.get("days") or [])
            ],
        }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def load_cache(path=CACHE_FILE):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_cache(data, path=CACHE_FILE):
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_path, path)


def cache_is_reusable(cache, fingerprint, forecast_date):
    if not isinstance(cache, dict):
        return False
    if cache.get("forecast_date") != forecast_date:
        return False
    if cache.get("fingerprint") != fingerprint:
        return False
    payload = cache.get("payload")
    return isinstance(payload, dict) and bool(payload.get("stations"))


def build_grounding_prompt(stations, europe_block, forecast_date):
    facts = {
        "forecast_date": forecast_date,
        "stations": {},
        "europe": None,
    }
    for loc, report in (stations or {}).items():
        facts["stations"][loc] = {
            "summary": report.get("summary"),
            "badges": [badge.get("label") for badge in (report.get("badges") or [])],
            "items": {
                item.get("key"): _plain(item.get("html"))
                for item in (report.get("items") or [])
            },
        }
    if isinstance(europe_block, dict):
        facts["europe"] = {
            "rule_headline": europe_block.get("headline"),
            "badge": (europe_block.get("regime_badge") or {}).get("label"),
            "east_block_status": europe_block.get("east_block_status"),
            "afyon_rain_signal": europe_block.get("afyon_rain_signal"),
            "arrival_window": europe_block.get("arrival_window"),
            "days": [
                {
                    "date": day.get("date"),
                    "label": day.get("day_label"),
                    "europe": day.get("eu_pill"),
                    "afyon": day.get("tr_pill"),
                    "afyon_mm": day.get("tr_precip"),
                }
                for day in (europe_block.get("days") or [])
            ],
        }
    instructions = (
        "Sen bir meteoroloji metin editörüsün. Aşağıdaki hesaplanmış tahmin gerçeklerine "
        "sıkı sıkıya bağlı kal. Yeni tarih, sayı, sistem veya uyarı uydurma. "
        "Sade, doğal Türkçe yaz. Olayları yakından uzağa, kronolojik anlat. "
        "Telefon kartına sığacak kadar kısa tut. Avrupa alçak basıncını yalnızca "
        "günlerde Avrupa AB ise an. JSON dışında hiçbir şey yazma.\n"
        "Şema:\n"
        "{"
        '"stations":{"İstasyonAdı":{"summary":"...","items":{"wind":"...","temp":"...","pressure":"...","humidity":"...","frost":"...","precip":"..."}}},'
        '"europe":{"headline":"...","east_block_status":"...","afyon_rain_signal":"..."}'
        "}\n"
        "İstasyon adları ve madde anahtarları girdidekiyle aynı olsun. "
        "Madde metinlerinde yalnızca düz metin kullan; HTML gerekmez.\n"
        "Gerçekler:\n"
    )
    return instructions + json.dumps(facts, ensure_ascii=False)


def _extract_text(response_json):
    candidates = (response_json or {}).get("candidates") or []
    if not candidates:
        return ""
    parts = ((candidates[0] or {}).get("content") or {}).get("parts") or []
    texts = [part.get("text") or "" for part in parts if isinstance(part, dict)]
    return "".join(texts).strip()


def _parse_json_payload(text):
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?", "", raw).strip()
        raw = re.sub(r"```$", "", raw).strip()
    return json.loads(raw)


def call_gemini(prompt, api_key, models=None, session=None, timeout=REQUEST_TIMEOUT):
    models = list(models or configured_models())
    http = session or requests
    last_error = "Gemini yanıt vermedi"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 4096,
            "responseMimeType": "application/json",
        },
    }
    for model in models:
        url = GEMINI_URL.format(model=model)
        try:
            response = http.post(url, headers=headers, json=body, timeout=timeout)
        except requests.Timeout:
            last_error = "Gemini zaman aşımı"
            continue
        except requests.RequestException:
            last_error = "Gemini bağlantı hatası"
            continue
        status = getattr(response, "status_code", 0)
        if status in (404, 429, 500, 503):
            last_error = f"Gemini HTTP {status}"
            continue
        if status >= 400:
            last_error = f"Gemini HTTP {status}"
            break
        try:
            payload = response.json()
        except Exception:
            last_error = "Gemini JSON çözülemedi"
            continue
        text = _extract_text(payload)
        if not text:
            last_error = "Gemini boş yanıt"
            continue
        try:
            return _parse_json_payload(text), model
        except Exception:
            last_error = "Gemini çıktısı JSON değil"
            continue
    raise RuntimeError(last_error)


def _too_long(text, limit):
    return len(_plain(text)) > limit


def _invented_facts(text, allowed_dates, allowed_numbers):
    for date_key in _date_keys(text):
        if date_key not in allowed_dates:
            return True
    for number in _numbers(text):
        if number in allowed_numbers:
            continue
        if round(number) in allowed_numbers:
            continue
        # Allow small integers that commonly appear as day counts already in text,
        # but reject clearly new measurements.
        if number >= 10 or (number != int(number)):
            return True
    return False


def validate_ai_payload(payload, stations, europe_block):
    if not isinstance(payload, dict):
        return None
    station_out = payload.get("stations")
    if not isinstance(station_out, dict):
        return None
    allowed_dates, allowed_numbers = _collect_allowed_facts(stations, europe_block)
    cleaned_stations = {}
    for loc, report in (stations or {}).items():
        block = station_out.get(loc)
        if not isinstance(block, dict):
            return None
        summary = sanitize_ai_text(block.get("summary"))
        items_in = block.get("items")
        if not summary or _too_long(summary, MAX_SUMMARY_LEN):
            return None
        if _invented_facts(summary, allowed_dates, allowed_numbers):
            return None
        if not isinstance(items_in, dict):
            return None
        cleaned_items = {}
        expected_keys = [item.get("key") for item in (report.get("items") or [])]
        for key in expected_keys:
            text = sanitize_ai_html(items_in.get(key))
            if not text or _too_long(text, MAX_ITEM_LEN):
                return None
            if _invented_facts(text, allowed_dates, allowed_numbers):
                return None
            cleaned_items[key] = text
        cleaned_stations[loc] = {"summary": summary, "items": cleaned_items}

    cleaned = {"stations": cleaned_stations, "europe": None}
    if isinstance(europe_block, dict) and europe_block.get("days"):
        europe_in = payload.get("europe")
        if not isinstance(europe_in, dict):
            return None
        headline = sanitize_ai_text(europe_in.get("headline"))
        east = sanitize_ai_text(europe_in.get("east_block_status") or europe_block.get("east_block_status"))
        rain = sanitize_ai_text(europe_in.get("afyon_rain_signal") or europe_block.get("afyon_rain_signal"))
        if not headline or _too_long(headline, MAX_HEADLINE_LEN):
            return None
        if _too_long(east, MAX_NOTE_LEN) or _too_long(rain, MAX_NOTE_LEN):
            return None
        for text in (headline, east, rain):
            if _invented_facts(text, allowed_dates, allowed_numbers):
                return None
        europe_days = europe_block.get("days") or []
        europe_has_low = any(day.get("eu_pill") == "AB" for day in europe_days)
        lowered = headline.lower()
        if (not europe_has_low) and ("avrupa" in lowered) and ("alçak" in lowered):
            return None
        cleaned["europe"] = {
            "headline": headline,
            "east_block_status": east,
            "afyon_rain_signal": rain,
        }
    return cleaned


def apply_ai_payload(stations, europe_block, payload):
    updated_stations = {}
    for loc, report in (stations or {}).items():
        new_report = dict(report)
        ai_station = payload["stations"][loc]
        new_report["summary"] = ai_station["summary"]
        new_items = []
        for item in report.get("items") or []:
            new_item = dict(item)
            new_item["html"] = ai_station["items"][item.get("key")]
            new_items.append(new_item)
        new_report["items"] = new_items
        new_report["ai_assisted"] = True
        updated_stations[loc] = new_report

    updated_europe = europe_block
    if isinstance(europe_block, dict) and payload.get("europe"):
        updated_europe = dict(europe_block)
        updated_europe["headline"] = payload["europe"]["headline"]
        updated_europe["east_block_status"] = payload["europe"]["east_block_status"]
        updated_europe["afyon_rain_signal"] = payload["europe"]["afyon_rain_signal"]
        updated_europe["ai_assisted"] = True
    return updated_stations, updated_europe


def enhance_synoptic_texts(
    stations,
    europe_block,
    now=None,
    cache_path=CACHE_FILE,
    session=None,
):
    """Rewrite displayed synoptic texts with Gemini when possible.

    Always returns usable rule-based or AI texts. Never raises to the caller.
    """
    stations = stations or {}
    try:
        api_key = gemini_api_key()
        if not api_key or not stations:
            return stations, europe_block

        if now is None:
            forecast_date = datetime.now().strftime("%Y-%m-%d")
        elif hasattr(now, "strftime"):
            forecast_date = now.strftime("%Y-%m-%d")
        else:
            forecast_date = str(now)[:10]

        fingerprint = _fingerprint_payload(stations, europe_block, forecast_date)
        cache = load_cache(cache_path)
        if cache_is_reusable(cache, fingerprint, forecast_date):
            validated = validate_ai_payload(cache.get("payload"), stations, europe_block)
            if validated:
                print("Sinoptik yorum önbellekten kullanıldı.")
                return apply_ai_payload(stations, europe_block, validated)

        prompt = build_grounding_prompt(stations, europe_block, forecast_date)
        raw_payload, model = call_gemini(prompt, api_key, session=session)
        validated = validate_ai_payload(raw_payload, stations, europe_block)
        if not validated:
            print("Sinoptik yapay zeka çıktısı doğrulanamadı; kural tabanlı metin kullanılıyor.")
            return stations, europe_block

        save_cache(
            {
                "forecast_date": forecast_date,
                "fingerprint": fingerprint,
                "model": model,
                "payload": validated,
            },
            path=cache_path,
        )
        print(f"Sinoptik yorum Gemini ile güncellendi ({model}).")
        return apply_ai_payload(stations, europe_block, validated)
    except Exception:
        print("Sinoptik yapay zeka adımı atlandı; kural tabanlı metin kullanılıyor.")
        return stations, europe_block
