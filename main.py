import os
import json
import pandas as pd
from datetime import datetime, timedelta
import pytz
from scraper_models import LOCATIONS, atomic_write_json, fetch_multimodel_data
from europe_synoptic import resolve_europe_synoptic
from analyzer import (
    analyze_location,
    commentary_from_report,
    generate_synoptic_commentary,
    generate_synoptic_report,
    deg_to_turkish_wind,
    classify_hourly_phase,
    feels_like_temperature,
    compute_agri_outdoor,
    build_model_breakdown,
    TR_MONTHS_SHORT,
    _finite_number,
)
from synoptic_ai import enhance_synoptic_texts
from daily_rain_logger import (
    get_daily_precipitation_report,
    save_morning_forecast_log,
    update_daily_mgm_checkpoint,
    fetch_station_instant_obs,
    ARCHIVE_FILE,
    MGM_PEAK_FILE,
    MGM_STATIONS,
    archive_has_date
)
from model_accuracy import (
    save_morning_model_precip_snapshot,
    score_completed_daily_precip,
    update_accuracy_pipeline,
)
from notifier import check_and_send_forecast_alerts, check_and_send_live_rain_alert, send_ntfy_push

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
    atomic_write_json(path, data)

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
    previous_live=None
):
    live_map = dict(previous_live or {})

    for loc_name in all_stations:
        obs = fetch_station_instant_obs(loc_name)
        if not obs or loc_name not in all_results:
            if loc_name in live_map:
                print(f"{loc_name}: MGM alınamadı, önceki canlı ölçüm korundu.")
            continue

        loc_hourly = all_results[loc_name]["hourly"]
        curr_row = _get_current_hour_row(loc_hourly, now)

        pred_temp = round(float(curr_row["temp"]), 1)
        pred_wind = round(float(curr_row["wind"]))
        _, pred_w_short = deg_to_turkish_wind(curr_row["wind_dir"])

        daily_list = all_results[loc_name].get("daily") or []
        pred_day_precip = round(float(daily_list[0]["total_precip"]), 1) if daily_list else round(float(curr_row["precip"]), 1)

        obs["pred_temp"] = pred_temp
        obs["pred_precip"] = pred_day_precip
        obs["pred_wind"] = pred_wind
        obs["pred_wind_dir"] = pred_w_short
        live_map[loc_name] = obs

    return live_map

def compute_precip_stats(now, all_results, live_map):
    today_str = now.strftime("%Y-%m-%d")
    month_prefix = now.strftime("%Y-%m")
    peaks = load_json(MGM_PEAK_FILE)

    history = {loc: {} for loc in LOCATIONS.keys()}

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

    for iso_d, loc_dict in peaks.items():
        if not isinstance(loc_dict, dict):
            continue
        for loc, val in loc_dict.items():
            if loc in history and val is not None:
                v = round(float(val), 1)
                history[loc][iso_d] = max(history[loc].get(iso_d, 0.0), v)

    for loc in LOCATIONS.keys():
        if loc in live_map and live_map[loc].get("precip") is not None:
            # Live MGM "Bugünkü Yağış" is the source of truth for BUGÜN.
            # Do not inflate it with a pre-reset daily peak.
            live_v = round(float(live_map[loc]["precip"]), 1)
            history[loc][today_str] = live_v
        elif today_str not in history[loc]:
            daily_list = all_results.get(loc, {}).get("daily", [])
            today_pred = round(float(daily_list[0]["total_precip"]), 1) if daily_list else 0.0
            history[loc][today_str] = today_pred

    stats_by_loc = {}
    last_7_days = [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(6, -1, -1)]

    for loc in LOCATIONS.keys():
        loc_hist = history[loc]
        daily_list = all_results.get(loc, {}).get("daily", [])
        today_forecast_tot = round(float(daily_list[0]["total_precip"]), 1) if daily_list else 0.0

        today_mm = round(loc_hist.get(today_str, 0.0), 1)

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
            "last_7_days": week_series,
            "source": "MGM" if loc in MGM_STATIONS else "Radar/Grid"
        }

    return stats_by_loc

def _empty_precip_archive():
    return {
        loc: {"monthly_totals": [], "top_rainy_days": [], "recent_days": []}
        for loc in LOCATIONS.keys()
    }

