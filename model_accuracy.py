"""Per-model accuracy tracking against live MGM station observations.

This module only measures, logs, and exports a read-only scorecard.
Live forecast weights in analyzer.MODEL_WEIGHTS are never changed here.
"""

from __future__ import annotations

import csv
import json
import os
from datetime import datetime, timedelta

import pandas as pd
import pytz

from scraper_models import MODELS, atomic_write_json

ACCURACY_LOG_FILE = "model_accuracy_log.json"
ARCHIVE_FILE = "yagis_arsivi.csv"
MGM_PEAK_FILE = "daily_mgm_peak.json"

MGM_STATIONS = ("Emirdağ", "Bolvadin", "Bayat", "Kemerkaya")
RETENTION_DAYS = 90
SCORECARD_WINDOW_DAYS = 30
MIN_TEMP_SAMPLES = 24
MIN_PRECIP_DAYS = 5
WET_THRESHOLD_MM = 0.2
STALE_OBS_MINUTES = 90
TZ = pytz.timezone("Europe/Istanbul")

MODEL_LABELS_TR = {
    "ecmwf_ifs025": "ECMWF IFS",
    "ecmwf_aifs025": "ECMWF AIFS",
    "icon_seamless": "ICON",
    "meteofrance_arpege_europe": "ARPEGE",
    "gfs_seamless": "GFS",
}


def empty_log():
    return {
        "version": 1,
        "retention_days": RETENTION_DAYS,
        "hourly": [],
        "daily_forecasts": {},
        "daily_scores": [],
    }


def load_accuracy_log(path=None):
    path = path or ACCURACY_LOG_FILE
    if not os.path.exists(path):
        return empty_log()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return empty_log()
    if not isinstance(data, dict):
        return empty_log()
    log = empty_log()
    log["hourly"] = data.get("hourly") if isinstance(data.get("hourly"), list) else []
    log["daily_forecasts"] = (
        data.get("daily_forecasts") if isinstance(data.get("daily_forecasts"), dict) else {}
    )
    log["daily_scores"] = data.get("daily_scores") if isinstance(data.get("daily_scores"), list) else []
    return log


def save_accuracy_log(log, path=None):
    path = path or ACCURACY_LOG_FILE
    atomic_write_json(path, log)


