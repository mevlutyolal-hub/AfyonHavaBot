import math
import pandas as pd
import numpy as np
from datetime import datetime
import pytz

MODEL_WEIGHTS = {
    "ecmwf_ifs025": 0.30,
    "ecmwf_aifs025": 0.25,
    "icon_seamless": 0.20,
    "meteofrance_arpege_europe": 0.15,
    "gfs_seamless": 0.10
}

TR_DAYS = {
    "Mon": "Pzt", "Tue": "Sal", "Wed": "Çar",
    "Thu": "Per", "Fri": "Cum", "Sat": "Cmt", "Sun": "Paz"
}

STATION_PROFILES = {
    "Emirdağ": {
        "elev": 980,
        "terrain": "Emirdağ ovası ve ilçe merkezi (980 m)",
        "fog_note": "ova tabanında hafif pus ve kırağı"
    },
    "Bolvadin": {
        "elev": 1015,
        "terrain": "Akarçay/Bolvadin kapalı havza tabanı (1015 m)",
        "fog_note": "Akarçay sulak alanı kaynaklı yoğun sis, pus ve kırağı"
    },
    "Bayat": {
        "elev": 1060,
        "terrain": "Kuzey geçidi ve Köroğlu Beli eteği (1060 m)",
        "fog_note": "geçit hattında soğuk hava drenajı, pus ve gizli buzlanma"
    },
    "Kemerkaya": {
        "elev": 1150,
        "terrain": "Emirdağları güneybatı yamaç kuşağı (1150 m)",
        "fog_note": "yamaç drenajı ve sabah saatlerinde kırağı"
    },
    "Avdan (Kemerkaya)": {
        "elev": 1350,
        "terrain": "Emirdağları yüksek yayla platosu (1350 m)",
        "fog_note": "yüksek yaylada bulut tabanı teması (orografik sis) ve kırağı"
    }
}

def translate_date_short(date_str):
    for en, tr in TR_DAYS.items():
        date_str = date_str.replace(en, tr)
    return date_str

def deg_to_turkish_wind(deg):
    try:
        deg = float(deg) % 360
    except (TypeError, ValueError):
        return "Bilinmiyor", "-"
    if 337.5 <= deg or deg < 22.5:
        return "Kuzey (Yıldız)", "K"
    elif 22.5 <= deg < 67.5:
        return "Kuzeydoğu (Poyraz)", "KD"
    elif 67.5 <= deg < 112.5:
        return "Doğu (Gündoğusu)", "D"
    elif 112.5 <= deg < 157.5:
        return "Güneydoğu (Keşişleme)", "GD"
    elif 157.5 <= deg < 202.5:
        return "Güney (Kıble)", "G"
    elif 202.5 <= deg < 247.5:
        return "Güneybatı (Lodos)", "GB"
    elif 247.5 <= deg < 292.5:
        return "Batı (Günbatısı)", "B"
    else:
        return "Kuzeybatı (Karayel)", "KB"

def is_northerly(deg):
    d = deg % 360
    return d >= 295 or d <= 65

def is_southerly(deg):
    d = deg % 360
    return 135 <= d <= 245

def get_weather_icon(precip, snow, temp, is_mixed=False):
    if is_mixed:
        return "🌨"
    if snow >= 0.2 and precip <= snow * 1.5:
        return "❄️"
    elif snow >= 0.2 and precip > snow * 1.5:
        return "🌨"
    elif precip >= 0.5:
        return "🌧"
    elif precip >= 0.1:
        return "🌦"
    elif temp <= 2:
        return "🥶"
    else:
        return "⛅"

def weighted_combine(df, prefix, fill_zero=False):
    n = len(df)
    total_val = np.zeros(n, dtype=np.float64)
    total_weight = np.zeros(n, dtype=np.float64)
    for model, w in MODEL_WEIGHTS.items():
        col = f"{prefix}_{model}"
        if col in df.columns:
            arr = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=np.float64)
            if fill_zero:
                arr = np.nan_to_num(arr, nan=0.0)
            valid = ~np.isnan(arr)
            total_val[valid] += arr[valid] * w
            total_weight[valid] += w
    with np.errstate(divide="ignore", invalid="ignore"):
        result = np.where(total_weight > 0, total_val / total_weight, 0.0)
    return pd.Series(result, index=df.index)

def weighted_combine_wind_dir(df):
    n = len(df)
    u_sum = np.zeros(n, dtype=np.float64)
    v_sum = np.zeros(n, dtype=np.float64)
    for model, w in MODEL_WEIGHTS.items():
        col = f"wind_direction_10m_{model}"
        if col in df.columns:
            deg = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=np.float64)
            valid = ~np.isnan(deg)
            rad = np.deg2rad(deg[valid])
            u_sum[valid] += np.sin(rad) * w
            v_sum[valid] += np.cos(rad) * w
    mean_deg = (np.rad2deg(np.arctan2(u_sum, v_sum)) + 360.0) % 360.0
    return pd.Series(mean_deg, index=df.index)

def circular_mean_deg(values):
    """Average wind directions on the circle so 350° and 10° yield ~0°, not 180°."""
    arr = pd.to_numeric(pd.Series(values), errors="coerce").to_numpy(dtype=np.float64)
    arr = arr[~np.isnan(arr)]
    if arr.size == 0:
        return float("nan")
    rad = np.deg2rad(arr)
    mean_deg = (np.rad2deg(np.arctan2(np.sin(rad).mean(), np.cos(rad).mean())) + 360.0) % 360.0
    return float(mean_deg)

def optional_weighted(df, prefix, fill_zero=False):
    has_any = False
    for model in MODEL_WEIGHTS.keys():
        col = f"{prefix}_{model}"
        if col in df.columns and pd.to_numeric(df[col], errors="coerce").notna().any():
            has_any = True
            break
    if not has_any:
        return pd.Series(np.nan, index=df.index, dtype=np.float64)
    return weighted_combine(df, prefix, fill_zero=fill_zero)

ELEVATION_BANDS = [
    ("Emirdağ", "Emirdağ", 980),
    ("Bolvadin", "Bolvadin", 1015),
    ("Bayat", "Bayat", 1060),
    ("Kemerkaya", "Kemerkaya", 1150),
    ("Avdan (Kemerkaya)", "Avdan", 1350),
]

MODEL_SHORT_NAMES = {
    "ecmwf_ifs025": "IFS",
    "ecmwf_aifs025": "AIFS",
    "icon_seamless": "ICON",
    "meteofrance_arpege_europe": "ARPEGE",
    "gfs_seamless": "GFS",
}

MODEL_DISPLAY_NAMES = {
    "ecmwf_ifs025": "ECMWF IFS",
    "ecmwf_aifs025": "ECMWF AIFS",
    "icon_seamless": "ICON",
    "meteofrance_arpege_europe": "ARPEGE",
    "gfs_seamless": "GFS",
}

TR_MONTHS_SHORT = {
    1: "Oca", 2: "Şub", 3: "Mar", 4: "Nis", 5: "May", 6: "Haz",
    7: "Tem", 8: "Ağu", 9: "Eyl", 10: "Eki", 11: "Kas", 12: "Ara",
}


def _finite_number(value, default=None):
    try:
        if value is None:
            return default
        num = float(value)
        if math.isnan(num) or math.isinf(num):
            return default
        return num
    except (TypeError, ValueError):
        return default