def _apply_today_overlay(history, now, today_overlay):
    if not today_overlay:
        return history
    today_str = now.strftime("%Y-%m-%d")
    for loc in LOCATIONS.keys():
        overlay = today_overlay.get(loc)
        today_mm = None
        if isinstance(overlay, dict):
            today_mm = overlay.get("today_mm")
        elif overlay is not None:
            today_mm = overlay
        if today_mm is None:
            continue
        try:
            history[loc][today_str] = round(float(today_mm), 1)
        except (TypeError, ValueError):
            continue
    return history


def _finalize_precip_archive(history, now=None, today_overlay=None):
    result = _empty_precip_archive()
    tz = pytz.timezone("Europe/Istanbul")
    now = now or datetime.now(tz)
    history = _apply_today_overlay(history, now, today_overlay)
    month_keys = []
    cursor = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    for _ in range(12):
        month_keys.append(cursor.strftime("%Y-%m"))
        if cursor.month == 1:
            cursor = cursor.replace(year=cursor.year - 1, month=12)
        else:
            cursor = cursor.replace(month=cursor.month - 1)
    month_keys = list(reversed(month_keys))

    for loc in LOCATIONS.keys():
        loc_hist = history[loc]
        monthly = []
        for month_key in month_keys:
            total = 0.0
            rainy_days = 0
            has_any = False
            for iso_d, val in loc_hist.items():
                if iso_d.startswith(month_key):
                    has_any = True
                    total += float(val)
                    if float(val) >= 0.2:
                        rainy_days += 1
            if not has_any:
                continue
            year, month = month_key.split("-")
            monthly.append({
                "month": month_key,
                "label": f"{TR_MONTHS_SHORT.get(int(month), month)} {year}",
                "total_mm": round(total, 1),
                "rainy_days": rainy_days,
            })

        ranked = sorted(loc_hist.items(), key=lambda item: (-float(item[1]), item[0]))
        top_days = []
        for iso_d, val in ranked:
            if float(val) <= 0:
                continue
            top_days.append({"date": iso_d, "mm": round(float(val), 1)})
            if len(top_days) >= 5:
                break

        recent_keys = sorted(loc_hist.keys())[-30:]
        recent_days = [{"date": iso_d, "mm": round(float(loc_hist[iso_d]), 1)} for iso_d in recent_keys]
        result[loc] = {
            "monthly_totals": monthly,
            "top_rainy_days": top_days,
            "recent_days": recent_days,
        }
    return result


def build_precip_archive(path=None, now=None, today_overlay=None):
    """Read yagis_arsivi.csv and export compact monthly/top/recent rain history."""
    archive_path = path or ARCHIVE_FILE
    history = {loc: {} for loc in LOCATIONS.keys()}
    tz = pytz.timezone("Europe/Istanbul")
    now = now or datetime.now(tz)
    if not archive_path or not os.path.exists(archive_path):
        if not today_overlay:
            return _empty_precip_archive()
        return _finalize_precip_archive(history, now=now, today_overlay=today_overlay)
    try:
        if os.path.getsize(archive_path) == 0:
            if not today_overlay:
                return _empty_precip_archive()
            return _finalize_precip_archive(history, now=now, today_overlay=today_overlay)
        df = pd.read_csv(archive_path)
    except Exception:
        if not today_overlay:
            return _empty_precip_archive()
        return _finalize_precip_archive(history, now=now, today_overlay=today_overlay)
    if df is None or df.empty or "Tarih" not in df.columns or "Istasyon" not in df.columns:
        if not today_overlay:
            return _empty_precip_archive()
        return _finalize_precip_archive(history, now=now, today_overlay=today_overlay)

    val_col = "Gerceklesen_mm" if "Gerceklesen_mm" in df.columns else (
        "Toplam_Yagis_mm" if "Toplam_Yagis_mm" in df.columns else None
    )
    if not val_col:
        if not today_overlay:
            return _empty_precip_archive()
        return _finalize_precip_archive(history, now=now, today_overlay=today_overlay)

    try:
        df = df.drop_duplicates(subset=["Tarih", "Istasyon"], keep="last")
    except Exception:
        if not today_overlay:
            return _empty_precip_archive()
        return _finalize_precip_archive(history, now=now, today_overlay=today_overlay)

    for _, row in df.iterrows():
        loc = str(row.get("Istasyon", "")).strip()
        t_raw = str(row.get("Tarih", "")).strip()
        if loc not in history:
            continue
        try:
            dt = datetime.strptime(t_raw, "%d.%m.%Y")
            iso_d = dt.strftime("%Y-%m-%d")
            raw_val = row.get(val_col)
            if raw_val is None or (isinstance(raw_val, float) and pd.isna(raw_val)) or str(raw_val).strip() == "":
                continue
            val = round(float(raw_val), 1)
            history[loc][iso_d] = val
        except Exception:
            continue

    return _finalize_precip_archive(history, now=now, today_overlay=today_overlay)

