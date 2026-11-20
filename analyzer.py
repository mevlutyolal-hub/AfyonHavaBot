import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

WEIGHTS = {
    "ecmwf": 0.45,
    "icon": 0.35,
    "gfs": 0.20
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

def analyze_location(df):
    res = pd.DataFrame()
    res["time"] = df["time"]
    
    res["temp"] = (
        df["temperature_2m_ecmwf_ifs025"] * WEIGHTS["ecmwf"] +
        df["temperature_2m_icon_seamless"] * WEIGHTS["icon"] +
        df["temperature_2m_gfs_seamless"] * WEIGHTS["gfs"]
    )
    res["precip"] = (
        df["precipitation_ecmwf_ifs025"].fillna(0) * WEIGHTS["ecmwf"] +
        df["precipitation_icon_seamless"].fillna(0) * WEIGHTS["icon"] +
        df["precipitation_gfs_seamless"].fillna(0) * WEIGHTS["gfs"]
    )
    res["snow"] = (
        df["snowfall_ecmwf_ifs025"].fillna(0) * WEIGHTS["ecmwf"] +
        df["snowfall_icon_seamless"].fillna(0) * WEIGHTS["icon"] +
        df["snowfall_gfs_seamless"].fillna(0) * WEIGHTS["gfs"]
    )
    res["wind"] = (
        df["wind_speed_10m_ecmwf_ifs025"].fillna(0) * WEIGHTS["ecmwf"] +
        df["wind_speed_10m_icon_seamless"].fillna(0) * WEIGHTS["icon"] +
        df["wind_speed_10m_gfs_seamless"].fillna(0) * WEIGHTS["gfs"]
    )

    # Model Uzlaşı Hesabı
    p_ecmwf = df["precipitation_ecmwf_ifs025"].fillna(0) > 0.1
    p_icon = df["precipitation_icon_seamless"].fillna(0) > 0.1
    p_gfs = df["precipitation_gfs_seamless"].fillna(0) > 0.1
    agreement_hours = ((p_ecmwf == p_icon) & (p_icon == p_gfs)).mean() * 100

    # Bugünün Saatlik Analizi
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

    # 1-2 Saat İçinde Yağış Alarmı Kontrolü
    next_2h_precip = res["precip"].iloc[0:2].max()
    models_agree_rain_now = (
        int(df["precipitation_ecmwf_ifs025"].iloc[0:2].max() >= 0.15) +
        int(df["precipitation_icon_seamless"].iloc[0:2].max() >= 0.15) +
        int(df["precipitation_gfs_seamless"].iloc[0:2].max() >= 0.15)
    )
    rain_alert = (next_2h_precip >= 0.2) or (models_agree_rain_now >= 2)

    # 3 Günlük Özet Tablosu (Yağış başlangıç saati dahil)
    res["date_str"] = res["time"].dt.strftime("%d.%m (%a)")
    daily_summary = []
    for day, group in res.groupby("date_str", sort=False):
        if len(daily_summary) >= 3:
            break
        tot_p = round(group["precip"].sum(), 1)
        tot_s = round(group["snow"].sum(), 1)
        icon = get_weather_icon(tot_p, tot_s, group["temp"].min())
        
        # O gün içinde yağış varsa başlangıç saatini bul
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
    """İlk versiyondaki çizgili ve yarı saydam dolgulu 72 saatlik karşılaştırma grafiği."""
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 7), sharex=True)
    plt.style.use("seaborn-v0_8-whitegrid")
    
    colors = {"Emirdağ": "#1f77b4", "Bolvadin": "#d62728", "Bayat": "#2ca02c"}
    
    for loc, data in all_results.items():
        df = data["hourly"]
        ax1.plot(df["time"], df["temp"], label=f"{loc} Sıcaklık (°C)", color=colors[loc], linewidth=2)
        ax2.plot(df["time"], df["precip"], label=f"{loc} Yağış (mm/sa)", color=colors[loc], linewidth=1.8)
        ax2.fill_between(df["time"], df["precip"], color=colors[loc], alpha=0.15)

    ax1.set_title("Emirdağ - Bolvadin - Bayat | 3 Günlük Çoklu Model Konsensüsü (ECMWF + ICON + GFS)", fontsize=12, fontweight="bold")
    ax1.set_ylabel("Sıcaklık (°C)")
    ax1.legend(loc="upper right")
    ax1.grid(True, linestyle="--", alpha=0.6)

    ax2.set_ylabel("Yağış (mm/saat)")
    ax2.set_xlabel("Tarih / Saat (TSİ)")
    ax2.legend(loc="upper right")
    ax2.grid(True, linestyle="--", alpha=0.6)
    
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m %H:%M"))
    fig.autofmt_xdate()
    
    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    plt.close()
    return output_path