def _sat_vapor_hpa(temp_c):
    return 6.105 * math.exp((17.27 * temp_c) / (237.7 + temp_c))


def _heat_index_c(temp_c, humidity):
    """NOAA heat index converted to Celsius."""
    t_f = temp_c * 9.0 / 5.0 + 32.0
    rh = max(0.0, min(100.0, humidity))
    hi = (
        -42.379
        + 2.04901523 * t_f
        + 10.14333127 * rh
        - 0.22475541 * t_f * rh
        - 0.00683783 * t_f * t_f
        - 0.05481717 * rh * rh
        + 0.00122874 * t_f * t_f * rh
        + 0.00085282 * t_f * rh * rh
        - 0.00000199 * t_f * t_f * rh * rh
    )
    if rh < 13.0 and 80.0 <= t_f <= 112.0:
        hi -= ((13.0 - rh) / 4.0) * math.sqrt((17.0 - abs(t_f - 95.0)) / 17.0)
    elif rh > 85.0 and 80.0 <= t_f <= 87.0:
        hi += ((rh - 85.0) / 10.0) * ((87.0 - t_f) / 5.0)
    return (hi - 32.0) * 5.0 / 9.0


def feels_like_temperature(temp_c, humidity=None, wind_kmh=None, dew_point=None):
    """Apparent temperature: wind chill in cold wind, heat index/Steadman when warm."""
    temp = _finite_number(temp_c)
    if temp is None:
        return None
    wind = _finite_number(wind_kmh, 0.0) or 0.0
    rh = _finite_number(humidity)
    dew = _finite_number(dew_point)

    if temp <= 10.0 and wind > 4.8:
        wind_chill = (
            13.12
            + 0.6215 * temp
            - 11.37 * (wind ** 0.16)
            + 0.3965 * temp * (wind ** 0.16)
        )
        return round(wind_chill, 1)

    if temp >= 20.0:
        if rh is None and dew is not None:
            rh = 100.0 * (_sat_vapor_hpa(dew) / max(_sat_vapor_hpa(temp), 0.01))
            rh = max(0.0, min(100.0, rh))
        if rh is not None:
            if temp >= 27.0:
                return round(_heat_index_c(temp, rh), 1)
            vapor = (rh / 100.0) * _sat_vapor_hpa(temp)
            wind_ms = wind / 3.6
            steadman = temp + 0.33 * vapor - 0.70 * wind_ms - 4.00
            return round(steadman, 1)

    return round(temp, 1)


def _frost_level(min_temp):
    if min_temp is None:
        return "yok"
    if min_temp <= -4.0:
        return "kuvvetli"
    if min_temp <= -2.0:
        return "orta"
    if min_temp <= 0.0:
        return "hafif"
    return "yok"


def _frost_guidance(level, min_temp):
    if level == "kuvvetli":
        return f"Kuvvetli zirai don bekleniyor ({min_temp}°C); açık alandaki ürünleri ve sulama hatlarını koruyun."
    if level == "orta":
        return f"Orta şiddette don riski var ({min_temp}°C); hassas bitkileri örtün ve sabah sulamasını erteleyin."
    if level == "hafif":
        return f"Hafif don/kırağı riski var ({min_temp}°C); fide ve çiçekli ürünleri gece örtmek yeterli olabilir."
    return "Önümüzdeki 48 saatte zirai don beklenmiyor; tarla işleri için sıcaklık uygun görünüyor."


def _hour_is_spray_ok(row):
    precip = _finite_number(row.get("precip") if hasattr(row, "get") else row["precip"], 0.0) or 0.0
    wind = _finite_number(row.get("wind") if hasattr(row, "get") else row["wind"], 0.0) or 0.0
    temp = _finite_number(row.get("temp") if hasattr(row, "get") else row["temp"])
    gust = None
    humidity = None
    try:
        gust = _finite_number(row["gust"]) if "gust" in row.index else None
    except Exception:
        gust = _finite_number(row.get("gust") if hasattr(row, "get") else None)
    try:
        humidity = _finite_number(row["humidity"]) if "humidity" in row.index else None
    except Exception:
        humidity = _finite_number(row.get("humidity") if hasattr(row, "get") else None)

    if temp is None:
        return False, "sıcaklık verisi yok"
    if precip >= 0.1:
        return False, "yağış"
    if wind > 15.0:
        return False, "rüzgâr"
    if gust is not None and gust > 25.0:
        return False, "rüzgâr"
    if temp < 5.0:
        return False, "soğuk"
    if temp > 30.0:
        return False, "sıcak"
    if humidity is not None and (humidity < 35.0 or humidity > 85.0):
        return False, "nem"
    return True, None


def _merge_hour_windows(hours):
    if not hours:
        return []
    windows = []
    start = hours[0]
    prev = hours[0]
    for current in hours[1:]:
        if (current - prev).total_seconds() <= 3600:
            prev = current
            continue
        windows.append((start, prev))
        start = current
        prev = current
    windows.append((start, prev))
    return windows


