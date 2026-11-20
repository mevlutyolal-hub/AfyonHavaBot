import os
import csv
import json
import calendar
import pandas as pd
from datetime import datetime, timedelta
import pytz
from scraper_models import LOCATIONS, get_retry_session

ARCHIVE_FILE = "yagis_arsivi.csv"
FORECAST_LOG_FILE = "forecast_log.json"

MGM_STATION_IDS = {
    "Emirdağ": [90306, 17752],
    "Bolvadin": [90302, 17754],
    "Bayat": [90301, 17750],
    "Kemerkaya": [18132, 90302]
}

def save_morning_forecast_log(date_str, all_results):
    """Sabah 07:00 tahminlerini gece doğrulaması için kaydeder."""
    logs = {}
    if os.path.exists(FORECAST_LOG_FILE):
        try:
            with open(FORECAST_LOG_FILE, "r", encoding="utf-8") as f:
                logs = json.load(f)
        except Exception:
            logs = {}
            
    logs[date_str] = {}
    for loc, res in all_results.items():
        if res["daily"]:
            logs[date_str][loc] = res["daily"][0]["total_precip"]
            
    # Sadece son 15 günün tahmin günlüğünü tut
    recent_keys = sorted(logs.keys())[-15:]
    logs = {k: logs[k] for k in recent_keys}
    
    with open(FORECAST_LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(logs, f, ensure_ascii=False, indent=2)

def fetch_mgm_observed_precip():
    mgm_results = {}
    session = get_retry_session()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://www.mgm.gov.tr",
        "Referer": "https://www.mgm.gov.tr/"
    }

    for loc_name, id_list in MGM_STATION_IDS.items():
        for st_id in id_list:
            try:
                url = f"https://servis.mgm.gov.tr/web/sondurumlar?merkezid={st_id}"
                r = session.get(url, headers=headers, timeout=10)
                if r.status_code == 200 and r.text.strip().startswith("["):
                    data = r.json()
                    if data:
                        item = data[0]
                        yagis = item.get("yagis00Now")
                        if yagis is None or yagis == -9999:
                            yagis = item.get("yagis24Saat")
                        
                        if yagis is not None and yagis != -9999:
                            mgm_results[loc_name] = round(float(yagis), 1)
                            break
            except Exception:
                continue

    return mgm_results

def fetch_reanalysis_daily_precip(lat, lon, target_date_str):
    session = get_retry_session()
    url = (
        f"https://api.open-meteo.com/v1/forecast?"
        f"latitude={lat}&longitude={lon}"
        f"&hourly=precipitation"
        f"&models=icon_seamless,ecmwf_ifs025"
        f"&timezone=Europe%2FIstanbul"
        f"&past_days=2&forecast_days=1"
    )
    r = session.get(url, timeout=30)
    r.raise_for_status()
    hourly = r.json()["hourly"]
    
    total_icon = 0.0
    total_ecmwf = 0.0
    count = 0
    
    for t_str, p_icon, p_ecmwf in zip(
        hourly["time"],
        hourly["precipitation_icon_seamless"],
        hourly["precipitation_ecmwf_ifs025"]
    ):
        if t_str.startswith(target_date_str):
            total_icon += (p_icon or 0.0)
            total_ecmwf += (p_ecmwf or 0.0)
            count += 1
            
    if count == 0:
        return 0.0
    return round((total_icon * 0.60) + (total_ecmwf * 0.40), 1)

