import os
import json
import requests
from datetime import datetime, timedelta
import pytz
from scraper_models import LOCATIONS, fetch_multimodel_data, fetch_climate_normals
from analyzer import (
    analyze_location,
    generate_comparison_chart,
    generate_trend_diff_chart,
    generate_synoptic_commentary
)
from daily_rain_logger import (
    get_daily_precipitation_report,
    save_morning_forecast_log,
    update_daily_mgm_checkpoint
)

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
STATE_FILE = "alert_state.json"
PREV_FORECAST_FILE = "previous_forecast.json"

TR_DAYS = {
    "Mon": "Pzt", "Tue": "Sal", "Wed": "Çar",
    "Thu": "Per", "Fri": "Cum", "Sat": "Cmt", "Sun": "Paz"
}

def translate_date(date_str):
    for en, tr in TR_DAYS.items():
        date_str = date_str.replace(en, tr)
    return date_str

def load_json(path):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_json(path, data):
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
    """
    Telegram'ın 4096 karakter sınırını aşan uzun raporları istasyon bloklarından
    temizce bölerek parçalar halinde gönderir.
    """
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
            # Tek bir blok bile 3800 karakterden uzunsa satır bazlı böl
            if len(block) > max_len:
                sub_lines = block.split("\n")
                sub_chunk = ""
                for line in sub_lines:
                    if len(sub_chunk) + len(line) + 1 <= max_len:
                        sub_chunk = (sub_chunk + "\n" + line) if sub_chunk else line
                    else:
                        if sub_chunk:
                            _post_telegram_chunk(sub_chunk.strip())
                        sub_chunk = line
                current_chunk = sub_chunk
            else:
                current_chunk = block

    if current_chunk.strip():
        _post_telegram_chunk(current_chunk.strip())

def send_telegram_photo(photo_path, caption=""):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
    with open(photo_path, "rb") as photo:
        files = {"photo": photo}
        data = {"chat_id": TELEGRAM_CHAT_ID, "caption": caption, "parse_mode": "HTML"}
        r = requests.post(url, files=files, data=data, timeout=20)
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

    if is_forecast_report:
        prev_forecast_data = load_json(PREV_FORECAST_FILE)
        new_snapshot = {
            "timestamp": now.isoformat(),
            "slot_label": current_slot_label,
            "locations": {}
        }

        synoptic_note = generate_synoptic_commentary(all_results)

        lines = [
            f"📅 <b>{now.strftime('%d.%m.%Y')} | {header_title}</b>",
            f"<i>ECMWF IFS • AIFS • ICON-EU • ARPEGE • GFS</i>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"🧭 <b>SİNOPTİK YORUM:</b> {synoptic_note}",
            "━━━━━━━━━━━━━━━━━━━━\n"
        ]
        
        for loc, res in all_results.items():
            lines.append(f"📍 <b>{loc.upper()}</b> <i>(Uzlaşı: %{res['consensus_pct']})</i>")
            
            normals = fetch_climate_normals(loc, now.date())
            if normals and res["daily"]:
                today_forecast = res["daily"][0]
                diff_max = round(today_forecast["t_max"] - normals["norm_tmax"], 1)
                sign = "+" if diff_max > 0 else ""
                lines.append(
                    f"📚 <i>Uzun Yıllar Ort:</i> {normals['norm_tmin']}° / {normals['norm_tmax']}°C "
                    f"<b>({sign}{diff_max}°C)</b>  •  Ort. Yağış: {normals['norm_precip']} mm"
                )

            if res["rainy_hours"]:
                rain_str = ", ".join(res["rainy_hours"])
                lines.append(f"🚨 <b>Kalan Saatlerde Yağış:</b> {rain_str}")
            else:
                lines.append("☀️ <b>Kalan saatlerde yağış beklenmiyor.</b>")
            
            hourly_line = "  |  ".join(res["today_blocks"])
            lines.append(f"🕒 <i>Saatlik:</i> {hourly_line}\n")
            
            new_snapshot["locations"][loc] = {}
            for d in res["daily"]:
                new_snapshot["locations"][loc][d["date"]] = {
                    "t_min": d["t_min"],
                    "t_max": d["t_max"],
                    "total_precip": d["total_precip"],
                    "total_snow": d["total_snow"],
                    "rain_window": d["rain_window"]
                }

                d_tr = translate_date(d["date"])
                p_text = d.get("phase_text", "Yağışsız")

                lines.append(
                    f"  ▸ <b>{d_tr}:</b> {d['icon']} {d['t_min']}° / {d['t_max']}°C  •  {p_text}  •  💨{d['wind_dir_short']} {d['max_wind']}km/s"
                )
            lines.append("\n━━━━━━━━━━━━━━━━━━━━\n")

        report_text = "\n".join(lines).strip()
        chart_path = generate_comparison_chart(all_results)
        trend_chart_path = generate_trend_diff_chart(all_results, prev_forecast_data, current_slot_label)
        
        send_telegram_message(report_text)
        send_telegram_photo(chart_path, caption=f"📊 {header_title} | 5 Günlük (120 Saat) Sıcaklık & Yağış Grafiği")
        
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