def compute_agri_outdoor(hourly_df, now=None):
    """Build frost-risk and spraying/outdoor windows from existing hourly fields."""
    empty = {
        "frost": {
            "level": "yok",
            "min_temp": None,
            "time_window": None,
            "guidance": "Zirai don değerlendirmesi için yeterli saatlik veri yok.",
        },
        "spray": {
            "suitable": False,
            "windows": [],
            "reason": "İlaçlama penceresi için yeterli saatlik veri yok.",
        },
    }
    if hourly_df is None or getattr(hourly_df, "empty", True) or "time" not in hourly_df.columns:
        return empty

    work = hourly_df.copy()
    if now is not None:
        now_naive = now.replace(tzinfo=None, minute=0, second=0, microsecond=0)
        future = work[work["time"] >= now_naive]
        if not future.empty:
            work = future

    next_48 = work.iloc[:48]
    next_24 = work.iloc[:24]
    if next_48.empty:
        return empty

    temps = pd.to_numeric(next_48["temp"], errors="coerce")
    if temps.dropna().empty:
        return empty
    min_idx = temps.idxmin()
    min_temp = round(float(temps.loc[min_idx]), 1)
    min_time = next_48.loc[min_idx, "time"]
    frost_hours = next_48.loc[temps <= 0.0, "time"].tolist()
    if frost_hours:
        window_start = frost_hours[0]
        window_end = frost_hours[-1]
        if window_start == window_end:
            time_window = window_start.strftime("%d.%m %H:%M")
        else:
            time_window = f"{window_start.strftime('%d.%m %H:%M')}–{window_end.strftime('%H:%M')}"
    else:
        time_window = min_time.strftime("%d.%m %H:%M")

    level = _frost_level(min_temp)
    frost = {
        "level": level,
        "min_temp": min_temp,
        "time_window": time_window,
        "guidance": _frost_guidance(level, min_temp),
    }

    suitable_times = []
    fail_counts = {"yağış": 0, "rüzgâr": 0, "soğuk": 0, "sıcak": 0, "nem": 0}
    daytime_count = 0
    for _, row in next_24.iterrows():
        hour = int(row["time"].hour)
        if hour < 6 or hour > 20:
            continue
        daytime_count += 1
        ok, reason = _hour_is_spray_ok(row)
        if ok:
            suitable_times.append(row["time"])
        elif reason in fail_counts:
            fail_counts[reason] += 1

    windows = []
    for start, end in _merge_hour_windows(suitable_times):
        label = start.strftime("%H:%M") if start == end else f"{start.strftime('%H:%M')}–{end.strftime('%H:%M')}"
        windows.append({
            "start": start.strftime("%H:%M"),
            "end": end.strftime("%H:%M"),
            "label": label,
            "hours": int((end - start).total_seconds() // 3600) + 1,
        })
    windows.sort(key=lambda item: item["hours"], reverse=True)
    windows = windows[:3]

    if windows:
        spray = {
            "suitable": True,
            "windows": windows,
            "reason": "Gündüz saatlerinde yağışsız, rüzgârı sakin ve sıcaklığı uygun pencereler var.",
        }
    else:
        if daytime_count == 0:
            reason = "Önümüzdeki 24 saatte 06:00–20:00 arası gündüz penceresi kalmadı."
        else:
            dominant = max(fail_counts, key=fail_counts.get)
            if fail_counts[dominant] <= 0:
                reason = "Bugün ilaçlama/açık hava için uygun saat bulunamadı."
            elif dominant == "yağış":
                reason = "Bugün ilaçlama uygun değil: gündüz saatlerinde yağış bekleniyor."
            elif dominant == "rüzgâr":
                reason = "Bugün ilaçlama uygun değil: rüzgâr veya hamleler sınırın üzerinde."
            elif dominant == "soğuk":
                reason = "Bugün ilaçlama uygun değil: hava ilaçlama için fazla soğuk."
            elif dominant == "sıcak":
                reason = "Bugün ilaçlama uygun değil: hava ilaçlama için fazla sıcak."
            else:
                reason = "Bugün ilaçlama uygun değil: bağıl nem uygun aralığın dışında."
        spray = {"suitable": False, "windows": [], "reason": reason}

    return {"frost": frost, "spray": spray}


def _rainy_hour_spread(times, precip_values):
    rainy = []
    for ts, precip in zip(times, precip_values):
        val = _finite_number(precip, 0.0) or 0.0
        if val >= 0.1:
            rainy.append(ts)
    if not rainy:
        return None
    start = rainy[0].strftime("%H:%M")
    end = rainy[-1].strftime("%H:%M")
    return start if start == end else f"{start}–{end}"


def build_model_breakdown(raw_df, max_days=5):
    """Export per-model daily t_min/t_max/precip for the next forecast days."""
    if raw_df is None or getattr(raw_df, "empty", True) or "time" not in raw_df.columns:
        return []

    work = raw_df.copy()
    work["day_label"] = work["time"].dt.strftime("%d.%m (%a)").apply(translate_date_short)
    breakdown = []
    for day_lbl, grp in work.groupby("day_label", sort=False):
        if len(breakdown) >= max_days:
            break
        models = {}
        precip_vals = []
        tmax_vals = []
        tmin_vals = []
        for model in MODEL_WEIGHTS.keys():
            tcol = f"temperature_2m_{model}"
            pcol = f"precipitation_{model}"
            t_min = t_max = precip_mm = None
            rainy_hours = None
            if tcol in grp.columns:
                tvals = pd.to_numeric(grp[tcol], errors="coerce")
                if tvals.notna().any():
                    t_min = round(float(tvals.min()), 1)
                    t_max = round(float(tvals.max()), 1)
                    tmin_vals.append(t_min)
                    tmax_vals.append(t_max)
            if pcol in grp.columns:
                pvals = pd.to_numeric(grp[pcol], errors="coerce")
                if pvals.notna().any():
                    precip_mm = round(float(pvals.fillna(0.0).sum()), 1)
                    precip_vals.append(precip_mm)
                    if precip_mm > 0:
                        rainy_hours = _rainy_hour_spread(grp["time"].tolist(), pvals.fillna(0.0).tolist())
            models[model] = {
                "name": MODEL_DISPLAY_NAMES.get(model, model),
                "short": MODEL_SHORT_NAMES.get(model, model),
                "t_min": t_min,
                "t_max": t_max,
                "precip_mm": precip_mm,
                "rainy_hours": rainy_hours,
            }

        spread = {}
        if precip_vals:
            spread["precip_min"] = round(min(precip_vals), 1)
            spread["precip_max"] = round(max(precip_vals), 1)
            spread["precip_spread"] = round(max(precip_vals) - min(precip_vals), 1)
        if tmax_vals:
            spread["t_max_min"] = round(min(tmax_vals), 1)
            spread["t_max_max"] = round(max(tmax_vals), 1)
        if tmin_vals:
            spread["t_min_min"] = round(min(tmin_vals), 1)
            spread["t_min_max"] = round(max(tmin_vals), 1)

        iso_date = None
        if not grp.empty:
            iso_date = grp["time"].iloc[0].strftime("%Y-%m-%d")
        breakdown.append({
            "date": day_lbl,
            "iso_date": iso_date,
            "models": models,
            "spread": spread,
        })
    return breakdown

def classify_hourly_phase(row):
    p = float(row["precip"])
    s = float(row["snow"])
    r = float(row["rain"])
    t = float(row["temp"])
    if p < 0.1 and s < 0.05:
        return "NONE"
    if s >= 0.05 and r >= 0.15:
        return "MIX"
    if s >= 0.05 and 0.8 <= t <= 2.8:
        return "MIX"
    if s >= 0.05 and t < 0.8:
        return "SNOW"
    return "RAIN"

def build_card_phase_lines(group):
    phases = []
    for _, row in group.iterrows():
        ph = classify_hourly_phase(row)
        if ph == "NONE":
            continue
        h_str = row["time"].strftime("%H:%M")
        p_val = float(row["precip"])
        s_val = float(row["snow"])
        if phases and phases[-1]["phase"] == ph:
            phases[-1]["end_h"] = h_str
            phases[-1]["precip"] += p_val
            phases[-1]["snow"] += s_val
        else:
            phases.append({
                "phase": ph,
                "start_h": h_str,
                "end_h": h_str,
                "precip": p_val,
                "snow": s_val
            })
    if not phases:
        return ["Yağışsız"], "DRY"
    unique_phases = {p["phase"] for p in phases}
    card_type = "MIX" if (len(unique_phases) > 1 or len(phases) > 1) else phases[0]["phase"]
    lines = []
    for item in phases[:3]:
        win = item["start_h"] if item["start_h"] == item["end_h"] else f"{item['start_h']}-{item['end_h']}"
        if item["phase"] == "SNOW":
            amt = f"{round(item['snow'], 1)}cm" if item["snow"] >= 0.1 else f"{round(item['precip'], 1)}mm"
            lines.append(f"Kar {amt} ({win})")
        elif item["phase"] == "MIX":
            lines.append(f"KKY {round(item['precip'], 1)}mm ({win})")
        else:
            lines.append(f"Yağmur {round(item['precip'], 1)}mm ({win})")
    return lines, card_type

def analyze_location(df):
    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz)
    today_date = now.date()
    now_naive = now.replace(tzinfo=None, minute=0, second=0, microsecond=0)

    df = df[df["time"].dt.date >= today_date].reset_index(drop=True)

    res = pd.DataFrame()
    res["time"] = df["time"]
    res["temp"] = weighted_combine(df, "temperature_2m", fill_zero=False)
    res["precip"] = weighted_combine(df, "precipitation", fill_zero=True)
    res["rain"] = weighted_combine(df, "rain", fill_zero=True)
    res["snow"] = weighted_combine(df, "snowfall", fill_zero=True)
    res["wind"] = weighted_combine(df, "wind_speed_10m", fill_zero=True)
    res["wind_dir"] = weighted_combine_wind_dir(df)
    res["pressure"] = weighted_combine(df, "surface_pressure", fill_zero=False)
    res["pressure_msl"] = weighted_combine(df, "pressure_msl", fill_zero=False)
    res["freezing_level"] = weighted_combine(df, "freezing_level_height", fill_zero=False)

    res["humidity"] = optional_weighted(df, "relative_humidity_2m", fill_zero=False)
    res["dew_point"] = optional_weighted(df, "dew_point_2m", fill_zero=False)
    res["gust"] = optional_weighted(df, "wind_gusts_10m", fill_zero=False)
    res["feels_like"] = [
        feels_like_temperature(temp, humidity, wind, dew)
        for temp, humidity, wind, dew in zip(res["temp"], res["humidity"], res["wind"], res["dew_point"])
    ]

    future_res = res[res["time"] >= now_naive]
    if future_res.empty:
        future_res = res
    future_df_raw = df[df["time"] >= now_naive]
    if future_df_raw.empty:
        future_df_raw = df

    rain_votes = pd.DataFrame()
    for model in MODEL_WEIGHTS.keys():
        col = f"precipitation_{model}"
        if col in future_df_raw.columns:
            rain_votes[model] = pd.to_numeric(future_df_raw[col], errors="coerce").fillna(0) > 0.1
    vote_sum = rain_votes.sum(axis=1)
    n_models = rain_votes.shape[1]
    strong_agreement = (vote_sum == 0) | (vote_sum >= (n_models - 1))
    agreement_hours = strong_agreement.mean() * 100

    today_future = future_res[future_res["time"].dt.date == today_date].copy()
    rainy_rows = today_future[today_future["precip"] >= 0.1]
    rainy_hours_list = []
    for _, row in rainy_rows.iterrows():
        ph = classify_hourly_phase(row)
        tag = "❄️" if ph == "SNOW" else ("🌨KKY" if ph == "MIX" else "💧")
        rainy_hours_list.append(f"{row['time'].strftime('%H:%M')} ({tag} {round(row['precip'], 1)} mm)")

    next_2h_precip = future_res["precip"].iloc[0:2].max()
    models_agree_rain_now = sum(
        int(pd.to_numeric(future_df_raw[f"precipitation_{m}"].iloc[0:2], errors="coerce").fillna(0).max() >= 0.15)
        for m in MODEL_WEIGHTS.keys()
        if f"precipitation_{m}" in future_df_raw.columns
    )
    rain_alert = (next_2h_precip >= 0.2) or (models_agree_rain_now >= 3)

    res["date_str"] = res["time"].dt.strftime("%d.%m (%a)")
    daily_summary = []
    for day, group in res.groupby("date_str", sort=False):
        if len(daily_summary) >= 5:
            break
        tot_p = round(group["precip"].sum(), 1)
        tot_s = round(group["snow"].sum(), 1)
        card_lines, card_type = build_card_phase_lines(group)
        icon = get_weather_icon(tot_p, tot_s, group["temp"].min(), is_mixed=(card_type == "MIX"))
        _, dom_w_short = deg_to_turkish_wind(circular_mean_deg(group["wind_dir"]))

        rain_hours_in_day = group[group["precip"] >= 0.1]
        if not rain_hours_in_day.empty and (tot_p > 0 or tot_s > 0):
            start_h = rain_hours_in_day["time"].iloc[0].strftime("%H:%M")
            end_h = rain_hours_in_day["time"].iloc[-1].strftime("%H:%M")
            rain_window = f"{start_h} başlangıç" if start_h == end_h else f"{start_h}–{end_h}"
        else:
            rain_window = None

        daily_summary.append({
            "date": day,
            "icon": icon,
            "t_min": round(group["temp"].min()),
            "t_max": round(group["temp"].max()),
            "total_precip": tot_p,
            "total_snow": tot_s,
            "rain_window": rain_window,
            "card_lines": card_lines,
            "card_type": card_type,
            "max_wind": round(group["wind"].max()),
            "max_gust": None if group["gust"].isna().all() else round(float(group["gust"].max())),
            "wind_dir_short": dom_w_short,
            "min_freezing_m": round(group["freezing_level"].min())
        })

    return {
        "hourly": res,
        "raw": df,
        "rainy_hours": rainy_hours_list,
        "daily": daily_summary,
        "consensus_pct": round(agreement_hours),
        "rain_alert": rain_alert,
        "next_2h_precip": round(next_2h_precip, 2)
    }

