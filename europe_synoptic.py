"""Europe–Turkey 10-day synoptic dipole and blocking tracker."""

from __future__ import annotations

from datetime import datetime

from scraper_models import get_retry_session

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY_VARS = (
    "geopotential_height_500hPa,temperature_850hPa,pressure_msl,precipitation"
)
MODELS = ("gfs_seamless", "ecmwf_ifs025")
FORECAST_DAYS = 10
TIMEZONE = "Europe/Istanbul"

ANCHORS = (
    {
        "id": "azores",
        "name": "Azor / Batı Avrupa",
        "short": "Azor",
        "lat": 40.0,
        "lon": -10.0,
    },
    {
        "id": "europe",
        "name": "Orta Avrupa / İtalya",
        "short": "Orta Avrupa",
        "lat": 44.0,
        "lon": 13.0,
    },
    {
        "id": "balkans",
        "name": "Balkanlar / Ege Kapısı",
        "short": "Balkanlar",
        "lat": 41.5,
        "lon": 23.0,
    },
    {
        "id": "afyon",
        "name": "Afyon / Türkiye",
        "short": "Afyon",
        "lat": 38.89,
        "lon": 31.06,
    },
    {
        "id": "east",
        "name": "Doğu / Rusya Blokajı",
        "short": "Doğu/Rusya",
        "lat": 46.0,
        "lon": 42.0,
    },
)

TR_WEEKDAYS = ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")
TR_WEEKDAYS_LONG = (
    "Pazartesi",
    "Salı",
    "Çarşamba",
    "Perşembe",
    "Cuma",
    "Cumartesi",
    "Pazar",
)

DIPOLE_BLOCKING = "Avrupa'da alçak, Türkiye'de yüksek basınç blokajı"
DIPOLE_CORRIDOR = "Avrupa'da yüksek basınç, Türkiye'ye koridor açık"
DIPOLE_NEUTRAL = "Geçiş / dengeli akış"

BADGE_LABELS = {
    "blocking": "YB Blokajı",
    "approaching": "Doğulama Sinyali",
    "corridor_open": "Koridor Açık",
    "neutral": "Dengeli",
}

Z500_TROUGH_DAM = 556.0
Z500_DEEP_TROUGH_DAM = 554.0
Z500_RIDGE_DAM = 568.0
MSL_LOW_HPA = 1012.0
MSL_HIGH_HPA = 1020.0
MSL_EAST_WALL_HPA = 1025.0
MSL_EAST_WEAK_HPA = 1022.0
DIPOLE_Z500_DAM = 8.0
AFYON_RAIN_MM = 1.5
AFYON_COLD_T850 = 0.0


def _finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number


def _mean(values):
    nums = [_finite(v) for v in values]
    nums = [v for v in nums if v is not None]
    if not nums:
        return None
    return sum(nums) / len(nums)


def _round(value, digits=1):
    number = _finite(value)
    if number is None:
        return None
    return round(number, digits)


def _as_location_list(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict) and "hourly" in payload:
        return [payload]
    return []


def _hourly_has_pressure_levels(hourly):
    z500 = hourly.get("geopotential_height_500hPa") or []
    t850 = hourly.get("temperature_850hPa") or []
    return any(_finite(v) is not None for v in z500) and any(
        _finite(v) is not None for v in t850
    )


def fetch_model_anchors(session, model):
    params = {
        "latitude": ",".join(str(anchor["lat"]) for anchor in ANCHORS),
        "longitude": ",".join(str(anchor["lon"]) for anchor in ANCHORS),
        "hourly": HOURLY_VARS,
        "forecast_days": FORECAST_DAYS,
        "timezone": TIMEZONE,
        "models": model,
    }
    response = session.get(FORECAST_URL, params=params, timeout=30)
    if response.status_code == 429:
        raise RuntimeError(f"Open-Meteo istek limiti aşıldı ({model})")
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, dict) and payload.get("error"):
        raise RuntimeError(payload.get("reason") or f"{model} yanıtı hatalı")
    locations = _as_location_list(payload)
    if len(locations) != len(ANCHORS):
        raise RuntimeError(
            f"{model}: {len(ANCHORS)} nokta beklenirken {len(locations)} geldi"
        )
    for loc in locations:
        hourly = loc.get("hourly") or {}
        if not _hourly_has_pressure_levels(hourly):
            raise RuntimeError(f"{model}: 500/850 hPa seviye verisi yok")
    return locations


