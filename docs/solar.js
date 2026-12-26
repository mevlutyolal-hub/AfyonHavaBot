/**
 * NOAA solar position equations (Meeus / NOAA GML).
 * Julian day, solar declination, equation of time, hour angle,
 * and the -0.833° atmospheric refraction + solar-disk correction
 * used for sunrise and sunset. Zero external API calls.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  root.AfyonSolar = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const TZ_TRT = 3;
  const SUNRISE_ZENITH = 90.833;
  const COMPASS_TR = ['K', 'KKD', 'KD', 'DKD', 'D', 'DGD', 'GD', 'GGD', 'G', 'GGB', 'GB', 'BGB', 'B', 'BKB', 'KB', 'KKB'];

  function degToRad(deg) {
    return deg * Math.PI / 180;
  }

  function radToDeg(rad) {
    return rad * 180 / Math.PI;
  }

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  function wrapMinutes(mins) {
    return ((mins % 1440) + 1440) % 1440;
  }

  function julianDay(year, month, day, hour, minute, second) {
    let y = year;
    let m = month;
    if (m <= 2) {
      y -= 1;
      m += 12;
    }
    const A = Math.floor(y / 100);
    const B = 2 - A + Math.floor(A / 4);
    const jd0 = Math.floor(365.25 * (y + 4716))
      + Math.floor(30.6001 * (m + 1))
      + day + B - 1524.5;
    const frac = ((hour || 0) + (minute || 0) / 60 + (second || 0) / 3600) / 24;
    return jd0 + frac;
  }

  function julianCentury(jd) {
    return (jd - 2451545.0) / 36525.0;
  }

  function geomMeanLongSun(t) {
    const L0 = 280.46646 + t * (36000.76983 + t * 0.0003032);
    return ((L0 % 360) + 360) % 360;
  }

  function geomMeanAnomalySun(t) {
    return 357.52911 + t * (35999.05029 - 0.0001537 * t);
  }

  function eccentricityEarthOrbit(t) {
    return 0.016708634 - t * (0.000042037 + 0.0000001267 * t);
  }

  function sunEqOfCenter(t) {
    const m = degToRad(geomMeanAnomalySun(t));
    return Math.sin(m) * (1.914602 - t * (0.004817 + 0.000014 * t))
      + Math.sin(2 * m) * (0.019993 - 0.000101 * t)
      + Math.sin(3 * m) * 0.000289;
  }

  function sunTrueLong(t) {
    return geomMeanLongSun(t) + sunEqOfCenter(t);
  }

  function sunApparentLong(t) {
    const omega = 125.04 - 1934.136 * t;
    return sunTrueLong(t) - 0.00569 - 0.00478 * Math.sin(degToRad(omega));
  }

  function meanObliquityOfEcliptic(t) {
    const seconds = 21.448 - t * (46.8150 + t * (0.00059 - t * 0.001813));
    return 23.0 + (26.0 + seconds / 60.0) / 60.0;
  }

  function obliquityCorrection(t) {
    const omega = 125.04 - 1934.136 * t;
    return meanObliquityOfEcliptic(t) + 0.00256 * Math.cos(degToRad(omega));
  }

  function sunDeclination(t) {
    const e = obliquityCorrection(t);
    const lambda = sunApparentLong(t);
    const sint = Math.sin(degToRad(e)) * Math.sin(degToRad(lambda));
    return radToDeg(Math.asin(clamp(sint, -1, 1)));
  }

  function equationOfTime(t) {
    const epsilon = obliquityCorrection(t);
    const l0 = geomMeanLongSun(t);
    const e = eccentricityEarthOrbit(t);
    const m = geomMeanAnomalySun(t);
    let y = Math.tan(degToRad(epsilon) / 2.0);
    y *= y;
    const Etime = y * Math.sin(2.0 * degToRad(l0))
      - 2.0 * e * Math.sin(degToRad(m))
      + 4.0 * e * y * Math.sin(degToRad(m)) * Math.cos(2.0 * degToRad(l0))
      - 0.5 * y * y * Math.sin(4.0 * degToRad(l0))
      - 1.25 * e * e * Math.sin(2.0 * degToRad(m));
    return radToDeg(Etime) * 4.0;
  }

  function hourAngleSunrise(lat, solarDec) {
    const latRad = degToRad(lat);
    const sdRad = degToRad(solarDec);
    const arg = (Math.cos(degToRad(SUNRISE_ZENITH)) / (Math.cos(latRad) * Math.cos(sdRad)))
      - Math.tan(latRad) * Math.tan(sdRad);
    if (arg >= 1) return null;
    if (arg <= -1) return null;
    return radToDeg(Math.acos(clamp(arg, -1, 1)));
  }

  function refractionCorrection(elevDeg) {
    if (elevDeg > 85) return 0;
    const te = Math.tan(degToRad(elevDeg));
    let corr;
    if (elevDeg > 5) {
      corr = 58.1 / te - 0.07 / (te * te * te) + 0.000086 / (te * te * te * te * te);
    } else if (elevDeg > -0.575) {
      corr = 1735 + elevDeg * (-518.2 + elevDeg * (103.4 + elevDeg * (-12.79 + elevDeg * 0.711)));
    } else {
      corr = -20.772 / te;
    }
    return corr / 3600;
  }

  function calcSunriseSetUTCMinutes(jd, lat, lon, rise) {
    let t = julianCentury(jd);
    let eqTime = equationOfTime(t);
    let solarDec = sunDeclination(t);
    let hourAngle = hourAngleSunrise(lat, solarDec);
    if (hourAngle === null) {
      const polarDay = lat * solarDec > 0;
      return { minutes: polarDay ? (rise ? 0 : 1440) : null, polar: polarDay ? 'day' : 'night', eqTime, solarDec };
    }
    if (!rise) hourAngle = -hourAngle;
    let timeUTC = 720 - 4.0 * (lon + hourAngle) - eqTime;

    const jd2 = jd + timeUTC / 1440.0;
    t = julianCentury(jd2);
    eqTime = equationOfTime(t);
    solarDec = sunDeclination(t);
    hourAngle = hourAngleSunrise(lat, solarDec);
    if (hourAngle === null) {
      const polarDay = lat * solarDec > 0;
      return { minutes: polarDay ? (rise ? 0 : 1440) : null, polar: polarDay ? 'day' : 'night', eqTime, solarDec };
    }
    if (!rise) hourAngle = -hourAngle;
    timeUTC = 720 - 4.0 * (lon + hourAngle) - eqTime;
    return { minutes: timeUTC, polar: null, eqTime, solarDec };
  }

  function solarNoonUTCMinutes(jd, lon) {
    const t = julianCentury(jd + 0.5);
    const eqTime = equationOfTime(t);
    return { minutes: 720 - 4.0 * lon - eqTime, eqTime, t };
  }

  function solarPositionUTC(jd, lat, lon) {
    const t = julianCentury(jd);
    const eqTime = equationOfTime(t);
    const decl = sunDeclination(t);
    const utcMinutes = ((jd + 0.5) - Math.floor(jd + 0.5)) * 1440;
    let tst = utcMinutes + eqTime + 4.0 * lon;
    tst = ((tst % 1440) + 1440) % 1440;
    let hourAngle = tst / 4.0 - 180.0;
    if (hourAngle < -180) hourAngle += 360;

    const latRad = degToRad(lat);
    const declRad = degToRad(decl);
    const haRad = degToRad(hourAngle);
    const cosZenith = Math.sin(latRad) * Math.sin(declRad) + Math.cos(latRad) * Math.cos(declRad) * Math.cos(haRad);
    const zenith = radToDeg(Math.acos(clamp(cosZenith, -1, 1)));
    const elevation = 90.0 - zenith;
    const apparent = elevation + refractionCorrection(elevation);

    let azimuth;
    const azDenom = Math.cos(latRad) * Math.sin(degToRad(zenith));
    if (Math.abs(azDenom) > 0.001) {
      let azArg = ((Math.sin(latRad) * Math.cos(degToRad(zenith))) - Math.sin(declRad)) / azDenom;
      azArg = clamp(azArg, -1, 1);
      azimuth = 180.0 - radToDeg(Math.acos(azArg));
      if (hourAngle > 0) azimuth = -azimuth;
    } else {
      azimuth = lat > 0 ? 180.0 : 0.0;
    }
    if (azimuth < 0) azimuth += 360.0;

    return {
      elevation,
      apparentElevation: apparent,
      azimuth,
      declination: decl,
      equationOfTime: eqTime,
      hourAngle,
      zenith
    };
  }

  function localMinutesToUTCJD(year, month, day, localMinutes, tzHours) {
    const utcMinutes = localMinutes - tzHours * 60;
    let y = year;
    let m = month;
    let d = day;
    let mins = utcMinutes;
    while (mins < 0) {
      mins += 1440;
      const prev = shiftDate(y, m, d, -1);
      y = prev.year;
      m = prev.month;
      d = prev.day;
    }
    while (mins >= 1440) {
      mins -= 1440;
      const next = shiftDate(y, m, d, 1);
      y = next.year;
      m = next.month;
      d = next.day;
    }
    const hour = Math.floor(mins / 60);
    const minute = Math.floor(mins % 60);
    const second = Math.round((mins - Math.floor(mins)) * 60);
    return julianDay(y, m, d, hour, minute, second);
  }

  function shiftDate(year, month, day, deltaDays) {
    const dt = new Date(Date.UTC(year, month - 1, day + deltaDays));
    return {
      year: dt.getUTCFullYear(),
      month: dt.getUTCMonth() + 1,
      day: dt.getUTCDate()
    };
  }

  function istanbulParts(date) {
    const src = date instanceof Date ? date : new Date();
    const fmt = new Intl.DateTimeFormat('en-GB', {
      timeZone: 'Europe/Istanbul',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hourCycle: 'h23'
    });
    const parts = {};
    fmt.formatToParts(src).forEach(p => {
      if (p.type !== 'literal') parts[p.type] = p.value;
    });
    let hour = Number(parts.hour);
    if (hour === 24) hour = 0;
    return {
      year: Number(parts.year),
      month: Number(parts.month),
      day: Number(parts.day),
      hour,
      minute: Number(parts.minute),
      second: Number(parts.second)
    };
  }

  function localMinutesNow(date) {
    const p = istanbulParts(date);
    return p.hour * 60 + p.minute + p.second / 60;
  }

  function computeDay(lat, lon, year, month, day, tzHours) {
    const tz = tzHours == null ? TZ_TRT : tzHours;
    const jd = julianDay(year, month, day, 0, 0, 0);
    const rise = calcSunriseSetUTCMinutes(jd, lat, lon, true);
    const set = calcSunriseSetUTCMinutes(jd, lat, lon, false);
    const noon = solarNoonUTCMinutes(jd, lon);

    const sunriseLocal = rise.minutes == null ? null : rise.minutes + tz * 60;
    const sunsetLocal = set.minutes == null ? null : set.minutes + tz * 60;
    const noonLocal = noon.minutes + tz * 60;

    let daylightMinutes = 0;
    if (rise.polar === 'day' || set.polar === 'day') daylightMinutes = 1440;
    else if (sunriseLocal != null && sunsetLocal != null) daylightMinutes = sunsetLocal - sunriseLocal;

    const noonJD = localMinutesToUTCJD(year, month, day, noonLocal, tz);
    const noonPos = solarPositionUTC(noonJD, lat, lon);

    return {
      year,
      month,
      day,
      lat,
      lon,
      tz,
      sunriseLocal,
      sunsetLocal,
      noonLocal,
      daylightMinutes,
      noonElevation: noonPos.elevation,
      noonAzimuth: noonPos.azimuth,
      declination: noonPos.declination,
      equationOfTime: noon.eqTime,
      polar: rise.polar || set.polar || null
    };
  }

  function positionAtLocal(lat, lon, year, month, day, localMinutes, tzHours) {
    const tz = tzHours == null ? TZ_TRT : tzHours;
    const jd = localMinutesToUTCJD(year, month, day, localMinutes, tz);
    return solarPositionUTC(jd, lat, lon);
  }

  function dayBundle(lat, lon, year, month, day, tzHours) {
    const today = computeDay(lat, lon, year, month, day, tzHours);
    const yestDate = shiftDate(year, month, day, -1);
    const yesterday = computeDay(lat, lon, yestDate.year, yestDate.month, yestDate.day, tzHours);
    const tomDate = shiftDate(year, month, day, 1);
    const tomorrow = computeDay(lat, lon, tomDate.year, tomDate.month, tomDate.day, tzHours);
    const deltaSeconds = Math.round((today.daylightMinutes - yesterday.daylightMinutes) * 60);
    return { today, yesterday, tomorrow, deltaSeconds };
  }

  function formatHM(localMinutes) {
    if (localMinutes == null || !Number.isFinite(localMinutes)) return '--:--';
    const rounded = Math.round(wrapMinutes(localMinutes));
    const wrapped = rounded === 1440 ? 0 : rounded;
    const hh = Math.floor(wrapped / 60);
    const mm = wrapped % 60;
    return String(hh).padStart(2, '0') + ':' + String(mm).padStart(2, '0');
  }

  function formatDaylight(minutes) {
    if (!Number.isFinite(minutes)) return '—';
    const total = Math.max(0, Math.round(minutes));
    const h = Math.floor(total / 60);
    const m = total % 60;
    return h + 's ' + m + 'dk';
  }

  function formatDelta(deltaSeconds) {
    if (!Number.isFinite(deltaSeconds) || Math.abs(deltaSeconds) < 1) {
      return { text: 'Gündönümü (değişim yok)', kind: 'flat', seconds: 0 };
    }
    const sign = deltaSeconds > 0 ? 1 : -1;
    const abs = Math.abs(deltaSeconds);
    const dk = Math.floor(abs / 60);
    const sn = abs % 60;
    const verb = sign > 0 ? 'uzadı' : 'kısaldı';
    const prefix = sign > 0 ? '+' : '-';
    return {
      text: prefix + dk + ' dk ' + sn + ' sn ' + verb,
      kind: sign > 0 ? 'up' : 'down',
      seconds: deltaSeconds
    };
  }

  function formatDuration(minutes) {
    if (!Number.isFinite(minutes)) return '—';
    const total = Math.max(0, Math.round(minutes));
    const h = Math.floor(total / 60);
    const m = total % 60;
    if (h <= 0) return m + 'dk';
    return h + 's ' + String(m).padStart(2, '0') + 'dk';
  }

  function compassTR(azimuth) {
    const az = ((azimuth % 360) + 360) % 360;
    const idx = Math.round(az / 22.5) % 16;
    return COMPASS_TR[idx];
  }

  function formatAzimuth(azimuth) {
    const az = Math.round(((azimuth % 360) + 360) % 360);
    return az + '° ' + compassTR(az);
  }

  function formatElevation(elevation) {
    if (!Number.isFinite(elevation)) return '—';
    const txt = elevation.toFixed(1) + '°';
    return elevation < 0 ? txt + ' (Ufuk altı)' : txt;
  }

  function remainingDaylight(bundle, localMinutes) {
    const today = bundle.today;
    const now = localMinutes;
    if (today.polar === 'day') {
      return { label: 'Kutup gündüzü', minutes: null, kind: 'day' };
    }
    if (today.polar === 'night' || today.sunriseLocal == null || today.sunsetLocal == null) {
      return { label: 'Kutup gecesi', minutes: null, kind: 'night' };
    }
    if (now < today.sunriseLocal) {
      const mins = today.sunriseLocal - now;
      return { label: 'Doğuma ' + formatDuration(mins), minutes: mins, kind: 'night' };
    }
    if (now < today.sunsetLocal) {
      const mins = today.sunsetLocal - now;
      return { label: 'Batıma ' + formatDuration(mins), minutes: mins, kind: 'day' };
    }
    const mins = (1440 - now) + bundle.tomorrow.sunriseLocal;
    return { label: 'Doğuma ' + formatDuration(mins), minutes: mins, kind: 'night' };
  }

  function skyTone(elevation) {
    if (elevation >= 12) return 'day';
    if (elevation >= 0) return 'golden';
    if (elevation >= -6) return 'twilight';
    return 'night';
  }

  return {
    TZ_TRT,
    SUNRISE_ZENITH,
    julianDay,
    julianCentury,
    sunDeclination,
    equationOfTime,
    refractionCorrection,
    computeDay,
    positionAtLocal,
    dayBundle,
    istanbulParts,
    localMinutesNow,
    shiftDate,
    formatHM,
    formatDaylight,
    formatDelta,
    formatDuration,
    formatAzimuth,
    formatElevation,
    compassTR,
    remainingDaylight,
    skyTone
  };
});
