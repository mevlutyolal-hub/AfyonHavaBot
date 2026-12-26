/**
 * Live weather scene resolver and nighttime hourly icons.
 * Pure functions: no DOM, no network. Used by the PWA and Node tests.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  root.AfyonWeatherScene = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const HADISE_KIND = {
    A: 'clear',
    AB: 'partly-cloudy',
    PB: 'partly-cloudy',
    CB: 'cloudy',
    HY: 'drizzle',
    HHY: 'drizzle',
    Y: 'rain',
    KY: 'heavy-rain',
    SY: 'heavy-rain',
    HSY: 'drizzle',
    K: 'snow',
    HK: 'snow',
    YKY: 'sleet',
    KKY: 'sleet',
    SIS: 'fog',
    PUS: 'fog',
    GSY: 'storm',
    GG: 'storm'
  };

  const PALETTES = {
    'drizzle-night': { top: '#0b1524', mid: '#15263c', bot: '#0a121c', theme: '#0b1524' },
    'drizzle-twilight': { top: '#101c2e', mid: '#1c3148', bot: '#121820', theme: '#101c2e' },
    'drizzle-day': { top: '#1a3348', mid: '#2a4a62', bot: '#152838', theme: '#1a3348' },
    'rain-night': { top: '#0a1422', mid: '#132338', bot: '#091018', theme: '#0a1422' },
    'rain-twilight': { top: '#0f1c2c', mid: '#1a3046', bot: '#10161e', theme: '#0f1c2c' },
    'rain-day': { top: '#173044', mid: '#27485e', bot: '#132636', theme: '#173044' },
    'heavy-rain-night': { top: '#08111c', mid: '#101e30', bot: '#070d14', theme: '#08111c' },
    'heavy-rain-twilight': { top: '#0c1826', mid: '#16283c', bot: '#0d141c', theme: '#0c1826' },
    'heavy-rain-day': { top: '#142838', mid: '#223e54', bot: '#101e2c', theme: '#142838' },
    'snow-night': { top: '#10182c', mid: '#1c2d4a', bot: '#0d1524', theme: '#10182c' },
    'snow-twilight': { top: '#162238', mid: '#2a3d5c', bot: '#141c2c', theme: '#162238' },
    'snow-day': { top: '#1c3a58', mid: '#2d5274', bot: '#163044', theme: '#1c3a58' },
    'sleet-night': { top: '#0e1728', mid: '#1a2c46', bot: '#0c1420', theme: '#0e1728' },
    'sleet-twilight': { top: '#142033', mid: '#263a56', bot: '#121a28', theme: '#142033' },
    'sleet-day': { top: '#1a3652', mid: '#2b4e6e', bot: '#152c42', theme: '#1a3652' },
    'storm-night': { top: '#070b16', mid: '#12182c', bot: '#060910', theme: '#070b16' },
    'storm-twilight': { top: '#0c1020', mid: '#1a1e34', bot: '#0a0e18', theme: '#0c1020' },
    'storm-day': { top: '#12182c', mid: '#222844', bot: '#101424', theme: '#12182c' },
    'fog-night': { top: '#141c28', mid: '#243040', bot: '#121820', theme: '#141c28' },
    'fog-twilight': { top: '#1a2432', mid: '#2c3a4a', bot: '#161e28', theme: '#1a2432' },
    'fog-day': { top: '#2a3c4e', mid: '#3d5366', bot: '#243444', theme: '#2a3c4e' },
    'cloudy-night': { top: '#0e1626', mid: '#1a2740', bot: '#0c121c', theme: '#0e1626' },
    'cloudy-twilight': { top: '#142033', mid: '#24344c', bot: '#121820', theme: '#142033' },
    'cloudy-day': { top: '#24384c', mid: '#355068', bot: '#1c2e40', theme: '#24384c' },
    'partly-cloudy-night': { top: '#08101f', mid: '#12203a', bot: '#070d18', theme: '#08101f' },
    'partly-cloudy-twilight': { top: '#12182c', mid: '#3a2a3c', bot: '#1c2430', theme: '#12182c' },
    'partly-cloudy-day': { top: '#0f3a6c', mid: '#1d5a96', bot: '#12345c', theme: '#0f3a6c' },
    'clear-night': { top: '#050914', mid: '#0c1730', bot: '#070c18', theme: '#050914' },
    'clear-twilight': { top: '#0e1630', mid: '#3a2a42', bot: '#241c28', theme: '#0e1630' },
    'clear-day': { top: '#0e3a70', mid: '#1c5aa0', bot: '#12345e', theme: '#0e3a70' }
  };

  const SUN_ICONS = ['☀️', '🌞', '🌤️', '⛅', '🌥️', '🌤', '⛅'];

  function foldTr(value) {
    return String(value || '')
      .toLocaleLowerCase('tr-TR')
      .replace(/ı/g, 'i')
      .replace(/ğ/g, 'g')
      .replace(/ü/g, 'u')
      .replace(/ş/g, 's')
      .replace(/ö/g, 'o')
      .replace(/ç/g, 'c')
      .trim();
  }

  function timeOfDayFromElevation(elevation) {
    const elev = Number(elevation);
    if (!Number.isFinite(elev) || elev < -4) return 'night';
    if (elev <= 6) return 'twilight';
    return 'day';
  }

  function kindFromWmo(code) {
    const n = Number(code);
    if (!Number.isFinite(n)) return null;
    if (n === 0) return 'clear';
    if (n === 1 || n === 2) return 'partly-cloudy';
    if (n === 3) return 'cloudy';
    if (n === 45 || n === 48) return 'fog';
    if (n >= 51 && n <= 55) return 'drizzle';
    if (n === 56 || n === 57 || n === 66 || n === 67) return 'sleet';
    if (n >= 61 && n <= 63) return 'rain';
    if (n === 65) return 'heavy-rain';
    if ((n >= 71 && n <= 77) || n === 85 || n === 86) return 'snow';
    if (n === 80) return 'drizzle';
    if (n === 81) return 'rain';
    if (n === 82) return 'heavy-rain';
    if (n >= 95 && n <= 99) return 'storm';
    return null;
  }

  function kindFromText(text) {
    const t = foldTr(text);
    if (!t) return null;
    if (t.includes('gok gurult') || t.includes('oraj') || t.includes('simsek')) return 'storm';
    if (t.includes('sulu kar') || t.includes('karla karisik')) return 'sleet';
    if (t.includes('kar yag') || t.includes('karli')) return 'snow';
    if (t.includes('kuvvetli yag') || t.includes('saganak')) {
      if (t.includes('hafif saganak')) return 'drizzle';
      return 'heavy-rain';
    }
    if (t.includes('hafif yagmur') || t.includes('cifis') || t.includes('cisenti')) return 'drizzle';
    if (t.includes('yagmur') || t.includes('yagis')) return 'rain';
    if (t.includes('sisli') || t.includes('sis ') || t === 'sis' || t.includes('puslu') || t === 'pus') return 'fog';
    if (t.includes('cok bulut') || t.includes('kapali')) return 'cloudy';
    if (t.includes('parcali') || t.includes('az bulut')) return 'partly-cloudy';
    if (t.includes('acik') || t.includes('gunesli')) return 'clear';
    return null;
  }

  function kindFromHadise(code) {
    const key = String(code || '').trim().toUpperCase();
    return HADISE_KIND[key] || null;
  }

  function kindFromPhase(phase, precip, snow) {
    const ph = String(phase || '').toUpperCase();
    const p = Number(precip) || 0;
    const s = Number(snow) || 0;
    if (ph === 'SNOW' || s >= 0.1) return 'snow';
    if (ph === 'MIX') return 'sleet';
    if (ph === 'RAIN' || p >= 0.1) {
      if (p >= 2.5) return 'heavy-rain';
      if (p >= 0.6) return 'rain';
      return 'drizzle';
    }
    return null;
  }

  function intensityForKind(kind) {
    if (kind === 'drizzle') return 0.45;
    if (kind === 'rain' || kind === 'sleet') return 0.72;
    if (kind === 'heavy-rain' || kind === 'storm') return 1;
    if (kind === 'snow') return 0.7;
    return 0;
  }

  function particleCountForKind(kind) {
    if (kind === 'drizzle') return 48;
    if (kind === 'rain') return 70;
    if (kind === 'heavy-rain' || kind === 'storm') return 90;
    if (kind === 'snow') return 64;
    if (kind === 'sleet') return 72;
    if (kind === 'fog') return 6;
    if (kind === 'cloudy' || kind === 'partly-cloudy') return 5;
    if (kind === 'clear') return 78;
    return 0;
  }

  function classifyCondition(input) {
    const src = input || {};
    const fromHadise = kindFromHadise(src.hadise);
    if (fromHadise) return fromHadise;
    const fromText = kindFromText(src.conditionText);
    if (fromText) return fromText;
    const fromWmo = kindFromWmo(src.wmo != null ? src.wmo : src.weather_code);
    if (fromWmo) return fromWmo;
    const fromPhase = kindFromPhase(src.phase, src.precip, src.snow);
    if (fromPhase) return fromPhase;
    const livePrecip = Number(src.livePrecip);
    if (Number.isFinite(livePrecip) && livePrecip > 0 && src.liveRaining) return 'rain';
    return 'clear';
  }

  function paletteFor(kind, timeOfDay) {
    return PALETTES[kind + '-' + timeOfDay] || PALETTES['clear-night'];
  }

  function resolveWeatherScene(input) {
    const src = input || {};
    const kind = classifyCondition(src);
    const timeOfDay = timeOfDayFromElevation(src.elevation);
    const palette = paletteFor(kind, timeOfDay);
    return {
      kind,
      timeOfDay,
      intensity: intensityForKind(kind),
      particleCount: particleCountForKind(kind),
      palette,
      effect: effectFor(kind, timeOfDay)
    };
  }

  function effectFor(kind, timeOfDay) {
    if (kind === 'drizzle' || kind === 'rain' || kind === 'heavy-rain') return 'rain';
    if (kind === 'snow') return 'snow';
    if (kind === 'sleet') return 'sleet';
    if (kind === 'storm') return 'storm';
    if (kind === 'fog') return 'fog';
    if (kind === 'cloudy') return 'clouds';
    if (kind === 'partly-cloudy') return timeOfDay === 'night' ? 'stars-clouds' : (timeOfDay === 'twilight' ? 'twilight-clouds' : 'sun-clouds');
    if (timeOfDay === 'night') return 'stars';
    if (timeOfDay === 'twilight') return 'twilight';
    return 'sun';
  }

  function isNightBySun(localMinutes, sunriseLocal, sunsetLocal) {
    const mins = Number(localMinutes);
    if (!Number.isFinite(mins)) return false;
    const rise = Number(sunriseLocal);
    const set = Number(sunsetLocal);
    if (!Number.isFinite(rise) || !Number.isFinite(set)) {
      const hour = Math.floor(((mins % 1440) + 1440) % 1440 / 60);
      return hour < 7 || hour >= 18;
    }
    return mins < rise || mins >= set;
  }

  function parseHourStamp(hour, yearHint) {
    const time = String((hour && hour.time) || '00:00');
    const day = String((hour && hour.day) || '');
    const [hh, mm] = time.split(':').map(Number);
    const parts = day.split('.');
    const d = Number(parts[0]);
    const m = Number(parts[1]);
    let year = Number(yearHint);
    if (!Number.isFinite(year)) year = new Date().getFullYear();
    return {
      year,
      month: Number.isFinite(m) ? m : 1,
      day: Number.isFinite(d) ? d : 1,
      minutes: (Number.isFinite(hh) ? hh : 0) * 60 + (Number.isFinite(mm) ? mm : 0)
    };
  }

  function hourlyWeatherIcon(opts) {
    const src = opts || {};
    const phase = String(src.phase || 'NONE').toUpperCase();
    const temp = Number(src.temp);
    const humidity = Number(src.humidity);
    const isNight = !!src.isNight;
    if (phase === 'SNOW') return '❄️';
    if (phase === 'MIX') return '🌨';
    if (phase === 'RAIN') return '🌧';
    if (Number.isFinite(temp) && temp <= 1) return '🥶';
    if (isNight) {
      if (Number.isFinite(humidity) && humidity >= 80) return '☁️';
      return '🌙';
    }
    return '⛅';
  }

  function isSunIcon(icon) {
    const value = String(icon || '');
    return SUN_ICONS.some(sun => value.includes(sun) || value === sun);
  }

  return {
    HADISE_KIND,
    PALETTES,
    foldTr,
    timeOfDayFromElevation,
    kindFromWmo,
    kindFromText,
    kindFromHadise,
    kindFromPhase,
    classifyCondition,
    resolveWeatherScene,
    paletteFor,
    isNightBySun,
    parseHourStamp,
    hourlyWeatherIcon,
    isSunIcon,
    particleCountForKind,
    intensityForKind
  };
});