def _at(values, idx):
    if not values or idx >= len(values):
        return None
    return values[idx]


def _series_map(location):
    hourly = location.get("hourly") or {}
    times = hourly.get("time") or []
    rows = {}
    for idx, stamp in enumerate(times):
        rows[stamp] = {
            "z500_m": _finite(_at(hourly.get("geopotential_height_500hPa"), idx)),
            "t850_c": _finite(_at(hourly.get("temperature_850hPa"), idx)),
            "msl_hpa": _finite(_at(hourly.get("pressure_msl"), idx)),
            "precip_mm": _finite(_at(hourly.get("precipitation"), idx)),
        }
    return rows


def average_model_locations(model_payloads):
    """Average hourly fields across successful models, per anchor."""
    if not model_payloads:
        raise RuntimeError("Kullanılabilir model yok")

    averaged = []
    for anchor_idx, anchor in enumerate(ANCHORS):
        maps = [_series_map(payload[anchor_idx]) for _, payload in model_payloads]
        stamps = sorted(set().union(*[m.keys() for m in maps]))
        hourly = {
            "time": stamps,
            "geopotential_height_500hPa": [],
            "temperature_850hPa": [],
            "pressure_msl": [],
            "precipitation": [],
        }
        for stamp in stamps:
            hourly["geopotential_height_500hPa"].append(
                _mean([m.get(stamp, {}).get("z500_m") for m in maps])
            )
            hourly["temperature_850hPa"].append(
                _mean([m.get(stamp, {}).get("t850_c") for m in maps])
            )
            hourly["pressure_msl"].append(
                _mean([m.get(stamp, {}).get("msl_hpa") for m in maps])
            )
            hourly["precipitation"].append(
                _mean([m.get(stamp, {}).get("precip_mm") for m in maps])
            )
        averaged.append({"anchor": anchor, "hourly": hourly})
    return averaged


def fetch_anchor_forecasts(session=None):
    session = session or get_retry_session()
    successes = []
    errors = []
    for model in MODELS:
        try:
            successes.append((model, fetch_model_anchors(session, model)))
        except Exception as exc:
            errors.append(f"{model}: {exc}")
    if not successes:
        raise RuntimeError("; ".join(errors) or "Open-Meteo sinoptik veri alınamadı")
    return average_model_locations(successes), [name for name, _ in successes]


def _day_label(date_obj, day_index):
    weekday = TR_WEEKDAYS[date_obj.weekday()]
    prefix = "Bugün" if day_index == 0 else date_obj.strftime("%d.%m")
    if day_index == 0:
        return f"Bugün {weekday}"
    return f"{prefix} {weekday}"


def aggregate_daily_summaries(anchor_series):
    """Collapse hourly anchor series into up to 10 daily summaries."""
    by_anchor = {item["anchor"]["id"]: item["hourly"] for item in anchor_series}
    dates = []
    seen = set()
    for stamp in (by_anchor.get("afyon") or {}).get("time") or []:
        day = stamp[:10]
        if day not in seen:
            seen.add(day)
            dates.append(day)
    dates = dates[:FORECAST_DAYS]

    days = []
    for day_index, day in enumerate(dates):
        date_obj = datetime.strptime(day, "%Y-%m-%d")
        summary = {
            "date": day,
            "day_index": day_index + 1,
            "day_label": _day_label(date_obj, day_index),
            "is_early_trend": day_index >= 6,
            "anchors": {},
        }
        for anchor in ANCHORS:
            hourly = by_anchor.get(anchor["id"]) or {}
            times = hourly.get("time") or []
            z_vals, msl_vals, t_vals, p_vals = [], [], [], []
            for idx, stamp in enumerate(times):
                if stamp[:10] != day:
                    continue
                z_vals.append(_at(hourly.get("geopotential_height_500hPa"), idx))
                msl_vals.append(_at(hourly.get("pressure_msl"), idx))
                t_vals.append(_at(hourly.get("temperature_850hPa"), idx))
                p_vals.append(_at(hourly.get("precipitation"), idx))
            z_mean_m = _mean(z_vals)
            t_nums = [_finite(v) for v in t_vals]
            t_nums = [v for v in t_nums if v is not None]
            p_nums = [_finite(v) for v in p_vals]
            p_nums = [v for v in p_nums if v is not None]
            summary["anchors"][anchor["id"]] = {
                "z500_dam": _round(None if z_mean_m is None else z_mean_m / 10.0, 1),
                "msl_hpa": _round(_mean(msl_vals), 1),
                "t850_min_c": _round(min(t_nums), 1) if t_nums else None,
                "t850_mean_c": _round(_mean(t_nums), 1) if t_nums else None,
                "precip_mm": _round(sum(p_nums), 1) if p_nums else 0.0,
            }
        days.append(summary)
    return days


