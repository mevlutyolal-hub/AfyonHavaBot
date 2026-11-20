import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

# Model ağırlıkları (İç Anadolu sinoptik tutarlılığına göre)
WEIGHTS = {
    "ecmwf": 0.45,
    "icon": 0.35,
    "gfs": 0.20
}

def analyze_location(df):
    """Saatlik verilerden ağırlıklı konsensüs ve uzlaşı oranı hesaplar."""
    res = pd.DataFrame()
    res["time"] = df["time"]
    
    # Ağırlıklı Sıcaklık
    res["temp"] = (
        df["temperature_2m_ecmwf_ifs025"] * WEIGHTS["ecmwf"] +
        df["temperature_2m_icon_seamless"] * WEIGHTS["icon"] +
        df["temperature_2m_gfs_seamless"] * WEIGHTS["gfs"]
    )
    
    # Ağırlıklı Yağış (mm)
    res["precip"] = (
        df["precipitation_ecmwf_ifs025"].fillna(0) * WEIGHTS["ecmwf"] +
        df["precipitation_icon_seamless"].fillna(0) * WEIGHTS["icon"] +
        df["precipitation_gfs_seamless"].fillna(0) * WEIGHTS["gfs"]
    )
    
    # Ağırlıklı Kar (cm)
    res["snow"] = (
        df["snowfall_ecmwf_ifs025"].fillna(0) * WEIGHTS["ecmwf"] +
        df["snowfall_icon_seamless"].fillna(0) * WEIGHTS["icon"] +
        df["snowfall_gfs_seamless"].fillna(0) * WEIGHTS["gfs"]
    )
    
    # Rüzgar (km/s)
    res["wind"] = (
        df["wind_speed_10m_ecmwf_ifs025"].fillna(0) * WEIGHTS["ecmwf"] +
        df["wind_speed_10m_icon_seamless"].fillna(0) * WEIGHTS["icon"] +
        df["wind_speed_10m_gfs_seamless"].fillna(0) * WEIGHTS["gfs"]
    )

    # Model Uzlaşı Hesabı (Yağış tahmini açısından 3 modelin ortak hareketi)
    p_ecmwf = df["precipitation_ecmwf_ifs025"].fillna(0) > 0.1
    p_icon = df["precipitation_icon_seamless"].fillna(0) > 0.1
    p_gfs = df["precipitation_gfs_seamless"].fillna(0) > 0.1
    
    agreement_hours = ((p_ecmwf == p_icon) & (p_icon == p_gfs)).mean() * 100
    
    # 1-2 Saat İçinde Yağış Kontrolü (Alarm için)
    # Önümüzdeki 2 saatlik dilimde (index 0 ve 1) en az 2 model yağış veriyorsa veya ortalama >= 0.2 mm ise
    next_2h_precip = res["precip"].iloc[0:2].max()
    models_agree_rain_now = (
        int(df["precipitation_ecmwf_ifs025"].iloc[0:2].max() >= 0.15) +
        int(df["precipitation_icon_seamless"].iloc[0:2].max() >= 0.15) +
        int(df["precipitation_gfs_seamless"].iloc[0:2].max() >= 0.15)
    )
    
    rain_alert = (next_2h_precip >= 0.2) or (models_agree_rain_now >= 2)
    
    # Günlük Özet Tablosu (3 Gün)
    res["date"] = res["time"].dt.strftime("%d.%m (%a)")
    daily_summary = []
    for day, group in res.groupby("date", sort=False):
        if len(daily_summary) >= 3:
            break
        daily_summary.append({
            "date": day,
            "t_min": round(group["temp"].min(), 1),
            "t_max": round(group["temp"].max(), 1),
            "total_precip": round(group["precip"].sum(), 1),
            "total_snow": round(group["snow"].sum(), 1),
            "max_wind": round(group["wind"].max(), 0)
        })
        
    return {
        "hourly": res,
        "daily": daily_summary,
        "consensus_pct": round(agreement_hours),
        "rain_alert": rain_alert,
        "next_2h_precip": round(next_2h_precip, 2),
        "rain_start_time": res["time"].iloc[0].strftime("%H:%M")
    }

def generate_comparison_chart(all_results, output_path="forecast_chart.png"):
    """3 ilçe için 72 saatlik sıcaklık ve yağış karşılaştırma grafiği oluşturur."""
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