import os
import csv
import json
import calendar
import pandas as pd
from datetime import datetime, timedelta
import pytz
from scraper_models import LOCATIONS, atomic_write_json, get_retry_session

ARCHIVE_FILE = "yagis_arsivi.csv"
FORECAST_LOG_FILE = "forecast_log.json"
MGM_PEAK_FILE = "daily_mgm_peak.json"

# Resmi OMGİ İstasyon Numaraları (Avdan'da MGM istasyonu olmadığı için Radar/Grid kullanılır)
MGM_STATIONS = {
    "Emirdağ": {"istno": [17752], "merkezid": [90306]},
    "Bolvadin": {"istno": [17796], "merkezid": [90302]},
    "Bayat": {"istno": [17753, 18761], "merkezid": [90301]},
    "Kemerkaya": {"istno": [18749], "merkezid": []}
}

PRECIP_EVENT_CODES = {
    "Y", "HY", "KY", "K", "HK", "YK", "KKY", "GSY", "HGSY", "KGSY", "DY", "KR", "MSY"
}

def _deg_to_short_dir(deg):
    if deg is None:
        return "-"
    d = float(deg) % 360
    dirs = ["K", "KD", "D", "GD", "G", "GB", "B", "KB"]
    idx = int((d + 22.5) // 45) % 8
    return dirs[idx]

def _load_peaks():
    if os.path.exists(MGM_PEAK_FILE):
        try:
            with open(MGM_PEAK_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}

def _mgm_headers():
    return {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
        "Origin": "https://www.mgm.gov.tr",
        "Referer": "https://www.mgm.gov.tr/",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }


def _normalize_mgm_precip(loc_name, raw_val, event_code, peaks_dict, today_key, yesterday_key, now=None):
    """
    1. MGM'nin gece yarısı sıfırlamadığı eski gün yağış artıklarını filtreler.
    2. Yağış hadisesi yokken tek seferde >= 3.0 mm oluşan sensör sıçramalarını reddeder.

    Artık gün filtresi MGM'nin 06:00 UTC / 09:00 TSİ günlük sıfırlamasına kadar
    uygulanır. Öğleden sonra bugünkü toplam dünün toplamına eşit diye yağışı
    sıfırlamak, gerçek ölçümleri yok ediyordu.
    """
    if raw_val <= 0:
        return 0.0

    ev = str(event_code or "").strip().upper()
    y_val = peaks_dict.get(yesterday_key, {}).get(loc_name)
    curr_peak = peaks_dict.get(today_key, {}).get(loc_name, 0.0)
    hour = now.hour if now is not None else 12
    leftover_window = hour < 9

    if leftover_window and y_val is not None and y_val > 0:
        if abs(raw_val - y_val) < 0.05 and ev not in PRECIP_EVENT_CODES and curr_peak <= 0:
            return 0.0
        if raw_val > y_val and curr_peak <= 0:
            raw_val = round(raw_val - y_val, 1)

    jump = raw_val - curr_peak
    if jump >= 3.0 and ev not in PRECIP_EVENT_CODES:
        return curr_peak

    return round(raw_val, 1)

def _extract_00now(item):
    raw = item.get("yagis00Now")
    if raw is None:
        return None
    val = float(raw)
    if val < -100:
        return 0.0
    if val >= 0:
        return round(val, 1)
    return None

def fetch_station_instant_obs(loc_name):
    """
    Bot çalıştığı anda belirtilen istasyondan (Emirdağ, Bayat vb.) MGM'nin anlık
    sıcaklık, günlük toplam yağış, rüzgar hızı/yönü ve nem bilgisini çeker.
    """
    cfg = MGM_STATIONS.get(loc_name)
    if not cfg:
        return None

    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz)
    today_key = now.strftime("%Y-%m-%d")
    yesterday_key = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    peaks = _load_peaks()

    session = get_retry_session()
    headers = _mgm_headers()

    urls = [f"https://servis.mgm.gov.tr/web/sondurumlar?istno={i}" for i in cfg.get("istno", [])]
    urls += [f"https://servis.mgm.gov.tr/web/sondurumlar?merkezid={m}" for m in cfg.get("merkezid", [])]

    last_error = None
    for url in urls:
        try:
            r = session.get(url, headers=headers, timeout=12)
            body = (r.text or "").strip()
            if r.status_code != 200 or not body.startswith("["):
                last_error = f"{url} -> HTTP {r.status_code} {body[:80]}"
                continue
            data = r.json()
            if not data:
                last_error = f"{url} -> boş liste"
                continue
            item = data[0]

            temp_raw = item.get("sicaklik")
            temp = round(float(temp_raw), 1) if temp_raw is not None and float(temp_raw) > -100 else None

            raw_precip = _extract_00now(item)
            event_code = item.get("hadiseKodu", "")
            clean_precip = _normalize_mgm_precip(
                loc_name, raw_precip or 0.0, event_code, peaks, today_key, yesterday_key, now=now
            )

            wind_ms_raw = item.get("ruzgarHiz")
            wind_kmh = round(float(wind_ms_raw) * 3.6) if wind_ms_raw is not None and float(wind_ms_raw) >= 0 else None

            wind_deg_raw = item.get("ruzgarYon")
            wind_dir = _deg_to_short_dir(wind_deg_raw) if wind_deg_raw is not None and float(wind_deg_raw) >= 0 else "-"

            nem_raw = item.get("nem")
            humidity = int(round(float(nem_raw))) if nem_raw is not None and float(nem_raw) >= 0 else None

            obs_time_raw = str(item.get("veriZamani", ""))
            obs_clock = ""
            obs_iso = ""
            obs_date = ""
            if "T" in obs_time_raw:
                try:
                    dt_utc = datetime.fromisoformat(obs_time_raw.replace("Z", "+00:00"))
                    dt_tr = dt_utc.astimezone(tz)
                    obs_clock = dt_tr.strftime("%H:%M")
                    obs_iso = dt_tr.isoformat()
                    obs_date = dt_tr.strftime("%d.%m.%Y")
                except Exception:
                    obs_clock = ""

            if temp is not None or raw_precip is not None:
                return {
                    "temp": temp,
                    "precip": clean_precip,
                    "wind_kmh": wind_kmh,
                    "wind_dir": wind_dir,
                    "humidity": humidity,
                    "obs_clock": obs_clock,
                    "obs_iso": obs_iso,
                    "obs_date": obs_date,
                    "ist_no": item.get("istNo"),
                    "hadise": event_code,
                }
        except Exception as exc:
            last_error = f"{url} -> {exc}"
            continue

    if last_error:
        print(f"MGM anlık ölçüm alınamadı ({loc_name}): {last_error}")
    return None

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
    
    atomic_write_json(FORECAST_LOG_FILE, logs)

