import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

MODEL_WEIGHTS = {
    "ecmwf_ifs025": 0.30,
    "ecmwf_aifs025": 0.25,
    "icon_seamless": 0.20,
    "meteofrance_arpege_europe": 0.15,
    "gfs_seamless": 0.10
}

def get_weather_icon(precip, snow, temp):
    if snow >= 0.2:
        return "❄️"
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

def analyze_location(df):
    res = pd.DataFrame()
    res["time"] = df["time"]
    
    res["temp"] = weighted_combine(df, "temperature_2m", fill_zero=False)
    res["precip"] = weighted_combine(df, "precipitation", fill_zero=True)
    res["snow"] = weighted_combine(df, "snowfall", fill_zero=True)
    res["wind"] = weighted_combine(df, "wind_speed_10m", fill_zero=True)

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
    rainy_hours_list = [
        f"{row['time'].strftime('%H:%M')} ({round(row['precip'], 1)} mm)"
        for _, row in rainy_rows.iterrows()
    ]
    
    hourly_blocks = []
    for _, row in today_df.iloc[::3].iterrows():
        icon = get_weather_icon(row["precip"], row["snow"], row["temp"])
        h_str = row["time"].strftime("%H:%M")
        t_str = f"{round(row['temp'])}°C"
        p_val = round(row["precip"], 1)
        if p_val >= 0.1:
            hourly_blocks.append(f"<b>{h_str}</b> {icon} {t_str} <b>[💧{p_val}mm]</b>")
        else:
            hourly_blocks.append(f"{h_str} {icon} {t_str}")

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
        if len(daily_summary) >= 3:
            break
        tot_p = round(group["precip"].sum(), 1)
        tot_s = round(group["snow"].sum(), 1)
        icon = get_weather_icon(tot_p, tot_s, group["temp"].min())
        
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
            "max_wind": round(group["wind"].max())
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

def generate_comparison_chart(all_results, output_path="forecast_chart.png"):
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 7.5), sharex=True)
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
        
        # Kar yağışı olan saatleri grafikte işaretle
        snow_mask = df["snow"] >= 0.1
        if snow_mask.any():
            lbl = "Kar Yağışı Beklentisi (*)" if not snow_plotted else None
            ax2.scatter(
                df.loc[snow_mask, "time"],
                df.loc[snow_mask, "precip"] + 0.03,
                marker="*", s=95, color="#003366", zorder=5, label=lbl
            )
            snow_plotted = True

    # 0°C Donma Sınırı Referans Çizgisi
    ax1.axhline(0, color="#d9534f", linestyle="--", linewidth=1.3, alpha=0.85, label="0°C Donma Sınırı")

    ax1.set_title("Emirdağ • Bolvadin • Bayat • Kemerkaya • Avdan | 5 Model Konsensüsü", fontsize=11.5, fontweight="bold")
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
