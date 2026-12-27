"""Time-aware station alerts from hourly forecast rows and live MGM observations."""

from datetime import datetime, timedelta

PRECIP_WET_MM = 0.1
LIVE_OBS_MAX_AGE = timedelta(minutes=45)
FOG_STATIONS = ("Bolvadin", "Emirdağ", "Bayat")

LIVE_RAIN_HADISE = {"HY", "HHY", "Y", "KY", "SY", "HSY", "GSY"}
LIVE_SNOW_HADISE = {"K", "HK"}
LIVE_MIX_HADISE = {"YKY", "KKY"}

WIND_NAME_BY_SHORT = {
    "K": "Kuzey (Yıldız)",
    "KD": "Kuzeydoğu (Poyraz)",
    "D": "Doğu (Gündoğusu)",
    "GD": "Güneydoğu (Keşişleme)",
    "G": "Güney (Kıble)",
    "GB": "Güneybatı (Lodos)",
    "B": "Batı (Günbatısı)",
    "KB": "Kuzeybatı (Karayel)",
}


def _finite(value):
    try:
        if value is None:
            return None
        num = float(value)
        if num != num:
            return None
        return num
    except (TypeError, ValueError):
        return None


def _now_naive(now):
    if now is None:
        return datetime.now().replace(minute=0, second=0, microsecond=0)
    if getattr(now, "tzinfo", None) is not None:
        now = now.replace(tzinfo=None)
    return now.replace(minute=0, second=0, microsecond=0)


def resolve_hour_datetime(hour, now):
    """Turn an hourly entry with only time + dd.mm into a naive datetime."""
    now_naive = now.replace(tzinfo=None) if getattr(now, "tzinfo", None) else now
    time_txt = str((hour or {}).get("time") or "00:00")
    day_txt = str((hour or {}).get("day") or "")
    try:
        hh, mi = [int(part) for part in time_txt.split(":")[:2]]
    except (TypeError, ValueError):
        hh, mi = 0, 0
    try:
        dd, mm = [int(part) for part in day_txt.split(".")[:2]]
    except (TypeError, ValueError):
        return now_naive.replace(hour=hh, minute=mi, second=0, microsecond=0)

    year = now_naive.year
    if mm == 12 and now_naive.month == 1:
        year -= 1
    elif mm == 1 and now_naive.month == 12:
        year += 1
    try:
        return datetime(year, mm, dd, hh, mi)
    except ValueError:
        return now_naive.replace(hour=hh, minute=mi, second=0, microsecond=0)


def remaining_hourly_entries(hours, now):
    """Drop forecast hours that are already in the past relative to now."""
    cutoff = _now_naive(now)
    remaining = []
    for hour in hours or []:
        stamp = resolve_hour_datetime(hour, now if now is not None else cutoff)
        if stamp >= cutoff:
            remaining.append(hour)
    return remaining


def live_obs_is_fresh(live_obs, now=None):
    if not live_obs:
        return False
    hadise = str(live_obs.get("hadise") or "").strip()
    if not hadise:
        return False
    iso = live_obs.get("obs_iso")
    if not iso or now is None:
        return True
    try:
        obs_dt = datetime.fromisoformat(str(iso))
    except ValueError:
        return True
    now_dt = now
    if obs_dt.tzinfo is None and getattr(now_dt, "tzinfo", None) is not None:
        obs_dt = now_dt.tzinfo.localize(obs_dt) if hasattr(now_dt.tzinfo, "localize") else obs_dt.replace(tzinfo=now_dt.tzinfo)
    elif obs_dt.tzinfo is not None and getattr(now_dt, "tzinfo", None) is None:
        now_dt = obs_dt.tzinfo.localize(now_dt) if hasattr(obs_dt.tzinfo, "localize") else now_dt.replace(tzinfo=obs_dt.tzinfo)
    age = now_dt - obs_dt
    return timedelta(minutes=-5) <= age <= LIVE_OBS_MAX_AGE


def live_precip_kind(live_obs):
    code = str((live_obs or {}).get("hadise") or "").strip().upper()
    if code in LIVE_SNOW_HADISE:
        return "SNOW"
    if code in LIVE_MIX_HADISE:
        return "MIX"
    if code in LIVE_RAIN_HADISE:
        return "RAIN"
    return None


