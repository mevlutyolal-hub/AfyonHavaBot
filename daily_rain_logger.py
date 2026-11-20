import os
import csv
import requests
from datetime import datetime, timedelta
import pytz
from scraper_models import LOCATIONS, get_retry_session

ARCHIVE_FILE = "yagis_arsivi.csv"

# MGM Resmi İlçe Merkez ve İstasyon ID'leri
MGM_STATION_IDS = {
    "Emirdağ": [90306, 17752],      # Emirdağ Merkez / OMGİ
    "Bolvadin": [90302, 17754],     # Bolvadin Merkez / OMGİ
    "Bayat": [90301, 17750],        # Bayat Merkez / OMGİ
    "Kemerkaya": [18132, 90302]     # Bolvadin / Kemerkaya Köyü OMGİ
}

def fetch_mgm_observed_precip():
    """MGM Son Durumlar servisinden resmi istasyon ID'leri ile yağış verisini çeker."""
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
                        # Günlük toplam yağış alanları (yagis00Now: 00:00'dan itibaren, yagis24Saat: son 24 saat)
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
    """MGM erişilemezse veya istasyon yoksa (örn. Avdan) yüksek çözünürlüklü grid birikimini hesaplar."""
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

def get_daily_precipitation_report():
    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz)
    
    if now.hour < 3:
        target_day = now - timedelta(days=1)
    else:
        target_day = now
        
    target_date_str = target_day.strftime("%Y-%m-%d")
    display_date = target_day.strftime("%d.%m.%Y")
    
    mgm_data = fetch_mgm_observed_precip()
    results = []
    
    for loc, coords in LOCATIONS.items():
        if loc in mgm_data:
            precip_mm = mgm_data[loc]
            source_tag = "MGM İstasyon"
        else:
            precip_mm = fetch_reanalysis_daily_precip(coords["lat"], coords["lon"], target_date_str)
            source_tag = "Radar/Grid Analiz"
            
        results.append({
            "date": display_date,
            "location": loc,
            "precip_mm": precip_mm,
            "source": source_tag
        })
        
    file_exists = os.path.exists(ARCHIVE_FILE)
    with open(ARCHIVE_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["Tarih", "Istasyon", "Toplam_Yagis_mm", "Veri_Kaynagi"])
        for row in results:
            writer.writerow([row["date"], row["location"], row["precip_mm"], row["source"]])
            
    lines = [
        f"🌧 <b>GÜN SONU TOPLAM YAĞIŞ RAPORU</b>",
        f"📅 <b>Tarih:</b> {display_date} <i>(00:00 – 24:00)</i>",
        "━━━━━━━━━━━━━━━━━━━━\n"
    ]
    
    for row in results:
        mm = row["precip_mm"]
        icon = "💧" if mm > 0 else "🏜"
        lines.append(
            f"{icon} <b>{row['location']}:</b> <b>{mm:.1f} mm</b>  <i>({row['source']})</i>"
        )
        
    lines.append("\n━━━━━━━━━━━━━━━━━━━━")
    lines.append("💾 <i>Veriler yagis_arsivi.csv dosyasına kaydedildi.</i>")
    
    return "\n".join(lines)
