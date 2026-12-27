/**
 * Agriculture guidance for the AfyonHava PWA.
 * Uses the selected station forecast and Europe/Istanbul calendar month.
 * Crop lists follow TÜİK district production for Emirdağ, Bolvadin and Bayat;
 * Kemerkaya and Avdan use Bolvadin district figures.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  root.AfyonAgri = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const PRECIP_WET_MM = 0.15;

  const CROP_META = {
    bugday: { id: 'bugday', name: 'Buğday' },
    arpa: { id: 'arpa', name: 'Arpa' },
    pancar: { id: 'pancar', name: 'Şeker pancarı' },
    patates: { id: 'patates', name: 'Patates' },
    aycicegi: { id: 'aycicegi', name: 'Ayçiçeği' },
    hashas: { id: 'hashas', name: 'Haşhaş' },
    visne: { id: 'visne', name: 'Vişne' },
    misir: { id: 'misir', name: 'Mısır' }
  };

  const STATION_CROPS = {
    'Emirdağ': ['bugday', 'arpa', 'pancar', 'patates', 'aycicegi', 'hashas', 'misir'],
    'Bolvadin': ['bugday', 'arpa', 'pancar', 'patates', 'hashas', 'visne', 'misir'],
    'Bayat': ['bugday', 'arpa', 'patates', 'aycicegi', 'hashas', 'visne', 'misir'],
    'Kemerkaya': ['bugday', 'arpa', 'pancar', 'patates', 'hashas', 'visne', 'misir'],
    'Avdan (Kemerkaya)': ['bugday', 'arpa', 'pancar', 'patates', 'hashas', 'visne', 'misir']
  };

  const STATION_NOTES = {
    'Emirdağ': 'Emirdağ’da en çok şeker pancarı, patates, buğday, arpa ve ayçiçeği ekilir; haşhaş ve mısır da vardır.',
    'Bolvadin': 'Bolvadin’de şeker pancarı, patates, arpa ve buğday öndedir; haşhaş, vişne ve mısır da yetişir.',
    'Bayat': 'Bayat’ta tarlanın çoğu buğday ve arpadır; patates, ayçiçeği, haşhaş, vişne ve mısır da üretilir.',
    'Kemerkaya': 'Kemerkaya, Bolvadin ovasındadır. Buğday, arpa, şeker pancarı, patates, haşhaş ve mısır öne çıkar.',
    'Avdan (Kemerkaya)': 'Avdan yaylası daha serin ve rüzgârlıdır. Ürünler Bolvadin ile aynıdır, mısır da ekilir; don daha erken gelir.'
  };

  function finite(value) {
    if (value === null || value === undefined) return null;
    if (typeof value === 'string' && value.trim() === '') return null;
    const num = Number(value);
    return Number.isFinite(num) ? num : null;
  }

  function round1(value) {
    const num = finite(value);
    if (num === null) return null;
    const rounded = Math.round(num * 10) / 10;
    return rounded === 0 ? 0 : rounded;
  }

  function formatTemp(value) {
    const rounded = round1(value);
    if (rounded === null) return '—';
    return `${rounded.toFixed(1)}°C`;
  }

  function formatMm(value) {
    const rounded = round1(value);
    if (rounded === null) return '—';
    return `${rounded.toFixed(1)} mm`;
  }

  function istanbulParts(date) {
    const forecast = (typeof globalThis !== 'undefined' && globalThis.AfyonForecastNow) || null;
    if (forecast && typeof forecast.istanbulParts === 'function') {
      return forecast.istanbulParts(date);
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

  function remainingHours(hours, nowParts) {
    const forecast = (typeof globalThis !== 'undefined' && globalThis.AfyonForecastNow) || null;
    if (forecast && typeof forecast.remainingHourly === 'function') {
      return forecast.remainingHourly(hours || [], nowParts || istanbulParts());
    }
    return hours || [];
  }

  function hourKind(hour) {
    const forecast = (typeof globalThis !== 'undefined' && globalThis.AfyonForecastNow) || null;
    if (forecast && typeof forecast.hourPrecipKind === 'function') {
      return forecast.hourPrecipKind(hour);
    }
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

  function frostLevelFromMin(minTemp) {
    if (minTemp === null || minTemp === undefined) return 'yok';
    if (minTemp <= -4) return 'kuvvetli';
    if (minTemp <= -2) return 'orta';
    if (minTemp <= 0) return 'hafif';
    return 'yok';
  }

  function frostGuidance(level, minTemp) {
    const tempTxt = formatTemp(minTemp);
    if (level === 'kuvvetli') return `Önümüzdeki 48 saatte en düşük ${tempTxt} bekleniyor. Açık alandaki hassas ürünleri ve sulama hatlarını koruyun.`;
    if (level === 'orta') return `Önümüzdeki 48 saatte en düşük ${tempTxt} ile orta şiddette don riski var. Hassas bitkileri örtün.`;
    if (level === 'hafif') return `Önümüzdeki 48 saatte en düşük ${tempTxt}; kırağı veya hafif don görülebilir. Fide ve çiçekteki ürünleri örtün.`;
    return 'Önümüzdeki 48 saatte zirai don beklenmiyor.';
  }

  function cropsForStation(station) {
    const ids = STATION_CROPS[station] || STATION_CROPS['Emirdağ'];
    return ids.map(id => CROP_META[id]);
  }

  function wheatStage(month) {
    if (month === 10) return { id: 'ekim', label: 'Ekim ve çıkış' };
    if (month === 11) return { id: 'kardes', label: 'Çıkış ve kardeşlenme' };
    if (month === 12 || month === 1 || month === 2) return { id: 'kis', label: 'Kış dinlenmesi' };
    if (month === 3 || month === 4) return { id: 'sapa', label: 'Sapa kalkma' };
    if (month === 5) return { id: 'basak', label: 'Başaklanma ve çiçeklenme' };
    if (month === 6) return { id: 'dane', label: 'Dane dolumu' };
    if (month === 7 || month === 8) return { id: 'hasat', label: 'Hasat dönemi' };
    return { id: 'hazirlik', label: 'Tarla hazırlığı' };
  }

  function barleyStage(month) {
    if (month === 10) return { id: 'ekim', label: 'Ekim ve çıkış' };
    if (month === 11) return { id: 'kardes', label: 'Çıkış ve kardeşlenme' };
    if (month === 12 || month === 1 || month === 2) return { id: 'kis', label: 'Kış dinlenmesi' };
    if (month === 3 || month === 4) return { id: 'sapa', label: 'Sapa kalkma' };
    if (month === 5) return { id: 'basak', label: 'Başaklanma ve çiçeklenme' };
    if (month === 6) return { id: 'dane', label: 'Dane dolumu / hasat başlangıcı' };
    if (month === 7) return { id: 'hasat', label: 'Hasat dönemi' };
    return { id: 'hazirlik', label: 'Tarla hazırlığı' };
  }

  function cropStage(cropId, month) {
    if (cropId === 'bugday') return wheatStage(month);
    if (cropId === 'arpa') return barleyStage(month);
    if (cropId === 'hashas') {
      if (month === 10) return { id: 'ekim', label: 'Kışlık ekim ve çıkış' };
      if (month === 11) return { id: 'rozet', label: 'Rozet oluşumu' };
      if (month === 12 || month === 1) return { id: 'kis', label: 'Kışlık rozet' };
      if (month === 2) return { id: 'kis', label: 'Kış sonu rozet' };
      if (month === 3) return { id: 'yazlik', label: 'Yazlık ekim / kışlık uyanış' };
      if (month === 4) return { id: 'sapa', label: 'Sapa kalkma' };
      if (month === 5) return { id: 'cicek', label: 'Çiçeklenme' };
      if (month === 6 || month === 7) return { id: 'hasat', label: 'Kapsül hasadı' };
      return { id: 'hazirlik', label: 'Hasat sonrası' };
    }
    if (cropId === 'pancar') {
      if (month === 3) return { id: 'ekim', label: 'Ekim başlangıcı' };
      if (month === 4) return { id: 'cikis', label: 'Ekim ve çıkış' };
      if (month === 5 || month === 6) return { id: 'yaprak', label: 'Yaprak gelişimi' };
      if (month === 7 || month === 8 || month === 9) return { id: 'kok', label: 'Kök gelişimi' };
      if (month === 10 || month === 11) return { id: 'hasat', label: 'Hasat dönemi' };
      if (month === 12) return { id: 'gec', label: 'Geç hasat' };
      return { id: 'sonrasi', label: 'Hasat sonrası' };
    }
    if (cropId === 'patates') {
      if (month === 4) return { id: 'dikim', label: 'Dikim dönemi' };
      if (month === 5) return { id: 'cikis', label: 'Çıkış' };
      if (month === 6 || month === 7) return { id: 'yumru', label: 'Yumru bağlama' };
      if (month === 8 || month === 9) return { id: 'hasat', label: 'Hasat dönemi' };
      if (month === 10) return { id: 'hasat', label: 'Geç hasat' };
      return { id: 'sonrasi', label: 'Hasat sonrası' };
    }
    if (cropId === 'aycicegi') {
      if (month === 4) return { id: 'ekim', label: 'Ekim başlangıcı' };
      if (month === 5) return { id: 'cikis', label: 'Ekim ve çıkış' };
      if (month === 6) return { id: 'gelisim', label: 'Boylanma' };
      if (month === 7) return { id: 'cicek', label: 'Çiçeklenme' };
      if (month === 8 || month === 9) return { id: 'hasat', label: 'Hasat dönemi' };
      return { id: 'sonrasi', label: 'Hasat sonrası' };
    }
    if (cropId === 'misir') {
      if (month === 4) return { id: 'ekim', label: 'Ekim başlangıcı' };
      if (month === 5) return { id: 'cikis', label: 'Çıkış' };
      if (month === 6) return { id: 'gelisim', label: 'Vejetatif gelişme' };
      if (month === 7) return { id: 'tepe', label: 'Tepe ve koçan püskülü' };
      if (month === 8) return { id: 'dane', label: 'Dane dolumu' };
      if (month === 9 || month === 10) return { id: 'hasat', label: 'Hasat dönemi' };
      if (month === 11 || month === 12 || month === 1) return { id: 'gec', label: 'Geç hasat' };
      return { id: 'hazirlik', label: 'Hasat sonrası' };
    }
    if (cropId === 'visne') {
      if (month === 12 || month === 1 || month === 2) return { id: 'dinlenme', label: 'Kış dinlenmesi' };
      if (month === 3) return { id: 'tomurcuk', label: 'Tomurcuk kabarması' };
      if (month === 4) return { id: 'cicek', label: 'Çiçeklenme' };
      if (month === 5) return { id: 'meyve', label: 'Meyve tutumu' };
      if (month === 6 || month === 7) return { id: 'hasat', label: 'Hasat dönemi' };
      if (month === 8 || month === 9) return { id: 'sonrasi', label: 'Hasat sonrası' };
      return { id: 'yaprak', label: 'Yaprak dökümü' };
    }
    return { id: 'genel', label: 'Mevsim dönemi' };
  }

  function sumPrecip(hours) {
    return (hours || []).reduce((sum, hour) => sum + (finite(hour.precip) || 0), 0);
  }

  function minMaxTemp(hours) {
    const temps = (hours || []).map(h => finite(h.temp)).filter(v => v !== null);
    if (!temps.length) return { min: null, max: null, minHour: null };
    let minHour = hours[0];
    hours.forEach(h => {
      const t = finite(h.temp);
      const cur = finite(minHour && minHour.temp);
      if (t !== null && (cur === null || t < cur)) minHour = h;
    });
    return { min: Math.min.apply(null, temps), max: Math.max.apply(null, temps), minHour };
  }

  function avgHumidity(hours) {
    const vals = (hours || []).map(h => finite(h.humidity)).filter(v => v !== null);
    if (!vals.length) return null;
    return vals.reduce((a, b) => a + b, 0) / vals.length;
  }

  function maxWindGust(hours) {
    let wind = null;
    let gust = null;
    (hours || []).forEach(h => {
      const w = finite(h.wind);
      const g = finite(h.gust);
      if (w !== null && (wind === null || w > wind)) wind = w;
      if (g !== null && (gust === null || g > gust)) gust = g;
    });
    return { wind, gust };
  }

  function weekRainMm(locData) {
    return finite(locData && locData.precip_stats && locData.precip_stats.week_mm);
  }

  function todayRainMm(locData, liveEntry) {
    const live = finite(liveEntry && liveEntry.precip);
    if (live !== null) return live;
    return finite(locData && locData.precip_stats && locData.precip_stats.today_mm);
  }

  function dailyPrecip(daily, days) {
    return (daily || []).slice(0, days).reduce((sum, day) => sum + (finite(day.total_precip) || 0), 0);
  }

  function dailySnow(daily, days) {
    return (daily || []).slice(0, days).reduce((sum, day) => sum + (finite(day.total_snow) || 0), 0);
  }

  function dailyDateLabel(day) {
    const raw = String((day && day.date) || '');
    const match = raw.match(/(\d{1,2}\.\d{1,2})/);
    return match ? match[1] : raw;
  }

  function upcomingDailyFrost(daily, nowParts, hours) {
    const covered = {};
    (hours || []).slice(0, 48).forEach(h => {
      const label = String((h && h.day) || '');
      const temp = finite(h && h.temp);
      if (!label || temp === null) return;
      if (covered[label] === undefined || temp < covered[label]) covered[label] = temp;
    });
    let best = null;
    (daily || []).forEach(day => {
      const min = finite(day && day.t_min);
      const label = dailyDateLabel(day);
      if (min === null || min > 0 || !label) return;
      if (covered[label] !== undefined && covered[label] > 0) return;
      if (!best || min < best.min) best = { date: label, min: round1(min) };
    });
    return best;
  }

  function dailyMinMax(daily, days) {
    const rows = (daily || []).slice(0, days);
    const mins = rows.map(d => finite(d.t_min)).filter(v => v !== null);
    const maxs = rows.map(d => finite(d.t_max)).filter(v => v !== null);
    return {
      min: mins.length ? Math.min.apply(null, mins) : null,
      max: maxs.length ? Math.max.apply(null, maxs) : null
    };
  }

  function buildFrost(hours) {
    const next48 = (hours || []).slice(0, 48);
    if (!next48.length) {
      return {
        level: 'yok',
        min_temp: null,
        time_window: null,
        guidance: 'Zirai don için yeterli saatlik veri yok.'
      };
    }
    const stats = minMaxTemp(next48);
    const minTemp = round1(stats.min);
    const level = frostLevelFromMin(minTemp);
    const frostHours = next48.filter(h => finite(h.temp) !== null && Number(h.temp) <= 0);
    let timeWindow;
    if (frostHours.length) {
      const first = frostHours[0];
      const last = frostHours[frostHours.length - 1];
      timeWindow = first.time === last.time && first.day === last.day
        ? `${first.day || ''} ${first.time}`.trim()
        : `${first.day || ''} ${first.time}–${last.time}`.trim();
    } else if (stats.minHour) {
      timeWindow = `${stats.minHour.day || ''} ${stats.minHour.time || ''}`.trim();
    } else {
      timeWindow = null;
    }
    return {
      level,
      min_temp: minTemp,
      time_window: timeWindow,
      date: stats.minHour && stats.minHour.day ? String(stats.minHour.day) : '',
      later_date: null,
      later_min: null,
      guidance: frostGuidance(level, minTemp)
    };
  }

  function enrichFrostWithDaily(frost, daily, nowParts, hours) {
    const later = upcomingDailyFrost(daily, nowParts, hours);
    if (!later) return frost;
    const next = Object.assign({}, frost, { later_date: later.date, later_min: later.min });
    if (frost.level === 'yok') {
      next.guidance = `Önümüzdeki 48 saatte don yok. Sonrasında don bekleniyor: ${later.date} (${formatTemp(later.min)}).`;
      return next;
    }
    if (frost.min_temp !== null && later.min < frost.min_temp) {
      next.guidance = `${frost.guidance} Sonrasında don bekleniyor: ${later.date} (${formatTemp(later.min)}).`;
    }
    return next;
  }

  function buildSpray(hours) {
    const next24 = (hours || []).slice(0, 24);
    if (!next24.length) {
      return { suitable: false, windows: [], reason: 'İlaçlama için yeterli saatlik veri yok.' };
    }
    const windows = [];
    let runStart = null;
    let runEnd = null;
    const fail = { yagis: 0, ruzgar: 0, soguk: 0, sicak: 0, nem: 0 };
    let daytime = 0;
    next24.forEach(h => {
      const hh = Number(String(h.time || '00:00').slice(0, 2));
      if (hh < 6 || hh > 20) return;
      daytime += 1;
      const precip = finite(h.precip) || 0;
      const wind = finite(h.wind) || 0;
      const gust = finite(h.gust);
      const temp = finite(h.temp);
      const rh = finite(h.humidity);
      let ok = true;
      if (precip >= 0.1) { ok = false; fail.yagis += 1; }
      else if (wind > 15 || (gust !== null && gust > 25)) { ok = false; fail.ruzgar += 1; }
      else if (temp !== null && temp < 5) { ok = false; fail.soguk += 1; }
      else if (temp !== null && temp > 30) { ok = false; fail.sicak += 1; }
      else if (rh !== null && (rh < 35 || rh > 85)) { ok = false; fail.nem += 1; }
      if (ok) {
        if (!runStart) runStart = h.time;
        runEnd = h.time;
      } else if (runStart) {
        windows.push({ label: runStart === runEnd ? runStart : `${runStart}–${runEnd}` });
        runStart = null;
        runEnd = null;
      }
    });
    if (runStart) windows.push({ label: runStart === runEnd ? runStart : `${runStart}–${runEnd}` });
    if (windows.length) {
      return { suitable: true, windows, reason: 'Gündüz yağış yok, rüzgâr sakin ve sıcaklık ilaçlamaya uygun.' };
    }
    if (daytime === 0) {
      return { suitable: false, windows: [], reason: 'Önümüzdeki 24 saatte 06:00–20:00 arası uygun saat kalmadı.' };
    }
    const dominant = Object.entries(fail).sort((a, b) => b[1] - a[1])[0];
    const map = {
      yagis: 'Bugün ilaçlama uygun değil; gündüz yağış bekleniyor.',
      ruzgar: 'Bugün ilaçlama uygun değil; rüzgâr veya hamle yüksek.',
      soguk: 'Bugün ilaçlama uygun değil; hava fazla soğuk.',
      sicak: 'Bugün ilaçlama uygun değil; hava fazla sıcak.',
      nem: 'Bugün ilaçlama uygun değil; nem uygun aralıkta değil.'
    };
    return {
      suitable: false,
      windows: [],
      reason: (dominant && dominant[1] > 0) ? map[dominant[0]] : 'Bugün ilaçlama için uygun saat yok.'
    };
  }

  function buildWeatherContext(input) {
    const nowParts = input.nowParts || istanbulParts();
    const locData = input.locData || {};
    const liveEntry = input.liveEntry || null;
    const hours = input.hours || remainingHours(locData.hourly_48h || [], nowParts);
    const next24 = hours.slice(0, 24);
    const next48 = hours.slice(0, 48);
    const temps48 = minMaxTemp(next48);
    const temps24 = minMaxTemp(next24);
    const wind = maxWindGust(next24);
    const humidity = avgHumidity(next24);
    const precip24 = sumPrecip(next24);
    const precip48 = sumPrecip(next48);
    const precip6 = sumPrecip(next24.slice(0, 6));
    const daily = locData.daily || [];
    const precip5d = dailyPrecip(daily, 5);
    const snow5d = dailySnow(daily, 5);
    const dailyTemps = dailyMinMax(daily, 5);
    const snowHourCount = next48.filter(h => hourKind(h) === 'SNOW' || hourKind(h) === 'MIX' || (finite(h.snow) || 0) >= 0.2).length;
    const snowHours = snowHourCount >= 3 || snow5d >= 1;
    const rainNow = next24.slice(0, 3).some(h => hourKind(h));
    const liveTemp = finite(liveEntry && liveEntry.temp);
    const liveHum = finite(liveEntry && liveEntry.humidity);
    const currentTemp = liveTemp !== null ? liveTemp : finite(next24[0] && next24[0].temp);
    const currentHum = liveHum !== null ? liveHum : finite(next24[0] && next24[0].humidity);
    const weekMm = weekRainMm(locData);
    const todayMm = todayRainMm(locData, liveEntry);
    const recentMm = weekMm !== null ? weekMm : (todayMm !== null ? todayMm : 0);
    const accumMm = recentMm + precip48;
    const month = nowParts.month;
    const growingWarm = month >= 4 && month <= 9;
    const min5d = dailyTemps.min !== null ? dailyTemps.min : temps48.min;
    const max5d = dailyTemps.max !== null ? dailyTemps.max : temps48.max;
    return {
      nowParts,
      month,
      hours,
      next24,
      next48,
      daily,
      min48: round1(temps48.min),
      max48: round1(temps48.max),
      min24: round1(temps24.min),
      max24: round1(temps24.max),
      min5d: round1(min5d),
      max5d: round1(max5d),
      precip6: round1(precip6) || 0,
      precip24: round1(precip24) || 0,
      precip48: round1(precip48) || 0,
      precip5d: round1(precip5d) || 0,
      snow5d: round1(snow5d) || 0,
      snow: snowHours,
      rainNow,
      lightRain: (precip24 >= 0.4 && precip24 < 4) || (rainNow && precip6 < 2),
      humidity24: humidity === null ? currentHum : round1(humidity),
      currentTemp: round1(currentTemp),
      currentHum: round1(currentHum),
      maxWind: wind.wind,
      maxGust: wind.gust,
      weekMm,
      todayMm,
      recentMm: round1(recentMm) || 0,
      accumMm: round1(accumMm) || 0,
      growingWarm,
      frost: frostLevelFromMin(temps48.min),
      windy: (wind.wind !== null && wind.wind >= 30) || (wind.gust !== null && wind.gust >= 40),
      sprayWind: (wind.wind !== null && wind.wind > 15) || (wind.gust !== null && wind.gust > 25),
      wetSoil: accumMm >= 15 || precip48 >= 10 || precip6 >= 6,
      moistSoil: accumMm >= 8 || precip48 >= 6 || (weekMm !== null && weekMm >= 8),
      drySpell: precip5d < 2 && (weekMm === null || weekMm < 6),
      humid: (humidity !== null && humidity >= 85) || (currentHum !== null && currentHum >= 90),
      heat: (temps48.max !== null && temps48.max >= 32) || (max5d !== null && max5d >= 32),
      cold: (currentTemp !== null && currentTemp < 5) || (temps48.max !== null && temps48.max < 8)
    };
  }

  function fieldWork(wx) {
    if (wx.wetSoil || wx.precip24 >= 8 || wx.precip6 >= 5) {
      return {
        level: 'uygun-degil',
        label: 'Uygun değil',
        text: `Son günler ve tahmin birlikte ${formatMm(wx.accumMm)} yağış gösteriyor. Tarla çamurlu olabilir; ağır işi toprak tava gelince yapın.`
      };
    }
    if (wx.moistSoil) {
      return {
        level: 'sinirli',
        label: 'Sınırlı',
        text: `Son günlerde ${formatMm(wx.recentMm)}, önümüzdeki 48 saatte ${formatMm(wx.precip48)} yağış var. Ağır iş yerine tarla kontrolü daha uygun.`
      };
    }
    if (wx.min24 !== null && wx.min24 <= 0 && wx.currentTemp !== null && wx.currentTemp <= 1) {
      return {
        level: 'sinirli',
        label: 'Sınırlı',
        text: `Sıcaklık ${formatTemp(wx.currentTemp)}; üst toprak donmuş olabilir. Sürüm ve ekimi bekletin.`
      };
    }
    if (wx.windy) {
      return {
        level: 'sinirli',
        label: 'Sınırlı',
        text: `Rüzgâr ${Math.round(wx.maxWind || wx.maxGust)} km/s civarında. Açıkta iş ve ürün taşımayı sakin saate bırakın.`
      };
    }
    if (wx.heat) {
      return {
        level: 'sinirli',
        label: 'Sınırlı',
        text: `Sıcaklık ${formatTemp(wx.max48 || wx.max5d)}'ye çıkabilir. Tarla işini sabah erken veya akşama alın.`
      };
    }
    if (wx.lightRain) {
      return {
        level: 'sinirli',
        label: 'Sınırlı',
        text: `Hafif yağış var; 24 saatte yaklaşık ${formatMm(wx.precip24)}. Tarla göllenmiş görünmüyor, zemin biraz nemli olabilir.`
      };
    }
    return {
      level: 'uygun',
      label: 'Uygun',
      text: 'Yağış birikimi düşük. Tarla kontrolü ve hafif işler için hava elverişli.'
    };
  }

  function irrigationNeed(wx) {
    if (wx.frost !== 'yok' && wx.min48 !== null && wx.min48 <= 0) {
      return {
        level: 'erteleyin',
        label: 'Erteleyin',
        text: `Gece ${formatTemp(wx.min48)}'ye inebilir. Don beklenen gecede sulama yapmayın.`
      };
    }
    if (wx.precip48 >= 8 || wx.accumMm >= 15) {
      return {
        level: 'gerekmez',
        label: 'Gerekmez',
        text: `Yağış toplamı ${formatMm(wx.accumMm)}. Toprak yeterince ıslak; sulamayı bekletin.`
      };
    }
    if (!wx.growingWarm) {
      if (wx.drySpell) {
        return {
          level: 'izleyin',
          label: 'İzleyin',
          text: `Kışın sulama genelde gerekmez. Yağış az; son 7 günde ${formatMm(wx.recentMm)}. Kışlık tahıl ve haşhaşın nemine bakın.`
        };
      }
      return {
        level: 'gerekmez',
        label: 'Gerekmez',
        text: `Kışın tarla sulaması gerekmez. Son 7 günde ${formatMm(wx.recentMm)} yağış var.`
      };
    }
    if (wx.drySpell && wx.max48 !== null && wx.max48 >= 26) {
      return {
        level: 'gerekli',
        label: 'Gerekebilir',
        text: `Hava ${formatTemp(wx.max48)}'ye çıkıyor ve yağış az. Pancar, patates ve ayçiçeğinde nemi kontrol edip gerekirse sulayın.`
      };
    }
    if (wx.drySpell) {
      return {
        level: 'izleyin',
        label: 'İzleyin',
        text: `Yağış az; 5 günde ${formatMm(wx.precip5d)}. Gelişen üründe toprak nemine bakın.`
      };
    }
    return {
      level: 'gerekmez',
      label: 'Gerekmez',
      text: `Yakın yağış ${formatMm(wx.precip48)}. Şimdilik sulama gerekmiyor.`
    };
  }

  function moistureRisk(wx) {
    const humTxt = wx.humidity24 !== null ? `%${Math.round(wx.humidity24)}` : 'yüksek';
    if (wx.wetSoil && wx.humid) {
      return {
        level: 'yuksek',
        label: 'Yüksek nem',
        text: `Nem ${humTxt}, yağış toplamı ${formatMm(wx.accumMm)}. Tarlada su birikebilir; hastalık riski de artar.`
      };
    }
    if (wx.humid && wx.moistSoil) {
      return {
        level: 'orta',
        label: 'Orta',
        text: `Nem ${humTxt} ve toprak nemli. Yaprak uzun süre ıslak kalırsa hastalık riski artar.`
      };
    }
    if (wx.humid && wx.lightRain) {
      return {
        level: 'orta',
        label: 'Orta',
        text: `Nem ${humTxt}, yağış hafif (${formatMm(wx.precip24)} / 24 saat). Göllenme beklenmez; ıslak yaprağı izleyin.`
      };
    }
    if (wx.humid && wx.currentTemp !== null && wx.currentTemp >= 8 && wx.currentTemp <= 25) {
      return {
        level: 'orta',
        label: 'Orta',
        text: `Nem ${humTxt}, sıcaklık ${formatTemp(wx.currentTemp)}. Yaprak ıslak kalırsa hastalık riski artar.`
      };
    }
    if (wx.humid) {
      return {
        level: 'orta',
        label: 'Orta',
        text: `Nem ${humTxt}. Kışın hastalık baskısı düşüktür; sabah kırağı ve ıslaklık olabilir.`
      };
    }
    if (wx.snow && wx.min5d !== null && wx.min5d <= 0) {
      return {
        level: 'izleyin',
        label: 'Kar / don',
        text: `Kar örtüsü kışlık ürünü korur. Erime sonrası su biriken yerlere bakın.`
      };
    }
    if (wx.drySpell && wx.growingWarm) {
      return {
        level: 'kurak',
        label: 'Kurak',
        text: `Yağış az, 5 günde ${formatMm(wx.precip5d)}. Özellikle sığ köklü dönemde su stresi olabilir.`
      };
    }
    return {
      level: 'dusuk',
      label: 'Düşük',
      text: 'Nem ve yağış şu an hastalık veya kuraklık açısından sakin görünüyor.'
    };
  }

  function cerealAdvice(kind, stage, wx) {
    const isBarley = kind === 'arpa';
    const name = isBarley ? 'Arpa' : 'Buğday';
    const coldLimit = isBarley ? -8 : -12;
    const minTxt = formatTemp(wx.min5d);
    const rainTxt = formatMm(wx.accumMm);
    if (stage.id === 'kis') {
      if (wx.min5d !== null && wx.min5d <= coldLimit) {
        return isBarley
          ? `Arpa kış dinlenmesinde. 5 günde en düşük ${minTxt}; arpa buğdaydan daha az soğuğa dayanır, kar yoksa tarlayı kontrol edin.`
          : `Buğday kış dinlenmesinde. 5 günde en düşük ${minTxt}; bu soğuk buğday için serttir, özellikle kar örtüsü yoksa zarar riski artar.`;
      }
      if (wx.snow) {
        return isBarley
          ? `Arpa kış dinlenmesinde. Kar örtüsü korur; arpa göllenmeye buğdaydan daha hassastır, eriyen suyun biriktiği yerlere bakın.`
          : `Buğday kış dinlenmesinde. Kar örtüsü bitkiyi korur. ${minTxt} civarı soğuk bu dönemde olağandır.`;
      }
      if (wx.wetSoil) {
        return isBarley
          ? `Arpa kış dinlenmesinde. Yağış toplamı ${rainTxt}; arpa su göllenmesine buğdaydan daha az dayanır, suyun çekildiği yerleri kontrol edin.`
          : `Buğday kış dinlenmesinde. Yağış toplamı ${rainTxt}; uzun süre su altında kalırsa kökler zarar görür.`;
      }
      if (wx.lightRain) {
        return isBarley
          ? `Arpa kış dinlenmesinde. Hafif yağış var (${formatMm(wx.precip24)} / 24 saat); göllenme beklenmez. Arpa soğuğa buğdaydan daha az dayanır.`
          : `Buğday kış dinlenmesinde. Hafif yağış var (${formatMm(wx.precip24)} / 24 saat). ${minTxt}'ye kadar soğuk bu dönemde sorun olmaz.`;
      }
      return isBarley
        ? `Arpa kış dinlenmesinde. 5 günde en düşük ${minTxt}. Arpa buğdaydan erken gelişir; aşırı kurak geçerse nemi izleyin.`
        : `Buğday kış dinlenmesinde. 5 günde en düşük ${minTxt}; kardeşlenmiş buğday bu soğuğu genelde kaldırır.`;
    }
    if (stage.id === 'ekim' || stage.id === 'kardes') {
      if (wx.wetSoil) return `${name} çıkış döneminde. Yağış toplamı ${rainTxt}; çamurlu tarlaya girmeyin, tohum yatağı bozulmasın.`;
      if (wx.min5d !== null && wx.min5d <= 0) return `${name} henüz genç. 5 günde en düşük ${minTxt}; yeni çıkan bitkide don riskine bakın.`;
      return `${name} ekim ve kardeşlenme döneminde. Toprak tavındaysa işe devam edilebilir.`;
    }
    if (stage.id === 'sapa') {
      if (wx.min5d !== null && wx.min5d <= 0) return `${name} sapa kalkma döneminde. 5 günde en düşük ${minTxt}; geç don saplara zarar verebilir.`;
      if (wx.humid && wx.precip48 >= 3) return `${name} sapa kalkma döneminde. Nem yüksek, 48 saatte ${formatMm(wx.precip48)} yağış var; yaprak hastalıklarına bakın.`;
      return `${name} sapa kalkma döneminde. Yağış ve sıcaklığı izleyin; henüz başaklanma yok.`;
    }
    if (stage.id === 'basak') {
      if (wx.min5d !== null && wx.min5d <= 0) return `${name} başaklanma döneminde. 5 günde en düşük ${minTxt}; geç don başak ve çiçeğe zarar verir.`;
      if (wx.heat) return `${name} başaklanma döneminde. Sıcaklık ${formatTemp(wx.max5d)}'ye çıkabilir; kuru sıcak döllenmeyi zorlaştırır.`;
      if (wx.humid && wx.precip48 >= 2) return `${name} başak döneminde. Nem ve ${formatMm(wx.precip48)} yağış yaprak hastalıklarını artırabilir.`;
      return isBarley
        ? `Arpa başaklanma döneminde. Arpa buğdaydan erken olgunlaşır; yağış hasadı öne çekebilir.`
        : `Buğday başaklanma döneminde. Yağış ve sıcaklığı izleyerek tarla nemini koruyun.`;
    }
    if (stage.id === 'dane') {
      if (wx.heat) return `${name} dane dolumunda. Sıcaklık ${formatTemp(wx.max5d)}'ye çıkabilir; sıcak hava daneyi buruşturabilir.`;
      if (wx.windy) return `${name} dane dolumunda. Rüzgâr ${Math.round(wx.maxWind || 0)} km/s; yatma olabilir.`;
      return `${name} dane dolumunda. Yağış hasadı geciktirebilir.`;
    }
    if (stage.id === 'hasat') {
      if (wx.precip48 >= 2 || wx.moistSoil) {
        return isBarley
          ? `Arpa hasat döneminde. 48 saatte ${formatMm(wx.precip48)} yağış var; arpa buğdaydan erken olgunlaşır, biçimi kuru havada yapın.`
          : `Buğday hasat döneminde. 48 saatte ${formatMm(wx.precip48)} yağış bekleniyor; yağış dinip dane kuruyunca biçin.`;
      }
      if (wx.humid) return `${name} hasadında nem yüksek. Dane rutubeti artar; öğleden sonra daha kuru saati seçin.`;
      return isBarley
        ? `Arpa hasat döneminde. Arpa buğdaydan erken olgunlaşır; kuru ve sakin hava biçime uygundur.`
        : `Buğday hasat döneminde. Kuru ve sakin hava biçime uygundur.`;
    }
    return `${name} tarlasında hazırlık dönemi. Yağış sonrası toprağın tava gelmesini bekleyin.`;
  }

  function hashasAdvice(stage, wx) {
    const minTxt = formatTemp(wx.min5d);
    if (stage.id === 'kis' || stage.id === 'rozet') {
      if (wx.min5d !== null && wx.min5d <= -10) return `Haşhaş kışlık rozette. 5 günde en düşük ${minTxt}; 4–6 yapraklı bitki daha dayanıklıdır, geç ekilen genç bitki zarar görebilir.`;
      if (wx.snow) return `Haşhaş kışlık rozette. Kar örtüsü korur. Kar kalkınca su biriken yerlere bakın.`;
      if (wx.wetSoil) return `Haşhaş kışlık rozette. Yağış toplamı ${formatMm(wx.accumMm)}; su uzun süre kalırsa rozet zarar görür.`;
      if (wx.lightRain) return `Haşhaş kışlık rozette. Hafif yağış var (${formatMm(wx.precip24)} / 24 saat). ${minTxt} civarı soğuk bu dönemde olağandır.`;
      return `Haşhaş kışlık rozette. 5 günde en düşük ${minTxt}. Tarlada su biriken yer olup olmadığına bakın.`;
    }
    if (stage.id === 'ekim') {
      if (wx.wetSoil) return `Haşhaş kışlık ekim döneminde. Yağış toplamı ${formatMm(wx.accumMm)}; çamurlu tarlada ekmeyin, kaymak bağlar.`;
      if (wx.min5d !== null && wx.min5d <= -4) return `Haşhaş kışlık ekimde. 5 günde en düşük ${minTxt}; yeni çıkan fide bu soğukta zarar görebilir, çıkmış tarlayı kontrol edin.`;
      return `Haşhaş kışlık ekim döneminde. Toprak tavındaysa ekim yapılabilir; amaç bitkinin kışa 4–6 yapraklı girmesidir.`;
    }
    if (stage.id === 'yazlik') {
      if (wx.wetSoil) return `Haşhaş yazlık ekim döneminde. Yağış toplamı ${formatMm(wx.accumMm)}; çamurlu tarlada ekmeyin, kaymak bağlar.`;
      if (wx.min5d !== null && wx.min5d <= 0) return `Haşhaş yazlık çıkışında don genç bitkiye zarar verir. 5 günde en düşük ${minTxt}; don riski varken ekimi bekletin.`;
      return `Haşhaş yazlık ekim döneminde. Toprak tavı ve ılıman hava çıkış için uygundur.`;
    }
    if (stage.id === 'sapa') {
      if (wx.min5d !== null && wx.min5d <= 0) return `Haşhaş sapa kalkma döneminde. 5 günde en düşük ${minTxt}; geç don saplara zarar verebilir.`;
      return `Haşhaş sapa kalkma döneminde. Düzenli nem ister; henüz çiçeklenme yok.`;
    }
    if (stage.id === 'cicek') {
      if (wx.min5d !== null && wx.min5d <= 0) return `Haşhaş çiçeklenme döneminde. 5 günde en düşük ${minTxt}; geç don kapsül tutumunu düşürür.`;
      if (wx.windy) return `Haşhaş çiçekte. Rüzgâr ${Math.round(wx.maxWind || 0)} km/s; bitki yatabilir.`;
      if (wx.humid) return `Haşhaş çiçekte. Nem %${Math.round(wx.humidity24 || 0)}; hastalık riski artabilir.`;
      return `Haşhaş çiçeklenme döneminde. Aşırı yağışta tarlada su kalmasın.`;
    }
    if (stage.id === 'hasat') {
      if (wx.precip48 >= 1 || wx.humid) return `Haşhaş hasadında yağış ve nem kapsülü ıslatır. 48 saatte ${formatMm(wx.precip48)} yağış var; kuru havayı bekleyin.`;
      return `Haşhaş hasat döneminde. Kuru hava kapsül toplamaya uygundur.`;
    }
    return `Haşhaş hasadı genellikle tamamlanmıştır. Kışlık ekim zamanı gelince toprak tavına bakılır.`;
  }

  function pancarAdvice(stage, wx) {
    if (stage.id === 'sonrasi') {
      if (wx.snow || wx.precip5d >= 3 || wx.recentMm >= 5) {
        return `Şeker pancarı hasadı genellikle tamamlanmıştır. 5 günlük yağış ${formatMm(wx.precip5d)}; hasat sonrası tarlada nem birikiyor. Açıkta pancar yığını varsa dona karşı örtün.`;
      }
      if (wx.min5d !== null && wx.min5d <= -4) {
        return `Şeker pancarı hasat sonrası dönemde. 5 günde en düşük ${formatTemp(wx.min5d)}; açıkta kalan pancar ve sulama hatları donmasın.`;
      }
      return `Şeker pancarı hasadı genellikle tamamlanmıştır. Kış yağışı az; hasat sonrası tarlada nem düşük kalabilir.`;
    }
    if (stage.id === 'ekim' || stage.id === 'cikis') {
      if (wx.min5d !== null && wx.min5d <= 0) return `Şeker pancarı çıkışında don fideyi yakar. 5 günde en düşük ${formatTemp(wx.min5d)}; toprak ısınmadan ekmeyin.`;
      if (wx.wetSoil) return `Şeker pancarı ekiminde yağış toplamı ${formatMm(wx.accumMm)}. Çamurlu tarla kaymak bağlar; tava gelmeden ekmeyin.`;
      return `Şeker pancarı ekim döneminde. Toprak sıcaklığı ve nem çıkışı belirler.`;
    }
    if (stage.id === 'yaprak') {
      if (wx.drySpell) return `Şeker pancarı yaprak döneminde. Yağış az; toprak nemini kontrol edin.`;
      if (wx.humid && wx.precip48 >= 3) return `Şeker pancarında nem yüksek, 48 saatte ${formatMm(wx.precip48)} yağış var. Yaprak hastalıklarına bakın.`;
      return `Şeker pancarı yaprak gelişiminde. Yağış ve sıcaklığa göre nemi dengede tutun.`;
    }
    if (stage.id === 'kok') {
      if (wx.drySpell) return `Şeker pancarı kök döneminde su ister. 5 günde ${formatMm(wx.precip5d)} yağış var; gerekirse sulayın.`;
      if (wx.heat) return `Şeker pancarı sıcakta yaprak pörsütür. Sıcaklık ${formatTemp(wx.max5d)}'ye çıkabilir; sulamayı serin saate alın.`;
      return `Şeker pancarı kök gelişiminde. Yağış ${formatMm(wx.precip5d)} / 5 gün; nemi izleyin.`;
    }
    if (stage.id === 'gec') {
      if (wx.wetSoil || wx.moistSoil || wx.precip48 >= 2) {
        return `Tarlada hâlâ sökülmemiş şeker pancarı varsa, 48 saatte ${formatMm(wx.precip48)} yağış ve ıslak zemin sökümü zorlaştırır. Toprak tava gelince devam edin.`;
      }
      if (wx.min5d !== null && wx.min5d <= 0) {
        return `Tarlada hâlâ sökülmemiş şeker pancarı varsa, 5 günde en düşük ${formatTemp(wx.min5d)}. Donmadan önce sökün veya üstünü örtün.`;
      }
      return `Tarlada hâlâ sökülmemiş şeker pancarı varsa, 5 günde en düşük ${formatTemp(wx.min5d)} ve 48 saatte ${formatMm(wx.precip48)} yağış görünüyor. Söküm için zemin ve don durumuna bakın.`;
    }
    if (stage.id === 'hasat') {
      if (wx.wetSoil || wx.precip48 >= 4) return `Şeker pancarı hasadında tarla ıslak. 48 saatte ${formatMm(wx.precip48)} yağış var; sökümü toprak tava gelince yapın.`;
      if (wx.min5d !== null && wx.min5d <= -4) return `Şeker pancarı hasadında 5 günde en düşük ${formatTemp(wx.min5d)}. Sökülen pancarı gece açıkta bırakmayın.`;
      return `Şeker pancarı hasat döneminde. Kuru ve donmayan günler söküm için daha uygundur.`;
    }
    return `Şeker pancarı için işleri yağış ve dona göre planlayın.`;
  }

  function patatesAdvice(stage, wx) {
    if (stage.id === 'sonrasi') {
      if (wx.min5d !== null && wx.min5d <= 0) {
        return `Patates hasadı genellikle tamamlanmıştır. Dışarıda 5 günde en düşük ${formatTemp(wx.min5d)}; ürün depodaysa depoyu dondan koruyun, 4–7°C civarında tutun.`;
      }
      if (wx.currentTemp !== null && wx.currentTemp >= 12) {
        return `Patates hasat sonrası dönemde. Dışarıda ${formatTemp(wx.currentTemp)}; ürün depodaysa depo ısınmasın, serin ve havadar kalsın.`;
      }
      return `Patates hasadı genellikle tamamlanmıştır. Dışarıda ${formatTemp(wx.currentTemp)}; ürün depodaysa depo serin, donmayacak ve havadar olsun.`;
    }
    if (stage.id === 'dikim' || stage.id === 'cikis') {
      if (wx.min5d !== null && wx.min5d <= 0) return `Patates çıkışında don genç sürgünü yakar. 5 günde en düşük ${formatTemp(wx.min5d)}; toprak ısınmadan dikmeyin.`;
      if (wx.wetSoil) return `Patates dikiminde yağış toplamı ${formatMm(wx.accumMm)}. Çamurlu toprak yumruyu çürütür; tava gelmeden dikmeyin.`;
      return `Patates dikim döneminde. Ilık ve tavlı toprak uygundur.`;
    }
    if (stage.id === 'yumru') {
      if (wx.drySpell) return `Patates yumru bağlarken su stresi verimi düşürür. 5 günde ${formatMm(wx.precip5d)} yağış var; nemi kontrol edin.`;
      if (wx.humid && wx.precip48 >= 2) return `Patateste nem yüksek, 48 saatte ${formatMm(wx.precip48)} yağış var. Mildiyö riskine karşı yaprağı izleyin.`;
      if (wx.heat) return `Patates sıcakta strese girer. Sıcaklık ${formatTemp(wx.max5d)}'ye çıkabilir; sulamayı serin saatte yapın.`;
      return `Patates yumru döneminde. Düzenli nem ve ılıman hava uygundur.`;
    }
    if (stage.id === 'hasat') {
      if (wx.wetSoil || wx.moistSoil) return `Patates hasadında toprak ıslak. Yağış toplamı ${formatMm(wx.accumMm)}; yumru çamurlanmadan sökün.`;
      if (wx.min5d !== null && wx.min5d <= 0) return `Patates hasadında 5 günde en düşük ${formatTemp(wx.min5d)}. Sökülen ürünü gece açıkta bırakmayın.`;
      return `Patates hasat döneminde. Kuru toprak söküm için daha uygundur.`;
    }
    return `Patates için işleri yağış ve dona göre planlayın.`;
  }

  function aycicegiAdvice(stage, wx) {
    if (stage.id === 'sonrasi') {
      if (wx.snow || wx.precip5d >= 3 || wx.recentMm >= 5) {
        return `Ayçiçeği hasadı genellikle tamamlanmıştır. 5 günlük yağış ${formatMm(wx.precip5d)}; anızlı tarlada kış nemi birikiyor.`;
      }
      return `Ayçiçeği hasat sonrası dönemde. Kış yağışı az; anızlı tarlada nem düşük kalabilir.`;
    }
    if (stage.id === 'ekim' || stage.id === 'cikis') {
      if (wx.min5d !== null && wx.min5d <= 0) return `Ayçiçeği çıkışında don fideyi yakar. 5 günde en düşük ${formatTemp(wx.min5d)}; toprak ısınmadan ekmeyin.`;
      if (wx.wetSoil) return `Ayçiçeği ekiminde yağış toplamı ${formatMm(wx.accumMm)}. Çamurlu tarla çıkışı bozar; tava gelmeden ekmeyin.`;
      return `Ayçiçeği ekim döneminde. Ilık toprak ve yeterli nem uygundur.`;
    }
    if (stage.id === 'gelisim') {
      if (wx.drySpell) return `Ayçiçeği boylanma döneminde su ister. Yağış az; toprak nemini kontrol edin.`;
      if (wx.windy) return `Ayçiçeği boylanırken rüzgâr ${Math.round(wx.maxWind || 0)} km/s; yatma olabilir.`;
      return `Ayçiçeği boylanma döneminde. Yağış ve rüzgârı izleyin; henüz çiçeklenme yok.`;
    }
    if (stage.id === 'cicek') {
      if (wx.drySpell) return `Ayçiçeği çiçeklenme döneminde. Yağış az; kuraklık döllenmeyi düşürür, nemi kontrol edin.`;
      if (wx.heat) return `Ayçiçeği çiçekte. Sıcaklık ${formatTemp(wx.max5d)}'ye çıkabilir; aşırı sıcak döllenmeyi zorlaştırır.`;
      if (wx.windy) return `Ayçiçeği çiçekte. Rüzgâr ${Math.round(wx.maxWind || 0)} km/s; tabla ve sap zarar görebilir.`;
      if (wx.humid && wx.precip48 >= 2) return `Ayçiçeği çiçekte. Nem yüksek, 48 saatte ${formatMm(wx.precip48)} yağış var; tablada hastalık riskine bakın.`;
      return `Ayçiçeği çiçeklenme döneminde. Yağış ve rüzgârı izleyin.`;
    }
    if (stage.id === 'hasat') {
      if (wx.precip48 >= 2 || wx.humid) return `Ayçiçeği hasadında yağış ve nem tablayı ıslatır. 48 saatte ${formatMm(wx.precip48)} yağış var; kuru havayı bekleyin.`;
      return `Ayçiçeği hasat döneminde. Kuru hava hasat için uygundur.`;
    }
    return `Ayçiçeği için işleri yağış ve rüzgâra göre planlayın.`;
  }

  function misirAdvice(stage, wx) {
    if (stage.id === 'gec') {
      const remain = 'Tarlada hâlâ hasat edilmemiş mısır varsa';
      const ground = (wx.wetSoil || wx.moistSoil) ? ' Zemin ıslaksa biçerdöver için toprağın oturmasını bekleyin.' : '';
      if (wx.snow) {
        return `${remain}, kar koçanı ıslak tutar ve dane nemi yüksek kalır.${ground || ' Kar sonrası yatmış saplara da bakın.'}`;
      }
      if (wx.precip48 >= 1) {
        return `${remain}, 48 saatte ${formatMm(wx.precip48)} yağış koçanı ıslak tutar ve dane nemini yükseltir.${ground}`;
      }
      if (wx.humid) {
        const hum = wx.humidity24 !== null ? `%${Math.round(wx.humidity24)}` : 'yüksek';
        return `${remain}, nem ${hum}; yağış az olsa da koçan geç kurur.${ground}`;
      }
      if (wx.min5d !== null && wx.min5d <= 0) {
        return `${remain}, 5 günde en düşük ${formatTemp(wx.min5d)}. Donmuş koçan ve sap hasadı zorlaştırabilir.`;
      }
      if (wx.windy) {
        return `${remain}, rüzgâr ${Math.round(wx.maxWind || 0)} km/s ile sapları yatırabilir. Dane nemini kontrol edin.`;
      }
      return `${remain}, dane nemini kontrol edin. Zemin kuruysa biçerdöver çalışabilir.`;
    }
    if (stage.id === 'hazirlik') {
      if (wx.snow || wx.precip5d >= 3 || wx.recentMm >= 5) {
        return `Mısır hasadı çoğunlukla tamamlanmıştır; tarlalar hazırlanıyor. 5 günlük yağış ${formatMm(wx.precip5d)}; tarlada nem birikiyor.`;
      }
      return `Mısır hasadı çoğunlukla tamamlanmıştır; tarlalar hazırlanıyor. Kış yağışı az; tarla nemi düşük kalabilir.`;
    }
    if (stage.id === 'ekim' || stage.id === 'cikis') {
      if (wx.min5d !== null && wx.min5d <= 0) return `Mısır çıkışında don fideyi yakar. 5 günde en düşük ${formatTemp(wx.min5d)}; toprak ısınmadan ekmeyin.`;
      if (wx.wetSoil) return `Mısır ekiminde yağış toplamı ${formatMm(wx.accumMm)}. Çamurlu tarla çıkışı bozar; tava gelmeden ekmeyin.`;
      return `Mısır ekim ve çıkış döneminde. Ilık toprak ve yeterli nem uygundur.`;
    }
    if (stage.id === 'gelisim') {
      if (wx.drySpell) return `Mısır vejetatif gelişmede su ister. Yağış az; toprak nemini kontrol edin.`;
      if (wx.windy) return `Mısır boylanırken rüzgâr ${Math.round(wx.maxWind || 0)} km/s; yatma olabilir.`;
      if (wx.heat) return `Mısır gelişirken sıcaklık ${formatTemp(wx.max5d)}'ye çıkabilir; sıcak stresi büyümeyi yavaşlatır.`;
      return `Mısır vejetatif gelişme döneminde. Yağış ve rüzgârı izleyin; henüz püskül yok.`;
    }
    if (stage.id === 'tepe') {
      if (wx.drySpell) return `Mısır tepe ve koçan püskülü döneminde su ister. Yağış az; bu dönemde kuraklık dane tutumunu düşürür.`;
      if (wx.heat) return `Mısır püskül döneminde. Sıcaklık ${formatTemp(wx.max5d)}'ye çıkabilir; aşırı sıcak döllenmeyi zorlaştırır.`;
      if (wx.windy) return `Mısır püskül döneminde. Rüzgâr ${Math.round(wx.maxWind || 0)} km/s; bitki yatabilir.`;
      return `Mısır tepe ve koçan püskülü döneminde. Yağış ve sıcaklığı izleyin.`;
    }
    if (stage.id === 'dane') {
      if (wx.drySpell) return `Mısır dane dolumunda. Yağış az; su stresi daneyi küçültür.`;
      if (wx.heat) return `Mısır dane dolumunda. Sıcaklık ${formatTemp(wx.max5d)}'ye çıkabilir; sıcak hava dolumu kısaltır.`;
      if (wx.windy) return `Mısır dane dolumunda. Rüzgâr ${Math.round(wx.maxWind || 0)} km/s; yatma hasadı zorlaştırır.`;
      return `Mısır dane dolumu döneminde. Yağış ve sıcaklığı izleyin.`;
    }
    if (stage.id === 'hasat') {
      if (wx.precip48 >= 2 || wx.humid) return `Mısır hasadında yağış ve nem daneyi ıslatır. 48 saatte ${formatMm(wx.precip48)} yağış var; dane kuruyunca biçin.`;
      if (wx.min5d !== null && wx.min5d <= 0) return `Mısır hasadında 5 günde en düşük ${formatTemp(wx.min5d)}. Geç hasatta don ve yüksek nem birlikte sorun olur.`;
      return `Mısır hasat döneminde. Kuru hava ve düşük dane nemi hasat için uygundur.`;
    }
    return `Mısır için işleri yağış ve dona göre planlayın.`;
  }

  function visneAdvice(stage, wx) {
    if (stage.id === 'dinlenme') {
      if (wx.max5d !== null && wx.max5d >= 15) return `Vişne kış dinlenmesinde. 5 günde ${formatTemp(wx.max5d)}'ye çıkabilir; uzun ılık dönem tomurcuğu erken uyandırır, ardından don risklidir.`;
      if (wx.min5d !== null && wx.min5d <= -15) return `Vişne dinlenmede. 5 günde en düşük ${formatTemp(wx.min5d)}; odun dokusu dayanıklıdır ama genç dalları kontrol edin.`;
      return `Vişne kış dinlenmesinde. 5 günde en düşük ${formatTemp(wx.min5d)}; soğuklama normal seyrinde.`;
    }
    if (stage.id === 'tomurcuk') {
      if (wx.min5d !== null && wx.min5d <= 0) return `Vişne tomurcuk döneminde. 5 günde en düşük ${formatTemp(wx.min5d)}; don tomurcuğu yakabilir.`;
      return `Vişne tomurcuk kabarmasında. Sıcaklık ${formatTemp(wx.currentTemp)}; ani dona karşı bahçeyi izleyin.`;
    }
    if (stage.id === 'cicek') {
      if (wx.min5d !== null && wx.min5d <= 0) return `Vişne çiçeklenme döneminde. 5 günde en düşük ${formatTemp(wx.min5d)}; don çiçeği yakar, meyve tutumu düşer.`;
      if (wx.windy) return `Vişne çiçekte. Rüzgâr ${Math.round(wx.maxWind || 0)} km/s; arı uçuşu ve tozlaşma bozulur.`;
      if (wx.precip48 >= 3) return `Vişne çiçekte. 48 saatte ${formatMm(wx.precip48)} yağış var; uzun yağış tozlaşmayı azaltır.`;
      return `Vişne çiçeklenme döneminde. Ilık ve sakin hava tutum için uygundur.`;
    }
    if (stage.id === 'meyve') {
      if (wx.min5d !== null && wx.min5d <= 0) return `Vişnede meyve tutumu sonrası 5 günde en düşük ${formatTemp(wx.min5d)}; don küçük meyveyi dökebilir.`;
      if (wx.drySpell) return `Vişne meyve döneminde yağış az. Kuraklık meyveyi küçük bırakır; nemi izleyin.`;
      return `Vişne meyve tutumu döneminde. Yağış ve sıcaklığı izleyin.`;
    }
    if (stage.id === 'hasat') {
      if (wx.precip48 >= 2) return `Vişne hasadında 48 saatte ${formatMm(wx.precip48)} yağış var; yağış meyveyi çatlatabilir, kuru havada toplayın.`;
      if (wx.heat) return `Vişne hasadında sıcaklık ${formatTemp(wx.max5d)}'ye çıkabilir; sabah serininde toplayın.`;
      return `Vişne hasat döneminde. Kuru ve ılıman hava toplamaya uygundur.`;
    }
    return `Vişne hasat sonrası dönemde. Bahçe işlerini yağışa göre planlayın.`;
  }

  function cropAdvice(cropId, stage, wx) {
    if (cropId === 'bugday') return cerealAdvice('bugday', stage, wx);
    if (cropId === 'arpa') return cerealAdvice('arpa', stage, wx);
    if (cropId === 'hashas') return hashasAdvice(stage, wx);
    if (cropId === 'pancar') return pancarAdvice(stage, wx);
    if (cropId === 'patates') return patatesAdvice(stage, wx);
    if (cropId === 'aycicegi') return aycicegiAdvice(stage, wx);
    if (cropId === 'misir') return misirAdvice(stage, wx);
    if (cropId === 'visne') return visneAdvice(stage, wx);
    return 'Bu ürün için hava durumunu izleyin.';
  }

  function cropTone(cropId, stage, wx) {
    if (cropId === 'visne' && (stage.id === 'cicek' || stage.id === 'tomurcuk') && wx.min5d !== null && wx.min5d <= 0) return 'alert';
    if ((cropId === 'pancar' || cropId === 'patates' || cropId === 'aycicegi' || cropId === 'misir') && (stage.id === 'cikis' || stage.id === 'ekim' || stage.id === 'dikim') && wx.min5d !== null && wx.min5d <= 0) return 'alert';
    if ((stage.id === 'hasat' || stage.id === 'gec') && (wx.precip48 >= 2 || wx.wetSoil || wx.snow)) return 'warn';
    if (cropId === 'arpa' && stage.id === 'kis' && wx.min5d !== null && wx.min5d <= -8) return 'warn';
    if (cropId === 'bugday' && stage.id === 'kis' && wx.min5d !== null && wx.min5d <= -12) return 'warn';
    if (wx.wetSoil && (stage.id === 'ekim' || stage.id === 'dikim' || stage.id === 'hasat' || stage.id === 'kis')) return 'warn';
    return 'ok';
  }

  function cropFrostRisk(cropId, stageId, minTemp) {
    if (minTemp === null || minTemp === undefined || minTemp > 0) return false;
    if (cropId === 'visne' && (stageId === 'tomurcuk' || stageId === 'cicek' || stageId === 'meyve')) return true;
    if ((cropId === 'pancar' || cropId === 'aycicegi' || cropId === 'misir') && (stageId === 'ekim' || stageId === 'cikis')) return true;
    if (cropId === 'patates' && (stageId === 'dikim' || stageId === 'cikis' || stageId === 'hasat')) return true;
    if ((cropId === 'bugday' || cropId === 'arpa') && (stageId === 'ekim' || stageId === 'kardes' || stageId === 'sapa' || stageId === 'basak')) return true;
    if (cropId === 'hashas' && (stageId === 'yazlik' || stageId === 'sapa' || stageId === 'cicek')) return true;
    if (cropId === 'arpa' && stageId === 'kis' && minTemp <= -8) return true;
    if (cropId === 'bugday' && stageId === 'kis' && minTemp <= -12) return true;
    if (cropId === 'hashas' && (stageId === 'kis' || stageId === 'rozet') && minTemp <= -10) return true;
    if (cropId === 'visne' && stageId === 'dinlenme' && minTemp <= -15) return true;
    if (cropId === 'patates' && stageId === 'sonrasi' && minTemp <= -4) return true;
    return false;
  }

  function frostHeadline(frost, wx, crops) {
    let minTemp = null;
    let date = '';
    if (frost && frost.level !== 'yok' && frost.min_temp !== null) {
      minTemp = frost.min_temp;
      date = frost.date || '';
    } else if (frost && frost.later_min !== null && frost.later_min !== undefined) {
      minTemp = frost.later_min;
      date = frost.later_date || '';
    } else if (wx && wx.min5d !== null && wx.min5d <= 0) {
      minTemp = wx.min5d;
    }
    if (minTemp === null) return null;
    const atRisk = (crops || []).some(crop => cropFrostRisk(crop.id, crop.stageId, minTemp));
    const mild = minTemp > -4;
    if (mild && !atRisk) return null;
    if (date) return `Don bekleniyor: ${date} (${formatTemp(minTemp)})`;
    return `Don bekleniyor (${formatTemp(minTemp)})`;
  }

  function summaryLine(frost, spray, field, wx, crops) {
    const frostBit = frostHeadline(frost, wx, crops);
    if (frostBit) return frostBit;
    if (field.level === 'uygun-degil') return 'Tarla işi uygun değil';
    if (field.level === 'sinirli' && wx && wx.lightRain && !wx.moistSoil) return 'Hafif yağış var';
    if (field.level === 'sinirli') return 'Tarla işi sınırlı';
    if (!spray.suitable) return 'İlaçlama uygun değil';
    return 'Tarla işi uygun';
  }

  function buildReport(input) {
    const station = (input && input.station) || 'Emirdağ';
    const nowParts = (input && input.nowParts) || istanbulParts(input && input.now);
    const locData = (input && input.locData) || {};
    const liveEntry = (input && input.liveEntry) || null;
    const hours = (input && input.hours) || remainingHours(locData.hourly_48h || [], nowParts);
    if (!hours.length && !(locData.daily && locData.daily.length)) return null;

    const wx = buildWeatherContext({ locData, liveEntry, nowParts, hours });
    const frost = enrichFrostWithDaily(buildFrost(hours), locData.daily || [], nowParts, hours);
    const spray = buildSpray(hours);
    const field = fieldWork(wx);
    const irrigation = irrigationNeed(wx);
    const moisture = moistureRisk(wx);
    const crops = cropsForStation(station).map(meta => {
      const stage = cropStage(meta.id, nowParts.month);
      return {
        id: meta.id,
        name: meta.name,
        stage: stage.label,
        stageId: stage.id,
        advice: cropAdvice(meta.id, stage, wx),
        tone: cropTone(meta.id, stage, wx)
      };
    });
    const feels = finite(input && input.displayFeels);
    const feelsLine = feels === null ? '' : `Hissedilen ${feels.toFixed(1)}°C`;

    return {
      station,
      month: nowParts.month,
      summary: summaryLine(frost, spray, field, wx, crops),
      frost,
      spray,
      field,
      irrigation,
      moisture,
      feelsLine,
      regionNote: STATION_NOTES[station] || STATION_NOTES['Emirdağ'],
      crops,
      disclaimer: 'Genel bilgidir; ilaç önerisi içermez.',
      weather: wx
    };
  }

  return {
    finite,
    istanbulParts,
    remainingHours,
    cropsForStation,
    cropStage,
    frostLevelFromMin,
    frostGuidance,
    buildFrost,
    buildSpray,
    buildWeatherContext,
    fieldWork,
    irrigationNeed,
    moistureRisk,
    buildReport
  };
});
