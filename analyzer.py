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

    # Bugünün Saatlik Analizi (İlk 18 saatlik gündüz/akşam dilimi: 07:00 - 24:00)
    today_date = res["time"].iloc[0].date()
    today_df = res[res["time"].dt.date == today_date].copy()
    
    # Yağış olan saatleri tespit et (precip >= 0.1 mm)
    rainy_rows = today_df[today_df["precip"] >= 0.1]
    rainy_hours_list = [
        f"{row['time'].strftime('%H:%M')} ({round(row['precip'], 1)} mm)"
        for _, row in rainy_rows.iterrows()
    ]
    
    # 3 saatlik periyotlarla temiz gün içi akış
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

    # 3 Günlük Özet Tablosu
    res["date_str"] = res["time"].dt.strftime("%d.%m (%a)")
    daily_summary = []
    for day, group in res.groupby("date_str", sort=False):
        if len(daily_summary) >= 3:
            break
        tot_p = round(group["precip"].sum(), 1)
        tot_s = round(group["snow"].sum(), 1)
        icon = get_weather_icon(tot_p, tot_s, group["temp"].min())
        daily_summary.append({
            "date": day,
            "icon": icon,
            "t_min": round(group["temp"].min()),
            "t_max": round(group["temp"].max()),
            "total_precip": tot_p,
            "total_snow": tot_s,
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
    """Görsel karmaşadan arındırılmış, yüksek okunaklı 3 günlük sıcaklık ve yağış grafiği."""
    plt.rcParams["font.sans-serif"] = "DejaVu Sans"
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 7.5), sharex=True, gridspec_kw={"height_ratios": [1.1, 1]})
    fig.patch.set_facecolor("#ffffff")
    
    colors = {"Emirdağ": "#005b96", "Bolvadin": "#d9534f", "Bayat": "#2e8b57"}
    offsets = {"Emirdağ": -0.03, "Bolvadin": 0.0, "Bayat": 0.03}
    
    for loc, data in all_results.items():
        df = data["hourly"]
        # Sıcaklık eğrisi
        ax1.plot(df["time"], df["temp"], label=loc, color=colors[loc], linewidth=2.4)
        
        # Yağış çubukları (üst üste binmemesi için hafif kaydırılmış çubuk grafik)
        shifted_time = df["time"] + pd.to_timedelta(offsets[loc] * 24, unit="h")
        bars = ax2.bar(shifted_time, df["precip"], width=0.035, label=loc, color=colors[loc], alpha=0.85)
        
        # Sadece belirgin yağış (>= 0.2 mm) olan çubukların üzerine değer yaz
        for bar, val in zip(bars, df["precip"]):
            if val >= 0.2:
                ax2.text(
                    bar.get_x() + bar.get_width() / 2,
                    bar.get_height() + 0.03,
                    f"{val:.1f}",
                    ha="center", va="bottom", fontsize=7.5, fontweight="bold", color=colors[loc]
                )

    # Üst Panel Ayarları (Sıcaklık)
    ax1.set_title("Emirdağ • Bolvadin • Bayat | 3 Günlük Sıcaklık ve Yağış Analizi", fontsize=13, fontweight="bold", pad=12, color="#222222")
    ax1.set_ylabel("Sıcaklık (°C)", fontsize=10, fontweight="bold", color="#333333")
    ax1.legend(loc="upper right", frameon=True, facecolor="#f8f9fa", fontsize=10)
    ax1.grid(True, linestyle=":", alpha=0.6, color="#bbbbbb")
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    # Alt Panel Ayarları (Yağış)
    ax2.set_ylabel("Yağış (mm/sa)", fontsize=10, fontweight="bold", color="#333333")
    ax2.set_xlabel("Gün ve Saat (TSİ)", fontsize=10, fontweight="bold", color="#333333")
    ax2.set_ylim(0, max(1.0, ax2.get_ylim()[1] * 1.25))
    ax2.grid(True, linestyle=":", alpha=0.6, color="#bbbbbb")
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    
    # X Ekseni Tarih Formatı (Her 6 saatte bir temiz etiket)
    ax2.xaxis.set_major_locator(mdates.HourLocator(byhour=[0, 6, 12, 18]))
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m\n%H:%M"))
    ax2.tick_params(axis="x", labelsize=9)
    
    plt.tight_layout()
    plt.savefig(output_path, dpi=180)
    plt.close()
    return output_path
