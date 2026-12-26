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

WEB_DATA_FILE = "docs/weather_data.json"
STATIONS = ("Emirdağ", "Bolvadin", "Bayat", "Kemerkaya")


def _obs_is_older(new_obs, prev_obs):
    new_iso = (new_obs or {}).get("obs_iso") or ""
    prev_iso = (prev_obs or {}).get("obs_iso") or ""
    return bool(new_iso and prev_iso and new_iso < prev_iso)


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

    with open(WEB_DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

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
            new_today_mm = round(float(obs["precip"]), 1)
            old_today_mm = round(float(stats.get("today_mm", 0.0)), 1)
            diff_mm = round(new_today_mm - old_today_mm, 1)

            if diff_mm > 0:
                stats["today_mm"] = new_today_mm
                stats["week_mm"] = round(float(stats.get("week_mm", 0.0)) + diff_mm, 1)
                stats["month_mm"] = round(float(stats.get("month_mm", 0.0)) + diff_mm, 1)
                if stats.get("last_7_days"):
                    stats["last_7_days"][-1]["mm"] = new_today_mm

    data["live_mgm"] = live_map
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

    with open(WEB_DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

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