def _classify_front_short(ref_df, day_indices):
    if len(day_indices) == 0:
        return "yağış geçişi"
    start_idx = max(0, day_indices[0] - 6)
    end_idx = min(len(ref_df) - 1, day_indices[-1] + 9)
    win = ref_df.iloc[start_idx:end_idx + 1]
    if len(win) < 4:
        return "yağış geçişi"
    mid = len(win) // 2
    before_w = circular_mean_deg(win.iloc[:mid]["wind_dir"])
    after_w = circular_mean_deg(win.iloc[mid:]["wind_dir"])
    dt = win.iloc[mid:]["temp"].mean() - win.iloc[:mid]["temp"].mean()
    p_min_idx = win["pressure"].idxmin()
    p_after = win.loc[p_min_idx:, "pressure"]
    p_rise = (p_after.iloc[-1] - p_after.min()) if len(p_after) > 1 else 0.0
    before_ok = not np.isnan(before_w)
    after_ok = not np.isnan(after_w)
    if (before_ok and after_ok and is_southerly(before_w) and is_northerly(after_w)) or (dt <= -2.0 and p_rise >= 1.5):
        _, w_after_short = deg_to_turkish_wind(after_w if after_ok else 0.0)
        return f"<b>soğuk cephe</b> (rüzgar {w_after_short}'ye dönüp soğutuyor)"
    if (dt >= 2.0 and after_ok and is_southerly(after_w)) or (
        before_ok and after_ok and is_northerly(before_w) and is_southerly(after_w) and dt >= 1.0
    ):
        return "<b>sıcak cephe</b> (güneyli ılık hava bindiriyor)"
    return "<b>siklonik cephe</b> (güneyli nem taşınımı)"

def _detect_day_phase_shift_short(grp):
    seq = []
    for _, row in grp.iterrows():
        ph = classify_hourly_phase(row)
        if ph == "NONE":
            continue
        h_str = row["time"].strftime("%H:%M")
        if not seq or seq[-1][0] != ph:
            seq.append((ph, h_str))
    phases_only = [s[0] for s in seq]
    if "SNOW" in phases_only and ("RAIN" in phases_only or "MIX" in phases_only):
        snow_idx = phases_only.index("SNOW")
        rain_idx = next((i for i, p in enumerate(phases_only) if p in ("RAIN", "MIX")), None)
        if rain_idx is not None:
            if snow_idx < rain_idx:
                return f" → <b>{seq[rain_idx][1]}</b>'de sulu kar/yağmura döner"
            else:
                return f" → <b>{seq[snow_idx][1]}</b>'de kara çevirir"
    return ""

