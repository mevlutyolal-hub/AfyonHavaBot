import os
import csv
import requests
from datetime import datetime, timedelta
import pytz
from scraper_models import LOCATIONS, get_retry_session

ARCHIVE_FILE = "yagis_arsivi.csv"

# MGM Resmi İstasyon İsim Eşleştirmeleri (Varsa doğrudan MGM API'den çeker)
MGM_STATION_NAMES = {
    "Emirdağ": ["EMİRDAĞ", "EMIRDAG"],
    "Bolvadin": ["BOLVADİN", "BOLVADIN"],
    "Bayat": ["BAYAT", "AFYONKARAHİSAR/BAYAT"],
    "Kemerkaya": ["KEMERKAYA", "BOLVADİN/KEMERKAYA"]
}

def fetch_mgm_observed_precip():
    """MGM Son Durumlar servisinden Afyonkarahisar istasyonlarının günlük yağış verisini dener."""
    mgm_results = {}
    session = get_retry_session()
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Origin": "https://www.mgm.gov.tr",
        "Referer": "https://www.mgm.gov.tr/"
    }
    try:
        # Afyonkarahisar il merkez ve ilçe istasyonları son durum uç noktası
        url = "https://servis.mgm.gov.tr/web/sondurumlar/il?il=Afyonkarahisar"
        r = session.get(url, headers=headers, timeout=15)
        if r.status_code == 200:
            data = r.json()
            for item in data:
                istasyon_adi = str(item.get("istasyonAdi", "")).upper()
                # MGM servisinde günlük toplam yağış genellikle yagis24Saat veya yagis00Now alanında tutulur
                yagis = item.get("yagis00Now")
                if yagis is None or yagis == -9999:
                    yagis = item.get("yagis24Saat")
                
                if yagis is not None and yagis != -9999:
                    for loc_key, aliases in MGM_STATION_NAMES.items():
                        if any(alias in istasyon_adi for alias in aliases):
                            mgm_results[loc_key] = round(float(yagis), 1)
    except Exception:
        pass
    return mgm_results

def fetch_reanalysis_daily_precip(lat, lon, target_date_str):
    """
    MGM istasyonu olmayan noktalar (örn. Avdan) veya MGM erişim kesintisi için
    yüksek çözünürlüklü saatlik gözlem/analiz birikimini hesaplar.
    """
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
    # ICON-EU (7 km) %60 + ECMWF %40 ağırlıklı gün sonu gerçekleşen birikim
    return round((total_icon * 0.60) + (total_ecmwf * 0.40), 1)

def get_daily_precipitation_report():
    """Saat 00:00'da çalıştığında tamamlanan günün (dünün) toplam yağışını raporlar."""
    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz)
    
    # Saat 00:00 - 02:00 arası çalışıyorsa az önce biten günü (dünü),
    # gündüz manuel test ediliyorsa bugünü baz al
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
        
    # CSV Arşivine Kaydet
    file_exists = os.path.exists(ARCHIVE_FILE)
    with open(ARCHIVE_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["Tarih", "Istasyon", "Toplam_Yagis_mm", "Veri_Kaynagi"])
        for row in results:
            writer.writerow([row["date"], row["location"], row["precip_mm"], row["source"]])
            
    # Telegram Mesaj Metnini Oluştur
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
