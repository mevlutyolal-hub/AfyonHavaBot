import os
import json
import requests
from datetime import datetime, timedelta
import pytz
from scraper_models import LOCATIONS, fetch_multimodel_data
from analyzer import analyze_location, generate_comparison_chart

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
STATE_FILE = "alert_state.json"

TR_DAYS = {
    "Mon": "Pzt", "Tue": "Sal", "Wed": "Çar",
    "Thu": "Per", "Fri": "Cum", "Sat": "Cmt", "Sun": "Paz"
}

def translate_date(date_str):
    for en, tr in TR_DAYS.items():
        date_str = date_str.replace(en, tr)
    return date_str

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

def send_telegram_message(text):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML"
    }
    r = requests.post(url, json=payload, timeout=15)
    r.raise_for_status()

def send_telegram_photo(photo_path, caption=""):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
    with open(photo_path, "rb") as photo:
        files = {"photo": photo}
        data = {"chat_id": TELEGRAM_CHAT_ID, "caption": caption, "parse_mode": "HTML"}
        r = requests.post(url, files=files, data=data, timeout=20)
        r.raise_for_status()

def run():
    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz)
    current_hour = now.hour
    
    # Manuel test veya zorunlu sabah raporu kontrolü
    force_morning = os.environ.get("FORCE_MORNING", "false").lower() == "true"
    is_morning_report = (current_hour == 7) or force_morning

    all_results = {}
    web_checks = {}

    for loc in LOCATIONS.keys():
        df, status = fetch_multimodel_data(loc)
        all_results[loc] = analyze_location(df)
        web_checks[loc] = status

    # 1. SABAH 07:00 GÜNLÜK RAPORU
    if is_morning_report:
        lines = [
            f"🌤 <b>3 GÜNLÜK HAVA TAHMİN RAPORU</b>",
            f"📅 <i>{now.strftime('%d.%m.%Y %H:%M')} TSİ</i>",
            f"📡 <i>Kaynaklar: Meteologix & Wetterzentrale (ECMWF/ICON/GFS)</i>\n"
        ]
        
        for loc, res in all_results.items():
            lines.append(f"📍 <b>{loc.upper()}</b> (Model Uzlaşısı: %{res['consensus_pct']})")
            for d in res["daily"]:
                d_tr = translate_date(d["date"])
                precip_info = f"💧 {d['total_precip']} mm"
                if d["total_snow"] > 0.5:
                    precip_info += f" (❄️ {d['total_snow']} cm kar)"
                lines.append(
                    f"  • <b>{d_tr}:</b> {d['t_min']}° / {d['t_max']}°C | {precip_info} | 💨 {int(d['max_wind'])} km/s"
                )
            lines.append("")

        report_text = "\n".join(lines)
        chart_path = generate_comparison_chart(all_results)
        
        send_telegram_message(report_text)
        send_telegram_photo(chart_path, caption="📊 Emirdağ, Bolvadin ve Bayat 72 Saatlik Sıcaklık & Yağış Grafiği")

    # 2. YAĞIŞ GELMEDEN 1 SAAT ÖNCESİ ALARMI (Her saat kontrol edilir)
    state = load_state()
    alert_messages = []

    for loc, res in all_results.items():
        if res["rain_alert"]:
            last_alert_str = state.get(loc)
            should_alert = True
            
            # Aynı yağış sistemi için son 4 saat içinde uyarı atıldıysa tekrar etme
            if last_alert_str:
                last_alert_time = datetime.fromisoformat(last_alert_str)
                if (now - last_alert_time) < timedelta(hours=4):
                    should_alert = False
            
            if should_alert:
                alert_messages.append(
                    f"⚠️ <b>{loc}</b> için önümüzdeki 1 saat içinde yağış başlıyor! "
                    f"(Beklenen şiddet: ~{res['next_2h_precip']} mm/sa)"
                )
                state[loc] = now.isoformat()

    if alert_messages:
        header = f"🌧 <b>YAKLAŞAN YAĞIŞ UYARISI ({now.strftime('%H:%M')})</b>\n\n"
        send_telegram_message(header + "\n".join(alert_messages))
        save_state(state)

if __name__ == "__main__":
    run()