def _parse_iso(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None
    if dt.tzinfo is None:
        return TZ.localize(dt)
    return dt.astimezone(TZ)


def _as_float(value):
    if value is None or value == "":
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(num):
        return None
    return num


def _hour_key(now):
    return now.strftime("%Y-%m-%dT%H")


def _obs_is_stale(obs, now):
    if not obs:
        return True
    obs_dt = _parse_iso(obs.get("obs_iso"))
    if obs_dt is None:
        obs_date = str(obs.get("obs_date") or "").strip()
        today_disp = now.strftime("%d.%m.%Y")
        return bool(obs_date and obs_date != today_disp)
    age_min = (now - obs_dt).total_seconds() / 60.0
    if age_min > STALE_OBS_MINUTES or age_min < -15:
        return True
    return obs_dt.strftime("%Y-%m-%d") != now.strftime("%Y-%m-%d")


def _current_hour_row(raw_df, now):
    if raw_df is None or getattr(raw_df, "empty", True) or "time" not in raw_df.columns:
        return None
    now_naive = now.replace(tzinfo=None, minute=0, second=0, microsecond=0)
    times = pd.to_datetime(raw_df["time"])
    matched = raw_df[times == now_naive]
    if not matched.empty:
        return matched.iloc[0]
    hour_mask = (times.dt.date == now_naive.date()) & (times.dt.hour == now_naive.hour)
    matched = raw_df[hour_mask]
    if not matched.empty:
        return matched.iloc[0]
    return None


def _model_hour_values(row):
    values = {}
    if row is None:
        return values
    for model in MODELS:
        temp = _as_float(row.get(f"temperature_2m_{model}"))
        wind = _as_float(row.get(f"wind_speed_10m_{model}"))
        if temp is None and wind is None:
            continue
        entry = {}
        if temp is not None:
            entry["temp"] = round(temp, 2)
        if wind is not None:
            entry["wind"] = round(wind, 2)
        values[model] = entry
    return values


def prune_accuracy_log(log, now=None):
    now = now or datetime.now(TZ)
    cutoff_dt = now - timedelta(days=RETENTION_DAYS)
    cutoff_hour = cutoff_dt.strftime("%Y-%m-%dT%H")
    cutoff_date = cutoff_dt.strftime("%Y-%m-%d")

    hourly = []
    seen = set()
    for sample in log.get("hourly") or []:
        if not isinstance(sample, dict):
            continue
        station = sample.get("station")
        hour_key = sample.get("hour_key")
        if not station or not hour_key or hour_key < cutoff_hour:
            continue
        key = (station, hour_key)
        if key in seen:
            continue
        seen.add(key)
        hourly.append(sample)
    log["hourly"] = hourly

    forecasts = {}
    for date_key, stations in (log.get("daily_forecasts") or {}).items():
        if str(date_key) >= cutoff_date and isinstance(stations, dict):
            forecasts[str(date_key)] = stations
    log["daily_forecasts"] = forecasts

    scores = []
    seen_scores = set()
    for row in log.get("daily_scores") or []:
        if not isinstance(row, dict):
            continue
        date_key = str(row.get("date") or "")
        station = row.get("station")
        if not date_key or not station or date_key < cutoff_date:
            continue
        key = (date_key, station)
        if key in seen_scores:
            continue
        seen_scores.add(key)
        scores.append(row)
    log["daily_scores"] = scores
    log["retention_days"] = RETENTION_DAYS
    log["version"] = 1
    return log


def log_hourly_verification(all_results, live_map, now=None, path=None):
    """Compare each model's current-hour forecast with live MGM observations."""
    now = now or datetime.now(TZ)
    path = path or ACCURACY_LOG_FILE
    log = load_accuracy_log(path)
    hour_key = _hour_key(now)
    existing = {
        (sample.get("station"), sample.get("hour_key"))
        for sample in log.get("hourly") or []
        if isinstance(sample, dict)
    }

    added = 0
    for station in MGM_STATIONS:
        obs = (live_map or {}).get(station)
        if not obs or _obs_is_stale(obs, now):
            continue
        obs_temp = _as_float(obs.get("temp"))
        obs_wind = _as_float(obs.get("wind_kmh"))
        if obs_temp is None and obs_wind is None:
            continue
        if (station, hour_key) in existing:
            continue

        loc_res = (all_results or {}).get(station) or {}
        raw_df = loc_res.get("raw")
        row = _current_hour_row(raw_df, now)
        model_vals = _model_hour_values(row)
        if not model_vals:
            continue

        sample = {
            "station": station,
            "hour_key": hour_key,
            "obs_temp": None if obs_temp is None else round(obs_temp, 2),
            "obs_wind": None if obs_wind is None else round(obs_wind, 2),
            "models": model_vals,
        }
        log["hourly"].append(sample)
        existing.add((station, hour_key))
        added += 1

    prune_accuracy_log(log, now=now)
    save_accuracy_log(log, path)
    return added


def _daily_precip_totals(raw_df, date_iso):
    totals = {}
    if raw_df is None or getattr(raw_df, "empty", True) or "time" not in raw_df.columns:
        return totals
    times = pd.to_datetime(raw_df["time"])
    day = raw_df[times.dt.strftime("%Y-%m-%d") == date_iso]
    if day.empty:
        return totals
    for model in MODELS:
        col = f"precipitation_{model}"
        if col not in day.columns:
            continue
        series = pd.to_numeric(day[col], errors="coerce").fillna(0.0)
        totals[model] = round(float(series.sum()), 2)
    return totals


def save_morning_model_precip_snapshot(date_str, all_results, now=None, path=None):
    """Persist the earliest daily precip forecast of the day for each model/station."""
    now = now or datetime.now(TZ)
    path = path or ACCURACY_LOG_FILE
    log = load_accuracy_log(path)
    forecasts = log.setdefault("daily_forecasts", {})
    if date_str in forecasts and forecasts[date_str]:
        prune_accuracy_log(log, now=now)
        save_accuracy_log(log, path)
        return False

    snapshot = {}
    for station in MGM_STATIONS:
        loc_res = (all_results or {}).get(station) or {}
        totals = _daily_precip_totals(loc_res.get("raw"), date_str)
        if totals:
            snapshot[station] = totals
    if not snapshot:
        return False

    forecasts[date_str] = snapshot
    prune_accuracy_log(log, now=now)
    save_accuracy_log(log, path)
    return True


def _iso_from_display_date(display_date):
    try:
        return datetime.strptime(str(display_date).strip(), "%d.%m.%Y").strftime("%Y-%m-%d")
    except Exception:
        return None


def load_finalized_mgm_actuals(now=None, archive_file=None, peak_file=None):
    """Return {iso_date: {station: mm}} for completed days only."""
    now = now or datetime.now(TZ)
    today = now.strftime("%Y-%m-%d")
    archive_file = archive_file or ARCHIVE_FILE
    peak_file = peak_file or MGM_PEAK_FILE
    actuals = {}

    if os.path.exists(archive_file):
        try:
            with open(archive_file, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    station = str(row.get("Istasyon") or "").strip()
                    if station not in MGM_STATIONS:
                        continue
                    source = str(row.get("Kaynak") or "").strip()
                    if source and source != "MGM":
                        continue
                    iso_d = _iso_from_display_date(row.get("Tarih"))
                    if not iso_d or iso_d >= today:
                        continue
                    val = _as_float(row.get("Gerceklesen_mm") or row.get("Toplam_Yagis_mm"))
                    if val is None:
                        continue
                    actuals.setdefault(iso_d, {})
                    actuals[iso_d][station] = max(actuals[iso_d].get(station, 0.0), round(val, 1))
        except Exception:
            pass

    if os.path.exists(peak_file):
        try:
            with open(peak_file, "r", encoding="utf-8") as f:
                peaks = json.load(f)
        except Exception:
            peaks = {}
        if isinstance(peaks, dict):
            for iso_d, loc_dict in peaks.items():
                if str(iso_d) >= today or not isinstance(loc_dict, dict):
                    continue
                for station, val in loc_dict.items():
                    if station not in MGM_STATIONS:
                        continue
                    num = _as_float(val)
                    if num is None:
                        continue
                    actuals.setdefault(str(iso_d), {})
                    if station not in actuals[str(iso_d)]:
                        actuals[str(iso_d)][station] = round(num, 1)

    return actuals


def score_completed_daily_precip(now=None, path=None, archive_file=None, peak_file=None):
    """Score morning model precip snapshots against finalized MGM daily totals."""
    now = now or datetime.now(TZ)
    path = path or ACCURACY_LOG_FILE
    log = load_accuracy_log(path)
    actuals = load_finalized_mgm_actuals(now=now, archive_file=archive_file, peak_file=peak_file)
    existing = {
        (str(row.get("date")), row.get("station"))
        for row in log.get("daily_scores") or []
        if isinstance(row, dict)
    }

    added = 0
    for date_key, stations in (log.get("daily_forecasts") or {}).items():
        day_actuals = actuals.get(str(date_key)) or {}
        if not isinstance(stations, dict):
            continue
        for station, model_preds in stations.items():
            if station not in MGM_STATIONS or station not in day_actuals:
                continue
            if (str(date_key), station) in existing:
                continue
            if not isinstance(model_preds, dict) or not model_preds:
                continue
            actual_mm = round(float(day_actuals[station]), 2)
            scored_models = {}
            for model in MODELS:
                pred = _as_float(model_preds.get(model))
                if pred is None:
                    continue
                scored_models[model] = {"pred_mm": round(pred, 2)}
            if not scored_models:
                continue
            log["daily_scores"].append({
                "date": str(date_key),
                "station": station,
                "actual_mm": actual_mm,
                "models": scored_models,
            })
            existing.add((str(date_key), station))
            added += 1

    prune_accuracy_log(log, now=now)
    save_accuracy_log(log, path)
    return added


def _in_window(date_or_hour, cutoff_date):
    text = str(date_or_hour or "")
    return text[:10] >= cutoff_date


def _empty_metric_block():
    return {
        "temp_mae": None,
        "temp_bias": None,
        "temp_n": 0,
        "precip_mae": None,
        "precip_bias": None,
        "rain_hit_rate": None,
        "precip_n": 0,
        "wind_mae": None,
        "wind_n": 0,
        "composite_score": None,
        "accuracy_pct": None,
        "suggested_weight_pct": None,
        "status": "Veri birikiyor",
        "ready": False,
    }


def _mean(values):
    if not values:
        return None
    return sum(values) / len(values)


def _round_or_none(value, digits=2):
    if value is None:
        return None
    return round(float(value), digits)


def _skill_from_stats(stats):
    parts = []
    weights = []
    if stats["temp_n"] > 0 and stats["temp_mae"] is not None:
        parts.append(1.0 / (1.0 + float(stats["temp_mae"])))
        weights.append(0.50)
    if stats["precip_n"] > 0 and stats["precip_mae"] is not None:
        hit = 0.0 if stats["rain_hit_rate"] is None else float(stats["rain_hit_rate"]) / 100.0
        precip_skill = (1.0 / (1.0 + float(stats["precip_mae"]))) * (0.55 + 0.45 * hit)
        parts.append(precip_skill)
        weights.append(0.35)
    if stats["wind_n"] > 0 and stats["wind_mae"] is not None:
        parts.append(1.0 / (1.0 + float(stats["wind_mae"]) / 8.0))
        weights.append(0.15)
    if not parts:
        return None
    total_w = sum(weights)
    return sum(p * (w / total_w) for p, w in zip(parts, weights))


def _model_ready(stats):
    return int(stats.get("temp_n") or 0) >= MIN_TEMP_SAMPLES or int(stats.get("precip_n") or 0) >= MIN_PRECIP_DAYS


def compute_model_metrics(log, now=None, window_days=None, station=None):
    now = now or datetime.now(TZ)
    window_days = SCORECARD_WINDOW_DAYS if window_days is None else window_days
    cutoff_date = (now - timedelta(days=window_days)).strftime("%Y-%m-%d")

    buckets = {model: {"temp_err": [], "temp_bias": [], "wind_err": [], "precip_err": [], "precip_bias": [], "hits": []} for model in MODELS}

    for sample in log.get("hourly") or []:
        if not isinstance(sample, dict):
            continue
        if station and sample.get("station") != station:
            continue
        if sample.get("station") not in MGM_STATIONS:
            continue
        if not _in_window(sample.get("hour_key"), cutoff_date):
            continue
        obs_temp = _as_float(sample.get("obs_temp"))
        obs_wind = _as_float(sample.get("obs_wind"))
        models = sample.get("models") or {}
        for model in MODELS:
            pred = models.get(model) or {}
            pred_temp = _as_float(pred.get("temp"))
            pred_wind = _as_float(pred.get("wind"))
            if obs_temp is not None and pred_temp is not None:
                buckets[model]["temp_err"].append(abs(pred_temp - obs_temp))
                buckets[model]["temp_bias"].append(pred_temp - obs_temp)
            if obs_wind is not None and pred_wind is not None:
                buckets[model]["wind_err"].append(abs(pred_wind - obs_wind))

    for row in log.get("daily_scores") or []:
        if not isinstance(row, dict):
            continue
        if station and row.get("station") != station:
            continue
        if row.get("station") not in MGM_STATIONS:
            continue
        if not _in_window(row.get("date"), cutoff_date):
            continue
        actual = _as_float(row.get("actual_mm"))
        if actual is None:
            continue
        actual_wet = actual >= WET_THRESHOLD_MM
        models = row.get("models") or {}
        for model in MODELS:
            pred = _as_float((models.get(model) or {}).get("pred_mm"))
            if pred is None:
                continue
            buckets[model]["precip_err"].append(abs(pred - actual))
            buckets[model]["precip_bias"].append(pred - actual)
            pred_wet = pred >= WET_THRESHOLD_MM
            buckets[model]["hits"].append(1.0 if pred_wet == actual_wet else 0.0)

    metrics = {}
    skills = {}
    for model in MODELS:
        stats = _empty_metric_block()
        b = buckets[model]
        stats["temp_n"] = len(b["temp_err"])
        stats["temp_mae"] = _round_or_none(_mean(b["temp_err"]), 2)
        stats["temp_bias"] = _round_or_none(_mean(b["temp_bias"]), 2)
        stats["wind_n"] = len(b["wind_err"])
        stats["wind_mae"] = _round_or_none(_mean(b["wind_err"]), 2)
        stats["precip_n"] = len(b["precip_err"])
        stats["precip_mae"] = _round_or_none(_mean(b["precip_err"]), 2)
        stats["precip_bias"] = _round_or_none(_mean(b["precip_bias"]), 2)
        if b["hits"]:
            stats["rain_hit_rate"] = round(100.0 * _mean(b["hits"]), 1)
        skill = _skill_from_stats(stats)
        stats["composite_score"] = _round_or_none(skill, 4)
        stats["accuracy_pct"] = None if skill is None else round(max(0.0, min(100.0, skill * 100.0)), 1)
        stats["ready"] = _model_ready(stats)
        stats["status"] = "Hazır" if stats["ready"] else "Veri birikiyor"
        metrics[model] = stats
        if skill is not None:
            skills[model] = skill

    ready_models = [m for m in MODELS if metrics[m]["ready"] and m in skills]
    all_ready = len(ready_models) == len(MODELS)
    if all_ready:
        total_skill = sum(skills[m] for m in MODELS)
        if total_skill > 0:
            raw = {m: 100.0 * skills[m] / total_skill for m in MODELS}
            rounded = {m: round(raw[m], 1) for m in MODELS}
            drift = round(100.0 - sum(rounded.values()), 1)
            if drift != 0:
                top = max(MODELS, key=lambda m: rounded[m])
                rounded[top] = round(rounded[top] + drift, 1)
            for model in MODELS:
                metrics[model]["suggested_weight_pct"] = rounded[model]
                metrics[model]["status"] = "Hazır"
        else:
            all_ready = False

    if not all_ready:
        for model in MODELS:
            metrics[model]["suggested_weight_pct"] = None
            if not metrics[model]["ready"]:
                metrics[model]["status"] = "Veri birikiyor"

    return metrics, all_ready


def _rank_models(metrics):
    def sort_key(model):
        stats = metrics[model]
        score = stats.get("composite_score")
        mae = stats.get("temp_mae")
        return (
            0 if score is not None else 1,
            -(score or 0.0),
            mae if mae is not None else 99.0,
            model,
        )

    ranked = sorted(MODELS, key=sort_key)
    out = []
    for idx, model in enumerate(ranked, start=1):
        item = dict(metrics[model])
        item["id"] = model
        item["label"] = MODEL_LABELS_TR.get(model, model)
        item["rank"] = idx
        out.append(item)
    return out


def build_model_scorecard(now=None, path=None, window_days=None):
    now = now or datetime.now(TZ)
    window_days = SCORECARD_WINDOW_DAYS if window_days is None else window_days
    log = load_accuracy_log(path or ACCURACY_LOG_FILE)
    prune_accuracy_log(log, now=now)

    overall_metrics, overall_ready = compute_model_metrics(log, now=now, window_days=window_days)
    by_station = {}
    station_ready = {}
    for station in MGM_STATIONS:
        metrics, ready = compute_model_metrics(log, now=now, window_days=window_days, station=station)
        by_station[station] = {
            "ready_for_weighting": ready,
            "models": _rank_models(metrics),
        }
        station_ready[station] = ready

    # Header progress is per-model, not the sum/max across 4 stations.
    station_temp_counts = []
    for station_block in by_station.values():
        for item in station_block.get("models") or []:
            station_temp_counts.append(int(item.get("temp_n") or 0))
    overall_temp_n = min(station_temp_counts) if station_temp_counts else min(
        (overall_metrics[m]["temp_n"] for m in MODELS), default=0
    )
    overall_precip_n = min((overall_metrics[m]["precip_n"] for m in MODELS), default=0)

    return {
        "updated_at": now.strftime("%d.%m.%Y %H:%M"),
        "updated_iso": now.isoformat(),
        "window_days": window_days,
        "retention_days": RETENTION_DAYS,
        "ready_for_weighting": overall_ready,
        "min_temp_samples": MIN_TEMP_SAMPLES,
        "min_precip_days": MIN_PRECIP_DAYS,
        "status": "Hazır" if overall_ready else "Veri birikiyor",
        "progress": {
            "temp_n": overall_temp_n,
            "temp_target": MIN_TEMP_SAMPLES,
            "precip_n": overall_precip_n,
            "precip_target": MIN_PRECIP_DAYS,
        },
        "models": [
            {"id": model, "label": MODEL_LABELS_TR.get(model, model)}
            for model in MODELS
        ],
        "overall": {
            "ready_for_weighting": overall_ready,
            "models": _rank_models(overall_metrics),
        },
        "by_station": by_station,
        "note": "Önerilen ağırlıklar yalnızca bilgilendirme amaçlıdır; canlı tahmin ağırlıkları değiştirilmez.",
        "avdan_note": "Avdan yaylasında MGM sensörü yok; karne 4 istasyonun bölgesel özetini gösterir.",
    }


def update_accuracy_pipeline(all_results, live_map, now=None, path=None):
    """Run snapshot, hourly verification, daily scoring, and return the scorecard."""
    now = now or datetime.now(TZ)
    path = path or ACCURACY_LOG_FILE
    today_key = now.strftime("%Y-%m-%d")
    save_morning_model_precip_snapshot(today_key, all_results, now=now, path=path)
    log_hourly_verification(all_results, live_map, now=now, path=path)
    score_completed_daily_precip(now=now, path=path)
    return build_model_scorecard(now=now, path=path)
