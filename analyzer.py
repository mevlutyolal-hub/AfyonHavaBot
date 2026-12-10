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
    """
    Bir saatlik dilimdeki yağışın fazını belirler:
    - 'NONE': Yağış yok
    - 'SNOW': Saf kar
    - 'MIX': Karla karışık yağmur / sulu kar (KKY)
    - 'RAIN': Yağmur
    """
    p = float(row["precip"])
    s = float(row["snow"])
    r = float(row["rain"])
    t = float(row["temp"])

    if p < 0.1 and s < 0.05:
        return "NONE"

    # Hem kar hem yağmur bileşeni varsa veya sıcaklık 0.5°C - 2.8°C sınırındaysa KKY
    if s >= 0.05 and r >= 0.15:
        return "MIX"
    if s >= 0.05 and 0.8 <= t <= 2.8:
        return "MIX"
    if s >= 0.05 and t < 0.8:
        return "SNOW"
    return "RAIN"

def build_phase_timeline_text(group):
    """
    Gün içindeki saatlik yağışları fazlarına (Kar -> KKY -> Yağmur) ayırarak
    hangi saatler arasında ne yağacağını okunaklı özetler.
    """
    phases = []
    for _, row in group.iterrows():
        ph = classify_hourly_phase(row)
        if ph == "NONE":
            continue
        h_str = row["time"].strftime("%H:%M")
        p_val = float(row["precip"])
        s_val = float(row["snow"])
        r_val = float(row["rain"])

        if phases and phases[-1]["phase"] == ph:
            phases[-1]["end_h"] = h_str
            phases[-1]["precip"] += p_val
            phases[-1]["snow"] += s_val
            phases[-1]["rain"] += r_val
        else:
            phases.append({
                "phase": ph,
                "start_h": h_str,
                "end_h": h_str,
                "precip": p_val,
                "snow": s_val,
                "rain": r_val
            })

    if not phases:
        return "Yağışsız", False

    # Tek faz varsa klasik sade görünüm
    unique_phases = {p["phase"] for p in phases}
    if len(phases) == 1 and len(unique_phases) == 1:
        ph_item = phases[0]
        win = ph_item["start_h"] if ph_item["start_h"] == ph_item["end_h"] else f"{ph_item['start_h']}–{ph_item['end_h']}"
        if ph_item["phase"] == "SNOW":
            return f"❄️{round(ph_item['snow'], 1)}cm <b>({win})</b>", False
        elif ph_item["phase"] == "MIX":
            return f"🌨KKY {round(ph_item['precip'], 1)}mm <b>({win})</b>", True
        else:
            return f"💧{round(ph_item['precip'], 1)}mm <b>({win})</b>", False

    # Çoklu faz dönüşümü (Örn: Kar -> KKY -> Yağmur)
    segments = []
    for item in phases:
        win = item["start_h"] if item["start_h"] == item["end_h"] else f"{item['start_h']}–{item['end_h']}"
        if item["phase"] == "SNOW":
            amt = f"{round(item['snow'], 1)}cm" if item["snow"] >= 0.1 else f"{round(item['precip'], 1)}mm"
            segments.append(f"❄️Kar {amt} ({win})")
        elif item["phase"] == "MIX":
            segments.append(f"🌨KKY {round(item['precip'], 1)}mm ({win})")
        else:
            segments.append(f"🌧Yağmur {round(item['precip'], 1)}mm ({win})")

    return " ➔ ".join(segments), True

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
    
    hourly_blocks = []
    for _, row in today_df.iloc[::3].iterrows():
        ph = classify_hourly_phase(row)
        icon = get_weather_icon(row["precip"], row["snow"], row["temp"], is_mixed=(ph == "MIX"))
        h_str = row["time"].strftime("%H:%M")
        t_str = f"{round(row['temp'])}°C"
        _, w_short = deg_to_turkish_wind(row["wind_dir"])
        p_val = round(row["precip"], 1)
        if p_val >= 0.1:
            p_icon = "❄️" if ph == "SNOW" else ("🌨" if ph == "MIX" else "💧")
            hourly_blocks.append(f"<b>{h_str}</b> {icon} {t_str} ({w_short}) <b>[{p_icon}{p_val}mm]</b>")
        else:
            hourly_blocks.append(f"{h_str} {icon} {t_str} <i>({w_short})</i>")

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
        
        phase_text, has_mixed_shift = build_phase_timeline_text(group)
        icon = get_weather_icon(tot_p, tot_s, group["temp"].min(), is_mixed=has_mixed_shift)
        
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
            "phase_text": phase_text,
            "max_wind": round(group["wind"].max()),
            "wind_dir_short": dom_w_short,
            "min_freezing_m": round(group["freezing_level"].min())
        })

    return {
        "hourly": res,
        "today_blocks": hourly_blocks,
        "rainy_hours": rainy_hours_list,
        "daily": daily_summary,
        "consensus_pct": round(agreement_hours),
        "rain_alert": rain_alert,
        "next_2h_precip": round(next_2h_precip, 2)
    }

