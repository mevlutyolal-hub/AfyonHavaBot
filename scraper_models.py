import json
import os
import tempfile

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import pandas as pd

LOCATIONS = {
    "Emirdağ": {"lat": 39.0197, "lon": 31.1500, "elev": 980},
    "Bolvadin": {"lat": 38.7111, "lon": 31.0486, "elev": 1015},
    "Bayat": {"lat": 38.9831, "lon": 30.9250, "elev": 1060},
    "Kemerkaya": {"lat": 38.8542, "lon": 31.0156, "elev": 1150},
    "Avdan (Kemerkaya)": {"lat": 38.8850, "lon": 31.0280, "elev": 1350}
}

MODELS = [
    "ecmwf_ifs025",
    "ecmwf_aifs025",
    "icon_seamless",
    "meteofrance_arpege_europe",
    "gfs_seamless"
]

def atomic_write_json(path, data):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=parent or ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def get_retry_session(retries=3, backoff_factor=0.6):
    session = requests.Session()
    retry = Retry(
        total=retries,
        read=retries,
        connect=retries,
        backoff_factor=backoff_factor,
        backoff_max=8,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET", "POST"),
        respect_retry_after_header=False,
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session

def fetch_multimodel_data(location_name):
    loc = LOCATIONS[location_name]
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": loc["lat"],
        "longitude": loc["lon"],
        "elevation": loc["elev"],
        "hourly": (
            "temperature_2m,precipitation,rain,snowfall,wind_speed_10m,wind_direction_10m,"
            "wind_gusts_10m,surface_pressure,pressure_msl,freezing_level_height,"
            "relative_humidity_2m,dew_point_2m"
        ),
        "models": ",".join(MODELS),
        "timezone": "Europe/Istanbul",
        "past_days": 1,
        "forecast_days": 5
    }
    
    session = get_retry_session()
    response = session.get(url, params=params, timeout=25)
    if response.status_code == 429:
        raise RuntimeError(f"Open-Meteo istek limiti aşıldı ({location_name})")
    response.raise_for_status()
    data = response.json()
    
    hourly = data["hourly"]
    df = pd.DataFrame({"time": pd.to_datetime(hourly["time"])})
    
    for key, values in hourly.items():
        if key != "time":
            df[key] = values
            
    return df, data