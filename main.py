import os
import json
import requests
from datetime import datetime, timedelta
import pytz
from scraper_models import LOCATIONS, fetch_multimodel_data
from analyzer import (
    analyze_location,
    generate_comparison_chart,
    generate_trend_diff_chart,
    generate_synoptic_commentary,
    deg_to_turkish_wind,
    classify_hourly_phase
)
from weather_ui_card import generate_mobile_weather_card
from daily_rain_logger import (
    get_daily_precipitation_report,
    save_morning_forecast_log,
    update_daily_mgm_checkpoint,
    fetch_station_instant_obs,
    fetch_reanalysis_daily_precip
)

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
STATE_FILE = "alert_state.json"
PREV_FORECAST_FILE = "previous_forecast.json"
WEB_DATA_FILE = "docs/weather_data.json"

def load_json(path):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_json(path, data):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def _post_telegram_chunk(chunk_text):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": chunk_text,
        "parse_mode": "HTML"
    }
    r = requests.post(url, json=payload, timeout=15)
    r.raise_for_status()

def send_telegram_message(text):
    max_len = 3800
    if len(text) <= max_len:
        _post_telegram_chunk(text)
        return

    separator = "\n━━━━━━━━━━━━━━━━━━━━\n"
    blocks = text.split(separator)
    current_chunk = ""

    for block in blocks:
        candidate = (current_chunk + separator + block) if current_chunk else block
        if len(candidate) <= max_len:
            current_chunk = candidate
        else:
            if current_chunk:
                _post_telegram_chunk(current_chunk.strip())
            current_chunk = block

    if current_chunk.strip():
        _post_telegram_chunk(current_chunk.strip())

def send_telegram_photo(photo_path, caption=""):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
    with open(photo_path, "rb") as photo:
        files = {"photo": photo}
        data = {"chat_id": TELEGRAM_CHAT_ID, "caption": caption, "parse_mode": "HTML"}
        r = requests.post(url, files=files, data=data, timeout=25)
        r.raise_for_status()

def get_active_forecast_slot(now):
    h = now.hour
    m = now.minute
    if (h == 6 and m >= 30) or (7 <= h <= 9):
        return "07:00", "SABAH HAVA TAHMİNİ"
    elif (h == 11 and m >= 30) or (12 <= h <= 14):
        return "12:00", "ÖĞLE HAVA TAHMİNİ"
    elif (h == 17 and m >= 30) or (18 <= h <= 20):
        return "18:00", "AKŞAM HAVA TAHMİNİ"
    elif (h == 22 and m >= 30) or (h == 23) or (0 <= h <= 1):
        return "23:00", "GECE HAVA TAHMİNİ"
    return None, None

def _get_current_hour_row(df_hourly, now):
    now_naive = now.replace(tzinfo=None, minute=0, second=0, microsecond=0)
    future_df = df_hourly[df_hourly["time"] >= now_naive]
    if not future_df.empty:
        return future_df.iloc[0]
    return df_hourly.iloc[-1]

def collect_live_comparison_data(
    all_results,
    today_key,
    now,
    all_stations=("Emirdağ", "Bolvadin", "Bayat", "Kemerkaya"),
    telegram_stations=("Emirdağ", "Bayat")
):
    live_map = {}
    text_lines = []

    for loc_name in all_stations:
        obs = fetch_station_instant_obs(loc_name)
        if not obs or loc_name not in all_results:
            continue

        loc_hourly = all_results[loc_name]["hourly"]
        curr_row = _get_current_hour_row(loc_hourly, now)

        pred_temp = round(float(curr_row["temp"]), 1)
        pred_wind = round(float(curr_row["wind"]))
        _, pred_w_short = deg_to_turkish_wind(curr_row["wind_dir"])

        coords = LOCATIONS[loc_name]
        try:
            pred_cum_precip = fetch_reanalysis_daily_precip(coords["lat"], coords["lon"], today_key)
        except Exception:
            pred_cum_precip = round(float(curr_row["precip"]), 1)

        obs["pred_temp"] = pred_temp
        obs["pred_precip"] = pred_cum_precip
        obs["pred_wind"] = pred_wind
        obs["pred_wind_dir"] = pred_w_short
        live_map[loc_name] = obs

        if loc_name in telegram_stations:
            clock_tag = f" ({obs['obs_clock']})" if obs.get("obs_clock") else ""
            if obs["temp"] is not None:
                dt = round(obs["temp"] - pred_temp, 1)
                dt_sign = "+" if dt > 0 else ""
                temp_str = f"🌡 {pred_temp}° ➔ <b>{obs['temp']}°C</b> ({dt_sign}{dt}°)"
            else:
                temp_str = f"🌡 Tahmin {pred_temp}°C"

            precip_str = f"💧 {pred_cum_precip} ➔ <b>{obs['precip']} mm</b>"
            wind_str = (
                f"💨 {pred_w_short} {pred_wind} ➔ <b>{obs['wind_dir']} {obs['wind_kmh']} km/s</b>"
                if obs["wind_kmh"] is not None else f"💨 {pred_w_short} {pred_wind} km/s"
            )
            text_lines.append(f"📡 <b>{loc_name}{clock_tag}:</b> {temp_str}  |  {precip_str}  |  {wind_str}")

    return live_map, ("\n".join(text_lines) if text_lines else None)