def _classify_front_type(ref_df, day_indices):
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

    before_t = win.iloc[:mid]["temp"].mean()
    after_t = win.iloc[mid:]["temp"].mean()
    dt = after_t - before_t

    p_min_idx = win["pressure"].idxmin()
    p_before = win.loc[:p_min_idx, "pressure"]
    p_after = win.loc[p_min_idx:, "pressure"]
    p_drop = (p_before.iloc[0] - p_before.min()) if len(p_before) > 1 else 0.0
    p_rise = (p_after.iloc[-1] - p_after.min()) if len(p_after) > 1 else 0.0

    if (is_southerly(before_w) and is_northerly(after_w)) or (dt <= -2.0 and p_rise >= 1.5):
        _, w_after_short = deg_to_turkish_wind(after_w)
        return (
            f"<b>soğuk cephe geçişi</b> (yağışla birlikte rüzgar {w_after_short} yönüne dönüp "
            f"basınç yükselirken sıcaklığı düşürüyor)"
        )

    if (dt >= 2.0 and is_southerly(after_w)) or (is_northerly(before_w) and is_southerly(after_w) and dt >= 1.0):
        return (
            f"<b>sıcak cephe geçişi</b> (güneyli ılık ve nemli hava kütlesinin soğuk hava üzerine "
            f"tırmanmasıyla oluşuyor, yağış sonrası hava ılımanlaşıyor)"
        )

    if p_drop >= 2.0 or is_southerly(before_w):
        return (
            f"<b>alçak basınç (siklonik) cephe sistemi</b> (güneyli nem taşınımı ve basınç düşüşüyle "
            f"beslenen ılıman yağış geçişi)"
        )

    return "<b>yerel/konvektif yağış geçişi</b>"

def _detect_day_phase_shift_note(grp):
    """Gün içinde kar -> yağmur veya yağmur -> kar dönüşümü varsa saatini sinoptik yoruma ekler."""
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
                turn_h = seq[rain_idx][1]
                return f" Sabah/gece <b>kar</b> olarak başlayan yağış, ısınmayla birlikte saat <b>{turn_h}</b> itibarıyla sulu kar/yağmura dönüyor."
            else:
                turn_h = seq[snow_idx][1]
                return f" Yağmur olarak başlayan yağış, soğumayla birlikte saat <b>{turn_h}</b> itibarıyla kara çeviriyor."
    return ""

