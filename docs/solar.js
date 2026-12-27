/**
 * NOAA solar position equations (Meeus / NOAA GML) plus a local
 * lunar ephemeris for moonrise, moonset, phase, and sky position.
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

  function wrap360(deg) {
    return ((deg % 360) + 360) % 360;
  }

  function wrap180(deg) {
    return ((deg + 180) % 360 + 360) % 360 - 180;
  }

  const MOON_LON_TERMS = [
    [0, 0, 1, 0, 6288774, -20905355], [2, 0, -1, 0, 1274027, -3699111], [2, 0, 0, 0, 658314, -2955968],
    [0, 0, 2, 0, 213618, -569925], [0, 1, 0, 0, -185116, 48888], [0, 0, 0, 2, -114332, -3149],
    [2, 0, -2, 0, 58793, 246158], [2, -1, -1, 0, 57066, -152138], [2, 0, 1, 0, 53322, -170733],
    [2, -1, 0, 0, 45758, -204586], [0, 1, -1, 0, -40923, -129620], [1, 0, 0, 0, -34720, 108743],
    [0, 1, 1, 0, -30383, 104755], [2, 0, 0, -2, 15327, 10321], [0, 0, 1, 2, -12528, 0],
    [0, 0, 1, -2, 10980, 79661], [4, 0, -1, 0, 10675, -34782], [0, 0, 3, 0, 10034, -23210],
    [4, 0, -2, 0, 8548, -21636], [2, 1, -1, 0, -7888, 24208], [2, 1, 0, 0, -6766, 30824],
    [1, 0, -1, 0, -5163, -8379], [1, 1, 0, 0, 4987, -16675], [2, -1, 1, 0, 4036, -12831],
    [2, 0, 2, 0, 3994, -10445], [4, 0, 0, 0, 3861, -11650], [2, 0, -3, 0, 3665, 14403],
    [0, 1, -2, 0, -2689, -7003], [2, 0, -1, 2, -2602, 0], [2, -1, -2, 0, 2390, 10056],
    [1, 0, 1, 0, -2348, 6322], [2, -2, 0, 0, 2236, -9884], [0, 1, 2, 0, -2120, 5751],
    [0, 2, 0, 0, -2069, 0], [2, -2, -1, 0, 2048, -4950], [2, 0, 1, -2, -1773, 4130],
    [2, 0, 0, 2, -1595, 0], [4, -1, -1, 0, 1215, -3958], [0, 0, 2, 2, -1110, 0],
    [3, 0, -1, 0, -892, 3258], [2, 1, 1, 0, -810, 2616], [4, -1, -2, 0, 759, -1897],
    [0, 2, -1, 0, -713, -2117], [2, 2, -1, 0, -700, 2354], [2, 1, -2, 0, 691, 0],
    [2, -1, 0, -2, 596, 0], [4, 0, 1, 0, 549, -1423], [0, 0, 4, 0, 537, -1117],
    [4, -1, 0, 0, 520, -1571], [1, 0, -2, 0, -487, -1739], [2, 1, 0, -2, -399, 0],
    [0, 0, 2, -2, -381, -4421], [1, 1, 1, 0, 351, 0], [3, 0, -2, 0, -340, 0],
    [4, 0, -3, 0, 330, 0], [2, -1, 2, 0, 327, 0], [0, 2, 1, 0, -323, 1165],
    [1, 1, -1, 0, 299, 0], [2, 0, 3, 0, 294, 0]
  ];

  const MOON_LAT_TERMS = [
    [0, 0, 0, 1, 5128122], [0, 0, 1, 1, 280602], [0, 0, 1, -1, 277693], [2, 0, 0, -1, 173237],
    [2, 0, -1, 1, 55413], [2, 0, -1, -1, 46271], [2, 0, 0, 1, 32573], [0, 0, 2, 1, 17198],
    [2, 0, 1, -1, 9266], [0, 0, 2, -1, 8822], [2, -1, 0, -1, 8216], [2, 0, -2, -1, 4324],
    [2, 0, 1, 1, 4200], [2, 1, 0, -1, -3359], [2, -1, -1, 1, 2463], [2, -1, 0, 1, 2211],
    [2, -1, -1, -1, 2065], [0, 1, -1, -1, -1870], [4, 0, -1, -1, 1828], [0, 1, 0, 1, -1794],
    [0, 0, 0, 3, -1749], [0, 1, -1, 1, -1565], [1, 0, 0, 1, -1491], [0, 1, 1, 1, -1475],
    [0, 1, 1, -1, -1410], [0, 1, 0, -1, -1344], [1, 0, 0, -1, -1335], [0, 0, 3, 1, 1107],
    [4, 0, 0, -1, 1021], [4, 0, -1, 1, 833], [0, 0, 1, -3, 777], [4, 0, -2, 1, 671],
    [2, 0, 0, -3, 607], [2, 0, 2, -1, 596], [2, -1, 1, -1, 491], [2, 0, -2, 1, -451],
    [0, 0, 3, -1, 439], [2, 0, 2, 1, 422], [2, 0, -3, -1, 421], [2, 1, -1, 1, -366],
    [2, 1, 0, 1, -351], [4, 0, 0, 1, 331], [2, -1, 1, 1, 315], [2, -2, 0, -1, 302],
    [0, 0, 1, 3, -283], [2, 1, 1, -1, -229], [1, 1, 0, -1, 223], [1, 1, 0, 1, 223],
    [0, 1, -2, -1, -220], [2, 1, -1, -1, -220], [1, 0, 1, 1, -185], [2, -1, -2, -1, 181],
    [0, 1, 2, 1, -177], [4, 0, -2, -1, 176], [4, -1, -1, -1, 166], [1, 0, 1, -1, -164],
    [4, 0, 1, -1, 132], [1, 0, -1, -1, -119], [4, -1, 0, -1, 115], [2, -2, 0, 1, 107]
  ];

  function moonEcliptic(jd) {
    const T = julianCentury(jd);
    const Lp = wrap360(218.3164477 + 481267.88123421 * T - 0.0015786 * T * T + T * T * T / 538841 - T * T * T * T / 65194000);
    const D = wrap360(297.8501921 + 445267.1114034 * T - 0.0018819 * T * T + T * T * T / 545868 - T * T * T * T / 113065000);
    const M = wrap360(357.5291092 + 35999.0502909 * T - 0.0001536 * T * T + T * T * T / 24490000);
    const Mp = wrap360(134.9633964 + 477198.8675055 * T + 0.0087414 * T * T + T * T * T / 69699 - T * T * T * T / 14712000);
    const F = wrap360(93.2720950 + 483202.0175233 * T - 0.0036539 * T * T - T * T * T / 3526000 + T * T * T * T / 863310000);
    const A1 = wrap360(119.75 + 131.849 * T);
    const A2 = wrap360(53.09 + 479264.290 * T);
    const A3 = wrap360(313.45 + 481266.484 * T);
    const E = 1 - 0.002516 * T - 0.0000074 * T * T;

    let sumL = 0;
    let sumR = 0;
    let sumB = 0;
    for (let i = 0; i < MOON_LON_TERMS.length; i++) {
      const term = MOON_LON_TERMS[i];
      const arg = degToRad(term[0] * D + term[1] * M + term[2] * Mp + term[3] * F);
      const ecorr = Math.abs(term[1]) === 1 ? E : (Math.abs(term[1]) === 2 ? E * E : 1);
      sumL += term[4] * ecorr * Math.sin(arg);
      sumR += term[5] * ecorr * Math.cos(arg);
    }
    for (let i = 0; i < MOON_LAT_TERMS.length; i++) {
      const term = MOON_LAT_TERMS[i];
      const arg = degToRad(term[0] * D + term[1] * M + term[2] * Mp + term[3] * F);
      const ecorr = Math.abs(term[1]) === 1 ? E : (Math.abs(term[1]) === 2 ? E * E : 1);
      sumB += term[4] * ecorr * Math.sin(arg);
    }
    sumL += 3958 * Math.sin(degToRad(A1)) + 1962 * Math.sin(degToRad(Lp - F)) + 318 * Math.sin(degToRad(A2));
    sumB += -2235 * Math.sin(degToRad(Lp)) + 382 * Math.sin(degToRad(A3))
      + 175 * Math.sin(degToRad(A1 - F)) + 175 * Math.sin(degToRad(A1 + F))
      + 127 * Math.sin(degToRad(Lp - Mp)) - 115 * Math.sin(degToRad(Lp + Mp));

    return {
      lon: wrap360(Lp + sumL / 1e6),
      lat: sumB / 1e6,
      dist: 385000.56 + sumR / 1000,
      T
    };
  }

  function sunEclipticLongitude(jd) {
    const T = julianCentury(jd);
    const L0 = wrap360(280.46646 + 36000.76983 * T + 0.0003032 * T * T);
    const M = wrap360(357.52911 + 35999.05029 * T - 0.0001537 * T * T);
    const C = (1.914602 - 0.004817 * T - 0.000014 * T * T) * Math.sin(degToRad(M))
      + (0.019993 - 0.000101 * T) * Math.sin(degToRad(2 * M))
      + 0.000289 * Math.sin(degToRad(3 * M));
    return wrap360(L0 + C);
  }

  function eclipticToEquatorial(lon, lat, eps) {
    const lonR = degToRad(lon);
    const latR = degToRad(lat);
    const epsR = degToRad(eps);
    const ra = Math.atan2(
      Math.sin(lonR) * Math.cos(epsR) - Math.tan(latR) * Math.sin(epsR),
      Math.cos(lonR)
    );
    const dec = Math.asin(clamp(
      Math.sin(latR) * Math.cos(epsR) + Math.cos(latR) * Math.sin(epsR) * Math.sin(lonR),
      -1,
      1
    ));
    return { ra: wrap360(radToDeg(ra)), dec: radToDeg(dec) };
  }

  function greenwichSiderealDeg(jd) {
    const T = julianCentury(jd);
    return wrap360(
      280.46061837
      + 360.98564736629 * (jd - 2451545.0)
      + 0.000387933 * T * T
      - T * T * T / 38710000
    );
  }

  function moonPhaseNameTR(illumination, waxing) {
    const illum = clamp(illumination, 0, 1);
    if (illum < 0.03) return 'Yeni Ay';
    if (illum > 0.97) return 'Dolunay';
    if (Math.abs(illum - 0.5) < 0.035) return waxing ? 'İlk Dördün' : 'Son Dördün';
    if (illum < 0.5) return waxing ? 'Büyüyen Hilal' : 'Küçülen Hilal';
    return waxing ? 'Büyüyen Şişkin Ay' : 'Küçülen Şişkin Ay';
  }

  function moonStateUTC(jd, lat, lon, heightM) {
    const moon = moonEcliptic(jd);
    const eps = obliquityCorrection(moon.T);
    const eq = eclipticToEquatorial(moon.lon, moon.lat, eps);
    const lst = wrap360(greenwichSiderealDeg(jd) + lon);
    const ha = wrap180(lst - eq.ra);

    const hp = radToDeg(Math.asin(clamp(6378.14 / moon.dist, -1, 1)));
    const sd = radToDeg(Math.asin(clamp(1737.4 / moon.dist, -1, 1)));

    const latR = degToRad(lat);
    const u = Math.atan(0.99664719 * Math.tan(latR));
    const h = (heightM || 0) / 6378140;
    const rhoSin = 0.99664719 * Math.sin(u) + h * Math.sin(latR);
    const rhoCos = Math.cos(u) + h * Math.cos(latR);
    const haR = degToRad(ha);
    const decR = degToRad(eq.dec);
    const sinPi = Math.sin(degToRad(hp));
    const dRa = Math.atan2(
      -rhoCos * sinPi * Math.sin(haR),
      Math.cos(decR) - rhoCos * sinPi * Math.cos(haR)
    );
    const raTopo = eq.ra + radToDeg(dRa);
    const decTopo = radToDeg(Math.atan2(
      (Math.sin(decR) - rhoSin * sinPi) * Math.cos(dRa),
      Math.cos(decR) - rhoCos * sinPi * Math.cos(haR)
    ));
    const haTopo = wrap180(lst - raTopo);

    const decTopoR = degToRad(decTopo);
    const haTopoR = degToRad(haTopo);
    const sinAlt = Math.sin(latR) * Math.sin(decTopoR)
      + Math.cos(latR) * Math.cos(decTopoR) * Math.cos(haTopoR);
    const altitude = radToDeg(Math.asin(clamp(sinAlt, -1, 1)));
    const apparent = altitude + refractionCorrection(altitude);

    let azimuth = 0;
    const cosAlt = Math.cos(degToRad(altitude));
    if (Math.abs(cosAlt) > 1e-6) {
      const sinAz = -Math.sin(haTopoR) * Math.cos(decTopoR) / cosAlt;
      const cosAz = (Math.sin(decTopoR) - Math.sin(latR) * Math.sin(degToRad(altitude)))
        / (Math.cos(latR) * cosAlt);
      azimuth = wrap360(radToDeg(Math.atan2(sinAz, cosAz)));
    }

    const sunLon = sunEclipticLongitude(jd);
    const elongation = wrap360(moon.lon - sunLon);
    const sunDistKm = 149597870.7;
    const psi = Math.acos(clamp(Math.cos(degToRad(moon.lat)) * Math.cos(degToRad(elongation)), -1, 1));
    const phaseAngle = Math.atan2(
      sunDistKm * Math.sin(psi),
      moon.dist - sunDistKm * Math.cos(psi)
    );
    const illumination = (1 + Math.cos(phaseAngle)) / 2;
    const waxing = elongation < 180;

    return {
      elevation: altitude,
      apparentElevation: apparent,
      azimuth,
      illumination,
      illuminationPct: illumination * 100,
      waxing,
      phaseName: moonPhaseNameTR(illumination, waxing),
      elongation,
      phaseAngle: radToDeg(phaseAngle),
      distanceKm: moon.dist,
      parallax: hp,
      semidiameter: sd,
      aboveHorizon: altitude + sd + 0.5667 >= 0
    };
  }

  function moonRiseSetTarget(state) {
    return -(state.semidiameter) - 0.5667;
  }

  function moonPositionAtLocal(lat, lon, year, month, day, localMinutes, tzHours, heightM) {
    const tz = tzHours == null ? TZ_TRT : tzHours;
    const jd = localMinutesToUTCJD(year, month, day, localMinutes, tz);
    return moonStateUTC(jd, lat, lon, heightM);
  }

  function moonAltitudeResidual(lat, lon, year, month, day, localMinutes, tzHours, heightM) {
    const state = moonPositionAtLocal(lat, lon, year, month, day, localMinutes, tzHours, heightM);
    return { state, residual: state.elevation - moonRiseSetTarget(state) };
  }

  function findMoonCrossings(lat, lon, year, month, day, rise, tzHours, heightM) {
    const events = [];
    const step = 10;
    let prevM = -30;
    let prev = moonAltitudeResidual(lat, lon, year, month, day, prevM, tzHours, heightM);
    for (let m = -20; m <= 1470; m += step) {
      const cur = moonAltitudeResidual(lat, lon, year, month, day, m, tzHours, heightM);
      const crossed = rise
        ? (prev.residual < 0 && cur.residual >= 0)
        : (prev.residual > 0 && cur.residual <= 0);
      if (crossed) {
        let a = prevM;
        let b = m;
        for (let i = 0; i < 24; i++) {
          const mid = (a + b) / 2;
          const sample = moonAltitudeResidual(lat, lon, year, month, day, mid, tzHours, heightM);
          const hit = rise ? sample.residual >= 0 : sample.residual <= 0;
          if (hit) b = mid;
          else a = mid;
        }
        const t = (a + b) / 2;
        if (t >= 0 && t < 1440) events.push(t);
      }
      prevM = m;
      prev = cur;
    }
    return events;
  }

  const moonDayEventCache = Object.create(null);
  const moonEventWindowCache = Object.create(null);

  function moonCacheKey(lat, lon, year, month, day, tzHours, heightM) {
    return [lat, lon, year, month, day, tzHours, heightM || 0].join('|');
  }

  function moonDayEvents(lat, lon, year, month, day, tzHours, heightM) {
    const tz = tzHours == null ? TZ_TRT : tzHours;
    const key = moonCacheKey(lat, lon, year, month, day, tz, heightM);
    if (moonDayEventCache[key]) return moonDayEventCache[key];
    const result = {
      year,
      month,
      day,
      rises: findMoonCrossings(lat, lon, year, month, day, true, tz, heightM),
      sets: findMoonCrossings(lat, lon, year, month, day, false, tz, heightM)
    };
    moonDayEventCache[key] = result;
    return result;
  }

  function collectMoonEvents(lat, lon, year, month, day, tzHours, heightM) {
    const tz = tzHours == null ? TZ_TRT : tzHours;
    const key = moonCacheKey(lat, lon, year, month, day, tz, heightM);
    if (moonEventWindowCache[key]) return moonEventWindowCache[key];
    const events = [];
    for (let offset = -2; offset <= 2; offset++) {
      const date = shiftDate(year, month, day, offset);
      const dayEvents = moonDayEvents(lat, lon, date.year, date.month, date.day, tz, heightM);
      dayEvents.rises.forEach(mins => {
        events.push({ kind: 'rise', minutes: mins, dayOffset: offset, abs: offset * 1440 + mins });
      });
      dayEvents.sets.forEach(mins => {
        events.push({ kind: 'set', minutes: mins, dayOffset: offset, abs: offset * 1440 + mins });
      });
    }
    events.sort((a, b) => a.abs - b.abs);
    moonEventWindowCache[key] = events;
    return events;
  }

  function formatMoonEvent(event) {
    if (!event) return 'Yok';
    const clock = formatHM(event.minutes);
    if (event.dayOffset === -1) return clock + ' dün';
    if (event.dayOffset === 1) return clock + ' yarın';
    if (event.dayOffset < -1) return clock + ' önce';
    if (event.dayOffset > 1) return clock + ' sonra';
    return clock;
  }

  function moonPassEvents(events, aboveHorizon, nowAbs) {
    let rise = null;
    let set = null;
    if (aboveHorizon) {
      for (let i = events.length - 1; i >= 0; i--) {
        if (events[i].kind === 'rise' && events[i].abs <= nowAbs + 0.2) {
          rise = events[i];
          break;
        }
      }
      for (let i = 0; i < events.length; i++) {
        if (events[i].kind === 'set' && events[i].abs >= nowAbs - 0.2) {
          set = events[i];
          break;
        }
      }
    } else {
      for (let i = 0; i < events.length; i++) {
        if (events[i].kind === 'rise' && events[i].abs >= nowAbs - 0.2) {
          rise = events[i];
          break;
        }
      }
      if (rise) {
        for (let i = 0; i < events.length; i++) {
          if (events[i].kind === 'set' && events[i].abs + 0.2 >= rise.abs) {
            set = events[i];
            break;
          }
        }
      }
    }
    return { rise, set };
  }

  function moonCycleAt(lat, lon, year, month, day, localMinutes, tzHours, heightM) {
    const tz = tzHours == null ? TZ_TRT : tzHours;
    const pos = moonPositionAtLocal(lat, lon, year, month, day, localMinutes, tz, heightM);
    const today = moonDayEvents(lat, lon, year, month, day, tz, heightM);
    const events = collectMoonEvents(lat, lon, year, month, day, tz, heightM);
    const nowAbs = localMinutes;
    const pass = moonPassEvents(events, pos.aboveHorizon, nowAbs);
    const rise = pass.rise;
    const set = pass.set;

    const notes = [];
    if (!today.rises.length) notes.push('Bugün ay doğumu yok');
    if (!today.sets.length) notes.push('Bugün ay batımı yok');
    if (!pos.aboveHorizon) notes.push('Ay şu an ufuk altında');

    let remain;
    if (pos.aboveHorizon && set) {
      remain = { label: 'Batıma ' + formatDuration(set.abs - nowAbs), kind: 'up', tile: 'set' };
    } else if (!pos.aboveHorizon && rise) {
      remain = { label: 'Doğuma ' + formatDuration(rise.abs - nowAbs), kind: 'down', tile: 'rise' };
    } else {
      remain = {
        label: pos.aboveHorizon ? 'Ay gökyüzünde' : 'Ay ufuk altında',
        kind: pos.aboveHorizon ? 'up' : 'down',
        tile: pos.aboveHorizon ? 'set' : 'rise'
      };
    }

    return {
      position: pos,
      today,
      rise,
      set,
      riseText: formatMoonEvent(rise),
      setText: formatMoonEvent(set),
      notes,
      remain,
      aboveHorizon: pos.aboveHorizon
    };
  }

  function formatIllumination(pct) {
    if (!Number.isFinite(pct)) return '—';
    return '%' + Math.round(pct);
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
    skyTone,
    moonEcliptic,
    moonStateUTC,
    moonPositionAtLocal,
    moonDayEvents,
    collectMoonEvents,
    moonCycleAt,
    moonPhaseNameTR,
    formatMoonEvent,
    formatIllumination
  };
});
