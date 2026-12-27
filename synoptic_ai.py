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
REQUEST_TIMEOUT = (8, 45)
ITEM_KEYS = ("wind", "temp", "pressure", "humidity", "frost", "precip")
MAX_OUTPUT_TOKENS = 16384
SUMMARY_LEN_FLOOR = 280
SUMMARY_LEN_CAP = 420
ITEM_LEN_FLOOR = 720
ITEM_LEN_CAP = 960
HEADLINE_LEN_FLOOR = 400
HEADLINE_LEN_CAP = 520
NOTE_LEN_FLOOR = 320
NOTE_LEN_CAP = 420
DATE_TOKEN = re.compile(r"\b(\d{1,2})\.(\d{1,2})\b")
NUMBER_TOKEN = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?)")
TAG_RE = re.compile(r"</?([a-zA-Z0-9]+)(?:\s[^>]*)?>")
ALLOWED_TAGS = {"b"}
DATE_EMPHASIS = re.compile(r"\b\d{2}\.\d{2}(?:\s*\([^)]+\))?")
VALUE_EMPHASIS = re.compile(
    r"(?<![\w./])[-+]?\d+(?:[.,]\d+)?(?:\s*[–-]\s*[-+]?\d+(?:[.,]\d+)?)?\s*(?:mm|hPa|km/s|°C)"
)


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


def thinking_level_for(model):
    name = (model or "").lower()
    if "flash-lite" in name or name.endswith("-lite"):
        return "MINIMAL"
    return "LOW"


def _plain(text):
    unescaped = html.unescape(str(text or ""))
    return re.sub(r"<[^>]+>", "", unescaped)


def _plain_len(text):
    return len(re.sub(r"\s+", " ", _plain(text)).strip())


def field_limit(source_text, floor, cap):
    source_len = _plain_len(source_text)
    relative = max(floor, source_len + 80, int(source_len * 1.2) if source_len else floor)
    return min(cap, relative)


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


def _redact(message, api_key=None):
    text = str(message or "")
    key = api_key or gemini_api_key()
    if key:
        text = text.replace(key, "[redacted]")
    return text


def log_ai(message, api_key=None):
    print(_redact(message, api_key=api_key))


def sanitize_ai_html(text):
    raw = html.unescape(str(text or "")).strip()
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


def restore_emphasis(ai_html):
    text = str(ai_html or "")
    if not text or "<b>" in text:
        return text

    def wrap(match):
        return f"<b>{match.group(0)}</b>"

    text = DATE_EMPHASIS.sub(wrap, text)
    text = VALUE_EMPHASIS.sub(wrap, text)
    return text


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
    return isinstance(payload, dict) and bool(payload.get("stations") or payload.get("europe"))


def build_grounding_prompt(stations, europe_block, forecast_date):
    facts = {
        "forecast_date": forecast_date,
        "limits": {
            "summary_max_chars": SUMMARY_LEN_CAP,
            "item_max_chars": ITEM_LEN_CAP,
            "headline_max_chars": HEADLINE_LEN_CAP,
            "note_max_chars": NOTE_LEN_CAP,
        },
        "stations": {},
        "europe": None,
    }
    for loc, report in (stations or {}).items():
        facts["stations"][loc] = {
            "summary": report.get("summary"),
            "summary_max_chars": field_limit(report.get("summary"), SUMMARY_LEN_FLOOR, SUMMARY_LEN_CAP),
            "badges": [badge.get("label") for badge in (report.get("badges") or [])],
            "items": {},
        }
        for item in report.get("items") or []:
            facts["stations"][loc]["items"][item.get("key")] = {
                "text": _plain(item.get("html")),
                "max_chars": field_limit(item.get("html"), ITEM_LEN_FLOOR, ITEM_LEN_CAP),
            }
    if isinstance(europe_block, dict):
        facts["europe"] = {
            "rule_headline": europe_block.get("headline"),
            "headline_max_chars": field_limit(
                europe_block.get("headline"), HEADLINE_LEN_FLOOR, HEADLINE_LEN_CAP
            ),
            "badge": (europe_block.get("regime_badge") or {}).get("label"),
            "east_block_status": europe_block.get("east_block_status"),
            "east_max_chars": field_limit(
                europe_block.get("east_block_status"), NOTE_LEN_FLOOR, NOTE_LEN_CAP
            ),
            "afyon_rain_signal": europe_block.get("afyon_rain_signal"),
            "rain_max_chars": field_limit(
                europe_block.get("afyon_rain_signal"), NOTE_LEN_FLOOR, NOTE_LEN_CAP
            ),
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
        "Her alan için verilen max_chars sınırını aşma. Kaynak metinden belirgin daha uzun yazma.\n"
        "Şema:\n"
        "{"
        '"stations":{"İstasyonAdı":{"summary":"...","items":{"wind":"...","temp":"...","pressure":"...","humidity":"...","frost":"...","precip":"..."}}},'
        '"europe":{"headline":"...","east_block_status":"...","afyon_rain_signal":"..."}'
        "}\n"
        "İstasyon adları ve madde anahtarları girdidekiyle aynı olsun. "
        "Madde metinlerinde tarihleri ve önemli değerleri <b> ile vurgula; başka HTML kullanma.\n"
        "Gerçekler:\n"
    )
    return instructions + json.dumps(facts, ensure_ascii=False)


