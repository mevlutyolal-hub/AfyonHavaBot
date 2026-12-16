import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.patches as patches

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
    deg = deg % 360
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
    w_sum = np.zeros(n, dtype=np.float64)

    for model, w in MODEL_WEIGHTS.items():
        col = f"wind_direction_10m_{model}"
        if col in df.columns:
            deg = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=np.float64)
            valid = ~np.isnan(deg)
            rad = np.deg2rad(deg[valid])
            u_sum[valid] += np.sin(rad) * w
            v_sum[valid] += np.cos(rad) * w
            w_sum[valid] += w

    mean_deg = (np.rad2deg(np.arctan2(u_sum, v_sum)) + 360.0) % 360.0
    return pd.Series(mean_deg, index=df.index)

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
    if len(unique_phases) > 1 or len(phases) > 1:
        card_type = "MIX"
    else:
        card_type = phases[0]["phase"]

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
    res = pd.DataFrame()
    res["time"] = df["time"]
    
    res["temp"] = weighted_combine(df, "temperature_2m", fill_zero=False)
    res["precip"] = weighted_combine(df, "precipitation", fill_zero=True)
    res["rain"] = weighted_combine(df, "rain", fill_zero=True)
    res["snow"] = weighted_combine(df, "snowfall", fill_zero=True)
    res["wind"] = weighted_combine(df, "wind_speed_10m", fill_zero=True)
    res["wind_dir"] = weighted_combine_wind_dir(df)
    res["pressure"] = weighted_combine(df, "surface_pressure", fill_zero=False)
    res["freezing_level"] = weighted_combine(df, "freezing_level_height", fill_zero=False)

    has_rh = any(f"relative_humidity_2m_{m}" in df.columns for m in MODEL_WEIGHTS.keys())
    if has_rh:
        res["humidity"] = weighted_combine(df, "relative_humidity_2m", fill_zero=False)
    else:
        res["humidity"] = np.nan

    rain_votes = pd.DataFrame()
    for model in MODEL_WEIGHTS.keys():
        col = f"precipitation_{model}"
        if col in df.columns:
            rain_votes[model] = pd.to_numeric(df[col], errors="coerce").fillna(0) > 0.1
            
    vote_sum = rain_votes.sum(axis=1)
    n_models = rain_votes.shape[1]
    strong_agreement = (vote_sum == 0) | (vote_sum >= (n_models - 1))
    agreement_hours = strong_agreement.mean() * 100

    today_date = res["time"].iloc[0].date()
    today_df = res[res["time"].dt.date == today_date].copy()
    
    rainy_rows = today_df[today_df["precip"] >= 0.1]
    rainy_hours_list = []
    for _, row in rainy_rows.iterrows():
        ph = classify_hourly_phase(row)
        tag = "❄️" if ph == "SNOW" else ("🌨KKY" if ph == "MIX" else "💧")
        rainy_hours_list.append(f"{row['time'].strftime('%H:%M')} ({tag} {round(row['precip'], 1)} mm)")

    next_2h_precip = res["precip"].iloc[0:2].max()
    models_agree_rain_now = sum(
        int(pd.to_numeric(df[f"precipitation_{m}"].iloc[0:2], errors="coerce").fillna(0).max() >= 0.15)
        for m in MODEL_WEIGHTS.keys()
        if f"precipitation_{m}" in df.columns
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
        
        u_g = np.sin(np.deg2rad(group["wind_dir"])).mean()
        v_g = np.cos(np.deg2rad(group["wind_dir"])).mean()
        dom_deg = (np.rad2deg(np.arctan2(u_g, v_g)) + 360.0) % 360.0
        _, dom_w_short = deg_to_turkish_wind(dom_deg)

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
            "wind_dir_short": dom_w_short,
            "min_freezing_m": round(group["freezing_level"].min())
        })

    return {
        "hourly": res,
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
    before_w = win.iloc[:mid]["wind_dir"].mean()
    after_w = win.iloc[mid:]["wind_dir"].mean()
    dt = win.iloc[mid:]["temp"].mean() - win.iloc[:mid]["temp"].mean()

    p_min_idx = win["pressure"].idxmin()
    p_after = win.loc[p_min_idx:, "pressure"]
    p_rise = (p_after.iloc[-1] - p_after.min()) if len(p_after) > 1 else 0.0

    if (is_southerly(before_w) and is_northerly(after_w)) or (dt <= -2.0 and p_rise >= 1.5):
        _, w_after_short = deg_to_turkish_wind(after_w)
        return f"<b>soğuk cephe</b> (rüzgar {w_after_short}'ye dönüp soğutuyor)"
    if (dt >= 2.0 and is_southerly(after_w)) or (is_northerly(before_w) and is_southerly(after_w) and dt >= 1.0):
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

def generate_synoptic_commentary(all_results, loc_name="Emirdağ"):
    """
    Seçilen istasyonun (Emirdağ, Bolvadin, Bayat, Kemerkaya, Avdan) kendi topografik
    konumu, rakımı ve saatlik model verilerine özel 6 başlıklı sinoptik değerlendirme üretir.
    """
    target_loc = loc_name if loc_name in all_results else "Emirdağ"
    ref_df = all_results[target_loc]["hourly"].copy()
    profile = STATION_PROFILES.get(target_loc, {
        "elev": 1000,
        "terrain": f"{target_loc} istasyonu",
        "fog_note": "yer seviyesinde pus ve kırağı"
    })
    station_elev = profile["elev"]

    ref_df["day_label"] = ref_df["time"].dt.strftime("%d.%m (%a)").apply(translate_date_short)

    days_stats = []
    for day_lbl, grp in ref_df.groupby("day_label", sort=False):
        if len(days_stats) >= 5:
            break
        u = np.sin(np.deg2rad(grp["wind_dir"])).mean()
        v = np.cos(np.deg2rad(grp["wind_dir"])).mean()
        dom_deg = (np.rad2deg(np.arctan2(u, v)) + 360.0) % 360.0
        w_name, w_short = deg_to_turkish_wind(dom_deg)

        rain_mask = grp["precip"] >= 0.1
        min_freeze_rain = float(grp.loc[rain_mask, "freezing_level"].min()) if rain_mask.any() else 9999.0
        min_freeze_any = float(grp["freezing_level"].min())

        rh_mean = float(grp["humidity"].mean()) if "humidity" in grp.columns and not grp["humidity"].isna().all() else None
        rh_max = float(grp["humidity"].max()) if "humidity" in grp.columns and not grp["humidity"].isna().all() else None

        days_stats.append({
            "label": day_lbl,
            "indices": grp.index.tolist(),
            "grp": grp,
            "w_name": w_name,
            "w_short": w_short,
            "max_wind": round(float(grp["wind"].max())),
            "mean_wind": round(float(grp["wind"].mean()), 1),
            "is_north": is_northerly(dom_deg),
            "is_south": is_southerly(dom_deg),
            "t_min": round(float(grp["temp"].min()), 1),
            "t_max": round(float(grp["temp"].max()), 1),
            "t_mean": float(grp["temp"].mean()),
            "precip": round(float(grp["precip"].sum()), 1),
            "snow": round(float(grp["snow"].sum()), 1),
            "pressure": float(grp["pressure"].mean()),
            "rh_mean": rh_mean,
            "rh_max": rh_max,
            "min_freeze_rain": min_freeze_rain,
            "min_freeze_any": min_freeze_any
        })

    if not days_stats:
        return "• Sinoptik veri hazırlanamadı."

    sections = []

    # 1. RÜZGAR REJİMİ & TOPOGRAFİK ETKİ
    first = days_stats[0]
    peak_wind_day = max(days_stats, key=lambda d: d["max_wind"])
    wind_changes = []
    for i in range(1, len(days_stats)):
        if days_stats[i]["w_short"] != days_stats[i - 1]["w_short"]:
            wind_changes.append(f"{days_stats[i]['label']} <b>{days_stats[i]['w_name']}</b>")

    w_text = f"🌬 <b>Rüzgar ({profile['terrain']}):</b> İlk etapta <b>{first['w_name']}</b> ({first['max_wind']} km/s) etkili."
    if wind_changes:
        w_text += f" Devamında yön kırılmasıyla {', '.join(wind_changes)} akışına geçiliyor."
    else:
        w_text += " 5 gün boyunca hakim yön korunuyor."

    if peak_wind_day["max_wind"] >= 18:
        w_text += f" En sert hamleler <b>{peak_wind_day['label']}</b> günü (<b>{peak_wind_day['max_wind']} km/s</b>) bekleniyor."
    elif peak_wind_day["max_wind"] <= 10:
        w_text += " Rüzgar hızları zayıf (≤10 km/s); gece saatlerinde soğuk hava çökmesine açık."
    sections.append(w_text)

    # 2. SICAKLIK SEYRİ & GÜNLÜK GENLİK (AMPLİTÜD)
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

    t_text = (
        f"🌡 <b>Sıcaklık & Genlik:</b> İstasyonun 5 günlük en soğuk noktası <b>{t_min_overall['label']} ({t_min_overall['t_min']}°C)</b>, "
        f"en ılıman zirvesi <b>{t_max_overall['label']} ({t_max_overall['t_max']}°C)</b>."
    )
    if temp_shifts:
        t_text += f" Belirgin kırılmalar: {', '.join(temp_shifts)}."
    if diurnal_diff >= 8.0:
        t_text += f" Açık gökyüzü nedeniyle <b>{max_diurnal['label']}</b> günü gece-gündüz farkı <b>{diurnal_diff}°C</b>'ye ulaşarak kuvvetli radyasyonel soğuma yaratıyor."
    sections.append(t_text)

    # 3. BASINÇ REJİMİ & TRENDİ (Rakıma göre yüzey basıncı)
    p_start = round(days_stats[0]["pressure"], 1)
    p_end = round(days_stats[-1]["pressure"], 1)
    p_mean = round(np.mean([d["pressure"] for d in days_stats]), 1)
    dp_5d = round(p_end - p_start, 1)

    # Rakım arttıkça normal yüzey basıncı düştüğü için eşiği rakıma göre ayarla
    expected_p = 1013.25 * ((1 - 2.25577e-5 * station_elev) ** 5.25588)
    p_anomaly = round(p_mean - expected_p, 1)

    if p_anomaly >= 4.0:
        regime_lbl = f"ortalamanın +{p_anomaly} hPa üzerinde yüksek basınç sırtı"
    elif p_anomaly <= -4.0:
        regime_lbl = f"ortalamanın {p_anomaly} hPa altında alçak basınç alanı"
    else:
        regime_lbl = "mevsim normallerine yakın geçiş basıncı"

    if dp_5d <= -3.0:
        p_trend = f"5 günde <b>{p_start} → {p_end} hPa</b> (<b>{dp_5d} hPa</b> düşüş; yeni sistem yaklaşımı sinyali)"
    elif dp_5d >= 3.0:
        p_trend = f"5 günde <b>{p_start} → {p_end} hPa</b> (<b>+{dp_5d} hPa</b> yükseliş; atmosferik oturma ve açılma)"
    else:
        p_trend = f"<b>{p_start}–{p_end} hPa</b> bandında yatay/kararlı seyir"
    sections.append(f"🧭 <b>Basınç ({station_elev} m):</b> Ortalama <b>{p_mean} hPa</b> ile {regime_lbl} hakim; {p_trend}.")

    # 4. NEMLİLİK, SİS & KIRAĞI POTANSİYELİ
    valid_rh_days = [d for d in days_stats if d["rh_mean"] is not None]
    if valid_rh_days:
        avg_rh = round(np.mean([d["rh_mean"] for d in valid_rh_days]))
        peak_rh_day = max(valid_rh_days, key=lambda d: d["rh_max"])
        if peak_rh_day["rh_max"] >= 88 and peak_rh_day["mean_wind"] <= 10:
            hum_note = (
                f"Sabah/gece bağıl nem <b>%{round(peak_rh_day['rh_max'])}</b> seviyesine çıkıp rüzgar zayıf kaldığından "
                f"<b>{peak_rh_day['label']}</b> sabahı {profile['fog_note']} oluşumu beklenir."
            )
        elif avg_rh <= 58:
            hum_note = f"Ortalama bağıl nem <b>%{avg_rh}</b> ile kuru hava kütlesi hakim; görüş mesafesi açık, gece ayazı sert hissedilir."
        else:
            hum_note = f"Ortalama bağıl nem <b>%{avg_rh}</b> (zirve %{round(peak_rh_day['rh_max'])}); {profile['fog_note']} ihtimali sınırlı."
    else:
        calm_cold = [d for d in days_stats if d["t_min"] <= -1.0 and d["mean_wind"] <= 9.0 and d["precip"] < 0.2]
        if calm_cold:
            hum_note = (
                f"Zayıf rüzgar ve gece soğuması nedeniyle özellikle <b>{calm_cold[0]['label']}</b> sabahı "
                f"yer seviyesi nemi yoğunlaşarak {profile['fog_note']} yapabilir."
            )
        else:
            hum_note = "Rüzgar karışımı nedeniyle yer seviyesinde yoğun sis birikimi beklenmiyor; hava kuru-serin karakterde."
    sections.append(f"💧 <b>Nem & Sis:</b> {hum_note}")

    # 5. DON & BUZLANMA RİSKİ
    frost_days = [d for d in days_stats if d["t_min"] <= 0.0]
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
        sections.append(
            f"❄️ <b>Don & Buzlanma:</b> 5 günün <b>{len(frost_days)} gecesinde</b> don riski var ({'; '.join(frost_parts)}). "
            f"En düşük sıcaklık <b>{coldest['label']}</b> gecesi <b>{coldest['t_min']}°C</b>; gece-sabah yollarda gizli buzlanmaya dikkat."
        )
    else:
        sections.append(f"❄️ <b>Don & Buzlanma:</b> Önümüzdeki 5 gecede {target_loc} rakımında sıcaklık 0°C üzerinde kalarak don riski beklenmiyor.")

    # 6. CEPHE & KAR SINIRI DİNAMİĞİ
    rainy_days = [d for d in days_stats if d["precip"] >= 0.4 or d["snow"] >= 0.3]
    if rainy_days:
        parts = []
        for d in rainy_days:
            f_type = _classify_front_short(ref_df, d["indices"])
            ph_shift = _detect_day_phase_shift_short(d["grp"])
            if d["min_freeze_rain"] <= station_elev + 100 or d["snow"] >= 0.3:
                snow_note = f" <i>(0°C sınırı {round(d['min_freeze_rain'])} m; {station_elev} m rakımda kar/sulu kar uygun)</i>"
            else:
                snow_note = f" <i>(0°C sınırı {round(d['min_freeze_rain'])} m; yağış yağmur formunda)</i>"
            parts.append(f"<b>{d['label']}</b> (~{d['precip']} mm): {f_type}{ph_shift}{snow_note}")
        sections.append("🌧 <b>Cephe & Yağış:</b> " + " | ".join(parts))
    else:
        min_f_5d = min(d["min_freeze_any"] for d in days_stats)
        sections.append(
            f"☀️ <b>Cephe & Yağış:</b> Aktif yağış cephesi beklenmiyor; gökyüzü açık/az bulutlu. "
            f"(5 günlük en düşük 0°C izotermi: <b>{round(min_f_5d)} m</b>)"
        )

    return "\n".join(sections)

def generate_daily_summary_card(all_results, header_title, output_path="daily_summary_card.png"):
    locations = list(all_results.keys())
    sample_days = [d["date"] for d in all_results[locations[0]]["daily"]]
    n_rows = len(locations)
    n_cols = len(sample_days)

    fig_w = 14.5
    fig_h = 8.4
    fig, ax = plt.subplots(figsize=(fig_w, fig_h))

    left_col_w = 1.65
    total_w = left_col_w + n_cols
    total_h = n_rows + 1.15

    ax.set_xlim(0, total_w)
    ax.set_ylim(0, total_h)
    ax.axis("off")

    ax.text(
        total_w / 2, total_h - 0.25,
        f"5 GÜNLÜK BÖLGE HAVA TAHMİN TABLOSU  |  {header_title}",
        ha="center", va="center", fontsize=14.5, fontweight="bold", color="#1a252f"
    )
    ax.text(
        total_w / 2, total_h - 0.53,
        "Mavi: Yağmur   •   Lacivert: Kar   •   Mor: Kar ➔ Yağmur / KKY Dönüşümü   •   Yeşil: Yağışsız",
        ha="center", va="center", fontsize=9.5, color="#555555"
    )

    header_y = n_rows + 0.05
    header_h = 0.42

    corner_box = patches.FancyBboxPatch(
        (0.05, header_y), left_col_w - 0.12, header_h,
        boxstyle="round,pad=0.02", facecolor="#263238", edgecolor="none"
    )
    ax.add_patch(corner_box)
    ax.text(
        0.05 + (left_col_w - 0.12) / 2, header_y + header_h / 2,
        "İSTASYON", ha="center", va="center", fontsize=10.5, fontweight="bold", color="white"
    )

    for c_idx, day_str in enumerate(sample_days):
        x0 = left_col_w + c_idx + 0.04
        w0 = 0.92
        d_box = patches.FancyBboxPatch(
            (x0, header_y), w0, header_h,
            boxstyle="round,pad=0.02", facecolor="#37474f", edgecolor="none"
        )
        ax.add_patch(d_box)
        ax.text(
            x0 + w0 / 2, header_y + header_h / 2,
            translate_date_short(day_str), ha="center", va="center", fontsize=11, fontweight="bold", color="white"
        )

    palette = {
        "DRY":  {"bg": "#f1f8e9", "bd": "#aed581", "tag_bg": "#558b2f", "tag": "YAĞIŞSIZ"},
        "RAIN": {"bg": "#e3f2fd", "bd": "#64b5f6", "tag_bg": "#1565c0", "tag": "YAĞMUR"},
        "SNOW": {"bg": "#e8eaf6", "bd": "#7986cb", "tag_bg": "#283593", "tag": "KAR"},
        "MIX":  {"bg": "#f3e5f5", "bd": "#ba68c8", "tag_bg": "#6a1b9a", "tag": "FAZ DÖNÜŞÜMÜ"}
    }

    short_loc_names = {
        "Emirdağ": "EMİRDAĞ\n(980 m)",
        "Bolvadin": "BOLVADİN\n(1015 m)",
        "Bayat": "BAYAT\n(1060 m)",
        "Kemerkaya": "KEMERKAYA\n(1150 m)",
        "Avdan (Kemerkaya)": "AVDAN\n(1350 m)"
    }

    for r_idx, loc in enumerate(locations):
        y0 = (n_rows - 1 - r_idx) + 0.06
        cell_h = 0.88
        res = all_results[loc]

        loc_box = patches.FancyBboxPatch(
            (0.05, y0), left_col_w - 0.12, cell_h,
            boxstyle="round,pad=0.02", facecolor="#eceff1", edgecolor="#b0bec5", linewidth=1.3
        )
        ax.add_patch(loc_box)
        cx_loc = 0.05 + (left_col_w - 0.12) / 2
        ax.text(
            cx_loc, y0 + cell_h * 0.62,
            short_loc_names.get(loc, loc.upper()),
            ha="center", va="center", fontsize=10, fontweight="bold", color="#1a252f"
        )
        ax.text(
            cx_loc, y0 + cell_h * 0.20,
            f"Model Uzlaşısı: %{res['consensus_pct']}",
            ha="center", va="center", fontsize=8.2, fontweight="bold", color="#546e7a"
        )

        for c_idx, d in enumerate(res["daily"]):
            x0 = left_col_w + c_idx + 0.04
            w0 = 0.92
            cx = x0 + w0 / 2

            c_type = d.get("card_type", "DRY")
            st = palette.get(c_type, palette["DRY"])

            cell = patches.FancyBboxPatch(
                (x0, y0), w0, cell_h,
                boxstyle="round,pad=0.02", facecolor=st["bg"], edgecolor=st["bd"], linewidth=1.4
            )
            ax.add_patch(cell)

            pill = patches.FancyBboxPatch(
                (x0 + 0.05, y0 + cell_h - 0.21), w0 - 0.10, 0.16,
                boxstyle="round,pad=0.01", facecolor=st["tag_bg"], edgecolor="none"
            )
            ax.add_patch(pill)
            ax.text(
                cx, y0 + cell_h - 0.13,
                st["tag"], ha="center", va="center", fontsize=7.3, fontweight="bold", color="white"
            )

            temp_wind_str = f"{d['t_min']}° / {d['t_max']}°C   •   {d['wind_dir_short']} {d['max_wind']}km/s"
            ax.text(
                cx, y0 + cell_h - 0.34,
                temp_wind_str, ha="center", va="center", fontsize=8.8, fontweight="bold", color="#111111"
            )

            c_lines = d.get("card_lines", ["Yağışsız"])
            if len(c_lines) == 1:
                ax.text(
                    cx, y0 + 0.23,
                    c_lines[0], ha="center", va="center",
                    fontsize=8.6 if c_type != "DRY" else 8.4,
                    fontweight="bold" if c_type != "DRY" else "normal",
                    color="#1a237e" if c_type != "DRY" else "#4e5d52"
                )
            elif len(c_lines) == 2:
                ax.text(cx, y0 + 0.31, c_lines[0], ha="center", va="center", fontsize=8.0, fontweight="bold", color="#1a237e")
                ax.text(cx, y0 + 0.14, c_lines[1], ha="center", va="center", fontsize=8.0, fontweight="bold", color="#4a148c")
            else:
                ax.text(cx, y0 + 0.35, c_lines[0], ha="center", va="center", fontsize=7.4, fontweight="bold", color="#1a237e")
                ax.text(cx, y0 + 0.21, c_lines[1], ha="center", va="center", fontsize=7.4, fontweight="bold", color="#4a148c")
                ax.text(cx, y0 + 0.08, c_lines[2], ha="center", va="center", fontsize=7.4, fontweight="bold", color="#0d47a1")

    plt.tight_layout()
    plt.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close()
    return output_path

def generate_comparison_chart(all_results, output_path="forecast_chart.png"):
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 7.5), sharex=True)
    plt.style.use("seaborn-v0_8-whitegrid")
    
    colors = {
        "Emirdağ": "#1f77b4",
        "Bolvadin": "#d62728",
        "Bayat": "#2ca02c",
        "Kemerkaya": "#ff7f0e",
        "Avdan (Kemerkaya)": "#9467bd"
    }
    
    snow_plotted = False
    for loc, data in all_results.items():
        df = data["hourly"]
        c = colors.get(loc, "#333333")
        ax1.plot(df["time"], df["temp"], label=f"{loc}", color=c, linewidth=2)
        ax2.plot(df["time"], df["precip"], label=f"{loc}", color=c, linewidth=1.8)
        ax2.fill_between(df["time"], df["precip"], color=c, alpha=0.12)
        
        snow_mask = df["snow"] >= 0.1
        if snow_mask.any():
            lbl = "Kar Yağışı Beklentisi (*)" if not snow_plotted else None
            ax2.scatter(
                df.loc[snow_mask, "time"],
                df.loc[snow_mask, "precip"] + 0.03,
                marker="*", s=95, color="#003366", zorder=5, label=lbl
            )
            snow_plotted = True

    ax1.axhline(0, color="#d9534f", linestyle="--", linewidth=1.3, alpha=0.85, label="0°C Donma Sınırı")

    ax1.set_title("Emirdağ • Bolvadin • Bayat • Kemerkaya • Avdan | 5 Günlük Model Konsensüsü", fontsize=11.5, fontweight="bold")
    ax1.set_ylabel("Sıcaklık (°C)")
    ax1.legend(loc="upper right", ncol=2, fontsize=8.5)
    ax1.grid(True, linestyle="--", alpha=0.6)

    ax2.set_ylabel("Yağış (mm/saat)  [ * = Kar ]")
    ax2.set_xlabel("Tarih / Saat (TSİ)")
    ax2.legend(loc="upper right", ncol=2, fontsize=8.5)
    ax2.grid(True, linestyle="--", alpha=0.6)
    
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m %H:%M"))
    fig.autofmt_xdate()
    
    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    plt.close()
    return output_path

