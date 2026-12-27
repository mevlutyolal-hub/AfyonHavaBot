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
    "Kemerkaya": {"lat": 38.8898, "lon": 31.0643, "elev": 1150},
    "Avdan (Kemerkaya)": {"lat": 38.8612, "lon": 31.0720, "elev": 1350}
}

MODELS = [
    "ecmwf_ifs025",
    "ecmwf_aifs025",
    "icon_seamless",
    "meteofrance_arpege_europe",
    "gfs_seamless"
]

# Open-Meteo retired usable output for `ecmwf_aifs025` (hourly fields are null).
# The working AIFS deterministic feed is `ecmwf_aifs025_single`. Internally we
# keep the historical `ecmwf_aifs025` key so weights, labels, and logs stay stable.
MODEL_API_IDS = {
    "ecmwf_ifs025": "ecmwf_ifs025",
    "ecmwf_aifs025": "ecmwf_aifs025_single",
    "icon_seamless": "icon_seamless",
    "meteofrance_arpege_europe": "meteofrance_arpege_europe",
    "gfs_seamless": "gfs_seamless",
}

AIFS_INTERNAL_ID = "ecmwf_aifs025"
AIFS_API_ID = "ecmwf_aifs025_single"

_INTERPOLATE_PREFIXES = (
    "temperature_2m",
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
    "surface_pressure",
    "pressure_msl",
    "freezing_level_height",
    "relative_humidity_2m",
    "dew_point_2m",
)
_PRECIP_PREFIXES = ("precipitation", "rain", "snowfall")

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

def api_model_id(model):
    return MODEL_API_IDS.get(model, model)


def requested_api_models():
    return [api_model_id(model) for model in MODELS]


def _rename_api_model_columns(hourly):
    """Map Open-Meteo AIFS single columns back onto the internal AIFS key."""
    renamed = {}
    api_suffix = f"_{AIFS_API_ID}"
    internal_suffix = f"_{AIFS_INTERNAL_ID}"
    for key, values in hourly.items():
        if key == "time":
            renamed[key] = values
            continue
        if key.endswith(api_suffix):
            renamed[key[: -len(api_suffix)] + internal_suffix] = values
        else:
            renamed[key] = values
    return renamed


def _series_looks_six_hourly(series):
    numeric = pd.to_numeric(series, errors="coerce")
    valid_idx = [i for i, val in enumerate(numeric.tolist()) if pd.notna(val)]
    if len(valid_idx) < 2 or numeric.isna().sum() == 0:
        return False
    gaps = [b - a for a, b in zip(valid_idx, valid_idx[1:])]
    if not gaps:
        return False
    typical = sorted(gaps)[len(gaps) // 2]
    return typical >= 5 and numeric.isna().mean() >= 0.4


def _spread_six_hourly_precip(series):
    """Turn native 6-hourly accumulations into an hourly series that keeps the total."""
    numeric = pd.to_numeric(series, errors="coerce")
    out = pd.Series(0.0, index=numeric.index, dtype="float64")
    valid_idx = [i for i, val in enumerate(numeric.tolist()) if pd.notna(val)]
    if not valid_idx:
        return numeric
    prev = -1
    for idx in valid_idx:
        amount = float(numeric.iloc[idx])
        start = prev + 1
        width = max(1, idx - prev)
        share = amount / float(width)
        for pos in range(start, idx + 1):
            out.iloc[pos] = share
        prev = idx
    if valid_idx[-1] < len(out) - 1:
        # Trailing hours belong to the next unfinished 6-hour bucket; leave at 0
        # rather than inventing rain past the last native step.
        pass
    return out


def interpolate_sparse_model_hours(df, model):
    """Fill 6-hourly AIFS gaps so daily min/max/precip can be computed."""
    if df is None or df.empty:
        return df
    work = df
    for prefix in _INTERPOLATE_PREFIXES:
        col = f"{prefix}_{model}"
        if col not in work.columns:
            continue
        series = pd.to_numeric(work[col], errors="coerce")
        if series.notna().sum() >= 2 and series.isna().any():
            work[col] = series.interpolate(method="linear", limit_direction="both")
        else:
            work[col] = series
    for prefix in _PRECIP_PREFIXES:
        col = f"{prefix}_{model}"
        if col not in work.columns:
            continue
        series = pd.to_numeric(work[col], errors="coerce")
        if _series_looks_six_hourly(series):
            work[col] = _spread_six_hourly_precip(series)
        elif series.notna().any() and series.isna().any():
            work[col] = series.interpolate(method="linear", limit_direction="both").clip(lower=0.0)
        else:
            work[col] = series
    return work


def normalize_multimodel_hourly(hourly):
    renamed = _rename_api_model_columns(hourly or {})
    df = pd.DataFrame({"time": pd.to_datetime(renamed.get("time") or [])})
    for key, values in renamed.items():
        if key != "time":
            df[key] = values
    interpolate_sparse_model_hours(df, AIFS_INTERNAL_ID)
    return df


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
        "models": ",".join(requested_api_models()),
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
    df = normalize_multimodel_hourly(hourly)
    return df, data