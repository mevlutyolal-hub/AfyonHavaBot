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
MGM_PEAK_FILE = "daily_mgm_peak.json"

# MGM merkezler servisindeki ilçe / belde adları
MGM_TARGET_DISTRICTS = {
    "Emirdağ": ["EMİRDAĞ", "EMIRDAG"],
    "Bolvadin": ["BOLVADİN", "BOLVADIN"],
    "Bayat": ["BAYAT"],
    "Kemerkaya": ["KEMERKAYA", "BOLVADİN/KEMERKAYA KÖYÜ"],
    "Avdan (Kemerkaya)": ["KEMERKAYA", "BOLVADİN/KEMERKAYA KÖYÜ"]
}

def save_morning_forecast_log(date_str, all_results):
    logs = {}
    if os.path.exists(FORECAST_LOG_FILE):
        try:
            with open(FORECAST_LOG_FILE, "r", encoding="utf-8") as f:
                logs = json.load(f)
        except Exception:
            logs = {}
            
    if date_str not in logs or not logs[date_str]:
        logs[date_str] = {}
        for loc, res in all_results.items():
            if res["daily"]:
                logs[date_str][loc] = res["daily"][0]["total_precip"]
            
    recent_keys = sorted(logs.keys())[-15:]
    logs = {k: logs[k] for k in recent_keys}
    
    with open(FORECAST_LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(logs, f, ensure_ascii=False, indent=2)

def _extract_00now(item):
    raw = item.get("yagis00Now")
    if raw is None:
        return None
    val = float(raw)
    if val < -100:  # MGM'nin -9999 (yağış yok) kodu
        return 0.0
    if val >= 0:
        return round(val, 1)
    return None

def fetch_mgm_live():
    """
    1. Önce MGM merkezler servisinden Afyonkarahisar'ın güncel merkezId ve sondurumIstNo kodlarını dinamik alır.
    2. Her istasyonun gerçek ID'si ile sondurumlar servisinden sadece yagis00Now değerini çeker.
    """
    mgm_results = {}
    session = get_retry_session()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
        "Origin": "https://www.mgm.gov.tr",
        "Referer": "https://www.mgm.gov.tr/"
    }

    # Afyonkarahisar merkez ve ilçelerinin güncel ID listesini çek
    district_meta = {}
    try:
        m_url = "https://servis.mgm.gov.tr/web/merkezler?il=Afyonkarahisar"
        r_m = session.get(m_url, headers=headers, timeout=12)
        if r_m.status_code == 200 and r_m.text.strip().startswith("["):
            for row in r_m.json():
                ilce = str(row.get("ilce", "")).strip().upper()
                if ilce:
                    district_meta[ilce] = {
                        "merkezId": row.get("merkezId"),
                        "istNo": row.get("sondurumIstNo")
                    }
    except Exception:
        pass

    # Yedek sabit ID'ler (merkezler servisi yanıt vermezse)
    fallback_ids = {
        "Emirdağ": {"merkezId": 90306, "istNo": 17752},
        "Bolvadin": {"merkezId": 90302, "istNo": 17754},
        "Bayat": {"merkezId": 90301, "istNo": 17750},
        "Kemerkaya": {"merkezId": None, "istNo": 18132},
        "Avdan (Kemerkaya)": {"merkezId": None, "istNo": 18132}
    }

    for loc_name, candidates in MGM_TARGET_DISTRICTS.items():
        meta = None
        for cand in candidates:
            if cand.upper() in district_meta:
                meta = district_meta[cand.upper()]
                break
        if not meta:
            meta = fallback_ids.get(loc_name, {})

        found_val = None
        ist_no = meta.get("istNo")
        merkez_id = meta.get("merkezId")

        # Önce doğrudan istno dene
        if ist_no:
            try:
                u1 = f"https://servis.mgm.gov.tr/web/sondurumlar?istno={ist_no}"
                r1 = session.get(u1, headers=headers, timeout=10)
                if r1.status_code == 200 and r1.text.strip().startswith("["):
                    data = r1.json()
                    if data:
                        found_val = _extract_00now(data[0])
            except Exception:
                pass

        # Yanıt yoksa merkezid dene
        if found_val is None and merkez_id:
            try:
                u2 = f"https://servis.mgm.gov.tr/web/sondurumlar?merkezid={merkez_id}"
                r2 = session.get(u2, headers=headers, timeout=10)
                if r2.status_code == 200 and r2.text.strip().startswith("["):
                    data = r2.json()
                    if data:
                        found_val = _extract_00now(data[0])
            except Exception:
                pass

        if found_val is not None:
            mgm_results[loc_name] = found_val

    return mgm_results

