import os
import sys
import json
from datetime import datetime
import pytz
from daily_rain_logger import (
    update_daily_mgm_checkpoint,
    fetch_station_instant_obs,
)
from notifier import check_and_send_live_rain_alert
from scraper_models import atomic_write_json
from station_alerts import refresh_payload_alerts

WEB_DATA_FILE = "docs/weather_data.json"
STATIONS = ("Emirdağ", "Bolvadin", "Bayat", "Kemerkaya")


def _obs_is_older(new_obs, prev_obs):
    new_iso = (new_obs or {}).get("obs_iso") or ""
    prev_iso = (prev_obs or {}).get("obs_iso") or ""
    return bool(new_iso and prev_iso and new_iso < prev_iso)


def _refresh_precip_stats(stats, now, live_precip):
    if not stats or live_precip is None:
        return

    live_v = round(float(live_precip), 1)
    today_dm = now.strftime("%d.%m")
    month_name = now.strftime("%m/%Y")
    series = list(stats.get("last_7_days") or [])

    if not series or series[-1].get("date") != today_dm:
        for item in series:
            item["is_today"] = False
        series.append({"date": today_dm, "mm": live_v, "is_today": True})
        series = series[-7:]
        stats["last_7_days"] = series
        stats["today_mm"] = live_v
        stats["week_mm"] = round(sum(float(x.get("mm") or 0.0) for x in series), 1)
        stats["week_rainy_days"] = sum(1 for x in series if float(x.get("mm") or 0.0) >= 0.2)
        if stats.get("month_name") != month_name:
            stats["month_name"] = month_name
            stats["month_mm"] = live_v
            stats["month_rainy_days"] = 1 if live_v >= 0.2 else 0
        else:
            stats["month_mm"] = round(float(stats.get("month_mm") or 0.0) + live_v, 1)
            if live_v >= 0.2:
                stats["month_rainy_days"] = int(stats.get("month_rainy_days") or 0) + 1
        return

    old_today_mm = round(float(stats.get("today_mm", 0.0)), 1)
    diff_mm = round(live_v - old_today_mm, 1)
    if diff_mm != 0:
        stats["today_mm"] = live_v
        stats["week_mm"] = round(max(0.0, float(stats.get("week_mm", 0.0)) + diff_mm), 1)
        stats["month_mm"] = round(max(0.0, float(stats.get("month_mm", 0.0)) + diff_mm), 1)
        series[-1]["mm"] = live_v
        series[-1]["is_today"] = True
        stats["last_7_days"] = series
        if old_today_mm < 0.2 <= live_v:
            stats["week_rainy_days"] = int(stats.get("week_rainy_days") or 0) + 1
            stats["month_rainy_days"] = int(stats.get("month_rainy_days") or 0) + 1
        elif old_today_mm >= 0.2 > live_v:
            stats["week_rainy_days"] = max(0, int(stats.get("week_rainy_days") or 0) - 1)
            stats["month_rainy_days"] = max(0, int(stats.get("month_rainy_days") or 0) - 1)


def _refresh_precip_archive_today(archive, now, live_precip, month_mm=None):
    if not isinstance(archive, dict) or live_precip is None:
        return
    today_iso = now.strftime("%Y-%m-%d")
    month_key = now.strftime("%Y-%m")
    live_v = round(float(live_precip), 1)
    recent = list(archive.get("recent_days") or [])
    replaced = False
    for item in recent:
        if item.get("date") == today_iso:
            item["mm"] = live_v
            replaced = True
            break
    if not replaced:
        recent.append({"date": today_iso, "mm": live_v})
        recent = recent[-30:]
    archive["recent_days"] = recent

    months = list(archive.get("monthly_totals") or [])
    current = None
    for item in months:
        if item.get("month") == month_key:
            current = item
            break
    if current is None:
        months.append({
            "month": month_key,
            "label": now.strftime("%m/%Y"),
            "total_mm": round(float(month_mm if month_mm is not None else live_v), 1),
            "rainy_days": 1 if live_v >= 0.2 else 0,
        })
    elif month_mm is not None:
        current["total_mm"] = round(float(month_mm), 1)
    archive["monthly_totals"] = months