def _anchor(day, anchor_id, field):
    return ((day.get("anchors") or {}).get(anchor_id) or {}).get(field)


def classify_dipole(day):
    eu_z = _anchor(day, "europe", "z500_dam")
    eu_msl = _anchor(day, "europe", "msl_hpa")
    tr_z = _anchor(day, "afyon", "z500_dam")
    tr_msl = _anchor(day, "afyon", "msl_hpa")

    dipole_z = None
    dipole_msl = None
    if tr_z is not None and eu_z is not None:
        dipole_z = round(tr_z - eu_z, 1)
    if tr_msl is not None and eu_msl is not None:
        dipole_msl = round(tr_msl - eu_msl, 1)

    blocking = False
    corridor = False
    if dipole_z is not None and dipole_z >= DIPOLE_Z500_DAM:
        blocking = True
    if (
        eu_z is not None
        and tr_msl is not None
        and eu_z <= Z500_DEEP_TROUGH_DAM
        and tr_msl >= MSL_HIGH_HPA
    ):
        blocking = True
    if dipole_z is not None and dipole_z <= -DIPOLE_Z500_DAM:
        corridor = True
    if (
        eu_msl is not None
        and tr_z is not None
        and eu_msl >= MSL_HIGH_HPA
        and tr_z <= Z500_DEEP_TROUGH_DAM
    ):
        corridor = True

    if blocking and not corridor:
        state = DIPOLE_BLOCKING
    elif corridor and not blocking:
        state = DIPOLE_CORRIDOR
    elif blocking and corridor:
        # Prefer the stronger 500 hPa signal when both threshold families fire.
        if dipole_z is not None and dipole_z < 0:
            state = DIPOLE_CORRIDOR
        else:
            state = DIPOLE_BLOCKING
    else:
        state = DIPOLE_NEUTRAL

    return {
        "dipole_state": state,
        "dipole_z500_dam": dipole_z,
        "dipole_hpa": dipole_msl,
    }


def system_pill(z500_dam, msl_hpa):
    z500 = _finite(z500_dam)
    msl = _finite(msl_hpa)
    if (z500 is not None and z500 <= Z500_TROUGH_DAM) or (
        msl is not None and msl <= MSL_LOW_HPA
    ):
        return "AB"
    if (z500 is not None and z500 >= Z500_RIDGE_DAM) or (
        msl is not None and msl >= MSL_HIGH_HPA
    ):
        return "YB"
    return "NÖTR"


def _europe_trough(day):
    eu_z = _anchor(day, "europe", "z500_dam")
    eu_msl = _anchor(day, "europe", "msl_hpa")
    return (eu_z is not None and eu_z <= Z500_TROUGH_DAM) or (
        eu_msl is not None and eu_msl <= MSL_LOW_HPA
    )


def _dropped(current, baseline, delta):
    if current is None or baseline is None:
        return False
    return current <= baseline - delta


