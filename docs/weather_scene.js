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
    'drizzle-twilight': { top: '#3d5368', mid: '#547089', bot: '#6a849a', theme: '#3d5368' },
    'drizzle-day': { top: '#475f78', mid: '#5f7892', bot: '#7b93ab', theme: '#475f78' },
    'rain-night': { top: '#0a1422', mid: '#132338', bot: '#091018', theme: '#0a1422' },
    'rain-twilight': { top: '#3a4e64', mid: '#51687e', bot: '#678096', theme: '#3a4e64' },
    'rain-day': { top: '#475f78', mid: '#5f7892', bot: '#7b93ab', theme: '#475f78' },
    'heavy-rain-night': { top: '#08111c', mid: '#101e30', bot: '#070d14', theme: '#08111c' },
    'heavy-rain-twilight': { top: '#334658', mid: '#475c70', bot: '#5c7388', theme: '#334658' },
    'heavy-rain-day': { top: '#3b4e63', mid: '#4e6379', bot: '#657b90', theme: '#3b4e63' },
    'snow-night': { top: '#10182c', mid: '#1c2d4a', bot: '#0d1524', theme: '#10182c' },
    'snow-twilight': { top: '#4e6478', mid: '#6a8196', bot: '#879caf', theme: '#4e6478' },
    'snow-day': { top: '#62798f', mid: '#7e94a8', bot: '#9fb2c2', theme: '#62798f' },
    'sleet-night': { top: '#0e1728', mid: '#1a2c46', bot: '#0c1420', theme: '#0e1728' },
    'sleet-twilight': { top: '#4a6074', mid: '#667d92', bot: '#8398ab', theme: '#4a6074' },
    'sleet-day': { top: '#62798f', mid: '#7e94a8', bot: '#9fb2c2', theme: '#62798f' },
    'storm-night': { top: '#070b16', mid: '#12182c', bot: '#060910', theme: '#070b16' },
    'storm-twilight': { top: '#314454', mid: '#45596c', bot: '#5a7084', theme: '#314454' },
    'storm-day': { top: '#3b4e63', mid: '#4e6379', bot: '#657b90', theme: '#3b4e63' },
    'fog-night': { top: '#141c28', mid: '#243040', bot: '#121820', theme: '#141c28' },
    'fog-twilight': { top: '#52687c', mid: '#6e8498', bot: '#8b9eaf', theme: '#52687c' },
    'fog-day': { top: '#62798f', mid: '#7e94a8', bot: '#9fb2c2', theme: '#62798f' },
    'cloudy-night': { top: '#0e1626', mid: '#1a2740', bot: '#0c121c', theme: '#0e1626' },
    'cloudy-twilight': { top: '#465c70', mid: '#5e758a', bot: '#7890a4', theme: '#465c70' },
    'cloudy-day': { top: '#556c82', mid: '#6e859b', bot: '#8ea2b5', theme: '#556c82' },
    'partly-cloudy-night': { top: '#08101f', mid: '#12203a', bot: '#070d18', theme: '#08101f' },
    'partly-cloudy-twilight': { top: '#3a5f8c', mid: '#c48462', bot: '#6d7f96', theme: '#3a5f8c' },
    'partly-cloudy-day': { top: '#3f78b2', mid: '#5e92c4', bot: '#83aecf', theme: '#3f78b2' },
    'clear-night': { top: '#050914', mid: '#0c1730', bot: '#070c18', theme: '#050914' },
    'clear-twilight': { top: '#3d5f92', mid: '#d08962', bot: '#7a6a78', theme: '#3d5f92' },
    'clear-day': { top: '#2d74c4', mid: '#4a95dc', bot: '#76b5eb', theme: '#2d74c4' }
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
    if (!Number.isFinite(elev) || elev < -3) return 'night';
    if (elev <= 3) return 'twilight';
    return 'day';
  }

  function hexLuminance(hex) {
    const value = String(hex || '').replace('#', '');
    if (value.length !== 6) return 0;
    const r = parseInt(value.slice(0, 2), 16);
    const g = parseInt(value.slice(2, 4), 16);
    const b = parseInt(value.slice(4, 6), 16);
    return r * 0.2126 + g * 0.7152 + b * 0.0722;
  }

  function paletteLuminance(palette) {
    const src = palette || {};
    return (hexLuminance(src.top) + hexLuminance(src.mid) + hexLuminance(src.bot)) / 3;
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
    hexLuminance,
    paletteLuminance,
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