def get_monthly_cumulative_summary(target_day):
    """Ayın son günü arşiv dosyasından o aya ait kümülatif toplam yağışı hesaplar."""
    if not os.path.exists(ARCHIVE_FILE):
        return None
    try:
        df = pd.read_csv(ARCHIVE_FILE)
        month_suffix = target_day.strftime(".%m.%Y")
        month_df = df[df["Tarih"].astype(str).str.endswith(month_suffix)].copy()
        if month_df.empty:
            return None
            
        # Aynı gün birden fazla test çalıştırıldıysa son kaydı baz al
        month_df = month_df.drop_duplicates(subset=["Tarih", "Istasyon"], keep="last")
        
        lines = [
            f"\n📊 <b>AY SONU KÜMÜLATİF YAĞIŞ ÖZETİ ({target_day.strftime('%m/%Y')})</b>",
            "━━━━━━━━━━━━━━━━━━━━"
        ]
        for loc in LOCATIONS.keys():
            loc_df = month_df[month_df["Istasyon"] == loc]
            if not loc_df.empty:
                tot_mm = round(loc_df["Toplam_Yagis_mm"].sum(), 1)
                rainy_days = int((loc_df["Toplam_Yagis_mm"] >= 0.2).sum())
                lines.append(f"  • <b>{loc}:</b> <b>{tot_mm:.1f} mm</b> ({rainy_days} yağışlı gün)")
        return "\n".join(lines)
    except Exception:
        return None

def get_daily_precipitation_report():
    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz)
    
    if now.hour < 3:
        target_day = now - timedelta(days=1)
    else:
        target_day = now
        
    target_date_str = target_day.strftime("%Y-%m-%d")
    display_date = target_day.strftime("%d.%m.%Y")
    
    # Sabahki tahmin kaydını oku
    morning_forecasts = {}
    if os.path.exists(FORECAST_LOG_FILE):
        try:
            with open(FORECAST_LOG_FILE, "r", encoding="utf-8") as f:
                all_logs = json.load(f)
                morning_forecasts = all_logs.get(target_date_str, {})
        except Exception:
            pass

    mgm_data = fetch_mgm_observed_precip()
    results = []
    
    for loc, coords in LOCATIONS.items():
        if loc in mgm_data:
            precip_mm = mgm_data[loc]
            source_tag = "MGM"
        else:
            precip_mm = fetch_reanalysis_daily_precip(coords["lat"], coords["lon"], target_date_str)
            source_tag = "Radar/Grid"
            
        pred_mm = morning_forecasts.get(loc)
        results.append({
            "date": display_date,
            "location": loc,
            "precip_mm": precip_mm,
            "pred_mm": pred_mm,
            "source": source_tag
        })
        
    file_exists = os.path.exists(ARCHIVE_FILE)
    with open(ARCHIVE_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["Tarih", "Istasyon", "Toplam_Yagis_mm", "Tahmin_Edilen_mm", "Veri_Kaynagi"])
        for row in results:
            writer.writerow([
                row["date"],
                row["location"],
                row["precip_mm"],
                row["pred_mm"] if row["pred_mm"] is not None else "",
                row["source"]
            ])
            
    lines = [
        f"🌧 <b>GÜN SONU YAĞIŞ & DOĞRULAMA KARNESİ</b>",
        f"📅 <b>Tarih:</b> {display_date} <i>(00:00 – 24:00)</i>",
        "━━━━━━━━━━━━━━━━━━━━\n"
    ]
    
    for row in results:
        mm = row["precip_mm"]
        icon = "💧" if mm > 0 else "🏜"
        
        # Tahmin vs Gerçekleşen kıyaslama metni
        if row["pred_mm"] is not None:
            diff = round(mm - row["pred_mm"], 1)
            sign = "+" if diff > 0 else ""
            comp_str = f" | Tahmin: {row['pred_mm']:.1f} mm ({sign}{diff} mm)"
        else:
            comp_str = ""
            
        lines.append(
            f"{icon} <b>{row['location']}:</b> <b>{mm:.1f} mm</b> <i>[{row['source']}{comp_str}]</i>"
        )
        
    # Ayın son günü mü kontrol et
    last_day_of_month = calendar.monthrange(target_day.year, target_day.month)[1]
    if target_day.day == last_day_of_month:
        monthly_block = get_monthly_cumulative_summary(target_day)
        if monthly_block:
            lines.append(monthly_block)

    lines.append("\n━━━━━━━━━━━━━━━━━━━━")
    lines.append("💾 <i>Arşiv ve model karnesi yagis_arsivi.csv dosyasına işlendi.</i>")
    
    return "\n".join(lines)