def detect_eastward_progression(days):
    """Return arrival day index (0-based) if a European trough shifts into Turkey."""
    if not days:
        return None

    trough_idxs = [idx for idx, day in enumerate(days) if _europe_trough(day)]
    if not trough_idxs:
        return None

    start = trough_idxs[0]
    base = days[start]
    base_balk_z = _anchor(base, "balkans", "z500_dam")
    base_balk_msl = _anchor(base, "balkans", "msl_hpa")
    base_east_msl = _anchor(base, "east", "msl_hpa")
    base_tr_z = _anchor(base, "afyon", "z500_dam")
    base_tr_msl = _anchor(base, "afyon", "msl_hpa")

    for idx in range(start, len(days)):
        day = days[idx]
        balk_z = _anchor(day, "balkans", "z500_dam")
        balk_msl = _anchor(day, "balkans", "msl_hpa")
        east_msl = _anchor(day, "east", "msl_hpa")
        tr_z = _anchor(day, "afyon", "z500_dam")
        tr_msl = _anchor(day, "afyon", "msl_hpa")
        tr_precip = _anchor(day, "afyon", "precip_mm") or 0.0
        tr_t850_min = _anchor(day, "afyon", "t850_min_c")

        balkans_drop = (
            _dropped(balk_z, base_balk_z, 3.0)
            or _dropped(balk_msl, base_balk_msl, 2.0)
            or (balk_z is not None and balk_z <= Z500_TROUGH_DAM)
            or (balk_msl is not None and balk_msl <= MSL_LOW_HPA)
        )
        east_weak = (east_msl is not None and east_msl < MSL_EAST_WEAK_HPA) or _dropped(
            east_msl, base_east_msl, 2.0
        )
        afyon_fall = (
            _dropped(tr_z, base_tr_z, 3.0)
            or _dropped(tr_msl, base_tr_msl, 2.0)
            or (tr_z is not None and tr_z <= Z500_TROUGH_DAM)
            or (tr_msl is not None and tr_msl <= 1013.0)
        )
        afyon_wx = (tr_precip >= AFYON_RAIN_MM) or (
            tr_t850_min is not None and tr_t850_min <= AFYON_COLD_T850
        )

        # Need a real eastward shift after the trough appears, unless the
        # system is already sitting on the Balkans/Turkey gate on day 1.
        shifted = idx > start or (
            balkans_drop and afyon_fall and east_weak
        )
        if shifted and balkans_drop and east_weak and afyon_fall and afyon_wx:
            return idx
    return None


def _east_block_status(days, arrival_idx):
    east_vals = [_anchor(day, "east", "msl_hpa") for day in days]
    east_vals = [v for v in east_vals if v is not None]
    if not east_vals:
        return "Doğu/Rusya yüksek basıncı için yeterli veri yok."

    today = east_vals[0]
    later = east_vals[arrival_idx] if arrival_idx is not None else min(east_vals)
    peak = max(east_vals)

    if today >= MSL_EAST_WALL_HPA and (arrival_idx is None or later >= MSL_EAST_WEAK_HPA):
        return (
            f"Doğu/Rusya üzerinde {today:.0f} hPa yüksek basınç duvarı duruyor; "
            "doğu kapısı henüz zayıflamış görünmüyor."
        )
    if arrival_idx is not None and later < today - 1.5:
        return (
            f"Doğu yüksek basıncı {today:.0f} hPa'dan "
            f"{later:.0f} hPa civarına geriliyor; duvar zayıflıyor."
        )
    if peak >= MSL_EAST_WALL_HPA:
        return (
            f"Doğu/Rusya yüksek basıncı zaman zaman {peak:.0f} hPa duvarına çıkıyor; "
            "doğu sırtı aralıklı güçleniyor."
        )
    if today < MSL_EAST_WEAK_HPA:
        return f"Doğu/Rusya yüksek basıncı zayıf ({today:.0f} hPa); doğu kapısı açık."
    return f"Doğu/Rusya basıncı {today:.0f} hPa; doğu sırtı orta kuvvette."


def _afyon_rain_signal(days, arrival_idx):
    rainy = [
        day
        for day in days
        if (_anchor(day, "afyon", "precip_mm") or 0.0) >= AFYON_RAIN_MM
    ]
    cold = [
        day
        for day in days
        if (_anchor(day, "afyon", "t850_min_c") is not None)
        and _anchor(day, "afyon", "t850_min_c") <= AFYON_COLD_T850
    ]
    total = round(sum((_anchor(day, "afyon", "precip_mm") or 0.0) for day in days), 1)
    t_vals = [
        _anchor(day, "afyon", "t850_min_c")
        for day in days
        if _anchor(day, "afyon", "t850_min_c") is not None
    ]
    t_min = min(t_vals) if t_vals else None

    if arrival_idx is not None:
        day = days[arrival_idx]
        precip = _anchor(day, "afyon", "precip_mm") or 0.0
        t850 = _anchor(day, "afyon", "t850_min_c")
        t_txt = f"{t850:.1f}°C" if t850 is not None else "—"
        return (
            f"{day['day_label']} civarında Afyon'da {precip:.1f} mm yağış bekleniyor; "
            f"850 hPa sıcaklığı {t_txt}. 10 günlük toplam yaklaşık {total:.1f} mm."
        )
    if rainy:
        first = rainy[0]
        precip = _anchor(first, "afyon", "precip_mm") or 0.0
        extra = f" 850 hPa'da en düşük sıcaklık {t_min:.1f}°C." if t_min is not None else ""
        return (
            f"Afyon'da {first['day_label']} {precip:.1f} mm yağış görünüyor; "
            f"10 günlük toplam yaklaşık {total:.1f} mm.{extra}"
        )
    if cold:
        return (
            f"Belirgin yağış yok; {cold[0]['day_label']} 850 hPa sıcaklığı "
            f"{_anchor(cold[0], 'afyon', 't850_min_c'):.1f}°C'ye inerek soğuyor."
        )
    t_txt = f" 850 hPa'da en düşük sıcaklık {t_min:.1f}°C." if t_min is not None else ""
    return f"Önümüzdeki 10 günde Afyon için belirgin yağış görünmüyor (toplam yaklaşık {total:.1f} mm).{t_txt}"