def update_daily_mgm_checkpoint():
    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz)
    if now.hour == 0 and now.minute < 45:
        return

    today_key = now.strftime("%Y-%m-%d")
    live_data = fetch_mgm_live()
    if not live_data:
        return

    peaks = {}
    if os.path.exists(MGM_PEAK_FILE):
        try:
            with open(MGM_PEAK_FILE, "r", encoding="utf-8") as f:
                peaks = json.load(f)
        except Exception:
            peaks = {}

    if today_key not in peaks:
        peaks[today_key] = {}

    for loc, val in live_data.items():
        prev_val = peaks[today_key].get(loc, 0.0)
        peaks[today_key][loc] = max(prev_val, val)

    recent_keys = sorted(peaks.keys())[-10:]
    peaks = {k: peaks[k] for k in recent_keys}

    with open(MGM_PEAK_FILE, "w", encoding="utf-8") as f:
        json.dump(peaks, f, ensure_ascii=False, indent=2)

def get_mgm_for_target_date(target_date_str, is_past_midnight):
    saved_peaks = {}
    if os.path.exists(MGM_PEAK_FILE):
        try:
            with open(MGM_PEAK_FILE, "r", encoding="utf-8") as f:
                saved_peaks = json.load(f).get(target_date_str, {})
        except Exception:
            saved_peaks = {}

    live_data = fetch_mgm_live()
    combined = dict(saved_peaks)

    if not is_past_midnight:
        for loc, val in live_data.items():
            if val > 0 or loc not in combined:
                combined[loc] = max(combined.get(loc, 0.0), val)

    return combined

def fetch_reanalysis_daily_precip(lat, lon, target_date_str):
    """
    MGM yanıt vermezse yedek olarak ICON + ECMWF verisini çeker.
    Sadece şu ana kadar tamamlanmış olan saatleri (time <= now) toplar.
    """
    tz = pytz.timezone("Europe/Istanbul")
    now_naive = datetime.now(tz).replace(tzinfo=None)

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
            t_dt = datetime.fromisoformat(t_str)
            if t_dt <= now_naive:
                total_icon += (p_icon or 0.0)
                total_ecmwf += (p_ecmwf or 0.0)
                count += 1
            
    if count == 0:
        return 0.0
    return round((total_icon * 0.60) + (total_ecmwf * 0.40), 1)

def calculate_accuracy_pct(pred, actual):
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
        val_col = "Gerceklesen_mm" if "Gerceklesen_mm" in month_df.columns else "Toplam_Yagis_mm"
        
        lines = [
            f"\n📊 <b>AY SONU KÜMÜLATİF YAĞIŞ ÖZETİ ({target_day.strftime('%m/%Y')})</b>",
            "━━━━━━━━━━━━━━━━━━━━"
        ]
        for loc in LOCATIONS.keys():
            loc_df = month_df[month_df["Istasyon"] == loc]
            if not loc_df.empty:
                tot_mm = round(loc_df[val_col].sum(), 1)
                rainy_days = int((loc_df[val_col] >= 0.2).sum())
                lines.append(f"  • <b>{loc}:</b> <b>{tot_mm:.1f} mm</b> ({rainy_days} yağışlı gün)")
        return "\n".join(lines)
    except Exception:
        return None

def get_daily_precipitation_report():
    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz)
    
    is_past_midnight = (now.hour < 4)
    if is_past_midnight:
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

    mgm_data = get_mgm_for_target_date(target_date_str, is_past_midnight)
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
