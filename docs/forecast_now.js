/**
 * Current-hour forecast helpers for the PWA.
 * Hourly rows only carry time + dd.mm, so year/month rollover is resolved
 * against Europe/Istanbul "now".
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  root.AfyonForecastNow = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const PRECIP_WET_MM = 0.1;
  const LIVE_OBS_MAX_AGE_MS = 45 * 60 * 1000;
  const FOG_STATIONS = ['Bolvadin', 'Emirdağ', 'Bayat'];
  const LIVE_RAIN_HADISE = { HY: 1, HHY: 1, Y: 1, KY: 1, SY: 1, HSY: 1, GSY: 1 };
  const LIVE_SNOW_HADISE = { K: 1, HK: 1 };
  const LIVE_MIX_HADISE = { YKY: 1, KKY: 1 };
  const WIND_NAME_BY_SHORT = {
    K: 'Kuzey (Yıldız)',
    KD: 'Kuzeydoğu (Poyraz)',
    D: 'Doğu (Gündoğusu)',
    GD: 'Güneydoğu (Keşişleme)',
    G: 'Güney (Kıble)',
    GB: 'Güneybatı (Lodos)',
    B: 'Batı (Günbatısı)',
    KB: 'Kuzeybatı (Karayel)'
  };

  function finite(value) {
    const num = Number(value);
    return Number.isFinite(num) ? num : null;
  }

  function istanbulParts(date) {
    if (rootAfyonSolar() && typeof rootAfyonSolar().istanbulParts === 'function') {
      return rootAfyonSolar().istanbulParts(date);
    }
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

  function rootAfyonSolar() {
    return (typeof globalThis !== 'undefined' && globalThis.AfyonSolar) || null;
  }

  function resolveHourStamp(hour, nowParts) {
    const now = nowParts || istanbulParts();
    const timeTxt = String((hour && hour.time) || '00:00');
    const dayTxt = String((hour && hour.day) || '');
    const timeBits = timeTxt.split(':');
    const dayBits = dayTxt.split('.');
    const hh = Number(timeBits[0]);
    const mi = Number(timeBits[1]);
    const dd = Number(dayBits[0]);
    const mm = Number(dayBits[1]);
    let year = now.year;
    if (mm === 12 && now.month === 1) year -= 1;
    else if (mm === 1 && now.month === 12) year += 1;
    return {
      year,
      month: Number.isFinite(mm) ? mm : now.month,
      day: Number.isFinite(dd) ? dd : now.day,
      hour: Number.isFinite(hh) ? hh : 0,
      minute: Number.isFinite(mi) ? mi : 0
    };
  }

  function stampValue(parts) {
    return (((((parts.year * 100) + parts.month) * 100 + parts.day) * 100 + parts.hour) * 100) + parts.minute;
  }

  function remainingHourly(hours, nowParts) {
    const now = nowParts || istanbulParts();
    const cutoff = stampValue({
      year: now.year,
      month: now.month,
      day: now.day,
      hour: now.hour,
      minute: 0
    });
    return (hours || []).filter(hour => stampValue(resolveHourStamp(hour, now)) >= cutoff);
  }

  function partsToUtcMs(parts) {
    if (!parts) return Date.now();
    return Date.UTC(
      parts.year,
      (parts.month || 1) - 1,
      parts.day || 1,
      (parts.hour || 0) - 3,
      parts.minute || 0,
      parts.second || 0
    );
  }

  function liveObsIsFresh(liveObs, nowParts) {
    if (!liveObs) return false;
    const hadise = String(liveObs.hadise || '').trim();
    if (!hadise) return false;
    if (!liveObs.obs_iso) return true;
    const obsMs = Date.parse(liveObs.obs_iso);
    if (!Number.isFinite(obsMs)) return true;
    const nowMs = nowParts ? partsToUtcMs(nowParts) : Date.now();
    const age = nowMs - obsMs;
    return age >= (-5 * 60 * 1000) && age <= LIVE_OBS_MAX_AGE_MS;
  }

  function livePrecipKind(liveObs) {
    const code = String((liveObs && liveObs.hadise) || '').trim().toUpperCase();
    if (LIVE_SNOW_HADISE[code]) return 'SNOW';
    if (LIVE_MIX_HADISE[code]) return 'MIX';
    if (LIVE_RAIN_HADISE[code]) return 'RAIN';
    return null;
  }

  function hourPrecipKind(hour) {
    if (!hour) return null;
    const precip = finite(hour.precip) || 0;
    const phase = String(hour.phase || '').trim().toUpperCase();
    if (phase === 'SNOW' || phase === 'MIX' || phase === 'RAIN') return phase;
    if (precip >= PRECIP_WET_MM) {
      const snow = finite(hour.snow) || 0;
      return snow >= 0.05 ? 'SNOW' : 'RAIN';
    }
    return null;
  }

  function hourIsWet(hour) {
    return hourPrecipKind(hour) !== null;
  }

  function windLabels(hour) {
    const short = String((hour && hour.wind_dir) || '-').trim().toUpperCase() || '-';
    const name = (hour && hour.wind_dir_name) || WIND_NAME_BY_SHORT[short] || short;
    return { name, short };
  }

  function ongoingAlert(kind, endHour) {
    let title = 'Yağış Sürüyor';
    let icon = '🌧';
    let level = 'rain';
    let noun = 'Yağmur';
    if (kind === 'SNOW') {
      title = 'Kar Yağışı Sürüyor';
      icon = '❄️';
      level = 'snow';
      noun = 'Kar';
    } else if (kind === 'MIX') {
      title = 'Karla Karışık Yağış Sürüyor';
      icon = '🌨';
      level = 'snow';
      noun = 'Sulu kar';
    }
    const detail = (endHour && endHour.time)
      ? `${noun} devam ediyor; ${endHour.time} civarında kesilmesi bekleniyor.`
      : `${noun} devam ediyor.`;
    return { level, icon, title, detail };
  }

  function forecastPossibleAlert(hours) {
    const wet = (hours || []).slice(0, 6).filter(hourIsWet);
    if (!wet.length) return null;
    const kind = hourPrecipKind(wet[0]) || 'RAIN';
    const maxPrecip = Math.max.apply(null, wet.map(hour => finite(hour.precip) || 0));
    const light = maxPrecip < 1;
    if (kind === 'SNOW') {
      const noun = light ? 'hafif kar' : 'kar';
      return {
        level: 'snow',
        icon: '❄️',
        title: 'Kar Beklentisi',
        detail: `Canlı gözlem yağış göstermiyor; modeller önümüzdeki saatlerde ${noun} bekliyor.`
      };
    }
    if (kind === 'MIX') {
      const noun = light ? 'hafif sulu kar' : 'sulu kar';
      return {
        level: 'snow',
        icon: '🌨',
        title: 'Sulu Kar Beklentisi',
        detail: `Canlı gözlem yağış göstermiyor; modeller önümüzdeki saatlerde ${noun} bekliyor.`
      };
    }
    const noun = light ? 'hafif yağmur' : 'yağmur';
    return {
      level: 'rain',
      icon: '🌧',
      title: 'Yağış Beklentisi',
      detail: `Canlı gözlem yağış göstermiyor; modeller önümüzdeki saatlerde ${noun} bekliyor.`
    };
  }

  function upcomingAlert(hour) {
    const kind = hourPrecipKind(hour) || 'RAIN';
    const hStr = hour.time || '';
    const amt = Math.round(((finite(hour.precip) || 0) + Number.EPSILON) * 10) / 10;
    if (kind === 'SNOW') {
      return {
        level: 'snow',
        icon: '❄️',
        title: 'Kar Yağışı Yaklaşıyor',
        detail: `${hStr} itibarıyla kar bekleniyor (~${amt} mm/sa).`
      };
    }
    if (kind === 'MIX') {
      return {
        level: 'snow',
        icon: '🌨',
        title: 'Karla Karışık Yağmur',
        detail: `${hStr} itibarıyla sulu kar/yağmur geçişi (~${amt} mm/sa).`
      };
    }
    return {
      level: 'rain',
      icon: '🌧',
      title: 'Yağış Başlamak Üzere',
      detail: `${hStr} itibarıyla yağmur bekleniyor (~${amt} mm/sa).`
    };
  }

  function precipEndHour(hours, currentlyWet) {
    if (!hours || !hours.length || !currentlyWet) return null;
    let start = 0;
    if (!hourIsWet(hours[0])) {
      while (start < hours.length && !hourIsWet(hours[start])) start += 1;
      if (start >= hours.length) return null;
    }
    for (let i = start; i < hours.length; i += 1) {
      if (!hourIsWet(hours[i])) return hours[i];
    }
    return null;
  }

  function buildPrecipAlert(hours, liveObs, nowParts) {
    const remaining = hours || [];
    const liveFresh = liveObsIsFresh(liveObs, nowParts);
    const liveKind = liveFresh ? livePrecipKind(liveObs) : null;
    const currentKind = remaining.length ? hourPrecipKind(remaining[0]) : null;
    if (liveFresh) {
      if (liveKind) return ongoingAlert(liveKind, precipEndHour(remaining, true));
      return forecastPossibleAlert(remaining);
    }
    if (currentKind) {
      return ongoingAlert(currentKind, precipEndHour(remaining, true));
    }
    const next3 = remaining.slice(0, 3);
    for (let i = 0; i < next3.length; i += 1) {
      if (hourIsWet(next3[i])) return upcomingAlert(next3[i]);
    }
    return null;
  }

  function buildStationAlerts(loc, hours, liveObs, nowParts) {
    const remaining = remainingHourly(hours, nowParts);
    const alerts = [];
    const future24 = remaining.slice(0, 24);
    const precipAlert = buildPrecipAlert(future24.length ? future24 : remaining, liveObs, nowParts);
    if (!future24.length) {
      if (precipAlert) alerts.push(precipAlert);
      return alerts;
    }
    if (precipAlert) alerts.push(precipAlert);

    const temps = future24.map(h => finite(h.temp)).filter(v => v !== null);
    let min24 = null;
    if (temps.length) {
      min24 = Math.round(Math.min.apply(null, temps) * 10) / 10;
      let minRow = future24[0];
      future24.forEach(h => {
        const t = finite(h.temp);
        const cur = finite(minRow.temp);
        if (t !== null && (cur === null || t < cur)) minRow = h;
      });
      const liveTemp = finite(liveObs && liveObs.temp);
      if (liveTemp !== null) min24 = Math.min(min24, Math.round(liveTemp * 10) / 10);
      const minTime = minRow.time || '';
      if (min24 <= -4) {
        alerts.push({
          level: 'frost',
          icon: '🥶',
          title: `Kuvvetli Don & Buzlanma (${min24}°C)`,
          detail: `En düşük ${minTime} civarında ${min24}°C; yollarda gizli buzlanmaya dikkat.`
        });
      } else if (min24 <= -1) {
        alerts.push({
          level: 'frost',
          icon: '❄️',
          title: `Gece Don & Ayaz Riski (${min24}°C)`,
          detail: `${minTime} civarında sıcaklık ${min24}°C'ye inerek kırağı/buzlanma yapacak.`
        });
      }
    }

    let maxWind = null;
    let windRow = null;
    future24.forEach(h => {
      const w = finite(h.wind);
      if (w === null) return;
      if (maxWind === null || w > maxWind) {
        maxWind = w;
        windRow = h;
      }
    });
    if (maxWind !== null && Math.round(maxWind) >= 30 && windRow) {
      const labels = windLabels(windRow);
      const maxRounded = Math.round(maxWind);
      alerts.push({
        level: 'wind',
        icon: '💨',
        title: `Kuvvetli Rüzgar (${labels.short} ${maxRounded} km/s)`,
        detail: `${windRow.time || ''} civarında ${labels.name} yönünden sert hamleler bekleniyor.`
      });
    }

    const next12 = future24.slice(0, 12);
    const windVals = next12.map(h => finite(h.wind)).filter(v => v !== null);
    const precipSum = next12.reduce((sum, h) => sum + (finite(h.precip) || 0), 0);
    if (
      min24 !== null
      && windVals.length
      && min24 <= -1
      && (windVals.reduce((a, b) => a + b, 0) / windVals.length) <= 8.5
      && precipSum < 0.2
      && FOG_STATIONS.indexOf(loc) !== -1
    ) {
      alerts.push({
        level: 'fog',
        icon: '🌫',
        title: 'Sabah Pus, Sis & Yoğun Kırağı',
        detail: 'Zayıf rüzgar ve açık gökyüzü nedeniyle görüş mesafesinde azalma olabilir.'
      });
    }

    return alerts;
  }

  return {
    PRECIP_WET_MM,
    istanbulParts,
    resolveHourStamp,
    remainingHourly,
    liveObsIsFresh,
    livePrecipKind,
    hourPrecipKind,
    hourIsWet,
    buildPrecipAlert,
    buildStationAlerts
  };
});