def run_fast_mgm():
    if not os.path.exists(WEB_DATA_FILE):
        print("docs/weather_data.json bulunamadı; hızlı MGM güncellemesi atlandı.")
        return 1

    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz)

    try:
        update_daily_mgm_checkpoint()
    except Exception as exc:
        print(f"Günlük MGM zirve kaydı güncellenemedi: {exc}")

    try:
        with open(WEB_DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:
        print(f"docs/weather_data.json okunamadı: {exc}")
        return 1

    live_map = dict(data.get("live_mgm") or {})
    updated = []
    failed = []
    unchanged = []

    for loc in STATIONS:
        prev_entry = live_map.get(loc, {}) or {}
        obs = fetch_station_instant_obs(loc)
        if not obs:
            failed.append(loc)
            print(f"{loc}: MGM yanıt vermedi, önceki ölçüm korundu ({prev_entry.get('obs_clock') or 'yok'}).")
            continue

        if prev_entry and _obs_is_older(obs, prev_entry):
            unchanged.append(loc)
            print(
                f"{loc}: MGM daha eski bir rasat döndü ({obs.get('obs_clock')}), "
                f"önceki ölçüm korundu ({prev_entry.get('obs_clock')})."
            )
            continue

        obs["pred_temp"] = prev_entry.get("pred_temp")
        obs["pred_precip"] = prev_entry.get("pred_precip", 0.0)
        obs["pred_wind"] = prev_entry.get("pred_wind")
        obs["pred_wind_dir"] = prev_entry.get("pred_wind_dir", "-")
        live_map[loc] = obs
        updated.append(loc)
        print(
            f"{loc}: {obs.get('obs_date', '')} {obs.get('obs_clock', '')} "
            f"{obs.get('temp')}°C yağış={obs.get('precip')} mm"
        )

        loc_block = data.get("locations", {}).get(loc, {})
        stats = loc_block.get("precip_stats")
        if stats and obs.get("precip") is not None:
            _refresh_precip_stats(stats, now, obs.get("precip"))
            archive = loc_block.get("precip_archive")
            if isinstance(archive, dict):
                _refresh_precip_archive_today(
                    archive, now, stats.get("today_mm"), month_mm=stats.get("month_mm")
                )

    data["live_mgm"] = live_map
    refresh_payload_alerts(data, now)
    data["mgm_fetch"] = {
        "attempted_at": now.isoformat(),
        "updated": updated,
        "failed": failed,
        "unchanged": unchanged,
        "ok_count": len(updated) + len(unchanged),
    }

    if updated:
        data["updated_at"] = now.strftime("%d.%m.%Y %H:%M")
        data["updated_iso"] = now.isoformat()
        data["mgm_updated_at"] = now.strftime("%d.%m.%Y %H:%M")
        data["mgm_updated_iso"] = now.isoformat()
    elif not failed:
        # MGM ayakta ama yeni rasat yok; mevcut ölçümleri koru, deneme zamanını yaz.
        data["mgm_checked_at"] = now.strftime("%d.%m.%Y %H:%M")
        data["mgm_checked_iso"] = now.isoformat()
    else:
        data["mgm_checked_at"] = now.strftime("%d.%m.%Y %H:%M")
        data["mgm_checked_iso"] = now.isoformat()
        print("MGM geçici olarak yanıt vermedi; iyi veri üzerine yazılmadı.")

    atomic_write_json(WEB_DATA_FILE, data)

    if live_map:
        try:
            check_and_send_live_rain_alert(live_map, now)
        except Exception as exc:
            print(f"Canlı yağış bildirimi gönderilemedi: {exc}")

    print(
        f"MGM özet: güncellenen={updated or '-'} "
        f"değişmeyen={unchanged or '-'} başarısız={failed or '-'}"
    )

    if not updated and failed and len(failed) == len(STATIONS):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(run_fast_mgm())
