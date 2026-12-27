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
    visne: { id: 'visne', name: 'Vişne' }
  };

  const STATION_CROPS = {
    'Emirdağ': ['bugday', 'arpa', 'pancar', 'patates', 'aycicegi', 'hashas'],
    'Bolvadin': ['bugday', 'arpa', 'pancar', 'patates', 'hashas', 'visne'],
    'Bayat': ['bugday', 'arpa', 'patates', 'aycicegi', 'hashas', 'visne'],
    'Kemerkaya': ['bugday', 'arpa', 'pancar', 'patates', 'hashas', 'visne'],
    'Avdan (Kemerkaya)': ['bugday', 'arpa', 'pancar', 'patates', 'hashas', 'visne']
  };

  const STATION_NOTES = {
    'Emirdağ': 'Emirdağ’da TÜİK 2025’e göre şeker pancarı, patates, buğday, arpa ve ayçiçeği öne çıkar; haşhaş da ekilir.',
    'Bolvadin': 'Bolvadin’de şeker pancarı, patates, arpa ve buğday başlıca ürünlerdir; haşhaş ve vişne de yetişir.',
    'Bayat': 'Bayat’ta ekili alanın çoğu buğday ve arpadır; patates, ayçiçeği, haşhaş ve vişne de üretilir.',
    'Kemerkaya': 'Kemerkaya, Bolvadin ovasındadır; ilçe üretiminde buğday, arpa, şeker pancarı, patates ve haşhaş öne çıkar.',
    'Avdan (Kemerkaya)': 'Avdan yaylası daha serin ve rüzgârlıdır; ürün deseni Bolvadin ile aynıdır, don riski daha erken başlar.'
  };

  function finite(value) {
    const num = Number(value);
    return Number.isFinite(num) ? num : null;
  }

  function round1(value) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) return null;
    const rounded = Math.round(Number(value) * 10) / 10;
    return rounded === 0 ? 0 : rounded;
  }

  function formatTemp(value) {
    const rounded = round1(value);
    if (rounded === null) return '—';
    return `${rounded.toFixed(1)}°C`;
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
    const tempTxt = formatTemp(minTemp).replace('°C', '');
    if (level === 'kuvvetli') return `Kuvvetli zirai don bekleniyor (${tempTxt}°C); açık alandaki ürünleri ve sulama hatlarını koruyun.`;
    if (level === 'orta') return `Orta şiddette don riski var (${tempTxt}°C); hassas bitkileri örtün.`;
    if (level === 'hafif') return `Hafif don/kırağı riski var (${tempTxt}°C); fide ve çiçekli ürünleri örtmek yeterli olabilir.`;
    return 'Önümüzdeki 48 saatte zirai don beklenmiyor.';
  }

  function cropsForStation(station) {
    const ids = STATION_CROPS[station] || STATION_CROPS['Emirdağ'];
    return ids.map(id => CROP_META[id]);
  }

  function cerealStage(month) {
    if (month === 10) return { id: 'ekim', label: 'Ekim ve çıkış' };
    if (month === 11) return { id: 'kardes', label: 'Çıkış ve kardeşlenme' };
    if (month === 12 || month === 1 || month === 2) return { id: 'kis', label: 'Kış dinlenmesi / kardeşlenme' };
    if (month === 3) return { id: 'sapa', label: 'Sapa kalkma başlangıcı' };
    if (month === 4) return { id: 'sapa', label: 'Sapa kalkma' };
    if (month === 5) return { id: 'basak', label: 'Başaklanma ve çiçeklenme' };
    if (month === 6) return { id: 'dane', label: 'Dane dolumu' };
    if (month === 7 || month === 8) return { id: 'hasat', label: 'Hasat dönemi' };
    return { id: 'hazirlik', label: 'Tarla hazırlığı' };
  }

  function cropStage(cropId, month) {
    if (cropId === 'bugday' || cropId === 'arpa') return cerealStage(month);
    if (cropId === 'hashas') {
      if (month === 10) return { id: 'ekim', label: 'Kışlık ekim ve çıkış' };
      if (month === 11) return { id: 'rozet', label: 'Rozet oluşumu' };
      if (month === 12 || month === 1) return { id: 'kis', label: 'Kışlık rozet / dinlenme' };
      if (month === 2) return { id: 'kis', label: 'Kış sonu rozet; yazlık ekim hazırlığı' };
      if (month === 3) return { id: 'yazlik', label: 'Yazlık ekim / kışlık uyanış' };
      if (month === 4) return { id: 'sapa', label: 'Sapa kalkma' };
      if (month === 5) return { id: 'cicek', label: 'Çiçeklenme' };
      if (month === 6 || month === 7) return { id: 'hasat', label: 'Kapsül hasadı' };
      return { id: 'hazirlik', label: 'Hasat sonrası / ekim hazırlığı' };
    }
    if (cropId === 'pancar') {
      if (month === 3) return { id: 'ekim', label: 'Ekim başlangıcı' };
      if (month === 4) return { id: 'cikis', label: 'Ekim ve çıkış' };
      if (month === 5 || month === 6) return { id: 'yaprak', label: 'Yaprak gelişimi' };
      if (month === 7 || month === 8 || month === 9) return { id: 'kok', label: 'Kök gelişimi' };
      if (month === 10 || month === 11) return { id: 'hasat', label: 'Hasat dönemi' };
      return { id: 'bos', label: 'Tarla boş / depolama' };
    }
    if (cropId === 'patates') {
      if (month === 4) return { id: 'dikim', label: 'Dikim dönemi' };
      if (month === 5) return { id: 'cikis', label: 'Çıkış' };
      if (month === 6 || month === 7) return { id: 'yumru', label: 'Yumru bağlama' };
      if (month === 8 || month === 9) return { id: 'hasat', label: 'Hasat dönemi' };
      if (month === 10) return { id: 'hasat', label: 'Geç hasat / depolama' };
      return { id: 'depo', label: 'Depolama dönemi' };
    }
    if (cropId === 'aycicegi') {
      if (month === 4) return { id: 'ekim', label: 'Ekim başlangıcı' };
      if (month === 5) return { id: 'cikis', label: 'Ekim ve çıkış' };
      if (month === 6) return { id: 'gelisim', label: 'Vejetatif gelişme' };
      if (month === 7) return { id: 'cicek', label: 'Çiçeklenme' };
      if (month === 8 || month === 9) return { id: 'hasat', label: 'Hasat dönemi' };
      return { id: 'bos', label: 'Tarla boş / hazırlık' };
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
    const stats = locData && locData.precip_stats;
    const week = finite(stats && stats.week_mm);
    return week;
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

  function buildFrost(hours) {
    const next48 = (hours || []).slice(0, 48);
    if (!next48.length) {
      return {
        level: 'yok',
        min_temp: null,
        time_window: null,
        guidance: 'Zirai don değerlendirmesi için yeterli saatlik veri yok.'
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
      guidance: frostGuidance(level, minTemp)
    };
  }

  function buildSpray(hours) {
    const next24 = (hours || []).slice(0, 24);
    if (!next24.length) {
      return { suitable: false, windows: [], reason: 'İlaçlama penceresi için yeterli saatlik veri yok.' };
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
      return { suitable: true, windows, reason: 'Gündüz saatlerinde yağışsız, rüzgârı sakin ve sıcaklığı uygun pencereler var.' };
    }
    if (daytime === 0) {
      return { suitable: false, windows: [], reason: 'Önümüzdeki 24 saatte 06:00–20:00 arası gündüz penceresi kalmadı.' };
    }
    const dominant = Object.entries(fail).sort((a, b) => b[1] - a[1])[0];
    const map = {
      yagis: 'Bugün ilaçlama uygun değil: gündüz saatlerinde yağış bekleniyor.',
      ruzgar: 'Bugün ilaçlama uygun değil: rüzgâr veya hamleler sınırın üzerinde.',
      soguk: 'Bugün ilaçlama uygun değil: hava ilaçlama için fazla soğuk.',
      sicak: 'Bugün ilaçlama uygun değil: hava ilaçlama için fazla sıcak.',
      nem: 'Bugün ilaçlama uygun değil: bağıl nem uygun aralığın dışında.'
    };
    return {
      suitable: false,
      windows: [],
      reason: (dominant && dominant[1] > 0) ? map[dominant[0]] : 'Bugün ilaçlama/açık hava için uygun saat bulunamadı.'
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
    const daily = locData.daily || [];
    const precip5d = dailyPrecip(daily, 5);
    const snow5d = dailySnow(daily, 5);
    const snowHourCount = next48.filter(h => hourKind(h) === 'SNOW' || hourKind(h) === 'MIX' || (finite(h.snow) || 0) >= 0.2).length;
    const snowHours = snowHourCount >= 3 || snow5d >= 1;
    const rainNow = next24.slice(0, 3).some(h => hourKind(h));
    const liveTemp = finite(liveEntry && liveEntry.temp);
    const liveHum = finite(liveEntry && liveEntry.humidity);
    const currentTemp = liveTemp !== null ? liveTemp : (finite(next24[0] && next24[0].temp));
    const currentHum = liveHum !== null ? liveHum : (finite(next24[0] && next24[0].humidity));
    const weekMm = weekRainMm(locData);
    const todayMm = todayRainMm(locData, liveEntry);
    const month = nowParts.month;
    const growingWarm = month >= 4 && month <= 9;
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
      precip24: round1(precip24) || 0,
      precip48: round1(precip48) || 0,
      precip5d: round1(precip5d) || 0,
      snow5d: round1(snow5d) || 0,
      snow: snowHours,
      rainNow,
      humidity24: humidity === null ? currentHum : round1(humidity),
      currentTemp: round1(currentTemp),
      currentHum: round1(currentHum),
      maxWind: wind.wind,
      maxGust: wind.gust,
      weekMm,
      todayMm,
      growingWarm,
      frost: frostLevelFromMin(temps48.min),
      windy: (wind.wind !== null && wind.wind >= 30) || (wind.gust !== null && wind.gust >= 40),
      sprayWind: (wind.wind !== null && wind.wind > 15) || (wind.gust !== null && wind.gust > 25),
      wetSoil: (todayMm !== null && todayMm >= 2) || precip24 >= 3 || rainNow || (weekMm !== null && weekMm >= 18 && precip24 >= 1),
      drySpell: precip5d < 2 && (weekMm === null || weekMm < 6),
      humid: (humidity !== null && humidity >= 85) || (currentHum !== null && currentHum >= 90),
      heat: temps48.max !== null && temps48.max >= 32,
      cold: (currentTemp !== null && currentTemp < 5) || (temps48.max !== null && temps48.max < 8)
    };
  }

  function fieldWork(wx) {
    if (wx.rainNow || wx.precip24 >= 3) {
      return { level: 'uygun-degil', label: 'Uygun değil', text: 'Yağış ve ıslak toprak nedeniyle tarlaya girmek sıkışmaya yol açar; toprak tava gelince devam edin.' };
    }
    if (wx.wetSoil) {
      return { level: 'sinirli', label: 'Sınırlı', text: 'Son yağışlar toprağı ıslatmış görünüyor; ağır iş makinesi yerine hafif kontrol işleri daha uygundur.' };
    }
    if (wx.min24 !== null && wx.min24 <= 0 && wx.currentTemp !== null && wx.currentTemp <= 1) {
      return { level: 'sinirli', label: 'Sınırlı', text: 'Don ve donmuş üst toprak varken toprak işleme ve ekim işleri bekletilmelidir.' };
    }
    if (wx.windy) {
      return { level: 'sinirli', label: 'Sınırlı', text: 'Kuvvetli rüzgâr tarla işini ve açıkta ürün taşımayı zorlaştırır; sakin saatleri bekleyin.' };
    }
    if (wx.heat) {
      return { level: 'sinirli', label: 'Sınırlı', text: 'Öğle sıcağı yüksek; tarla işini sabah erken veya akşam serinine kaydırın.' };
    }
    return { level: 'uygun', label: 'Uygun', text: 'Önümüzdeki saatlerde tarla kontrolü ve hafif işler için hava genel olarak elverişli görünüyor.' };
  }

  function irrigationNeed(wx) {
    if (wx.frost !== 'yok' && wx.min48 !== null && wx.min48 <= 0) {
      return { level: 'erteleyin', label: 'Erteleyin', text: 'Don beklenen gecelerde sulama yapmayın; ıslak yaprak ve toprak don zararını artırabilir.' };
    }
    if (wx.precip48 >= 8 || (wx.weekMm !== null && wx.weekMm >= 20 && wx.precip48 >= 2)) {
      return { level: 'gerekmez', label: 'Gerekmez', text: 'Yağış toprağı yeterince ıslatıyor; sulamayı yağış kesilip tarla tava gelene kadar bekletin.' };
    }
    if (!wx.growingWarm) {
      if (wx.drySpell) {
        return { level: 'izleyin', label: 'İzleyin', text: 'Kış döneminde sulama genellikle gerekmez; uzun kuraklıkta kışlık tahıl ve haşhaşın toprak nemini kontrol edin.' };
      }
      return { level: 'gerekmez', label: 'Gerekmez', text: 'Kış döneminde tarla sulaması genellikle gerekmez; mevcut yağış ve toprak nemi yeterlidir.' };
    }
    if (wx.drySpell && wx.max48 !== null && wx.max48 >= 26) {
      return { level: 'gerekli', label: 'Gerekebilir', text: 'Sıcak ve yağışsız dönem sürüyor; şeker pancarı, patates ve ayçiçeğinde toprak nemini kontrol edip gerekirse sulayın.' };
    }
    if (wx.drySpell) {
      return { level: 'izleyin', label: 'İzleyin', text: 'Yağış az; gelişme dönemindeki ürünlerde toprak nemini kontrol edin, gereksiz sulamadan kaçının.' };
    }
    return { level: 'gerekmez', label: 'Gerekmez', text: 'Yakın dönem yağışı ve nem, sulamayı şimdilik geri plana atacak düzeyde görünüyor.' };
  }

  function moistureRisk(wx) {
    if (wx.wetSoil && wx.humid) {
      return { level: 'yuksek', label: 'Yüksek nem', text: 'Yüksek nem ve ıslak toprak var; su birikintisi kökleri bunaltabilir, kışlık üründe hastalık baskısı da artabilir.' };
    }
    if (wx.humid && (wx.rainNow || wx.precip24 >= 1)) {
      return { level: 'yuksek', label: 'Yüksek nem', text: 'Hava nemli ve yağışlı; yaprak ıslaklığı uzarsa hastalık riski artar, tarlada göllenmeyi kontrol edin.' };
    }
    if (wx.humid && wx.currentTemp !== null && wx.currentTemp >= 8 && wx.currentTemp <= 25) {
      return { level: 'orta', label: 'Orta', text: 'Nem yüksek ve hava ılık; yaprak ıslaklığı uzarsa hastalık riski artar. Tarlayı havalanır tutun.' };
    }
    if (wx.humid) {
      return { level: 'orta', label: 'Orta', text: 'Bağıl nem yüksek; kışın hastalık baskısı sınırlı kalsa da tarlada ıslaklık ve kırağıya dikkat edin.' };
    }
    if (wx.snow && wx.min48 !== null && wx.min48 <= 0) {
      return { level: 'izleyin', label: 'Kar / don', text: 'Kar örtüsü kışlık ürünü koruyabilir; erime sonrası su birikintisi ve buz kabuğuna dikkat edin.' };
    }
    if (wx.drySpell && wx.growingWarm) {
      return { level: 'kurak', label: 'Kurak', text: 'Nem düşük ve yağış az; bitkiler su stresine girebilir, özellikle sığ köklü dönemlerde izleyin.' };
    }
    return { level: 'dusuk', label: 'Düşük', text: 'Nem ve yağış şu an hastalık veya kuraklık açısından olağan dışı bir tablo göstermiyor.' };
  }

  function cerealAdvice(name, stage, wx) {
    if (stage.id === 'kis') {
      if (wx.frost === 'kuvvetli') return `${name} kış dinlenmesinde; kuvvetli don kardeşlenmiş bitkide bile zarar verebilir, kar örtüsü yoksa tarlayı kontrol edin.`;
      if (wx.snow) return `${name} kış dinlenmesinde; kar örtüsü bitkiyi yalıtır. Erime sonrası su birikintisine dikkat edin.`;
      if (wx.frost !== 'yok') return `${name} kış dinlenmesinde; hafif-orta don genellikle tolere edilir. Aşırı su göllenmesinden kaçının.`;
      if (wx.wetSoil || wx.rainNow || wx.precip24 >= 2) return `${name} kış dinlenmesinde; yağışlı ve ıslak tarlada göllenme olmasın diye suyun tahliyesine bakın.`;
      return `${name} kış dinlenmesinde; mevcut soğuklar olağan. Tarlada göllenme ve kaymak tabakasını kontrol edin.`;
    }
    if (stage.id === 'ekim' || stage.id === 'kardes') {
      if (wx.wetSoil) return `${name} ekim/çıkış döneminde; çamurlu tarlaya girmeyin, tohum yatağı bozulmasın.`;
      if (wx.frost !== 'yok') return `${name} henüz genç; çıkış öncesi ve yeni fidede don riskine karşı tarlayı izleyin.`;
      return `${name} ekim ve kardeşlenme döneminde; toprak tavı uygunsa işlere devam edilebilir.`;
    }
    if (stage.id === 'sapa' || stage.id === 'basak') {
      if (wx.frost !== 'yok') return `${name} sapa/başak döneminde; geç don başak ve çiçeğe zarar verebilir.`;
      if (wx.heat) return `${name} başak/çiçek döneminde; sıcak ve kuru hava döllenmeyi zorlaştırır.`;
      if (wx.humid && wx.precip48 >= 2) return `${name} başak döneminde; nem ve yağış yaprak hastalıklarını artırabilir, tarlayı sık kontrol edin.`;
      return `${name} gelişme döneminde; yağış ve sıcaklığı izleyerek tarla nemini koruyun.`;
    }
    if (stage.id === 'dane') {
      if (wx.heat) return `${name} dane dolumunda; sıcak hava daneyi buruşturabilir, nem stresine dikkat.`;
      if (wx.windy) return `${name} dane dolumunda; kuvvetli rüzgâr yatmaya yol açabilir.`;
      return `${name} dane dolumunda; yağış hasadı geciktirebilir, tarla olgunluğunu izleyin.`;
    }
    if (stage.id === 'hasat') {
      if (wx.precip48 >= 2 || wx.rainNow) return `${name} hasat döneminde; yağış daneyi ıslatır, biçeri kuru havaya bırakın.`;
      if (wx.humid) return `${name} hasadında yüksek nem dane rutubetini yükseltir; öğleden sonra daha kuru saatleri seçin.`;
      return `${name} hasat döneminde; kuru ve sakin hava biçim için uygundur.`;
    }
    return `${name} için tarla hazırlığı dönemindeyiz; yağış sonrası toprak tavını bekleyin.`;
  }

  function hashasAdvice(stage, wx) {
    if (stage.id === 'kis' || stage.id === 'rozet') {
      if (wx.frost === 'kuvvetli') return 'Haşhaş rozet döneminde; 4–6 yapraklı bitki soğuğa daha dayanıklıdır, geç ekilen genç bitkiler kuvvetli dondan zarar görebilir.';
      if (wx.snow) return 'Haşhaş kışlık rozette; kar örtüsü koruyucudur. Kar kalkınca su göllenmesini kontrol edin.';
      if (wx.frost !== 'yok') return 'Haşhaş rozet döneminde; hafif don genellikle tolere edilir, çıplak ve ıslak toprakta risk artar.';
      if (wx.wetSoil || wx.rainNow || wx.precip24 >= 2) return 'Haşhaş kışlık rozette; yağış sonrası göllenme rozeti çürütebilir, suyun tarladan çıkmasına bakın.';
      return 'Haşhaş kışlık rozet döneminde; soğuklar olağan. Tarlada kaymak ve göllenme olup olmadığına bakın.';
    }
    if (stage.id === 'ekim' || stage.id === 'yazlik') {
      if (wx.wetSoil) return 'Haşhaş ekim/çıkışında toprak çamurluysa ekimi erteleyin; tohum yüzlek ekildiği için kaymak bağlar.';
      if (wx.frost !== 'yok') return 'Haşhaş çıkışında don genç bitkiye zarar verir; ekimi don riski geçene veya toprak ısınınca planlayın.';
      return 'Haşhaş ekim döneminde; toprak tavı ve ılıman hava çıkış için uygundur.';
    }
    if (stage.id === 'sapa' || stage.id === 'cicek') {
      if (wx.frost !== 'yok') return 'Haşhaş sapa/çiçek döneminde; geç don kapsül tutumunu düşürebilir.';
      if (wx.windy) return 'Haşhaş çiçekteyken kuvvetli rüzgâr bitkiyi yatırabilir; tarlayı kontrol edin.';
      if (wx.humid) return 'Haşhaş çiçek ve kapsül döneminde yüksek nem hastalık riskini artırır.';
      return 'Haşhaş gelişme döneminde; düzenli nem ister, aşırı yağışta tarla suyunu kontrol edin.';
    }
    if (stage.id === 'hasat') {
      if (wx.precip48 >= 1 || wx.humid) return 'Haşhaş hasadında yağış ve yüksek nem kapsülü ıslatır; kuru havayı bekleyin.';
      return 'Haşhaş hasat döneminde; kuru hava kapsül toplamaya uygundur.';
    }
    return 'Haşhaş hasadı bitmiş olmalı; kışlık ekim için tarla hazırlığı ve toprak tavını izleyin.';
  }

  function pancarAdvice(stage, wx) {
    if (stage.id === 'bos') {
      if (wx.frost === 'kuvvetli') return 'Şeker pancarı tarlada değil; kuvvetli donda açıkta kalan pancar yığınlarını ve sulama hatlarını koruyun.';
      return 'Şeker pancarı hasadı tamamlanmış olmalı; tarla boş. İlkbahar ekimi için toprak tavını ve donları izleyin.';
    }
    if (stage.id === 'ekim' || stage.id === 'cikis') {
      if (wx.frost !== 'yok') return 'Şeker pancarı çıkışında don fideyi yakar; ekimi toprak ısındıktan sonraya bırakın.';
      if (wx.wetSoil) return 'Şeker pancarı ekiminde çamurlu tarla kaymak bağlar; tava gelmeden ekmeyin.';
      return 'Şeker pancarı ekim/çıkış döneminde; toprak sıcaklığı ve nem çıkış için belirleyicidir.';
    }
    if (stage.id === 'yaprak' || stage.id === 'kok') {
      if (wx.drySpell && wx.growingWarm) return 'Şeker pancarı kök döneminde su ister; yağış yoksa toprak nemini kontrol edip sulamayı planlayın.';
      if (wx.heat) return 'Şeker pancarı sıcakta yapraklarını pörsütür; sulamayı serin saatlere alın.';
      if (wx.humid && wx.precip48 >= 3) return 'Şeker pancarında sık yağış ve nem yaprak hastalıklarını artırabilir; tarlayı kontrol edin.';
      return 'Şeker pancarı gelişme döneminde; yağış ve sıcaklığa göre nemi dengede tutun.';
    }
    if (stage.id === 'hasat') {
      if (wx.wetSoil || wx.precip48 >= 4) return 'Şeker pancarı hasadında ıslak tarla sökümü zorlaştırır; toprak tava gelince devam edin.';
      if (wx.frost === 'kuvvetli') return 'Şeker pancarı hasadında kuvvetli don kökü zararlandırır; sökülen pancarı açıkta bırakmayın.';
      return 'Şeker pancarı hasat döneminde; kuru ve donmayan günler söküm için daha uygundur.';
    }
    return 'Şeker pancarı için mevsim işlerini yağış ve dona göre planlayın.';
  }

  function patatesAdvice(stage, wx) {
    if (stage.id === 'depo') {
      if (wx.frost === 'kuvvetli') return 'Patates depoda olmalı; kuvvetli donda depo girişleri ve havalandırmayı kontrol edin, yumruyu dondan koruyun.';
      return 'Patates tarlada değil, depolama döneminde; serin ve donmayan depo koşullarını koruyun.';
    }
    if (stage.id === 'dikim' || stage.id === 'cikis') {
      if (wx.frost !== 'yok') return 'Patates çıkışında don genç sürgünü yakar; dikimi toprak ısındıktan sonraya bırakın.';
      if (wx.wetSoil) return 'Patates dikiminde çamurlu toprak yumruyu çürütür; tarla tava gelmeden dikmeyin.';
      return 'Patates dikim/çıkış döneminde; ılık ve tavlı toprak uygundur.';
    }
    if (stage.id === 'yumru') {
      if (wx.drySpell) return 'Patates yumru bağlarken su stresi verimi düşürür; yağış yoksa nemi kontrol edin.';
      if (wx.humid && wx.precip48 >= 2) return 'Patateste nem ve yağış mildiyö riskini artırır; yaprak ıslaklığını izleyin.';
      if (wx.heat) return 'Patates sıcakta strese girer; sulamayı serin saatlerde yapın.';
      return 'Patates yumru döneminde; düzenli nem ve ılıman hava uygundur.';
    }
    if (stage.id === 'hasat') {
      if (wx.wetSoil) return 'Patates hasadında ıslak toprak yumruyu çamurlar ve çürümeyi artırır; kuru havayı bekleyin.';
      if (wx.frost !== 'yok') return 'Patates hasadında don yumruyu zararlandırır; sökülen ürünü gece açıkta bırakmayın.';
      return 'Patates hasat döneminde; kuru toprak söküm için daha uygundur.';
    }
    return 'Patates için mevsim işlerini yağış ve dona göre planlayın.';
  }

  function aycicegiAdvice(stage, wx) {
    if (stage.id === 'bos') {
      return 'Ayçiçeği tarlada değil; kış döneminde tarla hazırlığı yapılır. İlkbahar ekimi için toprak tavını izleyin.';
    }
    if (stage.id === 'ekim' || stage.id === 'cikis') {
      if (wx.frost !== 'yok') return 'Ayçiçeği çıkışında don fideyi yakar; ekimi toprak ısındıktan sonraya bırakın.';
      if (wx.wetSoil) return 'Ayçiçeği ekiminde çamurlu tarla çıkışı bozar; tava gelmeden ekmeyin.';
      return 'Ayçiçeği ekim/çıkış döneminde; ılık toprak ve yeterli nem uygundur.';
    }
    if (stage.id === 'gelisim' || stage.id === 'cicek') {
      if (wx.drySpell) return 'Ayçiçeği çiçeklenme öncesi su ister; yağış yoksa toprak nemini kontrol edin.';
      if (wx.windy) return 'Ayçiçeği uzun boylandığında kuvvetli rüzgâr yatmaya yol açabilir.';
      if (wx.heat) return 'Ayçiçeği çiçekteyken aşırı sıcak döllenmeyi zorlaştırır.';
      return 'Ayçiçeği gelişme döneminde; yağış ve rüzgârı izleyin.';
    }
    if (stage.id === 'hasat') {
      if (wx.precip48 >= 2 || wx.humid) return 'Ayçiçeği hasadında yağış ve nem tablayı ıslatır; kuru havayı bekleyin.';
      return 'Ayçiçeği hasat döneminde; kuru hava hasat için uygundur.';
    }
    return 'Ayçiçeği için mevsim işlerini yağış ve rüzgâra göre planlayın.';
  }

  function visneAdvice(stage, wx) {
    if (stage.id === 'dinlenme') {
      if (wx.max48 !== null && wx.max48 >= 15) return 'Vişne kış dinlenmesinde; uzun ılık dönem tomurcukları erken uyandırabilir, ardından gelen don risklidir.';
      if (wx.frost === 'kuvvetli') return 'Vişne dinlenmede; odun dokusu soğuğa dayanıklıdır ama çok sert donda genç dalları kontrol edin.';
      return 'Vişne kış dinlenmesinde; soğuklama dönemi normal seyrinde. Bahçe tabanında su göllenmesine bakın.';
    }
    if (stage.id === 'tomurcuk' || stage.id === 'cicek') {
      if (wx.frost !== 'yok') return 'Vişne tomurcuk/çiçek döneminde; don çiçeği yakar ve meyve tutumunu düşürür.';
      if (wx.windy) return 'Vişne çiçekteyken kuvvetli rüzgâr tozlaşmayı ve arı uçuşunu bozar.';
      if (wx.precip48 >= 3) return 'Vişne çiçekteyken uzun yağış tozlaşmayı azaltır; bahçeyi kontrol edin.';
      return 'Vişne çiçeklenme döneminde; ılık ve sakin hava tutum için uygundur.';
    }
    if (stage.id === 'meyve') {
      if (wx.frost !== 'yok') return 'Vişnede meyve tutumu sonrası don küçük meyveyi dökebilir.';
      if (wx.drySpell) return 'Vişne meyve döneminde kuraklık meyveyi küçük bırakır; toprak nemini izleyin.';
      return 'Vişne meyve tutumu döneminde; yağış ve sıcaklığı izleyin.';
    }
    if (stage.id === 'hasat') {
      if (wx.precip48 >= 2) return 'Vişne hasadında yağış meyveyi çatlatabilir; kuru havada toplayın.';
      if (wx.heat) return 'Vişne hasadında aşırı sıcak meyveyi yumuşatır; sabah serininde toplayın.';
      return 'Vişne hasat döneminde; kuru ve ılıman hava toplamaya uygundur.';
    }
    return 'Vişne hasat sonrası / yaprak dökümünde; bahçe bakımını yağışa göre planlayın.';
  }

  function cropAdvice(cropId, stage, wx) {
    if (cropId === 'bugday') return cerealAdvice('Buğday', stage, wx);
    if (cropId === 'arpa') return cerealAdvice('Arpa', stage, wx);
    if (cropId === 'hashas') return hashasAdvice(stage, wx);
    if (cropId === 'pancar') return pancarAdvice(stage, wx);
    if (cropId === 'patates') return patatesAdvice(stage, wx);
    if (cropId === 'aycicegi') return aycicegiAdvice(stage, wx);
    if (cropId === 'visne') return visneAdvice(stage, wx);
    return 'Bu ürün için genel hava koşullarını izleyin.';
  }

  function cropTone(cropId, stage, wx) {
    if (cropId === 'visne' && (stage.id === 'cicek' || stage.id === 'tomurcuk') && wx.frost !== 'yok') return 'alert';
    if ((cropId === 'pancar' || cropId === 'patates' || cropId === 'aycicegi') && (stage.id === 'cikis' || stage.id === 'ekim' || stage.id === 'dikim') && wx.frost !== 'yok') return 'alert';
    if (stage.id === 'hasat' && (wx.precip48 >= 2 || wx.wetSoil)) return 'warn';
    if (wx.frost === 'kuvvetli' && (stage.id === 'kis' || stage.id === 'rozet' || stage.id === 'cicek')) return 'warn';
    if (wx.wetSoil && (stage.id === 'ekim' || stage.id === 'dikim' || stage.id === 'hasat')) return 'warn';
    return 'ok';
  }

  function summaryLine(frost, spray, field, crops) {
    const frostBit = frost.level === 'yok' ? 'Zirai don yok' : `Zirai don ${frost.level}`;
    const sprayBit = spray.suitable ? 'ilaçlama penceresi var' : 'ilaçlama uygun değil';
    const fieldBit = field.level === 'uygun' ? 'tarla işi uygun' : (field.level === 'sinirli' ? 'tarla işi sınırlı' : 'tarla işi uygun değil');
    const winterCrop = (crops || []).find(c => c.stageId === 'kis' || c.stageId === 'dinlenme' || c.stageId === 'rozet');
    const stageBit = winterCrop ? `${winterCrop.name.toLowerCase()} ${winterCrop.stage.toLowerCase()}` : ((crops && crops[0]) ? `${crops[0].name.toLowerCase()}: ${crops[0].stage.toLowerCase()}` : '');
    return [frostBit, sprayBit, fieldBit, stageBit].filter(Boolean).join(' · ');
  }

  function buildReport(input) {
    const station = (input && input.station) || 'Emirdağ';
    const nowParts = (input && input.nowParts) || istanbulParts(input && input.now);
    const locData = (input && input.locData) || {};
    const liveEntry = (input && input.liveEntry) || null;
    const hours = (input && input.hours) || remainingHours(locData.hourly_48h || [], nowParts);
    if (!hours.length && !(locData.daily && locData.daily.length)) return null;

    const wx = buildWeatherContext({ locData, liveEntry, nowParts, hours });
    const frost = buildFrost(hours);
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
    const feelsLine = feels === null
      ? ''
      : `Hissedilen sıcaklık ${feels.toFixed(1)}°C. Bu değer tarla işinden çok açık havada çalışan kişi içindir.`;

    return {
      station,
      month: nowParts.month,
      summary: summaryLine(frost, spray, field, crops),
      frost,
      spray,
      field,
      irrigation,
      moisture,
      feelsLine,
      regionNote: STATION_NOTES[station] || STATION_NOTES['Emirdağ'],
      crops,
      disclaimer: 'Genel tarımsal yönlendirmedir; ilaç adı veya doz önerisi içermez. Tarla kararını kendi gözleminizle birlikte verin.',
      weather: wx
    };
  }

  return {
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