def describe_pressure_trend(days_stats):
    """Describe 5-day MSL evolution, including mid-window troughs and ridges."""
    vals = [round(float(d["pressure_msl"]), 1) for d in days_stats]
    labels = [d["label"] for d in days_stats]
    n = len(vals)
    i_min = min(range(n), key=lambda i: vals[i])
    i_max = max(range(n), key=lambda i: vals[i])
    msl_start, msl_end = vals[0], vals[-1]
    dp_msl = round(msl_end - msl_start, 1)

    drop_to_trough = round(vals[0] - vals[i_min], 1)
    rebound = round(vals[-1] - vals[i_min], 1)
    rise_to_ridge = round(vals[i_max] - vals[0], 1)
    fall_after_ridge = round(vals[i_max] - vals[-1], 1)

    mid_trough = n >= 3 and 0 < i_min < n - 1 and drop_to_trough >= 2.5 and rebound >= 2.0
    mid_ridge = n >= 3 and 0 < i_max < n - 1 and rise_to_ridge >= 2.5 and fall_after_ridge >= 2.0

    extrema = (
        f" 5 günün en düşük deniz seviyesi basıncı <b>{vals[i_min]} hPa</b> "
        f"(<b>{labels[i_min]}</b>), en yüksek <b>{vals[i_max]} hPa</b> (<b>{labels[i_max]}</b>)."
    )

    if mid_trough:
        trend = (
            f"<b>{labels[i_min]}</b> günü alçak basınç oluğu "
            f"(<b>{vals[i_min]} hPa</b>, başlangıca göre <b>-{drop_to_trough} hPa</b>) oluşuyor; "
            f"ardından <b>{labels[-1]}</b> günü <b>{vals[-1]} hPa</b>'ya toparlanma var"
        )
        kind = "trough"
    elif mid_ridge:
        trend = (
            f"<b>{labels[i_max]}</b> günü yüksek basınç sırtı "
            f"(<b>{vals[i_max]} hPa</b>) güçleniyor; sonrasında <b>{vals[-1]} hPa</b>'ya gerileme var"
        )
        kind = "ridge"
    elif dp_msl <= -3.0:
        trend = (
            f"5 günde deniz seviyesi basıncı <b>{msl_start} → {msl_end} hPa</b> "
            f"(<b>{dp_msl} hPa</b> düşüş; yeni sistem yaklaşımı sinyali)"
        )
        kind = "fall"
    elif dp_msl >= 3.0:
        trend = (
            f"5 günde deniz seviyesi basıncı <b>{msl_start} → {msl_end} hPa</b> "
            f"(<b>+{dp_msl} hPa</b> yükseliş; atmosferik oturma ve açılma)"
        )
        kind = "rise"
    else:
        trend = f"deniz seviyesi <b>{msl_start}–{msl_end} hPa</b> bandında yatay/kararlı seyir"
        kind = "flat"

    return {
        "text": trend + "." + extrema,
        "kind": kind,
        "msl_min": vals[i_min],
        "msl_max": vals[i_max],
        "msl_min_day": labels[i_min],
        "msl_max_day": labels[i_max],
        "mid_trough": mid_trough,
        "mid_ridge": mid_ridge,
        "dp_msl": dp_msl,
    }


def _series_or_nan(grp, col):
    if col not in grp.columns:
        return None
    series = pd.to_numeric(grp[col], errors="coerce")
    if series.isna().all():
        return None
    return series


def _day_dew_stats(grp):
    dew = _series_or_nan(grp, "dew_point")
    if dew is None:
        return None
    hours = grp["time"].dt.hour
    night_mask = hours.isin([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 21, 22, 23])
    use = grp.loc[night_mask] if night_mask.any() else grp
    dew_use = pd.to_numeric(use["dew_point"], errors="coerce")
    temp_use = pd.to_numeric(use["temp"], errors="coerce")
    dep = temp_use - dew_use
    if dep.dropna().empty:
        return None
    return {
        "min_depression": float(dep.min()),
        "min_dew": float(dew_use.min()),
        "min_temp": float(temp_use.min()),
        "mean_depression": float(dep.mean()),
    }


def detect_model_divergence(raw_df, day_labels):
    """Flag days where the 5 models disagree on precip or temperature."""
    notes = []
    if raw_df is None or raw_df.empty or "time" not in raw_df.columns:
        return notes

    work = raw_df.copy()
    work["day_label"] = work["time"].dt.strftime("%d.%m (%a)").apply(translate_date_short)
    wanted = set(day_labels)

    for day_lbl, grp in work.groupby("day_label", sort=False):
        if day_lbl not in wanted:
            continue
        precip_by_model = {}
        tmax_by_model = {}
        tmin_by_model = {}
        for model in MODEL_WEIGHTS.keys():
            pcol = f"precipitation_{model}"
            tcol = f"temperature_2m_{model}"
            if pcol in grp.columns:
                pvals = pd.to_numeric(grp[pcol], errors="coerce")
                if pvals.notna().any():
                    precip_by_model[model] = float(pvals.fillna(0).sum())
            if tcol in grp.columns:
                tvals = pd.to_numeric(grp[tcol], errors="coerce")
                if tvals.notna().any():
                    tmax_by_model[model] = float(tvals.max())
                    tmin_by_model[model] = float(tvals.min())

        day_notes = []
        if len(precip_by_model) >= 3:
            pmin = min(precip_by_model.values())
            pmax = max(precip_by_model.values())
            spread = pmax - pmin
            wet = [m for m, v in precip_by_model.items() if v >= 1.0]
            dry = [m for m, v in precip_by_model.items() if v < 0.3]
            if (wet and dry and spread >= 1.5) or spread >= 4.0:
                wet_names = ", ".join(MODEL_SHORT_NAMES.get(m, m) for m in wet) or "yok"
                dry_names = ", ".join(MODEL_SHORT_NAMES.get(m, m) for m in dry) or "yok"
                day_notes.append(
                    f"yağış {round(pmin, 1)}–{round(pmax, 1)} mm "
                    f"(yağışlı: {wet_names}; kuru: {dry_names})"
                )
        if len(tmax_by_model) >= 3:
            tmax_spread = max(tmax_by_model.values()) - min(tmax_by_model.values())
            tmin_spread = max(tmin_by_model.values()) - min(tmin_by_model.values())
            if tmax_spread >= 3.5 or tmin_spread >= 3.0:
                day_notes.append(
                    f"sıcaklık gündüz {round(min(tmax_by_model.values()), 1)}–{round(max(tmax_by_model.values()), 1)}°C, "
                    f"gece {round(min(tmin_by_model.values()), 1)}–{round(max(tmin_by_model.values()), 1)}°C"
                )
        if day_notes:
            notes.append({"day": day_lbl, "detail": "; ".join(day_notes)})
    return notes


def classify_phase_by_elevation(freeze_m, elev):
    if freeze_m <= elev:
        return "kar"
    if freeze_m <= elev + 200:
        return "sulu kar"
    return "yağmur"


def _station_day_freeze(all_results, loc_key, day_label):
    if loc_key not in all_results:
        return None, False
    hdf = all_results[loc_key]["hourly"].copy()
    hdf["day_label"] = hdf["time"].dt.strftime("%d.%m (%a)").apply(translate_date_short)
    grp = hdf[hdf["day_label"] == day_label]
    if grp.empty:
        return None, False
    rain_mask = grp["precip"] >= 0.1
    rainy = bool(rain_mask.any() or float(grp["snow"].sum()) >= 0.2)
    if rain_mask.any():
        freeze = float(grp.loc[rain_mask, "freezing_level"].min())
    else:
        freeze = float(grp["freezing_level"].min())
    return freeze, rainy