def generate_trend_diff_chart(all_results, prev_data, current_slot_label, output_path="trend_diff_chart.png"):
    if not prev_data or "locations" not in prev_data:
        return None

    locations = list(all_results.keys())
    sample_days = [d["date"] for d in all_results[locations[0]]["daily"]]
    if not sample_days:
        return None

    prev_slot_label = prev_data.get("slot_label", "Önceki")
    n_cols = len(sample_days)

    fig, ax = plt.subplots(figsize=(13.5, 4.7))
    ax.set_xlim(0, n_cols)
    ax.set_ylim(0, 4.2)
    ax.axis("off")

    ax.text(
        n_cols / 2, 3.85,
        f"5 GÜNLÜK TAHMİN DEĞİŞİM ÖZETİ  ({prev_slot_label}  ➔  {current_slot_label})",
        ha="center", va="center", fontsize=15, fontweight="bold", color="#1a252f"
    )
    ax.text(
        n_cols / 2, 3.48,
        "Bölge Geneli (Emirdağ • Bolvadin • Bayat • Kemerkaya • Avdan Ortalaması)",
        ha="center", va="center", fontsize=10, color="#666666"
    )

    for c_idx, day_key in enumerate(sample_days):
        old_tmax_list, new_tmax_list = [], []
        old_tmin_list, new_tmin_list = [], []
        old_p_list, new_p_list = [], []
        old_s_list, new_s_list = [], []

        for loc in locations:
            curr_map = {d["date"]: d for d in all_results[loc]["daily"]}
            prev_map = prev_data["locations"].get(loc, {})
            if day_key in curr_map and day_key in prev_map:
                c_d = curr_map[day_key]
                p_d = prev_map[day_key]
                old_tmax_list.append(p_d.get("t_max", c_d["t_max"]))
                new_tmax_list.append(c_d["t_max"])
                old_tmin_list.append(p_d.get("t_min", c_d["t_min"]))
                new_tmin_list.append(c_d["t_min"])
                old_p_list.append(p_d.get("total_precip", c_d["total_precip"]))
                new_p_list.append(c_d["total_precip"])
                old_s_list.append(p_d.get("total_snow", c_d["total_snow"]))
                new_s_list.append(c_d["total_snow"])

        x_left = c_idx + 0.05
        x_center = c_idx + 0.50
        card_w = 0.90

        if not new_tmax_list:
            rect = patches.FancyBboxPatch(
                (x_left, 0.2), card_w, 2.95,
                boxstyle="round,pad=0.03", facecolor="#f4f6f8", edgecolor="#cfd8dc", linewidth=1.5
            )
            ax.add_patch(rect)
            ax.text(x_center, 2.85, translate_date_short(day_key), ha="center", va="center", fontsize=12, fontweight="bold", color="#2c3e50")
            ax.text(x_center, 1.6, "Yeni Gün\nVerisi", ha="center", va="center", fontsize=11, fontweight="bold", color="#7f8c8d")
            continue

        o_tmax = round(np.mean(old_tmax_list))
        n_tmax = round(np.mean(new_tmax_list))
        dt_max = n_tmax - o_tmax

        o_tmin = round(np.mean(old_tmin_list))
        n_tmin = round(np.mean(new_tmin_list))
        dt_min = n_tmin - o_tmin

        o_p = round(float(np.mean(old_p_list)), 1)
        n_p = round(float(np.mean(new_p_list)), 1)
        dp = round(n_p - o_p, 1)

        o_s = round(float(np.mean(old_s_list)), 1)
        n_s = round(float(np.mean(new_s_list)), 1)
        ds = round(n_s - o_s, 1)

        has_snow = (n_s >= 0.2 or o_s >= 0.2)
        if abs(ds) >= 0.3 and has_snow:
            if ds > 0:
                badge = "KAR ARTTI ▲"
                bg_col, bd_col, badge_bg = "#e8f4fd", "#64b5f6", "#1565c0"
            else:
                badge = "KAR AZALDI ▼"
                bg_col, bd_col, badge_bg = "#fff8e1", "#ffd54f", "#ef6c00"
        elif abs(dp) >= 0.3:
            if dp > 0:
                badge = "YAĞIŞ ARTTI ▲"
                bg_col, bd_col, badge_bg = "#e8f4fd", "#64b5f6", "#1565c0"
            else:
                badge = "YAĞIŞ AZALDI ▼"
                bg_col, bd_col, badge_bg = "#fff8e1", "#ffd54f", "#ef6c00"
        elif dt_max >= 1 or dt_min >= 1:
            badge = "HAVA ISINDI ▲"
            bg_col, bd_col, badge_bg = "#ffebee", "#ef9a9a", "#c62828"
        elif dt_max <= -1 or dt_min <= -1:
            badge = "HAVA SOĞUDU ▼"
            bg_col, bd_col, badge_bg = "#e3f2fd", "#90caf9", "#0277bd"
        else:
            badge = "DEĞİŞMEDİ ✔"
            bg_col, bd_col, badge_bg = "#e8f5e9", "#a5d6a7", "#2e7d32"

        card = patches.FancyBboxPatch(
            (x_left, 0.18), card_w, 3.0,
            boxstyle="round,pad=0.03", facecolor=bg_col, edgecolor=bd_col, linewidth=1.8
        )
        ax.add_patch(card)

        ax.text(x_center, 2.92, translate_date_short(day_key), ha="center", va="center", fontsize=12, fontweight="bold", color="#1a252f")

        pill = patches.FancyBboxPatch(
            (x_left + 0.06, 2.38), card_w - 0.12, 0.34,
            boxstyle="round,pad=0.02", facecolor=badge_bg, edgecolor="none"
        )
        ax.add_patch(pill)
        ax.text(x_center, 2.55, badge, ha="center", va="center", fontsize=9.5, fontweight="bold", color="white")

        ax.text(x_center, 2.02, "SICAKLIK (Gece/Gündüz)", ha="center", va="center", fontsize=8, fontweight="bold", color="#555555")
        temp_str = f"{o_tmin}°/{o_tmax}° ➔ {n_tmin}°/{n_tmax}°"
        ax.text(x_center, 1.72, temp_str, ha="center", va="center", fontsize=10.8, fontweight="bold", color="#111111")

        t_diff_parts = []
        if abs(dt_max) >= 1:
            t_diff_parts.append(f"Gündüz {'▲+' if dt_max > 0 else '▼'}{dt_max}°")
        if abs(dt_min) >= 1:
            t_diff_parts.append(f"Gece {'▲+' if dt_min > 0 else '▼'}{dt_min}°")
        t_sub = " | ".join(t_diff_parts) if t_diff_parts else "Sıcaklık aynı"
        ax.text(x_center, 1.44, t_sub, ha="center", va="center", fontsize=8.5, fontweight="bold", color="#333333")

        ax.plot([x_left + 0.08, x_left + card_w - 0.08], [1.22, 1.22], color=bd_col, linewidth=1, alpha=0.8)

        if has_snow:
            ax.text(x_center, 0.98, "KAR BEKLENTİSİ", ha="center", va="center", fontsize=8, fontweight="bold", color="#555555")
            p_str = f"{o_s}cm ➔ {n_s}cm"
            diff_sub = f"{'▲ +' if ds > 0 else '▼ '}{ds} cm" if abs(ds) >= 0.2 else "Miktar aynı"
        else:
            ax.text(x_center, 0.98, "YAĞIŞ BEKLENTİSİ", ha="center", va="center", fontsize=8, fontweight="bold", color="#555555")
            p_str = f"{o_p}mm ➔ {n_p}mm"
            diff_sub = f"{'▲ +' if dp > 0 else '▼ '}{dp} mm" if abs(dp) >= 0.2 else "Miktar aynı"

        ax.text(x_center, 0.68, p_str, ha="center", va="center", fontsize=10.8, fontweight="bold", color="#111111")
        ax.text(x_center, 0.40, diff_sub, ha="center", va="center", fontsize=8.8, fontweight="bold", color=badge_bg)

    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close()
    return output_path