def _candidate(response_json):
    candidates = (response_json or {}).get("candidates") or []
    return candidates[0] if candidates else {}


def _extract_text(response_json):
    parts = ((_candidate(response_json).get("content") or {}).get("parts") or [])
    texts = []
    for part in parts:
        if not isinstance(part, dict) or part.get("thought"):
            continue
        texts.append(part.get("text") or "")
    return "".join(texts).strip()


def _finish_reason(response_json):
    return str(_candidate(response_json).get("finishReason") or "")


def _parse_json_payload(text):
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?", "", raw).strip()
        raw = re.sub(r"```$", "", raw).strip()
    return json.loads(raw)


def generation_config_for(model, include_thinking=True):
    config = {
        "temperature": 0.2,
        "maxOutputTokens": MAX_OUTPUT_TOKENS,
        "responseMimeType": "application/json",
    }
    if include_thinking:
        config["thinkingConfig"] = {"thinkingLevel": thinking_level_for(model)}
    return config


def call_gemini(prompt, api_key, models=None, session=None, timeout=REQUEST_TIMEOUT):
    models = list(models or configured_models())
    http = session or requests
    last_error = "Gemini yanıt vermedi"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    for model in models:
        url = GEMINI_URL.format(model=model)
        include_thinking = True
        for _attempt in range(2):
            body = {
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": generation_config_for(model, include_thinking=include_thinking),
            }
            try:
                response = http.post(url, headers=headers, json=body, timeout=timeout)
            except requests.Timeout:
                last_error = f"Gemini zaman aşımı ({model})"
                log_ai(last_error, api_key=api_key)
                break
            except requests.RequestException as exc:
                last_error = f"Gemini bağlantı hatası ({model}): {exc.__class__.__name__}"
                log_ai(last_error, api_key=api_key)
                break
            status = getattr(response, "status_code", 0)
            if status == 400 and include_thinking:
                last_error = f"Gemini HTTP 400 ({model}); thinkingConfig olmadan yeniden denenecek"
                log_ai(last_error, api_key=api_key)
                include_thinking = False
                continue
            if status in (404, 429, 500, 503):
                last_error = f"Gemini HTTP {status} ({model})"
                log_ai(last_error, api_key=api_key)
                break
            if status >= 400:
                last_error = f"Gemini HTTP {status} ({model})"
                log_ai(last_error, api_key=api_key)
                raise RuntimeError(last_error)
            try:
                payload = response.json()
            except Exception:
                last_error = f"Gemini JSON çözülemedi ({model})"
                log_ai(last_error, api_key=api_key)
                break
            finish = _finish_reason(payload)
            text = _extract_text(payload)
            if finish == "MAX_TOKENS":
                last_error = f"Gemini yanıtı kesildi ({model}, MAX_TOKENS)"
                log_ai(last_error, api_key=api_key)
                break
            if not text:
                last_error = f"Gemini boş yanıt ({model}, finishReason={finish or 'yok'})"
                log_ai(last_error, api_key=api_key)
                break
            try:
                return _parse_json_payload(text), model
            except Exception:
                last_error = f"Gemini çıktısı JSON değil ({model}, finishReason={finish or 'yok'})"
                log_ai(last_error, api_key=api_key)
                break
    raise RuntimeError(last_error)