def build_station_alerts(loc, res, live_obs, now):
    alerts = []
    now_naive = now.replace(tzinfo=None, minute=0, second=0, microsecond=0)
    df_h = res["hourly"]
    future_24h = df_h[df_h["time"] >= now_naive].iloc[:24]
    if future_24h.empty:
        return alerts

    next_3h = future_24h.iloc[:3]
    rain_rows = next_3h[next_3h["precip"] >= 0.15]
    if not rain_rows.empty:
        first_r = rain_rows.iloc[0]
        ph = classify_hourly_phase(first_r)
        h_str = first_r["time"].strftime("%H:%M")
        amt = round(float(first_r["precip"]), 1)
        if ph == "SNOW":
            alerts.append({
                "level": "snow",
                "icon": "❄️",
                "title": "Kar Yağışı Yaklaşıyor",
                "detail": f"{h_str} itibarıyla kar bekleniyor (~{amt} mm/sa)."
            })
        elif ph == "MIX":
            alerts.append({
                "level": "snow",
                "icon": "🌨",
                "title": "Karla Karışık Yağmur",
                "detail": f"{h_str} itibarıyla sulu kar/yağmur geçişi (~{amt} mm/sa)."
            })
        else:
            alerts.append({
                "level": "rain",
                "icon": "🌧",
                "title": "Yağış Başlamak Üzere",
                "detail": f"{h_str} itibarıyla yağmur bekleniyor (~{amt} mm/sa)."
            })

    min_24h = round(float(future_24h["temp"].min()), 1)
    min_row = future_24h.loc[future_24h["temp"].idxmin()]
    min_time_str = min_row["time"].strftime("%H:%M")

    if live_obs and live_obs.get("temp") is not None:
        min_24h = min(min_24h, round(float(live_obs["temp"]), 1))

    if min_24h <= -4.0:
        alerts.append({
            "level": "frost",
            "icon": "🥶",
            "title": f"Kuvvetli Don & Buzlanma ({min_24h}°C)",
            "detail": f"En düşük {min_time_str} civarında {min_24h}°C; yollarda gizli buzlanmaya dikkat."
        })
    elif min_24h <= -1.0:
        alerts.append({
            "level": "frost",
            "icon": "❄️",
            "title": f"Gece Don & Ayaz Riski ({min_24h}°C)",
            "detail": f"{min_time_str} civarında sıcaklık {min_24h}°C'ye inerek kırağı/buzlanma yapacak."
        })

    max_w_24h = round(float(future_24h["wind"].max()))
    if max_w_24h >= 30:
        w_row = future_24h.loc[future_24h["wind"].idxmax()]
        w_name, w_short = deg_to_turkish_wind(w_row["wind_dir"])
        w_time = w_row["time"].strftime("%H:%M")
        alerts.append({
            "level": "wind",
            "icon": "💨",
            "title": f"Kuvvetli Rüzgar ({w_short} {max_w_24h} km/s)",
            "detail": f"{w_time} civarında {w_name} yönünden sert hamleler bekleniyor."
        })

    mean_w_12h = float(future_24h.iloc[:12]["wind"].mean())
    tot_p_12h = float(future_24h.iloc[:12]["precip"].sum())
    if min_24h <= -1.0 and mean_w_12h <= 8.5 and tot_p_12h < 0.2 and loc in ("Bolvadin", "Emirdağ", "Bayat"):
        alerts.append({
            "level": "fog",
            "icon": "🌫",
            "title": "Sabah Pus, Sis & Yoğun Kırağı",
            "detail": "Zayıf rüzgar ve açık gökyüzü nedeniyle görüş mesafesinde azalma olabilir."
        })

    return alerts

