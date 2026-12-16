import os
import json
import pandas as pd
from datetime import datetime, timedelta
import pytz
from scraper_models import LOCATIONS, fetch_multimodel_data
from analyzer import (
    analyze_location,
    generate_synoptic_commentary,
    deg_to_turkish_wind,
    classify_hourly_phase
)
from daily_rain_logger import (
    get_daily_precipitation_report,
    save_morning_forecast_log,
    update_daily_mgm_checkpoint,
    fetch_station_instant_obs,
    fetch_reanalysis_daily_precip,
    ARCHIVE_FILE,
    MGM_PEAK_FILE
)

STATE_FILE = "alert_state.json"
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
    all_stations=("Emirdağ", "Bolvadin", "Bayat", "Kemerkaya")
):
    live_map = {}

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

    return live_map

def compute_precip_stats(now, all_results, live_map):
    """
    yagis_arsivi.csv, daily_mgm_peak.json ve canlı MGM gözlemlerini birleştirerek
    her istasyon için Günlük, Haftalık (Son 7 Gün) ve Aylık kümülatif yağış özetini hesaplar.
    """
    today_str = now.strftime("%Y-%m-%d")
    month_prefix = now.strftime("%Y-%m")
    peaks = load_json(MGM_PEAK_FILE)

    # Tarih -> İstasyon -> mm haritası oluştur
    history = {loc: {} for loc in LOCATIONS.keys()}

    # 1. Arşiv CSV'den geçmiş günleri oku
    if os.path.exists(ARCHIVE_FILE):
        try:
            df = pd.read_csv(ARCHIVE_FILE)
            val_col = "Gerceklesen_mm" if "Gerceklesen_mm" in df.columns else "Toplam_Yagis_mm"
            df = df.drop_duplicates(subset=["Tarih", "Istasyon"], keep="last")
            for _, row in df.iterrows():
                loc = str(row.get("Istasyon", "")).strip()
                t_raw = str(row.get("Tarih", "")).strip()
                if loc not in history:
                    continue
                try:
                    dt = datetime.strptime(t_raw, "%d.%m.%Y")
                    iso_d = dt.strftime("%Y-%m-%d")
                    val = round(float(row[val_col]), 1)
                    history[loc][iso_d] = max(history[loc].get(iso_d, 0.0), val)
                except Exception:
                    continue
        except Exception:
            pass

    # 2. daily_mgm_peak.json dosyasındaki son günlerin zirve değerlerini birleştir
    for iso_d, loc_dict in peaks.items():
        if not isinstance(loc_dict, dict):
            continue
        for loc, val in loc_dict.items():
            if loc in history and val is not None:
                v = round(float(val), 1)
                history[loc][iso_d] = max(history[loc].get(iso_d, 0.0), v)

    # 3. Bugünün canlı MGM gözlemini (veya Avdan için model birikimini) ekle
    for loc in LOCATIONS.keys():
        if loc in live_map and live_map[loc].get("precip") is not None:
            live_v = round(float(live_map[loc]["precip"]), 1)
            history[loc][today_str] = max(history[loc].get(today_str, 0.0), live_v)
        elif today_str not in history[loc]:
            # MGM istasyonu yoksa (Avdan) bugünkü model toplamını kullan
            daily_list = all_results.get(loc, {}).get("daily", [])
            today_pred = round(float(daily_list[0]["total_precip"]), 1) if daily_list else 0.0
            history[loc][today_str] = today_pred

    stats_by_loc = {}
    last_7_days = [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(6, -1, -1)]

    for loc in LOCATIONS.keys():
        loc_hist = history[loc]
        daily_list = all_results.get(loc, {}).get("daily", [])
        today_forecast_tot = round(float(daily_list[0]["total_precip"]), 1) if daily_list else 0.0

        # Günlük (Bugün)
        today_mm = round(loc_hist.get(today_str, 0.0), 1)

        # Haftalık (Son 7 Gün)
        week_series = []
        week_mm = 0.0
        week_rainy_days = 0
        for d_iso in last_7_days:
            val = round(loc_hist.get(d_iso, 0.0), 1)
            week_mm += val
            if val >= 0.2:
                week_rainy_days += 1
            dt_obj = datetime.strptime(d_iso, "%Y-%m-%d")
            week_series.append({
                "date": dt_obj.strftime("%d.%m"),
                "mm": val,
                "is_today": (d_iso == today_str)
            })
        week_mm = round(week_mm, 1)

        # Aylık (İçinde bulunulan ayın 1'inden bugüne)
        month_mm = 0.0
        month_rainy_days = 0
        for d_iso, val in loc_hist.items():
            if d_iso.startswith(month_prefix) and d_iso <= today_str:
                month_mm += float(val)
                if float(val) >= 0.2:
                    month_rainy_days += 1
        month_mm = round(month_mm, 1)

        stats_by_loc[loc] = {
            "today_mm": today_mm,
            "today_forecast_mm": today_forecast_tot,
            "week_mm": week_mm,
            "week_rainy_days": week_rainy_days,
            "month_mm": month_mm,
            "month_rainy_days": month_rainy_days,
            "month_name": now.strftime("%m/%Y"),
            "last_7_days": week_series
        }

    return stats_by_loc

def export_pwa_weather_json(now, all_results, live_map, synoptic_bullets, precip_stats):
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
            "hourly_48h": hourly_list,
            "precip_stats": precip_stats.get(loc, {})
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

    force_midnight = os.environ.get("FORCE_MIDNIGHT", "false").lower() == "true"
    midnight_already_sent = (state.get("last_midnight_date") == report_day_key)
    in_night_window = (current_hour == 22 and current_minute >= 35) or (current_hour == 23) or (0 <= current_hour <= 3)
    is_midnight_archive = force_midnight or (in_night_window and not midnight_already_sent)

    if is_midnight_archive:
        get_daily_precipitation_report()
        state["last_midnight_date"] = report_day_key
        save_json(STATE_FILE, state)

    all_results = {}
    for loc in LOCATIONS.keys():
        df, _ = fetch_multimodel_data(loc)
        all_results[loc] = analyze_location(df)

    save_morning_forecast_log(today_key, all_results)

    synoptic_bullets = generate_synoptic_commentary(all_results)
    live_map = collect_live_comparison_data(
        all_results,
        today_key,
        now,
        all_stations=("Emirdağ", "Bolvadin", "Bayat", "Kemerkaya")
    )
    precip_stats = compute_precip_stats(now, all_results, live_map)

    export_pwa_weather_json(now, all_results, live_map, synoptic_bullets, precip_stats)

if __name__ == "__main__":
    run()