def hour_precip_kind(hour):
    if not hour:
        return None
    precip = _finite(hour.get("precip")) or 0.0
    phase = str(hour.get("phase") or "").strip().upper()
    if phase in ("SNOW", "MIX", "RAIN"):
        return phase
    if precip >= PRECIP_WET_MM:
        snow = _finite(hour.get("snow")) or 0.0
        if snow >= 0.05:
            return "SNOW"
        return "RAIN"
    return None


def hour_is_wet(hour):
    return hour_precip_kind(hour) is not None


def _format_mm(value):
    num = _finite(value) or 0.0
    return round(num, 1)


def _wind_labels(hour):
    short = str((hour or {}).get("wind_dir") or "-").strip().upper() or "-"
    name = (hour or {}).get("wind_dir_name") or WIND_NAME_BY_SHORT.get(short) or short
    return name, short


def _ongoing_alert(kind, end_hour):
    if kind == "SNOW":
        title, icon, level, noun = "Kar Yağışı Sürüyor", "❄️", "snow", "Kar"
    elif kind == "MIX":
        title, icon, level, noun = "Karla Karışık Yağış Sürüyor", "🌨", "snow", "Sulu kar"
    else:
        title, icon, level, noun = "Yağış Sürüyor", "🌧", "rain", "Yağmur"
    if end_hour and end_hour.get("time"):
        detail = f"{noun} devam ediyor; {end_hour['time']} civarında kesilmesi bekleniyor."
    else:
        detail = f"{noun} devam ediyor."
    return {"level": level, "icon": icon, "title": title, "detail": detail}


def _forecast_possible_alert(hours):
    wet = [hour for hour in (hours or [])[:6] if hour_is_wet(hour)]
    if not wet:
        return None
    kind = hour_precip_kind(wet[0]) or "RAIN"
    max_precip = max((_finite(hour.get("precip")) or 0.0) for hour in wet)
    light = max_precip < 1.0
    if kind == "SNOW":
        noun = "hafif kar" if light else "kar"
        return {
            "level": "snow",
            "icon": "❄️",
            "title": "Kar Beklentisi",
            "detail": f"Canlı gözlem yağış göstermiyor; modeller önümüzdeki saatlerde {noun} bekliyor.",
        }
    if kind == "MIX":
        noun = "hafif sulu kar" if light else "sulu kar"
        return {
            "level": "snow",
            "icon": "🌨",
            "title": "Sulu Kar Beklentisi",
            "detail": f"Canlı gözlem yağış göstermiyor; modeller önümüzdeki saatlerde {noun} bekliyor.",
        }
    noun = "hafif yağmur" if light else "yağmur"
    return {
        "level": "rain",
        "icon": "🌧",
        "title": "Yağış Beklentisi",
        "detail": f"Canlı gözlem yağış göstermiyor; modeller önümüzdeki saatlerde {noun} bekliyor.",
    }


def _upcoming_alert(hour):
    kind = hour_precip_kind(hour) or "RAIN"
    h_str = hour.get("time") or ""
    amt = _format_mm(hour.get("precip"))
    if kind == "SNOW":
        return {
            "level": "snow",
            "icon": "❄️",
            "title": "Kar Yağışı Yaklaşıyor",
            "detail": f"{h_str} itibarıyla kar bekleniyor (~{amt} mm/sa).",
        }
    if kind == "MIX":
        return {
            "level": "snow",
            "icon": "🌨",
            "title": "Karla Karışık Yağmur",
            "detail": f"{h_str} itibarıyla sulu kar/yağmur geçişi (~{amt} mm/sa).",
        }
    return {
        "level": "rain",
        "icon": "🌧",
        "title": "Yağış Başlamak Üzere",
        "detail": f"{h_str} itibarıyla yağmur bekleniyor (~{amt} mm/sa).",
    }


def precip_end_hour(hours, currently_wet):
    if not hours or not currently_wet:
        return None
    start = 0
    if not hour_is_wet(hours[0]):
        while start < len(hours) and not hour_is_wet(hours[start]):
            start += 1
        if start >= len(hours):
            return None
    for hour in hours[start:]:
        if not hour_is_wet(hour):
            return hour
    return None