def export_pwa_weather_json(now, all_results, live_map, synoptic_bullets):
    elev_map = {
        "Emirdağ": 980,
        "Bolvadin": 1015,
        "Bayat": 1060,
        "Kemerkaya": 1150,
        "Avdan (Kemerkaya)": 1350
    }

    now_naive = now.replace(tzinfo=None, minute=0, second=0, microsecond=0)

    payload = {
        "updated_at": now.strftime("%d.%m.%Y %H:%M"),
        "updated_iso": now.isoformat(),
        "synoptic_html": synoptic_bullets,
        "live_mgm": live_map,
        "locations": {}
    }

    for loc, res in all_results.items():
        df_h = res["hourly"]
        future_h = df_h[df_h["time"] >= now_naive]
        if future_h.empty:
            future_h = df_h

        hourly_list = []
        for _, row in future_h.iloc[:48].iterrows():
            _, w_short = deg_to_turkish_wind(row["wind_dir"])
            ph = classify_hourly_phase(row)
            hourly_list.append({
                "time": row["time"].strftime("%H:%M"),
                "day": row["time"].strftime("%d.%m"),
                "temp": round(float(row["temp"]), 1),
                "precip": round(float(row["precip"]), 1),
                "snow": round(float(row["snow"]), 1),
                "wind": round(float(row["wind"])),
                "wind_dir": w_short,
                "phase": ph
            })

        payload["locations"][loc] = {
            "elevation": elev_map.get(loc, 1000),
            "consensus_pct": res["consensus_pct"],
            "rainy_hours": res["rainy_hours"],
            "daily": res["daily"],
            "hourly_48h": hourly_list
        }

    save_json(WEB_DATA_FILE, payload)

