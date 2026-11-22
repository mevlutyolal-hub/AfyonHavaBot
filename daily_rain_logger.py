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

# MGM Resmi İstasyon ve Merkez ID'leri (Önce spesifik istasyon, sonra ilçe merkezi)
MGM_STATION_IDS = {
    "Emirdağ": [17752, 90306],
    "Bolvadin": [17754, 90302],
    "Bayat": [17750, 90301],
    "Kemerkaya": [18132, 17754]
}

def save_morning_forecast_log(date_str, all_results):
    """Sabah tahminlerini gece doğrulaması için kaydeder (gün içinde üzerine ezmez)."""
    logs = {}
    if os.path.exists(FORECAST_LOG_FILE):
        try:
            with open(FORECAST_LOG_FILE, "r", encoding="utf-8") as f:
                logs = json.load(f)
        except Exception:
            logs = {}
            
    # Eğer o günün sabah kaydı zaten varsa koru, yoksa oluştur
    if date_str not in logs or not logs[date_str]:
        logs[date_str] = {}
        for loc, res in all_results.items():
            if res["daily"]:
                logs[date_str][loc] = res["daily"][0]["total_precip"]
            
    recent_keys = sorted(logs.keys())[-15:]
    logs = {k: logs[k] for k in recent_keys}
    
    with open(FORECAST_LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(logs, f, ensure_ascii=False, indent=2)

def fetch_mgm_observed_precip():
    """
    Gece 00:00 sonrasında yagis00Now sıfırlandığı için öncelikle son 24 saatlik
    toplam yağışı (yagis24Saat) okur.
    """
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
                r = session.get(url, headers=headers, timeout=12)
                if r.status_code == 200 and r.text.strip().startswith("["):
                    data = r.json()
                    if data:
                        item = data[0]
                        # 00:00'dan sonra sıfırlanmayan son 24 saatlik toplam yağışı önceliklendir
                        yagis_24 = item.get("yagis24Saat")
                        yagis_00 = item.get("yagis00Now")
                        
                        val = None
                        if yagis_24 is not None and float(yagis_24) >= 0:
                            val = float(yagis_24)
                        elif yagis_00 is not None and float(yagis_00) >= 0:
                            val = float(yagis_00)
                            
                        if val is not None:
                            mgm_results[loc_name] = round(val, 1)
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

def calculate_accuracy_pct(pred, actual):
    """Tahmin ile gerçekleşen yağış arasındaki isabet yüzdesini hesaplar."""
    if pred == 0 and actual == 0:
        return 100
    max_val = max(pred, actual, 1.0)
    error_ratio = abs(actual - pred) / max_val
    return max(0, round((1.0 - error_ratio) * 100))

def get_monthly_cumulative_summary(target_day):
    if not os.path.exists(ARCHIVE_FILE):
        return None
    try:
        df = pd.read_csv(ARCHIVE_FILE)
        month_suffix = target_day.strftime(".%m.%Y")
        month_df = df[df["Tarih"].astype(str).str.endswith(month_suffix)].copy()
        if month_df.empty:
            return None
            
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
            source_tag = "MGM 24s"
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
            writer.writerow(["Tarih", "Istasyon", "Gerceklesen_mm", "Tahmin_mm", "Fark_mm", "Basari_Yuzdesi", "Kaynak"])
        for row in results:
            if row["pred_mm"] is not None:
                diff_val = round(row["precip_mm"] - row["pred_mm"], 1)
                acc_val = calculate_accuracy_pct(row["pred_mm"], row["precip_mm"])
            else:
                diff_val = ""
                acc_val = ""
            writer.writerow([
                row["date"],
                row["location"],
                row["precip_mm"],
                row["pred_mm"] if row["pred_mm"] is not None else "",
                diff_val,
                acc_val,
                row["source"]
            ])
            
    lines = [
        f"🌧 <b>GÜN SONU YAĞIŞ & DOĞRULAMA KARNESİ</b>",
        f"📅 <b>Tarih:</b> {display_date}",
        "━━━━━━━━━━━━━━━━━━━━\n"
    ]
    
    for row in results:
        mm = row["precip_mm"]
        icon = "💧" if mm > 0 else "🏜"
        lines.append(f"{icon} <b>{row['location']}:</b> <b>{mm:.1f} mm</b> <i>({row['source']})</i>")
        
        if row["pred_mm"] is not None:
            diff = round(mm - row["pred_mm"], 1)
            sign = "+" if diff > 0 else ""
            acc = calculate_accuracy_pct(row["pred_mm"], mm)
            lines.append(
                f"   └ 🎯 Tahmin: {row['pred_mm']:.1f} mm  •  Fark: <b>{sign}{diff} mm</b>  •  Başarı: <b>%{acc}</b>"
            )
        else:
            lines.append("   └ <i>(Sabah tahmin kaydı bulunamadı)</i>")
        
    last_day_of_month = calendar.monthrange(target_day.year, target_day.month)[1]
    if target_day.day == last_day_of_month:
        monthly_block = get_monthly_cumulative_summary(target_day)
        if monthly_block:
            lines.append(monthly_block)

    lines.append("\n━━━━━━━━━━━━━━━━━━━━")
    lines.append("💾 <i>Veriler yagis_arsivi.csv dosyasına kaydedildi.</i>")
    
    return "\n".join(lines)
