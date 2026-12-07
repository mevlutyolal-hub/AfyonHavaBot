import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import pandas as pd
import numpy as np
from datetime import datetime
import pytz

LOCATIONS = {
    "Emirdağ": {"lat": 39.0197, "lon": 31.1500, "elev": 980},
    "Bolvadin": {"lat": 38.7111, "lon": 31.0486, "elev": 1015},
    "Bayat": {"lat": 38.9831, "lon": 30.9247, "elev": 1060},
    "Kemerkaya": {"lat": 38.9036, "lon": 31.1064, "elev": 1150},
    "Avdan (Kemerkaya)": {"lat": 38.9265, "lon": 31.1245, "elev": 1350}
}

def get_retry_session():
    session = requests.Session()
    retry = Retry(
        total=2,
        backoff_factor=1.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"]
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session

def fetch_climate_normals(location_name, target_date):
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
        r = session.get(url, timeout=15)
        r.raise_for_status()
        daily = r.json()["daily"]
        
        df = pd.DataFrame({
            "date": pd.to_datetime(daily["time"]),
            "t_min": daily["temperature_2m_min"],
            "t_max": daily["temperature_2m_max"],
            "precip": daily["precipitation_sum"]
        })
        
        target_doy = target_date.timetuple().tm_yday
        doy = df["date"].dt.dayofyear
        diff = np.abs(doy - target_doy)
        diff = np.minimum(diff, 365 - diff)
        
        window_df = df[diff <= 2]
        return {
            "norm_tmin": round(float(window_df["t_min"].mean()), 1),
            "norm_tmax": round(float(window_df["t_max"].mean()), 1),
            "norm_precip": round(float(window_df["precip"].mean()), 1)
        }
    except Exception:
        return None

def fetch_multimodel_data(location_name):
    info = LOCATIONS[location_name]
    lat, lon = info["lat"], info["lon"]
    session = get_retry_session()
    
    models = "ecmwf_ifs025,ecmwf_aifs025,icon_seamless,meteofrance_arpege_europe,gfs_seamless"
    
    url = (
        f"https://api.open-meteo.com/v1/forecast?"
        f"latitude={lat}&longitude={lon}"
        f"&hourly=temperature_2m,precipitation,rain,snowfall,wind_speed_10m,wind_direction_10m,surface_pressure,freezing_level_height"
        f"&models={models}"
        f"&timezone=Europe%2FIstanbul"
        f"&forecast_days=6"
    )
    
    response = session.get(url, timeout=30)
    response.raise_for_status()
    data = response.json()
    
    hourly = data["hourly"]
    df = pd.DataFrame(hourly)
    df["time"] = pd.to_datetime(df["time"])
    
    tz = pytz.timezone("Europe/Istanbul")
    now = datetime.now(tz).replace(tzinfo=None, minute=0, second=0, microsecond=0)
    
    df = df[df["time"] >= now].head(120).reset_index(drop=True)
    return df, {}