def run():
    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz)
    current_hour = now.hour
    current_minute = now.minute
    today_key = now.strftime("%Y-%m-%d")
    
    update_daily_mgm_checkpoint()
    
    report_day_key = (now - timedelta(days=1)).strftime("%Y-%m-%d") if current_hour < 4 else today_key
    state = load_json(STATE_FILE)
    
    force_morning = os.environ.get("FORCE_MORNING", "false").lower() == "true"
    force_midnight = os.environ.get("FORCE_MIDNIGHT", "false").lower() == "true"
    
    midnight_already_sent = (state.get("last_midnight_date") == report_day_key)
    in_night_window = (current_hour == 22 and current_minute >= 35) or (current_hour == 23) or (0 <= current_hour <= 3)
    is_midnight_report = force_midnight or (in_night_window and not midnight_already_sent)

    slot_code, slot_title = get_active_forecast_slot(now)
    slot_key = f"{today_key}_{slot_code}" if slot_code else None
    
    if force_morning:
        is_forecast_report = True
        header_title = f"5 GÜNLÜK HAVA DURUMU ({now.strftime('%H:%M')})"
        current_slot_label = now.strftime("%H:%M")
    elif slot_code and state.get("last_forecast_slot") != slot_key:
        is_forecast_report = True
        header_title = f"{slot_code} {slot_title}"
        current_slot_label = slot_code
    else:
        is_forecast_report = False
        header_title = ""
        current_slot_label = ""

    if is_midnight_report:
        midnight_text = get_daily_precipitation_report()
        send_telegram_message(midnight_text)
        state["last_midnight_date"] = report_day_key
        save_json(STATE_FILE, state)

    all_results = {}
    for loc in LOCATIONS.keys():
        df, _ = fetch_multimodel_data(loc)
        all_results[loc] = analyze_location(df)

    save_morning_forecast_log(today_key, all_results)

    synoptic_bullets = generate_synoptic_commentary(all_results)
    live_map, reality_block = collect_live_comparison_data(
        all_results,
        today_key,
        now,
        all_stations=("Emirdağ", "Bolvadin", "Bayat", "Kemerkaya"),
        telegram_stations=("Emirdağ", "Bayat")
    )

    export_pwa_weather_json(now, all_results, live_map, synoptic_bullets)

    if is_forecast_report:
        prev_forecast_data = load_json(PREV_FORECAST_FILE)
        new_snapshot = {
            "timestamp": now.isoformat(),
            "slot_label": current_slot_label,
            "locations": {}
        }

        for loc, res in all_results.items():
            new_snapshot["locations"][loc] = {}
            for d in res["daily"]:
                new_snapshot["locations"][loc][d["date"]] = {
                    "t_min": d["t_min"],
                    "t_max": d["t_max"],
                    "total_precip": d["total_precip"],
                    "total_snow": d["total_snow"],
                    "rain_window": d["rain_window"]
                }

        today_rain_alerts = []
        for loc, res in all_results.items():
            if res["rainy_hours"]:
                today_rain_alerts.append(f"<b>{loc}:</b> {', '.join(res['rainy_hours'][:4])}")

        lines = [
            f"📅 <b>{now.strftime('%d.%m.%Y')} | {header_title}</b>",
            "━━━━━━━━━━━━━━━━━━━━"
        ]

        if reality_block:
            lines.append("<b>ANLIK TAHMİN ➔ GERÇEKLEŞEN (MGM)</b>")
            lines.append(reality_block)
            lines.append("━━━━━━━━━━━━━━━━━━━━")

        lines.append("🧭 <b>SİNOPTİK ÖZET</b>")
        lines.append(synoptic_bullets)

        if today_rain_alerts:
            lines.append("━━━━━━━━━━━━━━━━━━━━")
            lines.append("🚨 <b>Bugün Kalan Saatlerde Yağış:</b>")
            for item in today_rain_alerts:
                lines.append(f"  • {item}")

        report_text = "\n".join(lines).strip()

        mobile_ui_path = generate_mobile_weather_card(
            all_results,
            header_title=header_title,
            date_display=now.strftime("%d.%m.%Y"),
            live_obs_map=live_map
        )
        chart_path = generate_comparison_chart(all_results)
        trend_chart_path = generate_trend_diff_chart(all_results, prev_forecast_data, current_slot_label)
        
        send_telegram_photo(mobile_ui_path, caption=f"📱 <b>{header_title}</b> | Afyonkarahisar 5 Günlük Bölge Kartı")
        send_telegram_message(report_text)
        send_telegram_photo(chart_path, caption="📈 <b>120 Saatlik Sıcaklık & Yağış Eğrisi</b>")
        
        if trend_chart_path:
            prev_lbl = prev_forecast_data.get("slot_label", "Önceki")
            send_telegram_photo(
                trend_chart_path,
                caption=f"🔄 <b>5 Günlük Tahmin Değişim Özeti:</b> {prev_lbl} ➔ {current_slot_label}"
            )
        
        save_json(PREV_FORECAST_FILE, new_snapshot)
        if slot_key:
            state["last_forecast_slot"] = slot_key
            save_json(STATE_FILE, state)

    alert_messages = []
    for loc, res in all_results.items():
        if res["rain_alert"]:
            last_alert_str = state.get(loc)
            should_alert = True
            
            if last_alert_str:
                try:
                    last_alert_time = datetime.fromisoformat(last_alert_str)
                    if (now - last_alert_time) < timedelta(hours=4):
                        should_alert = False
                except Exception:
                    pass
            
            if should_alert:
                alert_messages.append(
                    f"⚠️ <b>{loc}:</b> 1 saat içinde yağış başlıyor (~{res['next_2h_precip']} mm/sa)"
                )
                state[loc] = now.isoformat()

    if alert_messages:
        header = f"🌧 <b>YAKLAŞAN YAĞIŞ UYARISI ({now.strftime('%H:%M')})</b>\n\n"
        send_telegram_message(header + "\n".join(alert_messages))
        save_json(STATE_FILE, state)

if __name__ == "__main__":
    run()