def build_snowline_comparison(all_results, day_label, fallback_freeze=None):
    parts = []
    phases = []
    approaching = False
    for loc_key, short_name, elev in ELEVATION_BANDS:
        freeze, _rainy = _station_day_freeze(all_results, loc_key, day_label)
        if freeze is None:
            freeze = fallback_freeze
        if freeze is None:
            continue
        if freeze <= elev + 250:
            approaching = True
        phase = classify_phase_by_elevation(freeze, elev)
        phases.append(phase)
        parts.append(f"<b>{short_name}</b> {elev} m {phase}")
    if not parts:
        return "", False, False
    mixed = len(set(phases)) > 1
    text = "Rakım kuşağı: " + ", ".join(parts) + "."
    return text, mixed, approaching


def _synoptic_item(key, title, icon, severity, html):
    return {
        "key": key,
        "title": title,
        "icon": icon,
        "severity": severity,
        "html": html,
    }


def generate_synoptic_report(all_results, loc_name="Emirdağ"):
    target_loc = loc_name if loc_name in all_results else next(iter(all_results), "Emirdağ")
    if target_loc not in all_results:
        return {
            "summary": "Sinoptik veri hazırlanamadı.",
            "badges": [],
            "items": [],
            "consensus_pct": None,
            "model_divergence": [],
        }

    loc_res = all_results[target_loc]
    ref_df = loc_res["hourly"].copy()
    profile = STATION_PROFILES.get(target_loc, {
        "elev": 1000,
        "terrain": f"{target_loc} istasyonu",
        "fog_note": "yer seviyesinde pus ve kırağı"
    })
    station_elev = profile["elev"]
    consensus_pct = loc_res.get("consensus_pct")
    raw_df = loc_res.get("raw")
    ref_df["day_label"] = ref_df["time"].dt.strftime("%d.%m (%a)").apply(translate_date_short)

    days_stats = []
    for day_lbl, grp in ref_df.groupby("day_label", sort=False):
        if len(days_stats) >= 5:
            break
        w_name, w_short = deg_to_turkish_wind(circular_mean_deg(grp["wind_dir"]))
        rain_mask = grp["precip"] >= 0.1
        min_freeze_rain = float(grp.loc[rain_mask, "freezing_level"].min()) if rain_mask.any() else 9999.0
        min_freeze_any = float(grp["freezing_level"].min())
        rh_mean = float(grp["humidity"].mean()) if "humidity" in grp.columns and not grp["humidity"].isna().all() else None
        rh_max = float(grp["humidity"].max()) if "humidity" in grp.columns and not grp["humidity"].isna().all() else None
        gust_series = _series_or_nan(grp, "gust")
        max_gust = None if gust_series is None else round(float(gust_series.max()))
        dew_stats = _day_dew_stats(grp)

        p_surf = float(grp["pressure"].mean())
        if "pressure_msl" in grp.columns and grp["pressure_msl"].mean() > 900:
            p_msl = float(grp["pressure_msl"].mean())
        else:
            t_kelvin = float(grp["temp"].mean()) + 273.15
            p_msl = p_surf * ((1.0 - (0.0065 * station_elev) / (t_kelvin + 0.0065 * station_elev)) ** -5.257)

        days_stats.append({
            "label": day_lbl,
            "indices": grp.index.tolist(),
            "grp": grp,
            "w_name": w_name,
            "w_short": w_short,
            "max_wind": round(float(grp["wind"].max())),
            "mean_wind": round(float(grp["wind"].mean()), 1),
            "max_gust": max_gust,
            "t_min": round(float(grp["temp"].min()), 1),
            "t_max": round(float(grp["temp"].max()), 1),
            "precip": round(float(grp["precip"].sum()), 1),
            "snow": round(float(grp["snow"].sum()), 1),
            "pressure": p_surf,
            "pressure_msl": p_msl,
            "rh_mean": rh_mean,
            "rh_max": rh_max,
            "min_freeze_rain": min_freeze_rain,
            "min_freeze_any": min_freeze_any,
            "dew": dew_stats,
        })

    if not days_stats:
        return {
            "summary": "Sinoptik veri hazırlanamadı.",
            "badges": [],
            "items": [],
            "consensus_pct": consensus_pct,
            "model_divergence": [],
        }

    items = []
    badges = []
    divergence = detect_model_divergence(raw_df, [d["label"] for d in days_stats])

    # 1. RÜZGAR
    first = days_stats[0]
    peak_wind_day = max(days_stats, key=lambda d: d["max_wind"])
    gust_days = [d for d in days_stats if d["max_gust"] is not None]
    peak_gust_day = max(gust_days, key=lambda d: d["max_gust"]) if gust_days else None
    wind_changes = []
    for i in range(1, len(days_stats)):
        if days_stats[i]["w_short"] != days_stats[i - 1]["w_short"]:
            wind_changes.append(f"{days_stats[i]['label']} <b>{days_stats[i]['w_name']}</b>")

    w_html = f"{profile['terrain']}: İlk etapta <b>{first['w_name']}</b> ({first['max_wind']} km/s) etkili."
    if wind_changes:
        w_html += f" Devamında yön kırılmasıyla {', '.join(wind_changes)} akışına geçiliyor."
    else:
        w_html += " 5 gün boyunca hakim yön korunuyor."
    if peak_wind_day["max_wind"] >= 18:
        w_html += f" En sert sürekli rüzgar <b>{peak_wind_day['label']}</b> günü (<b>{peak_wind_day['max_wind']} km/s</b>)."
    elif peak_wind_day["max_wind"] <= 10:
        w_html += " Rüzgar hızları zayıf (≤10 km/s); gece saatlerinde soğuk hava çökmesine açık."
    notable_gust = False
    if peak_gust_day is not None:
        gust_gap = peak_gust_day["max_gust"] - peak_gust_day["max_wind"]
        if peak_gust_day["max_gust"] >= 25 or gust_gap >= 12:
            notable_gust = True
            w_html += (
                f" Ani hamleler <b>{peak_gust_day['label']}</b> günü "
                f"<b>{peak_gust_day['max_gust']} km/s</b> seviyesine çıkabilir "
                f"(sürekli rüzgar {peak_gust_day['max_wind']} km/s)."
            )
    wind_sev = "info"
    if (peak_gust_day and peak_gust_day["max_gust"] >= 40) or peak_wind_day["max_wind"] >= 30:
        wind_sev = "alert"
    elif peak_wind_day["max_wind"] >= 18 or notable_gust:
        wind_sev = "warn"
    items.append(_synoptic_item("wind", "Rüzgar", "🌬", wind_sev, w_html))
    if wind_sev in ("warn", "alert"):
        badges.append({"label": "Sert Hamle", "severity": wind_sev})

    # 2. SICAKLIK & GENLİK
    t_min_overall = min(days_stats, key=lambda d: d["t_min"])
    t_max_overall = max(days_stats, key=lambda d: d["t_max"])
    max_diurnal = max(days_stats, key=lambda d: (d["t_max"] - d["t_min"]))
    diurnal_diff = round(max_diurnal["t_max"] - max_diurnal["t_min"], 1)

    temp_shifts = []
    for i in range(1, len(days_stats)):
        dt_day = round(days_stats[i]["t_max"] - days_stats[i - 1]["t_max"], 1)
        if dt_day >= 3.0:
            temp_shifts.append(f"{days_stats[i]['label']} gündüz <b>+{dt_day}°C</b> ısınma")
        elif dt_day <= -3.0:
            temp_shifts.append(f"{days_stats[i]['label']} gündüz <b>{dt_day}°C</b> soğuma")

    t_html = (
        f"İstasyonun 5 günlük en soğuk noktası <b>{t_min_overall['label']} ({t_min_overall['t_min']}°C)</b>, "
        f"en ılıman zirvesi <b>{t_max_overall['label']} ({t_max_overall['t_max']}°C)</b>."
    )
    if temp_shifts:
        t_html += f" Belirgin kırılmalar: {', '.join(temp_shifts)}."
    if diurnal_diff >= 8.0:
        t_html += (
            f" Açık gökyüzü nedeniyle <b>{max_diurnal['label']}</b> günü gece-gündüz farkı "
            f"<b>{diurnal_diff}°C</b>'ye ulaşarak kuvvetli radyasyonel soğuma yaratıyor."
        )
    temp_div = [n for n in divergence if "sıcaklık" in n["detail"]]
    if temp_div:
        t_html += " Model ayrışması: " + " | ".join(f"<b>{n['day']}</b> {n['detail']}" for n in temp_div) + "."
    temp_sev = "warn" if temp_shifts or temp_div else "info"
    items.append(_synoptic_item("temp", "Sıcaklık & Genlik", "🌡", temp_sev, t_html))

    # 3. BASINÇ
    p_mean = round(np.mean([d["pressure"] for d in days_stats]), 1)
    msl_mean = round(np.mean([d["pressure_msl"] for d in days_stats]), 1)
    if msl_mean >= 1020.0:
        regime_lbl = "kuvvetli yüksek basınç sırtı (antisiklonik kararlılık)"
    elif msl_mean >= 1015.0:
        regime_lbl = "ılımlı yüksek basınç etkisi"
    elif msl_mean <= 1008.0:
        regime_lbl = "alçak basınç alanı (siklonik hareketlilik)"
    else:
        regime_lbl = "mevsim normallerine yakın geçiş basıncı"

    p_info = describe_pressure_trend(days_stats)
    p_html = (
        f"Yüzey basıncı <b>{p_mean} hPa</b> (Deniz seviyesine indirgenmiş: <b>{msl_mean} hPa</b>) ile "
        f"{regime_lbl} hakim; {p_info['text']}"
    )
    p_sev = "warn" if p_info["kind"] in ("trough", "fall") else "info"
    items.append(_synoptic_item("pressure", f"Basınç ({station_elev} m)", "🧭", p_sev, p_html))

    # 4. NEM & SİS (çiğ noktası depresyonu dahil)
    fog_days = []
    hoar_days = []
    for d in days_stats:
        dew = d["dew"]
        calm = d["mean_wind"] <= 11.0 and d["precip"] < 0.4
        if dew and calm and dew["min_depression"] <= 2.0:
            fog_days.append(d)
        if dew and calm and dew["min_dew"] <= 0.5 and dew["min_temp"] <= 1.5 and dew["min_depression"] <= 2.5:
            hoar_days.append(d)

    valid_rh_days = [d for d in days_stats if d["rh_mean"] is not None]
    if fog_days or hoar_days:
        focus = (hoar_days or fog_days)[0]
        dew = focus["dew"]
        kind = "kırağı" if hoar_days else "sis/pus"
        hum_html = (
            f"Çiğ noktası depresyonu <b>{round(dew['min_depression'], 1)}°C</b>'ye kadar daralıyor "
            f"(çiğ noktası {round(dew['min_dew'], 1)}°C). "
            f"<b>{focus['label']}</b> sabahı {profile['fog_note']} ile {kind} beklenir."
        )
        if fog_days and hoar_days and fog_days[0]["label"] != hoar_days[0]["label"]:
            hum_html += f" Sis sinyali ayrıca <b>{fog_days[0]['label']}</b> için de var."
        hum_sev = "warn"
    elif valid_rh_days:
        avg_rh = round(np.mean([d["rh_mean"] for d in valid_rh_days]))
        peak_rh_day = max(valid_rh_days, key=lambda d: d["rh_max"])
        if peak_rh_day["rh_max"] >= 88 and peak_rh_day["mean_wind"] <= 10:
            hum_html = (
                f"Sabah/gece bağıl nem <b>%{round(peak_rh_day['rh_max'])}</b> seviyesine çıkıp rüzgar zayıf kaldığından "
                f"<b>{peak_rh_day['label']}</b> sabahı {profile['fog_note']} oluşumu beklenir."
            )
            hum_sev = "warn"
            fog_days = [peak_rh_day]
        elif avg_rh <= 58:
            hum_html = f"Ortalama bağıl nem <b>%{avg_rh}</b> ile kuru hava kütlesi hakim; görüş mesafesi açık, gece ayazı sert hissedilir."
            hum_sev = "info"
        else:
            hum_html = f"Ortalama bağıl nem <b>%{avg_rh}</b> (zirve %{round(peak_rh_day['rh_max'])}); {profile['fog_note']} ihtimali sınırlı."
            hum_sev = "info"
        dew_available = [d for d in days_stats if d["dew"] is not None]
        if dew_available:
            tight = min(dew_available, key=lambda d: d["dew"]["min_depression"])
            hum_html += f" En dar çiğ noktası farkı <b>{tight['label']}</b> için <b>{round(tight['dew']['min_depression'], 1)}°C</b>."
    else:
        calm_cold = [d for d in days_stats if d["t_min"] <= -1.0 and d["mean_wind"] <= 9.0 and d["precip"] < 0.2]
        dew_available = [d for d in days_stats if d["dew"] is not None]
        if dew_available:
            tight = min(dew_available, key=lambda d: d["dew"]["min_depression"])
            if tight["dew"]["min_depression"] <= 2.5 and tight["mean_wind"] <= 11:
                hum_html = (
                    f"Çiğ noktası depresyonu <b>{round(tight['dew']['min_depression'], 1)}°C</b> ile dar; "
                    f"<b>{tight['label']}</b> sabahı {profile['fog_note']} oluşabilir."
                )
                hum_sev = "warn"
                fog_days = [tight]
            else:
                hum_html = (
                    f"Çiğ noktası farkı en dar <b>{round(tight['dew']['min_depression'], 1)}°C</b> "
                    f"(<b>{tight['label']}</b>); yoğun sis için yeterli doygunluk görünmüyor."
                )
                hum_sev = "info"
        elif calm_cold:
            hum_html = (
                f"Zayıf rüzgar ve gece soğuması nedeniyle özellikle <b>{calm_cold[0]['label']}</b> sabahı "
                f"yer seviyesi nemi yoğunlaşarak {profile['fog_note']} yapabilir."
            )
            hum_sev = "warn"
            fog_days = calm_cold[:1]
        else:
            hum_html = "Rüzgar karışımı nedeniyle yer seviyesinde yoğun sis birikimi beklenmiyor; hava kuru-serin karakterde."
            hum_sev = "info"
    items.append(_synoptic_item("humidity", "Nem & Sis", "💧", hum_sev, hum_html))
    if fog_days or hoar_days or hum_sev == "warn":
        badges.append({"label": "Sis/Kırağı", "severity": "warn"})

    # 5. DON & BUZLANMA
    frost_days = [d for d in days_stats if d["t_min"] <= 0.0]
    dew_frost_days = [
        d for d in days_stats
        if d["dew"] is not None and d["dew"]["min_dew"] <= 0.0 and d["t_min"] <= 2.0
    ]
    if frost_days:
        severe_days = [d["label"] for d in frost_days if d["t_min"] <= -5.0]
        mod_days = [d["label"] for d in frost_days if -5.0 < d["t_min"] <= -2.0]
        light_days = [d["label"] for d in frost_days if -2.0 < d["t_min"] <= 0.0]
        frost_parts = []
        if severe_days:
            frost_parts.append(f"<b>Kuvvetli don (≤-5°C):</b> {', '.join(severe_days)}")
        if mod_days:
            frost_parts.append(f"<b>Orta şiddette don:</b> {', '.join(mod_days)}")
        if light_days:
            frost_parts.append(f"<b>Hafif don:</b> {', '.join(light_days)}")
        coldest = min(frost_days, key=lambda d: d["t_min"])
        frost_html = (
            f"5 günün <b>{len(frost_days)} gecesinde</b> don riski var ({'; '.join(frost_parts)}). "
            f"En düşük sıcaklık <b>{coldest['label']}</b> gecesi <b>{coldest['t_min']}°C</b>; "
            f"gece-sabah yollarda gizli buzlanmaya dikkat."
        )
        if dew_frost_days:
            frost_html += (
                f" Çiğ noktası <b>{', '.join(d['label'] for d in dew_frost_days)}</b> geceleri 0°C altına inerek "
                f"kırağı ve ince buzlanmayı destekliyor."
            )
        frost_sev = "alert" if severe_days else "warn"
        badges.append({"label": "Don riski", "severity": frost_sev})
    else:
        frost_html = f"Önümüzdeki 5 gecede {target_loc} rakımında sıcaklık 0°C üzerinde kalarak don riski beklenmiyor."
        if dew_frost_days:
            frost_html += (
                f" Yine de çiğ noktası <b>{dew_frost_days[0]['label']}</b> gecesi 0°C civarına inerek "
                f"yer yer kırağı yapabilir."
            )
            frost_sev = "warn"
            badges.append({"label": "Don riski", "severity": "warn"})
        else:
            frost_sev = "info"
    items.append(_synoptic_item("frost", "Don & Buzlanma", "❄️", frost_sev, frost_html))

    # 6. CEPHE & YAĞIŞ + rakım karşılaştırması
    rainy_days = [d for d in days_stats if d["precip"] >= 0.4 or d["snow"] >= 0.3]
    mixed_snowline = False
    approaching_freeze = any(d["min_freeze_any"] <= 1550 for d in days_stats)
    if rainy_days:
        parts = []
        station_snow = False
        freeze_by_day = []
        for d in rainy_days:
            f_type = _classify_front_short(ref_df, d["indices"])
            ph_shift = _detect_day_phase_shift_short(d["grp"])
            freeze_for_day = d["min_freeze_rain"] if d["min_freeze_rain"] < 9000 else d["min_freeze_any"]
            freeze_by_day.append((freeze_for_day, d))
            if freeze_for_day <= station_elev + 100 or d["snow"] >= 0.3:
                snow_note = f" <i>(0°C sınırı {round(freeze_for_day)} m; {station_elev} m rakımda kar/sulu kar uygun)</i>"
                station_snow = True
            else:
                snow_note = f" <i>(0°C sınırı {round(freeze_for_day)} m; yağış yağmur formunda)</i>"
            parts.append(f"<b>{d['label']}</b> (~{d['precip']} mm): {f_type}{ph_shift}{snow_note}")
        rain_html = " | ".join(parts)
        crit_freeze, crit_day = min(freeze_by_day, key=lambda x: x[0])
        cmp_txt, mixed, approaching = build_snowline_comparison(
            all_results, crit_day["label"], fallback_freeze=crit_freeze
        )
        mixed_snowline = mixed
        approaching_freeze = approaching_freeze or approaching
        if cmp_txt:
            rain_html += f"<br><b>{crit_day['label']}</b> {cmp_txt}"
        rain_sev = "alert" if station_snow else "warn"
        badges.append({"label": "Cephe/Yağış", "severity": rain_sev})
        if mixed_snowline:
            badges.append({"label": "Kar sınırı", "severity": "warn"})
    else:
        min_f_5d = min(d["min_freeze_any"] for d in days_stats)
        rain_html = (
            f"Aktif yağış cephesi beklenmiyor; gökyüzü açık/az bulutlu. "
            f"(5 günlük en düşük 0°C izotermi: <b>{round(min_f_5d)} m</b>)"
        )
        if approaching_freeze:
            cold_day = min(days_stats, key=lambda d: d["min_freeze_any"])
            cmp_txt, mixed, _ = build_snowline_comparison(
                all_results, cold_day["label"], fallback_freeze=cold_day["min_freeze_any"]
            )
            mixed_snowline = mixed
            if cmp_txt:
                rain_html += f" 0°C sınırı istasyon rakımlarına yaklaşıyor. <b>{cold_day['label']}</b> {cmp_txt}"
                if mixed:
                    badges.append({"label": "Kar sınırı", "severity": "info"})
        rain_sev = "info"
    precip_div = [n for n in divergence if "yağış" in n["detail"]]
    if precip_div:
        rain_html += " Model ayrışması: " + " | ".join(f"<b>{n['day']}</b> {n['detail']}" for n in precip_div) + "."
        if rain_sev == "info":
            rain_sev = "warn"
    items.append(_synoptic_item("precip", "Cephe & Yağış", "🌧" if rainy_days else "☀️", rain_sev, rain_html))

    if consensus_pct is not None:
        cons_sev = "info" if consensus_pct >= 75 else "warn"
        badges.append({"label": f"Model Uzlaşısı %{int(consensus_pct)}", "severity": cons_sev})
    if divergence:
        badges.append({"label": "Model Ayrışması", "severity": "warn"})

    # Executive summary
    bits = []
    if rainy_days:
        bits.append(f"{len(rainy_days)} günde cephe/yağış geçişi")
    else:
        bits.append("yağışsız ve görece sakin bir 5 gün")
    if frost_days:
        bits.append(f"{frost_days[0]['label']} itibarıyla don riski")
    if fog_days or hoar_days:
        bits.append("sabah sis/kırağı ihtimali")
    if p_info["mid_trough"]:
        bits.append(f"{p_info['msl_min_day']} alçak basınç oluğu")
    if notable_gust or peak_wind_day["max_wind"] >= 18:
        bits.append("sert rüzgar hamleleri")
    if mixed_snowline:
        bits.append("yüksek rakımda kar/sulu kar ayrışması")
    if consensus_pct is not None:
        bits.append(f"model uzlaşısı %{int(consensus_pct)}")
    loc_short = "Avdan" if "Avdan" in target_loc else target_loc
    summary = f"{loc_short} için 5 günlük görünüm: " + ", ".join(bits) + "."

    return {
        "summary": summary,
        "badges": badges,
        "items": items,
        "consensus_pct": consensus_pct,
        "model_divergence": divergence,
        "pressure": p_info,
    }


def generate_synoptic_commentary(all_results, loc_name="Emirdağ"):
    report = generate_synoptic_report(all_results, loc_name=loc_name)
    if not report.get("items"):
        return "• Sinoptik veri hazırlanamadı."
    lines = [f"📌 <b>Özet:</b> {report['summary']}"]
    for item in report["items"]:
        lines.append(f"{item['icon']} <b>{item['title']}:</b> {item['html']}")
    return "\n".join(lines)