def _too_long(text, limit):
    return _plain_len(text) > limit


def _invented_facts(text, allowed_dates, allowed_numbers):
    for date_key in _date_keys(text):
        if date_key not in allowed_dates:
            return True
    for number in _numbers(text):
        if number in allowed_numbers:
            continue
        if round(number) in allowed_numbers:
            continue
        if number >= 10 or (number != int(number)):
            return True
    return False


def _accept_text(raw, source, floor, cap, allowed_dates, allowed_numbers, as_html=False):
    if raw is None:
        return None, "eksik alan"
    text = sanitize_ai_html(raw) if as_html else sanitize_ai_text(raw)
    if as_html:
        text = restore_emphasis(text)
    if not text:
        return None, "boş metin"
    limit = field_limit(source, floor, cap)
    if _too_long(text, limit):
        return None, f"çok uzun ({_plain_len(text)}>{limit})"
    if _invented_facts(text, allowed_dates, allowed_numbers):
        return None, "girdiyle çelişen tarih veya sayı"
    return text, None


def validate_ai_payload(payload, stations, europe_block):
    if not isinstance(payload, dict):
        return None, ["çıktı nesne değil"]
    allowed_dates, allowed_numbers = _collect_allowed_facts(stations, europe_block)
    reasons = []
    cleaned_stations = {}
    station_out = payload.get("stations") if isinstance(payload.get("stations"), dict) else {}
    for loc, report in (stations or {}).items():
        block = station_out.get(loc) if isinstance(station_out.get(loc), dict) else {}
        cleaned = {"summary": None, "items": {}}
        summary, reason = _accept_text(
            block.get("summary"),
            report.get("summary"),
            SUMMARY_LEN_FLOOR,
            SUMMARY_LEN_CAP,
            allowed_dates,
            allowed_numbers,
        )
        if summary:
            cleaned["summary"] = summary
        elif block:
            reasons.append(f"{loc}.summary: {reason}")
        items_in = block.get("items") if isinstance(block.get("items"), dict) else {}
        for item in report.get("items") or []:
            key = item.get("key")
            text, item_reason = _accept_text(
                items_in.get(key),
                item.get("html"),
                ITEM_LEN_FLOOR,
                ITEM_LEN_CAP,
                allowed_dates,
                allowed_numbers,
                as_html=True,
            )
            if text:
                cleaned["items"][key] = text
            elif items_in:
                reasons.append(f"{loc}.{key}: {item_reason}")
        if cleaned["summary"] or cleaned["items"]:
            cleaned_stations[loc] = cleaned

    cleaned = {"stations": cleaned_stations, "europe": None}
    if isinstance(europe_block, dict) and europe_block.get("days"):
        europe_in = payload.get("europe") if isinstance(payload.get("europe"), dict) else {}
        europe_clean = {}
        headline, reason = _accept_text(
            europe_in.get("headline"),
            europe_block.get("headline"),
            HEADLINE_LEN_FLOOR,
            HEADLINE_LEN_CAP,
            allowed_dates,
            allowed_numbers,
        )
        if headline:
            europe_days = europe_block.get("days") or []
            europe_has_low = any(day.get("eu_pill") == "AB" for day in europe_days)
            lowered = headline.lower()
            if (not europe_has_low) and ("avrupa" in lowered) and ("alçak" in lowered):
                reasons.append("europe.headline: günlerde olmayan Avrupa alçak basıncı")
            else:
                europe_clean["headline"] = headline
        elif europe_in:
            reasons.append(f"europe.headline: {reason}")
        for field, source_key, floor, cap in (
            ("east_block_status", "east_block_status", NOTE_LEN_FLOOR, NOTE_LEN_CAP),
            ("afyon_rain_signal", "afyon_rain_signal", NOTE_LEN_FLOOR, NOTE_LEN_CAP),
        ):
            text, note_reason = _accept_text(
                europe_in.get(field),
                europe_block.get(source_key),
                floor,
                cap,
                allowed_dates,
                allowed_numbers,
            )
            if text:
                europe_clean[field] = text
            elif europe_in:
                reasons.append(f"europe.{field}: {note_reason}")
        if europe_clean:
            cleaned["europe"] = europe_clean

    if not cleaned_stations and not cleaned["europe"]:
        return None, reasons or ["kullanılabilir alan yok"]
    return cleaned, reasons