def _arrival_window(days, arrival_idx):
    if arrival_idx is None:
        return None
    day = days[arrival_idx]
    confidence = (
        "Erken Trend (7–10. gün)"
        if day.get("is_early_trend")
        else "Orta-Yüksek (1–6. gün)"
    )
    return {
        "date": day["date"],
        "day_label": day["day_label"],
        "day_index": day["day_index"],
        "confidence": confidence,
        "label": f"{day['day_label']} • {confidence}",
    }


def _day_pills(day):
    eu = system_pill(
        _anchor(day, "europe", "z500_dam"),
        _anchor(day, "europe", "msl_hpa"),
    )
    tr = system_pill(
        _anchor(day, "afyon", "z500_dam"),
        _anchor(day, "afyon", "msl_hpa"),
    )
    precip = _finite(_anchor(day, "afyon", "precip_mm")) or 0.0
    return eu, tr, precip


def _spoken_when(day, idx):
    if idx == 0:
        return "Bugün"
    date_obj = datetime.strptime(day["date"], "%Y-%m-%d")
    return f"{TR_WEEKDAYS_LONG[date_obj.weekday()]} günü"


def _ddmm(day):
    return datetime.strptime(day["date"], "%Y-%m-%d").strftime("%d.%m")


def _today_sentence(eu_pill, tr_pill, precip):
    rainy = precip >= 0.2
    eu_txt = {
        "NÖTR": "Avrupa'da basınç şimdilik nötr",
        "AB": "Avrupa alçak basıncın etkisinde",
        "YB": "Avrupa'da yüksek basınç hakim",
    }.get(eu_pill, "Avrupa'da basınç şimdilik nötr")
    if tr_pill == "AB":
        tr_txt = "Afyon ise alçak basıncın etkisinde"
        if rainy:
            tr_txt += " ve yağışlı"
    elif tr_pill == "YB":
        tr_txt = "Afyon ise yüksek basınç altında"
        if rainy:
            tr_txt += ", yer yer yağış var"
    else:
        tr_txt = "Afyon'da basınç nötr"
        if rainy:
            tr_txt += " ve yağışlı"
    return f"{eu_txt}, {tr_txt}."


def _placement_clause(when, place, pill):
    if pill == "YB":
        return f"{when} {place} yüksek basınç yerleşiyor"
    if pill == "AB":
        return f"{when} {place} alçak basınç yerleşiyor"
    return f"{when} {place} basınç nötrleşiyor"