def fetch_mgm_live():
    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz)
    today_key = now.strftime("%Y-%m-%d")
    yesterday_key = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    peaks = _load_peaks()

    mgm_results = {}
    session = get_retry_session()
    headers = _mgm_headers()

    for loc_name, cfg in MGM_STATIONS.items():
        found_val = None

        for ist_id in cfg.get("istno", []):
            try:
                u1 = f"https://servis.mgm.gov.tr/web/sondurumlar?istno={ist_id}"
                r1 = session.get(u1, headers=headers, timeout=12)
                if r1.status_code == 200 and r1.text.strip().startswith("["):
                    data = r1.json()
                    if data:
                        raw_v = _extract_00now(data[0])
                        if raw_v is not None:
                            found_val = _normalize_mgm_precip(
                                loc_name, raw_v, data[0].get("hadiseKodu", ""), peaks, today_key, yesterday_key, now=now
                            )
                            break
            except Exception as exc:
                print(f"MGM yağış okunamadı ({loc_name} istno={ist_id}): {exc}")
                continue

        if found_val is None:
            for m_id in cfg.get("merkezid", []):
                try:
                    u2 = f"https://servis.mgm.gov.tr/web/sondurumlar?merkezid={m_id}"
                    r2 = session.get(u2, headers=headers, timeout=12)
                    if r2.status_code == 200 and r2.text.strip().startswith("["):
                        data = r2.json()
                        if data:
                            raw_v = _extract_00now(data[0])
                            if raw_v is not None:
                                found_val = _normalize_mgm_precip(
                                    loc_name, raw_v, data[0].get("hadiseKodu", ""), peaks, today_key, yesterday_key, now=now
                                )
                                break
                except Exception as exc:
                    print(f"MGM yağış okunamadı ({loc_name} merkezid={m_id}): {exc}")
                    continue

        if found_val is not None:
            mgm_results[loc_name] = found_val
        else:
            print(f"MGM yağış verisi yok, önceki zirve korunacak: {loc_name}")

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

    peaks = _load_peaks()
    if today_key not in peaks:
        peaks[today_key] = {}

    for loc, val in live_data.items():
        prev_val = peaks[today_key].get(loc, 0.0)
        # After the 09:00 TSİ MGM reset, a sharp drop is a new observing day,
        # not a sensor glitch. Keep the live total instead of yesterday's peak.
        if now.hour >= 9 and prev_val > 0 and val + 0.15 < prev_val:
            peaks[today_key][loc] = val
        else:
            peaks[today_key][loc] = max(prev_val, val)

    recent_keys = sorted(peaks.keys())[-10:]
    peaks = {k: peaks[k] for k in recent_keys}

    atomic_write_json(MGM_PEAK_FILE, peaks)

