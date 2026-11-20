import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import pytz

# İlçe ve Yerel Nokta Koordinatları
LOCATIONS = {
    "Emirdağ": {
        "lat": 39.0197,
        "lon": 31.1500,
        "meteologix_url": "https://meteologix.com/tr/forecast/315726-emirdag",
        "wetterzentrale_url": "https://www.wetterzentrale.de/en/show_diagrams.php?model=gfs&var=201&geoid=118673"
    },
    "Bolvadin": {
        "lat": 38.7111,
        "lon": 31.0486,
        "meteologix_url": "https://meteologix.com/tr/forecast/320977-bolvadin",
        "wetterzentrale_url": "https://www.wetterzentrale.de/en/show_diagrams.php?model=gfs&var=201&geoid=118669"
    },
    "Bayat": {
        "lat": 38.9831,
        "lon": 30.9247,
        "meteologix_url": "https://meteologix.com/tr/forecast/321772-bayat",
        "wetterzentrale_url": "https://www.wetterzentrale.de/en/show_diagrams.php?model=gfs&var=201&geoid=118668"
    },
    "Kemerkaya": {
        "lat": 38.9036,
        "lon": 31.1064,
        "meteologix_url": "https://meteologix.com/tr/forecast/307512-kemerkaya",
        "wetterzentrale_url": "https://www.wetterzentrale.de/en/show_diagrams.php?model=gfs&var=201&geoid=118669"
    },
    "Avdan (Kemerkaya)": {
        "lat": 38.9265,
        "lon": 31.1245,
        "meteologix_url": "https://meteologix.com/tr/forecast/307512-kemerkaya",
        "wetterzentrale_url": "https://www.wetterzentrale.de/en/show_diagrams.php?model=gfs&var=201&geoid=118669"
    }
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
}

def get_retry_session():
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=2,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"]
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session

def check_web_sources(location_name):
    info = LOCATIONS[location_name]
    source_status = {"meteologix": False, "wetterzentrale": False}
    session = get_retry_session()
    
    try:
        r_mlx = session.get(info["meteologix_url"], headers=HEADERS, timeout=20)
        if r_mlx.status_code == 200:
            soup = BeautifulSoup(r_mlx.text, "html.parser")
            if soup.title:
                source_status["meteologix"] = True
    except Exception:
        pass

    try:
        r_wz = session.get(info["wetterzentrale_url"], headers=HEADERS, timeout=20)
        if r_wz.status_code == 200:
            source_status["wetterzentrale"] = True
    except Exception:
        pass

    return source_status

def fetch_climate_normals(location_name, target_date):
    """
    1991-2020 (30 yıllık WMO periyodu) ERA5-Land arşivinden o güne (±2 gün) ait
    uzun yıllar en düşük/en yüksek sıcaklık ve ortalama günlük yağış değerlerini hesaplar.
    """
    info = LOCATIONS[location_name]
    lat, lon = info["lat"], info["lon"]
    session = get_retry_session()

    url = (
        f"https://archive-api.open-meteo.com/v1/archive?"
        f"latitude={lat}&longitude={lon}"
        f"&start_date=1991-01-01&end_date=2020-12-31"
        f"&daily=temperature_2m_min,temperature_2m_max,precipitation_sum"
        f"&timezone=Europe%2FIstanbul"
    )
    try:
        r = session.get(url, timeout=30)
        r.raise_for_status()
        daily = r.json()["daily"]
        
        df = pd.DataFrame({
            "date": pd.to_datetime(daily["time"]),
            "t_min": daily["temperature_2m_min"],
            "t_max": daily["temperature_2m_max"],
            "precip": daily["precipitation_sum"]
        })
        
        # Hedef günün yıl içindeki sırası (day of year) ±2 günlük klimatolojik pencere
        target_doy = target_date.timetuple().tm_yday
        doy = df["date"].dt.dayofyear
        diff = np.abs(doy - target_doy)
        diff = np.minimum(diff, 365 - diff)
        
        window_df = df[diff <= 2]
        
        norm_tmin = round(float(window_df["t_min"].mean()), 1)
        norm_tmax = round(float(window_df["t_max"].mean()), 1)
        # Uzun yıllar günlük ortalama yağış miktarı (mm/gün)
        norm_precip = round(float(window_df["precip"].mean()), 1)
        
        return {
            "norm_tmin": norm_tmin,
            "norm_tmax": norm_tmax,
            "norm_precip": norm_precip
        }
    except Exception:
        return None

def fetch_multimodel_data(location_name):
    """
    5 yüksek tutarlıklı modeli (ECMWF IFS, ECMWF AIFS, ICON-EU, ARPEGE 10km, GFS)
    72 saatlik periyot ve yerel kot düzeltmesiyle çeker.
    """
    info = LOCATIONS[location_name]
    lat, lon = info["lat"], info["lon"]
    session = get_retry_session()
    
    models = "ecmwf_ifs025,ecmwf_aifs025,icon_seamless,meteofrance_arpege_europe,gfs_seamless"
    
    url = (
        f"https://api.open-meteo.com/v1/forecast?"
        f"latitude={lat}&longitude={lon}"
        f"&hourly=temperature_2m,precipitation,rain,snowfall,weather_code,wind_speed_10m"
        f"&models={models}"
        f"&timezone=Europe%2FIstanbul"
        f"&forecast_days=4"
    )
    
    response = session.get(url, timeout=45)
    response.raise_for_status()
    data = response.json()
    
    hourly = data["hourly"]
    df = pd.DataFrame(hourly)
    df["time"] = pd.to_datetime(df["time"])
    
    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz).replace(tzinfo=None, minute=0, second=0, microsecond=0)
    
    df = df[df["time"] >= now].head(72).reset_index(drop=True)
    web_status = check_web_sources(location_name)
    
    return df, web_status