def _transition_sentence(days, pills):
    if len(pills) < 2:
        return ""
    eu0, tr0, _ = pills[0]
    eu_idx = next((idx for idx in range(1, len(pills)) if pills[idx][0] != eu0), None)
    tr_idx = next((idx for idx in range(1, len(pills)) if pills[idx][1] != tr0), None)
    if eu_idx is None and tr_idx is None:
        return ""

    clauses = []
    if eu_idx is not None and tr_idx is not None and eu_idx == tr_idx:
        when = _spoken_when(days[eu_idx], eu_idx)
        eu_pill = pills[eu_idx][0]
        tr_pill = pills[tr_idx][1]
        if eu_pill == tr_pill:
            clauses.append(_placement_clause(when, "Avrupa ve Afyon'a", eu_pill))
        else:
            clauses.append(_placement_clause(when, "Avrupa'ya", eu_pill))
            clauses.append(_placement_clause("aynı gün", "Afyon'a", tr_pill))
    else:
        ordered = []
        if eu_idx is not None:
            ordered.append((eu_idx, "Avrupa'ya", pills[eu_idx][0]))
        if tr_idx is not None:
            ordered.append((tr_idx, "Afyon'a", pills[tr_idx][1]))
        ordered.sort(key=lambda item: item[0])
        same_target = (
            len(ordered) == 2
            and ordered[0][2] == ordered[1][2]
            and ordered[0][2] in ("YB", "AB")
        )
        if same_target:
            first_when = _spoken_when(days[ordered[0][0]], ordered[0][0])
            second_when = _spoken_when(days[ordered[1][0]], ordered[1][0])
            target = "yüksek basınç" if ordered[0][2] == "YB" else "alçak basınç"
            return (
                f"{first_when} {ordered[0][1]}, {second_when} {ordered[1][1]} "
                f"{target} yerleşiyor."
            )
        for idx, place, pill in ordered:
            clauses.append(_placement_clause(_spoken_when(days[idx], idx), place, pill))

    if not clauses:
        return ""
    text = clauses[0][0].upper() + clauses[0][1:]
    for extra in clauses[1:]:
        text += f"; {extra}"
    return text + "."


def _europe_low_sentence(days, pills, arrival_idx):
    first_ab = next((idx for idx, (eu, _, _) in enumerate(pills) if eu == "AB"), None)
    if first_ab is None:
        return ""
    if arrival_idx is not None:
        day = days[arrival_idx]
        when = day.get("day_label") or _ddmm(day)
        if day.get("is_early_trend"):
            return (
                f"Avrupa'daki alçak basınç {when} civarında erken eğilim olarak "
                "Türkiye'ye doğru kayma sinyali veriyor."
            )
        return (
            f"Avrupa'daki alçak basıncın {when} civarında Türkiye'ye kayması bekleniyor."
        )
    if first_ab == 0 and pills[0][1] == "AB":
        return "Alçak basınç şu an hem Avrupa'da hem Afyon çevresinde etkili."
    if first_ab == 0:
        return "Avrupa'daki alçak basıncın Türkiye'ye ulaşması beklenmiyor."
    return (
        f"{_ddmm(days[first_ab])} itibarıyla Avrupa'da oluşan alçak basıncın "
        "Türkiye'ye ulaşması beklenmiyor."
    )


def _headline(days, regime, arrival_idx):
    if not days:
        return "Avrupa–Türkiye sinoptik özeti hazırlanamadı."
    pills = [_day_pills(day) for day in days]
    sentences = [_today_sentence(*pills[0])]
    transition = _transition_sentence(days, pills)
    if transition:
        sentences.append(transition)
    low_sentence = _europe_low_sentence(days, pills, arrival_idx)
    if low_sentence:
        sentences.append(low_sentence)
    elif regime == "corridor_open" and pills[0][0] == "YB" and pills[0][1] == "AB":
        sentences.append("Soğuk ve yağışlı koridor Türkiye'ye açık.")
    elif len(sentences) == 1:
        sentences.append(
            "Önümüzdeki günlerde Avrupa–Türkiye hattında belirgin bir sistem kayması görünmüyor."
        )
    return " ".join(sentences)


def _regime_for_window(days, arrival_idx):
    if arrival_idx is not None:
        return "approaching"
    if not days:
        return "neutral"
    eu_pill, tr_pill, _ = _day_pills(days[0])
    if eu_pill == "AB" and tr_pill == "YB":
        return "blocking"
    if eu_pill == "YB" and tr_pill == "AB":
        return "corridor_open"
    return "neutral"