def export_pwa_weather_json(
    now,
    all_results,
    live_map,
    synoptic_bullets,
    precip_stats,
    model_scorecard=None,
    precip_archive=None,
    europe_synoptic=None,
    synoptic_reports=None,
):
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
        "mgm_updated_at": now.strftime("%d.%m.%Y %H:%M"),
        "mgm_updated_iso": now.isoformat(),
        "synoptic_html": synoptic_bullets,
        "live_mgm": live_map,
        "station_coords": {
            loc: {"lat": info["lat"], "lon": info["lon"], "elev": info["elev"]}
            for loc, info in LOCATIONS.items()
        },
        "locations": {}
    }
    if model_scorecard:
        payload["model_scorecard"] = model_scorecard
    if isinstance(europe_synoptic, dict) and europe_synoptic.get("days"):
        payload["europe_synoptic"] = europe_synoptic

    for loc, res in all_results.items():
        df_h = res["hourly"]
        future_h = df_h[df_h["time"] >= now_naive]
        if future_h.empty:
            future_h = df_h

        hourly_list = []
        for _, row in future_h.iloc[:48].iterrows():
            _, w_short = deg_to_turkish_wind(row["wind_dir"])
            ph = classify_hourly_phase(row)
            humidity = _finite_number(row["humidity"]) if "humidity" in row.index else None
            dew_point = _finite_number(row["dew_point"]) if "dew_point" in row.index else None
            gust = _finite_number(row["gust"]) if "gust" in row.index else None
            feels = None
            if "feels_like" in row.index:
                feels = _finite_number(row["feels_like"])
            if feels is None:
                feels = feels_like_temperature(row["temp"], humidity, row["wind"], dew_point)
            hour_item = {
                "time": row["time"].strftime("%H:%M"),
                "day": row["time"].strftime("%d.%m"),
                "temp": round(float(row["temp"]), 1),
                "precip": round(float(row["precip"]), 1),
                "snow": round(float(row["snow"]), 1),
                "wind": round(float(row["wind"])),
                "wind_dir": w_short,
                "phase": ph,
                "feels_like": None if feels is None else round(float(feels), 1),
            }
            if humidity is not None:
                hour_item["humidity"] = round(humidity)
            if dew_point is not None:
                hour_item["dew_point"] = round(dew_point, 1)
            if gust is not None:
                hour_item["gust"] = round(gust)
            hourly_list.append(hour_item)

        daily_copy = [dict(d) for d in res["daily"]]
        live_obs = live_map.get(loc)
        if daily_copy and live_obs and live_obs.get("temp") is not None:
            lt_round = round(float(live_obs["temp"]))
            daily_copy[0]["t_max"] = max(daily_copy[0]["t_max"], lt_round)
            daily_copy[0]["t_min"] = min(daily_copy[0]["t_min"], lt_round)

        loc_report = None
        if isinstance(synoptic_reports, dict):
            loc_report = synoptic_reports.get(loc)
        if not isinstance(loc_report, dict):
            loc_report = generate_synoptic_report(all_results, loc_name=loc)
        loc_synoptic = commentary_from_report(loc_report)
        loc_alerts = build_station_alerts(loc, res, live_obs, now)
        agri_outdoor = compute_agri_outdoor(df_h, now=now)
        model_breakdown = build_model_breakdown(res.get("raw"))
        loc_archive = {}
        if isinstance(precip_archive, dict):
            loc_archive = precip_archive.get(loc) or {}

        current_feels = None
        if hourly_list:
            current_feels = hourly_list[0].get("feels_like")
        if live_obs and live_obs.get("temp") is not None:
            live_feels = feels_like_temperature(
                live_obs.get("temp"),
                live_obs.get("humidity"),
                live_obs.get("wind_kmh"),
            )
            if live_feels is not None:
                current_feels = live_feels
                live_obs["feels_like"] = live_feels

        loc_coords = LOCATIONS.get(loc, {})
        payload["locations"][loc] = {
            "elevation": elev_map.get(loc, 1000),
            "lat": loc_coords.get("lat"),
            "lon": loc_coords.get("lon"),
            "consensus_pct": res["consensus_pct"],
            "rainy_hours": res["rainy_hours"],
            "daily": daily_copy,
            "hourly_48h": hourly_list,
            "precip_stats": precip_stats.get(loc, {}),
            "synoptic_html": loc_synoptic,
            "synoptic": loc_report,
            "alerts": loc_alerts,
            "feels_like": current_feels,
            "agri_outdoor": agri_outdoor,
            "model_breakdown": model_breakdown,
            "precip_archive": loc_archive,
        }

    save_json(WEB_DATA_FILE, payload)

