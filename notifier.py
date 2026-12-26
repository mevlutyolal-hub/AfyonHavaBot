import os
import json
import requests
from datetime import datetime, timedelta
from email.header import Header
import pytz
from analyzer import classify_hourly_phase, deg_to_turkish_wind
from scraper_models import atomic_write_json

STATE_FILE = "alert_state.json"

def _load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def _save_state(state):
    atomic_write_json(STATE_FILE, state)

def _encode_ntfy_header(value):
    text = "" if value is None else str(value)
    try:
        text.encode("latin-1")
        return text
    except UnicodeEncodeError:
        return Header(text, "utf-8").encode()

def send_ntfy_push(title, message, priority="default", tags="partly_sunny"):
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return False

    url = f"https://ntfy.sh/{topic}"
    headers = {
        "Title": _encode_ntfy_header(title),
        "Priority": priority,
        "Tags": tags
    }
    try:
        res = requests.post(url, data=message.encode("utf-8"), headers=headers, timeout=12)
        return res.status_code in (200, 201, 202)
    except Exception:
        return False

def _can_send(state, key, now, cooldown_hours=6):
    last_iso = state.get("push_sent", {}).get(key)
    if not last_iso:
        return True
    try:
        last_dt = datetime.fromisoformat(last_iso)
        return (now - last_dt) >= timedelta(hours=cooldown_hours)
    except Exception:
        return True

def _mark_sent(state, key, now):
    if "push_sent" not in state:
        state["push_sent"] = {}
    state["push_sent"][key] = now.isoformat()

def check_and_send_forecast_alerts(all_results, live_map, now):
    """
    Saatlik ana model güncellemesinde yaklaşan yağış/kar, kuvvetli don
    ve kuvvetli rüzgar için akıllı push bildirimi gönderir.
    """
    if not os.environ.get("NTFY_TOPIC", "").strip():
        return

    state = _load_state()
    today_key = now.strftime("%Y-%m-%d")
    now_naive = now.replace(tzinfo=None, minute=0, second=0, microsecond=0)

    # 1. YAKLAŞAN YAĞIŞ / KAR (Önümüzdeki 2 saat)
    rain_hits = []
    has_snow_hit = False
    for loc, res in all_results.items():
        df_h = res["hourly"]
        next_2h = df_h[df_h["time"] >= now_naive].iloc[:2]
        wet = next_2h[next_2h["precip"] >= 0.2]
        if not wet.empty:
            first_r = wet.iloc[0]
            ph = classify_hourly_phase(first_r)
            h_str = first_r["time"].strftime("%H:%M")
            amt = round(float(first_r["precip"]), 1)
            short_loc = "Avdan" if "Avdan" in loc else loc
            if ph == "SNOW":
                has_snow_hit = True
                rain_hits.append(f"{short_loc}: {h_str} Kar (~{amt} mm)")
            elif ph == "MIX":
                has_snow_hit = True
                rain_hits.append(f"{short_loc}: {h_str} KKY (~{amt} mm)")
            else:
                rain_hits.append(f"{short_loc}: {h_str} Yağmur (~{amt} mm)")

    if rain_hits and _can_send(state, "upcoming_precip", now, cooldown_hours=6):
        title = "Kar Yağışı Başlamak Üzere" if has_snow_hit else "Yağış Yaklaşıyor"
        tag = "snowflake" if has_snow_hit else "umbrella_with_rain_drops"
        body = "Önümüzdeki 2 saat içinde yağış bekleniyor:\n" + " • ".join(rain_hits)
        if send_ntfy_push(title, body, priority="high", tags=tag):
            _mark_sent(state, "upcoming_precip", now)

    # 2. KUVVETLİ DON & GİZLİ BUZLANMA (Akşam 19:00-23:59 arası günde 1 kez)
    if 19 <= now.hour <= 23:
        frost_key = f"frost_{today_key}"
        if _can_send(state, frost_key, now, cooldown_hours=20):
            frost_lines = []
            coldest_val = 99.0
            for loc, res in all_results.items():
                df_h = res["hourly"]
                next_14h = df_h[df_h["time"] >= now_naive].iloc[:14]
                if next_14h.empty:
                    continue
                min_t = round(float(next_14h["temp"].min()), 1)
                coldest_val = min(coldest_val, min_t)
                short_loc = "Avdan" if "Avdan" in loc else loc
                frost_lines.append(f"{short_loc}: {min_t}°C")

            if coldest_val <= -4.0 and frost_lines:
                title = f"Kuvvetli Don Uyarısı ({coldest_val}°C)"
                body = "Bu gece ve sabaha karşı gizli buzlanma riski yüksek:\n" + " • ".join(frost_lines)
                if send_ntfy_push(title, body, priority="default", tags="cold_face,warning"):
                    _mark_sent(state, frost_key, now)

    # 3. KUVVETLİ RÜZGAR / FIRTINA (Önümüzdeki 6 saatte ≥ 32 km/s)
    wind_hits = []
    for loc, res in all_results.items():
        df_h = res["hourly"]
        next_6h = df_h[df_h["time"] >= now_naive].iloc[:6]
        if next_6h.empty:
            continue
        max_w = round(float(next_6h["wind"].max()))
        if max_w >= 32:
            w_row = next_6h.loc[next_6h["wind"].idxmax()]
            _, w_short = deg_to_turkish_wind(w_row["wind_dir"])
            short_loc = "Avdan" if "Avdan" in loc else loc
            wind_hits.append(f"{short_loc}: {w_short} {max_w} km/s ({w_row['time'].strftime('%H:%M')})")

    if wind_hits and _can_send(state, "strong_wind", now, cooldown_hours=6):
        title = "Kuvvetli Rüzgar Uyarısı"
        body = "Bölgede sert rüzgar hamleleri bekleniyor:\n" + " • ".join(wind_hits)
        if send_ntfy_push(title, body, priority="default", tags="dash,warning"):
            _mark_sent(state, "strong_wind", now)

    _save_state(state)

def check_and_send_live_rain_alert(live_map, now):
    """
    15 dakikalık hızlı MGM kontrolünde istasyonlardan biri o gün ilk kez
    gerçek yağış (> 0.0 mm) ölçtüğünde anlık bildirim gönderir.
    """
    if not os.environ.get("NTFY_TOPIC", "").strip():
        return

    state = _load_state()
    today_key = now.strftime("%Y-%m-%d")

    for loc, obs in live_map.items():
        precip = obs.get("precip")
        if precip is not None and float(precip) >= 0.2:
            live_key = f"mgm_rain_{today_key}_{loc}"
            if _can_send(state, live_key, now, cooldown_hours=18):
                clk = obs.get("obs_clock", "Anlık")
                temp = obs.get("temp", "-")
                title = f"{loc}: Yağış Başladı ({precip} mm)"
                body = f"MGM canlı ölçümü ({clk}): {precip} mm yağış kaydedildi. Anlık sıcaklık: {temp}°C"
                if send_ntfy_push(title, body, priority="high", tags="droplet"):
                    _mark_sent(state, live_key, now)

    _save_state(state)