def get_mgm_for_target_date(target_date_str, is_past_midnight):
    saved_peaks = _load_peaks().get(target_date_str, {})
    live_data = fetch_mgm_live()
    combined = dict(saved_peaks)

    if not is_past_midnight:
        for loc, val in live_data.items():
            if val > 0 or loc not in combined:
                combined[loc] = max(combined.get(loc, 0.0), val)

    combined = {k: v for k, v in combined.items() if k in MGM_STATIONS}
    return combined

def fetch_reanalysis_daily_precip(lat, lon, target_date_str):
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

def archive_has_date(display_date):
    if not os.path.exists(ARCHIVE_FILE):
        return False
    try:
        with open(ARCHIVE_FILE, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if str(row.get("Tarih", "")).strip() == display_date:
                    return True
    except Exception:
        return False
    return False


def _existing_archive_stations(display_date):
    found = set()
    if not os.path.exists(ARCHIVE_FILE):
        return found
    try:
        with open(ARCHIVE_FILE, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if str(row.get("Tarih", "")).strip() == display_date:
                    found.add(str(row.get("Istasyon", "")).strip())
    except Exception:
        return found
    return found


def get_daily_precipitation_report(target_day=None, use_live=None):
    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz)

    if target_day is None:
        is_past_midnight = (now.hour < 4)
        target_day = (now - timedelta(days=1)) if is_past_midnight else now
        use_live = not is_past_midnight
    elif use_live is None:
        use_live = target_day.strftime("%Y-%m-%d") == now.strftime("%Y-%m-%d") and now.hour >= 4

    target_date_str = target_day.strftime("%Y-%m-%d")
    display_date = target_day.strftime("%d.%m.%Y")
    existing_stations = _existing_archive_stations(display_date)
    
    morning_forecasts = {}
    if os.path.exists(FORECAST_LOG_FILE):
        try:
            with open(FORECAST_LOG_FILE, "r", encoding="utf-8") as f:
                all_logs = json.load(f)
                morning_forecasts = all_logs.get(target_date_str, {})
        except Exception:
            pass

    mgm_data = get_mgm_for_target_date(target_date_str, is_past_midnight=not use_live)
    results = []
    
    for loc, coords in LOCATIONS.items():
        if loc in existing_stations:
            continue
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

    if not results:
        return ""
        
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