def run():
    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz)
    current_hour = now.hour
    current_minute = now.minute
    today_key = now.strftime("%Y-%m-%d")

    update_daily_mgm_checkpoint()

    state = load_json(STATE_FILE)

    force_midnight = os.environ.get("FORCE_MIDNIGHT", "false").lower() == "true"
    in_night_window = (current_hour == 22 and current_minute >= 35) or (current_hour == 23) or (0 <= current_hour <= 3)
    yesterday = now - timedelta(days=1)
    yesterday_disp = yesterday.strftime("%d.%m.%Y")
    today_disp = now.strftime("%d.%m.%Y")

    archive_jobs = []
    if force_midnight:
        if current_hour < 4:
            archive_jobs.append((yesterday, False, yesterday.strftime("%Y-%m-%d")))
        else:
            archive_jobs.append((now, True, today_key))
    else:
        # Gece penceresi GitHub gecikmesiyle kaçarsa öğlene kadar dünü tamamla.
        if not archive_has_date(yesterday_disp) and (in_night_window or current_hour < 12):
            archive_jobs.append((yesterday, False, yesterday.strftime("%Y-%m-%d")))
        if in_night_window and current_hour >= 22 and not archive_has_date(today_disp):
            archive_jobs.append((now, True, today_key))

    for target_day, use_live, day_key in archive_jobs:
        report_text = get_daily_precipitation_report(target_day=target_day, use_live=use_live)
        if report_text:
            plain = (
                report_text.replace("<b>", "")
                .replace("</b>", "")
                .replace("<i>", "")
                .replace("</i>", "")
            )
            send_ntfy_push("Gün Sonu Yağış Karnesi", plain, priority="default", tags="bar_chart")
            state["last_midnight_date"] = day_key
            save_json(STATE_FILE, state)

    try:
        score_completed_daily_precip(now=now)
    except Exception as exc:
        print(f"Model yağış doğrulaması yapılamadı: {exc}")

    all_results = {}
    failed_locs = []
    for loc in LOCATIONS.keys():
        try:
            df, _ = fetch_multimodel_data(loc)
            all_results[loc] = analyze_location(df)
        except Exception as exc:
            failed_locs.append(loc)
            print(f"{loc}: model verisi alınamadı: {exc}")
    if failed_locs:
        raise RuntimeError(f"Eksik model verisi: {', '.join(failed_locs)}")

    save_morning_forecast_log(today_key, all_results)
    try:
        save_morning_model_precip_snapshot(today_key, all_results, now=now)
    except Exception as exc:
        print(f"Model sabah yağış kaydı yazılamadı: {exc}")

    previous_web = load_json(WEB_DATA_FILE)
    synoptic_reports = {
        loc: generate_synoptic_report(all_results, loc_name=loc)
        for loc in all_results
    }
    previous_live = previous_web.get("live_mgm", {})
    live_map = collect_live_comparison_data(
        all_results,
        today_key,
        now,
        all_stations=("Emirdağ", "Bolvadin", "Bayat", "Kemerkaya"),
        previous_live=previous_live
    )
    precip_stats = compute_precip_stats(now, all_results, live_map)
    precip_archive = build_precip_archive(now=now, today_overlay=precip_stats)

    model_scorecard = None
    try:
        model_scorecard = update_accuracy_pipeline(all_results, live_map, now=now)
    except Exception as exc:
        print(f"Model doğruluk karnesi güncellenemedi: {exc}")

    europe_synoptic = resolve_europe_synoptic(previous_web.get("europe_synoptic"))
    try:
        synoptic_reports, europe_synoptic = enhance_synoptic_texts(
            synoptic_reports,
            europe_synoptic,
            now=now,
        )
    except Exception:
        print("Sinoptik yapay zeka adımı atlandı; kural tabanlı metin kullanılıyor.")

    emirdag_report = synoptic_reports.get("Emirdağ") or next(iter(synoptic_reports.values()), None)
    synoptic_bullets = commentary_from_report(emirdag_report)

    export_pwa_weather_json(
        now,
        all_results,
        live_map,
        synoptic_bullets,
        precip_stats,
        model_scorecard=model_scorecard,
        precip_archive=precip_archive,
        europe_synoptic=europe_synoptic,
        synoptic_reports=synoptic_reports,
    )
    check_and_send_forecast_alerts(all_results, live_map, now)
    check_and_send_live_rain_alert(live_map, now)

if __name__ == "__main__":
    run()