def generate_synoptic_commentary(all_results):
    ref_df = all_results["Emirdağ"]["hourly"].copy()
    avdan_df = all_results["Avdan (Kemerkaya)"]["hourly"].copy()

    ref_df["day_label"] = ref_df["time"].dt.strftime("%d.%m (%a)").apply(translate_date_short)
    avdan_df["day_label"] = avdan_df["time"].dt.strftime("%d.%m (%a)").apply(translate_date_short)

    days_stats = []
    for day_lbl, grp in ref_df.groupby("day_label", sort=False):
        if len(days_stats) >= 5:
            break
        u = np.sin(np.deg2rad(grp["wind_dir"])).mean()
        v = np.cos(np.deg2rad(grp["wind_dir"])).mean()
        dom_deg = (np.rad2deg(np.arctan2(u, v)) + 360.0) % 360.0
        w_name, w_short = deg_to_turkish_wind(dom_deg)

        avdan_grp = avdan_df[avdan_df["day_label"] == day_lbl]
        rain_mask = avdan_grp["precip"] >= 0.1
        min_freeze_rain = float(avdan_grp.loc[rain_mask, "freezing_level"].min()) if rain_mask.any() else 9999.0

        days_stats.append({
            "label": day_lbl,
            "short_day": day_lbl.split(" ")[0],
            "indices": grp.index.tolist(),
            "grp": grp,
            "deg": dom_deg,
            "w_name": w_name,
            "w_short": w_short,
            "is_north": is_northerly(dom_deg),
            "is_south": is_southerly(dom_deg),
            "t_mean": float(grp["temp"].mean()),
            "t_max": float(grp["temp"].max()),
            "t_min": float(grp["temp"].min()),
            "precip": float(grp["precip"].sum()),
            "snow": float(grp["snow"].sum()),
            "pressure": float(grp["pressure"].mean()),
            "min_freeze_rain": min_freeze_rain
        })

    if not days_stats:
        return "5 günlük sinoptik veri hazırlanamadı."

    notes = []

    first = days_stats[0]
    south_turn_day = next((d for d in days_stats[1:] if d["is_south"]), None)
    north_turn_day = next((d for d in days_stats[1:] if d["is_north"]), None)

    if first["is_north"] and south_turn_day:
        idx_s = days_stats.index(south_turn_day)
        after_temps = [d["t_max"] for d in days_stats[idx_s:]]
        temp_gain = round(max(after_temps) - first["t_max"], 1)
        gain_txt = f"gündüz sıcaklıklarını <b>+{temp_gain}°C</b> yükselterek ılımanlaştıracak" if temp_gain >= 2.0 else "soğuk havayı kırarak sıcaklıkları artıracak"

        future_rain_after_south = [d for d in days_stats[idx_s:] if d["precip"] >= 0.5]
        moisture_txt = (
            f" ve Akdeniz/Ege üzerinden nem koridoru açarak <b>{future_rain_after_south[0]['label']}</b> günkü yağış sistemine nem taşıyacak"
            if future_rain_after_south else ""
        )

        notes.append(
            f"Başlangıçta <b>{first['w_name']}</b> ile soğuk ve kuru hava hakimken; "
            f"<b>{south_turn_day['label']}</b> günü rüzgarın <b>{south_turn_day['w_name']}</b> yönüne dönmesi "
            f"{gain_txt}{moisture_txt}."
        )
    elif first["is_south"] and north_turn_day:
        idx_n = days_stats.index(north_turn_day)
        temp_drop = round(days_stats[idx_n]["t_max"] - first["t_max"], 1)
        notes.append(
            f"Başlangıçta <b>{first['w_name']}</b> ile ılıman ve nemli hava etkiliyken; "
            f"<b>{north_turn_day['label']}</b> günü rüzgarın <b>{north_turn_day['w_name']}</b> yönüne kırılmasıyla "
            f"nem taşınımı kesilip sıcaklıklar ({temp_drop}°C) düşüşe geçiyor."
        )
    else:
        notes.append(
            f"5 günlük süreçte bölge genelinde ağırlıklı olarak <b>{first['w_name']}</b> akışı etkili."
        )

    temp_jumps = []
    for i in range(1, len(days_stats)):
        dt = round(days_stats[i]["t_mean"] - days_stats[i - 1]["t_mean"], 1)
        if dt >= 3.0:
            temp_jumps.append(f"<b>{days_stats[i]['label']}</b> (+{dt}°C belirgin ısınma)")
        elif dt <= -3.0:
            temp_jumps.append(f"<b>{days_stats[i]['label']}</b> ({dt}°C ani soğuma)")

    if temp_jumps:
        notes.append(f"🌡 <b>Sıcaklık Kırılması:</b> {', '.join(temp_jumps)}.")

    rainy_days = [d for d in days_stats if d["precip"] >= 0.4 or d["snow"] >= 0.3]
    if rainy_days:
        front_descriptions = []
        for d in rainy_days:
            front_type = _classify_front_type(ref_df, d["indices"])
            phase_shift_txt = _detect_day_phase_shift_note(d["grp"])
            if d["min_freeze_rain"] <= 1450 or d["snow"] >= 0.3:
                elev_note = f" (0°C sınırı {int(d['min_freeze_rain'])} m'ye indiği için <b>Kemerkaya ve Avdan</b> yükseklerinde kar/sulu kar)"
            else:
                elev_note = f" (0°C sınırı {int(d['min_freeze_rain'])} m üzerinde olduğundan ovada ağırlıklı <b>yağmur</b>)"

            front_descriptions.append(
                f"<b>{d['label']}</b> (~{round(d['precip'], 1)} mm): {front_type}{elev_note}{phase_shift_txt}"
            )
        notes.append("🌧 <b>Yağış & Cephe Analizi:</b> " + " | ".join(front_descriptions) + ".")
    else:
        avg_p = round(np.mean([d["pressure"] for d in days_stats]), 1)
        notes.append(f"☀️ 5 gün boyunca yüksek basınç ({avg_p} hPa) hakim; cephesel yağış yok, gece ayaz/don riskine dikkat.")

    return " ".join(notes)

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