def apply_ai_payload(stations, europe_block, payload):
    updated_stations = {}
    payload = payload or {}
    station_payload = payload.get("stations") or {}
    for loc, report in (stations or {}).items():
        new_report = dict(report)
        ai_station = station_payload.get(loc) or {}
        used = False
        if ai_station.get("summary"):
            new_report["summary"] = ai_station["summary"]
            used = True
        new_items = []
        ai_items = ai_station.get("items") or {}
        for item in report.get("items") or []:
            new_item = dict(item)
            replacement = ai_items.get(item.get("key"))
            if replacement:
                new_item["html"] = replacement
                used = True
            new_items.append(new_item)
        new_report["items"] = new_items
        if used:
            new_report["ai_assisted"] = True
        else:
            new_report.pop("ai_assisted", None)
        updated_stations[loc] = new_report

    updated_europe = europe_block
    europe_ai = payload.get("europe") if isinstance(payload, dict) else None
    if isinstance(europe_block, dict) and isinstance(europe_ai, dict) and europe_ai:
        updated_europe = dict(europe_block)
        used = False
        for field in ("headline", "east_block_status", "afyon_rain_signal"):
            if europe_ai.get(field):
                updated_europe[field] = europe_ai[field]
                used = True
        if used:
            updated_europe["ai_assisted"] = True
        else:
            updated_europe.pop("ai_assisted", None)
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
    api_key = None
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
            validated, reasons = validate_ai_payload(cache.get("payload"), stations, europe_block)
            if validated:
                if reasons:
                    log_ai("Sinoptik önbellek kısmen kullanıldı: " + "; ".join(reasons[:6]), api_key=api_key)
                else:
                    log_ai("Sinoptik yorum önbellekten kullanıldı.", api_key=api_key)
                return apply_ai_payload(stations, europe_block, validated)
            log_ai(
                "Sinoptik önbellek doğrulanamadı: " + "; ".join((reasons or ["bilinmeyen neden"])[:6]),
                api_key=api_key,
            )

        prompt = build_grounding_prompt(stations, europe_block, forecast_date)
        raw_payload, model = call_gemini(prompt, api_key, session=session)
        validated, reasons = validate_ai_payload(raw_payload, stations, europe_block)
        if not validated:
            log_ai(
                "Sinoptik yapay zeka çıktısı doğrulanamadı; kural tabanlı metin kullanılıyor. "
                + "; ".join((reasons or ["bilinmeyen neden"])[:8]),
                api_key=api_key,
            )
            return stations, europe_block
        if reasons:
            log_ai(
                "Sinoptik yapay zeka çıktısının bazı alanları reddedildi: " + "; ".join(reasons[:8]),
                api_key=api_key,
            )

        save_cache(
            {
                "forecast_date": forecast_date,
                "fingerprint": fingerprint,
                "model": model,
                "payload": validated,
            },
            path=cache_path,
        )
        log_ai(f"Sinoptik yorum Gemini ile güncellendi ({model}).", api_key=api_key)
        return apply_ai_payload(stations, europe_block, validated)
    except Exception as exc:
        log_ai(
            "Sinoptik yapay zeka adımı atlandı; kural tabanlı metin kullanılıyor. "
            f"Neden: {exc}",
            api_key=api_key,
        )
        return stations, europe_block