def build_precip_alert(hours, live_obs, now=None):
    remaining = list(hours or [])
    live_fresh = live_obs_is_fresh(live_obs, now)
    live_kind = live_precip_kind(live_obs) if live_fresh else None
    current_kind = hour_precip_kind(remaining[0]) if remaining else None

    if live_fresh:
        if live_kind:
            return _ongoing_alert(live_kind, precip_end_hour(remaining, True))
        return _forecast_possible_alert(remaining)

    if current_kind:
        return _ongoing_alert(current_kind, precip_end_hour(remaining, True))

    for hour in remaining[:3]:
        if hour_is_wet(hour):
            return _upcoming_alert(hour)
    return None


def build_station_alerts_from_hours(loc, hours, live_obs, now):
    remaining = remaining_hourly_entries(hours, now)
    alerts = []
    future_24h = remaining[:24]
    if not future_24h:
        precip_alert = build_precip_alert([], live_obs, now)
        if precip_alert:
            alerts.append(precip_alert)
        return alerts

    precip_alert = build_precip_alert(future_24h, live_obs, now)
    if precip_alert:
        alerts.append(precip_alert)

    temps = [_finite(h.get("temp")) for h in future_24h]
    temps = [t for t in temps if t is not None]
    if temps:
        min_24h = round(min(temps), 1)
        min_row = min(future_24h, key=lambda h: _finite(h.get("temp")) if _finite(h.get("temp")) is not None else 99.0)
        min_time_str = min_row.get("time") or ""
        live_temp = _finite((live_obs or {}).get("temp"))
        if live_temp is not None:
            min_24h = min(min_24h, round(live_temp, 1))

        if min_24h <= -4.0:
            alerts.append({
                "level": "frost",
                "icon": "🥶",
                "title": f"Kuvvetli Don & Buzlanma ({min_24h}°C)",
                "detail": f"En düşük {min_time_str} civarında {min_24h}°C; yollarda gizli buzlanmaya dikkat.",
            })
        elif min_24h <= -1.0:
            alerts.append({
                "level": "frost",
                "icon": "❄️",
                "title": f"Gece Don & Ayaz Riski ({min_24h}°C)",
                "detail": f"{min_time_str} civarında sıcaklık {min_24h}°C'ye inerek kırağı/buzlanma yapacak.",
            })
    else:
        min_24h = None

    winds = [(_finite(h.get("wind")), h) for h in future_24h]
    winds = [(w, h) for w, h in winds if w is not None]
    if winds:
        max_w_24h = round(max(w for w, _ in winds))
        if max_w_24h >= 30:
            w_row = max(winds, key=lambda item: item[0])[1]
            w_name, w_short = _wind_labels(w_row)
            w_time = w_row.get("time") or ""
            alerts.append({
                "level": "wind",
                "icon": "💨",
                "title": f"Kuvvetli Rüzgar ({w_short} {max_w_24h} km/s)",
                "detail": f"{w_time} civarında {w_name} yönünden sert hamleler bekleniyor.",
            })

    next_12 = future_24h[:12]
    wind_vals = [_finite(h.get("wind")) for h in next_12]
    wind_vals = [w for w in wind_vals if w is not None]
    precip_vals = [_finite(h.get("precip")) or 0.0 for h in next_12]
    if (
        min_24h is not None
        and wind_vals
        and min_24h <= -1.0
        and (sum(wind_vals) / len(wind_vals)) <= 8.5
        and sum(precip_vals) < 0.2
        and loc in FOG_STATIONS
    ):
        alerts.append({
            "level": "fog",
            "icon": "🌫",
            "title": "Sabah Pus, Sis & Yoğun Kırağı",
            "detail": "Zayıf rüzgar ve açık gökyüzü nedeniyle görüş mesafesinde azalma olabilir.",
        })

    return alerts


def refresh_payload_alerts(payload, now):
    if not isinstance(payload, dict):
        return payload
    live_map = payload.get("live_mgm") or {}
    locations = payload.get("locations") or {}
    for loc, loc_block in locations.items():
        if not isinstance(loc_block, dict):
            continue
        loc_block["alerts"] = build_station_alerts_from_hours(
            loc,
            loc_block.get("hourly_48h") or [],
            live_map.get(loc),
            now,
        )
    return payload
