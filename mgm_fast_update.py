import os
import json
from datetime import datetime
import pytz
from daily_rain_logger import (
    update_daily_mgm_checkpoint,
    fetch_station_instant_obs,
    MGM_PEAK_FILE
)

WEB_DATA_FILE = "docs/weather_data.json"

def run_fast_mgm():
    if not os.path.exists(WEB_DATA_FILE):
        return

    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz)
    today_str = now.strftime("%Y-%m-%d")

    update_daily_mgm_checkpoint()

    with open(WEB_DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    peaks = {}
    if os.path.exists(MGM_PEAK_FILE):
        try:
            with open(MGM_PEAK_FILE, "r", encoding="utf-8") as f:
                peaks = json.load(f)
        except Exception:
            peaks = {}

    live_map = data.get("live_mgm", {})
    stations = ("Emirdağ", "Bolvadin", "Bayat", "Kemerkaya")

    for loc in stations:
        obs = fetch_station_instant_obs(loc)
        if not obs:
            continue

        prev_entry = live_map.get(loc, {})
        obs["pred_temp"] = prev_entry.get("pred_temp")
        obs["pred_precip"] = prev_entry.get("pred_precip", 0.0)
        obs["pred_wind"] = prev_entry.get("pred_wind")
        obs["pred_wind_dir"] = prev_entry.get("pred_wind_dir", "-")
        live_map[loc] = obs

        # İstasyonun bugünkü yağış bilançosunu da anlık güncelle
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
    data["updated_at"] = now.strftime("%d.%m.%Y %H:%M")
    data["updated_iso"] = now.isoformat()

    with open(WEB_DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    run_fast_mgm()