def _compact_day(day, arrival_idx):
    dipole = classify_dipole(day)
    azores = day["anchors"].get("azores") or {}
    eu = day["anchors"]["europe"]
    balk = day["anchors"]["balkans"]
    tr = day["anchors"]["afyon"]
    east = day["anchors"]["east"]
    return {
        "date": day["date"],
        "day_label": day["day_label"],
        "day_index": day["day_index"],
        "is_early_trend": day["is_early_trend"],
        "azores_msl": azores.get("msl_hpa"),
        "azores_z500": azores.get("z500_dam"),
        "eu_msl": eu.get("msl_hpa"),
        "eu_z500": eu.get("z500_dam"),
        "balkans_msl": balk.get("msl_hpa"),
        "balkans_z500": balk.get("z500_dam"),
        "tr_msl": tr.get("msl_hpa"),
        "tr_z500": tr.get("z500_dam"),
        "east_msl": east.get("msl_hpa"),
        "east_z500": east.get("z500_dam"),
        "tr_t850": tr.get("t850_mean_c"),
        "tr_t850_min": tr.get("t850_min_c"),
        "tr_precip": tr.get("precip_mm"),
        "dipole_state": dipole["dipole_state"],
        "dipole_z500_dam": dipole["dipole_z500_dam"],
        "dipole_hpa": dipole["dipole_hpa"],
        "eu_pill": system_pill(eu.get("z500_dam"), eu.get("msl_hpa")),
        "tr_pill": system_pill(tr.get("z500_dam"), tr.get("msl_hpa")),
        "is_arrival": arrival_idx is not None and (day["day_index"] - 1) == arrival_idx,
    }


def _snapshot_points(day):
    order = ("azores", "europe", "balkans", "afyon", "east")
    labels = {
        "azores": "Azor",
        "europe": "Orta Avrupa",
        "balkans": "Balkanlar",
        "afyon": "Afyon",
        "east": "Doğu/Rusya",
    }
    points = []
    for anchor_id in order:
        block = day["anchors"][anchor_id]
        point = {
            "id": anchor_id,
            "label": labels[anchor_id],
            "msl_hpa": block.get("msl_hpa"),
            "z500_dam": block.get("z500_dam"),
            "pill": system_pill(block.get("z500_dam"), block.get("msl_hpa")),
        }
        if anchor_id == "afyon":
            point["t850_c"] = block.get("t850_mean_c")
        points.append(point)
    return points


def analyze_daily_window(days, models_used=None):
    if not days:
        raise RuntimeError("Günlük sinoptik özet hazırlanamadı.")

    arrival_idx = detect_eastward_progression(days)
    regime = _regime_for_window(days, arrival_idx)
    snapshot_idx = arrival_idx if arrival_idx is not None else 0
    compact_days = [_compact_day(day, arrival_idx) for day in days]
    today_dipole = classify_dipole(days[0])

    return {
        "headline": _headline(days, regime, arrival_idx),
        "regime_badge": {
            "label": BADGE_LABELS[regime],
            "severity": regime,
        },
        "arrival_window": _arrival_window(days, arrival_idx),
        "east_block_status": _east_block_status(days, arrival_idx),
        "afyon_rain_signal": _afyon_rain_signal(days, arrival_idx),
        "dipole_today": today_dipole,
        "snapshot": {
            "date": days[snapshot_idx]["date"],
            "day_label": days[snapshot_idx]["day_label"],
            "kind": "arrival" if arrival_idx is not None else "today",
            "points": _snapshot_points(days[snapshot_idx]),
        },
        "today_snapshot": {
            "date": days[0]["date"],
            "day_label": days[0]["day_label"],
            "points": _snapshot_points(days[0]),
        },
        "days": compact_days,
        "models_used": list(models_used or []),
        "confidence_note": "İlk 6 gün için güven orta-yüksek; 7–10. günler erken eğilim olarak okunmalı.",
    }


def build_europe_synoptic(session=None):
    anchor_series, models_used = fetch_anchor_forecasts(session=session)
    days = aggregate_daily_summaries(anchor_series)
    result = analyze_daily_window(days, models_used=models_used)
    result["anchors"] = [
        {
            "id": anchor["id"],
            "name": anchor["name"],
            "lat": anchor["lat"],
            "lon": anchor["lon"],
        }
        for anchor in ANCHORS
    ]
    result["source"] = "Open-Meteo"
    result["unit_z500"] = "dam"
    return result


def resolve_europe_synoptic(previous=None, session=None):
    """Fetch/analyze Europe-Turkey tracker; never raise to the caller."""
    try:
        return build_europe_synoptic(session=session)
    except Exception as exc:
        print(f"Avrupa–Türkiye 10 günlük sistem takibi alınamadı: {exc}")
        if isinstance(previous, dict) and previous.get("days"):
            print("Önceki europe_synoptic verisi korunuyor.")
            return previous
        return None
