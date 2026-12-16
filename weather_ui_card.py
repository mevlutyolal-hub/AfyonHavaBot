import os
import math
from PIL import Image, ImageDraw, ImageFont, ImageFilter

TR_DAYS_FULL = {
    "Mon": "Pazartesi", "Tue": "Salı", "Wed": "Çarşamba",
    "Thu": "Perşembe", "Fri": "Cuma", "Sat": "Cumartesi", "Sun": "Pazar"
}

TR_DAYS_SHORT = {
    "Mon": "Pzt", "Tue": "Sal", "Wed": "Çar",
    "Thu": "Per", "Fri": "Cum", "Sat": "Cmt", "Sun": "Paz"
}

def _translate_short(date_str):
    for en, tr in TR_DAYS_SHORT.items():
        date_str = date_str.replace(en, tr)
    return date_str

def _load_font(size, bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()

def _create_vertical_gradient(width, height, top_rgb, mid_rgb, bot_rgb):
    img = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(img)
    half = height // 2
    for y in range(height):
        if y < half:
            t = y / max(1, half)
            r = int(top_rgb[0] + (mid_rgb[0] - top_rgb[0]) * t)
            g = int(top_rgb[1] + (mid_rgb[1] - top_rgb[1]) * t)
            b = int(top_rgb[2] + (mid_rgb[2] - top_rgb[2]) * t)
        else:
            t = (y - half) / max(1, height - half)
            r = int(mid_rgb[0] + (bot_rgb[0] - mid_rgb[0]) * t)
            g = int(mid_rgb[1] + (bot_rgb[1] - mid_rgb[1]) * t)
            b = int(mid_rgb[2] + (bot_rgb[2] - mid_rgb[2]) * t)
        draw.line([(0, y), (width, y)], fill=(r, g, b, 255))
    return img

def _draw_glass_panel(base_img, bbox, radius=24, fill_rgba=(255, 255, 255, 28), border_rgba=(255, 255, 255, 65), border_w=2):
    overlay = Image.new("RGBA", base_img.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    odraw.rounded_rectangle(bbox, radius=radius, fill=fill_rgba, outline=border_rgba, width=border_w)
    return Image.alpha_composite(base_img, overlay)

def _draw_weather_vector_icon(draw, cx, cy, size, cond_type, t_min=5):
    """
    Mobil uygulama kalitesinde vektörel güneş, bulut, yağmur, kar ve KKY ikonu çizer.
    """
    s = size / 48.0

    def draw_sun(sx, sy, sr):
        # Işınlar
        for ang in range(0, 360, 45):
            rad = math.radians(ang)
            x1 = sx + math.cos(rad) * (sr + 3 * s)
            y1 = sy + math.sin(rad) * (sr + 3 * s)
            x2 = sx + math.cos(rad) * (sr + 7 * s)
            y2 = sy + math.sin(rad) * (sr + 7 * s)
            draw.line([(x1, y1), (x2, y2)], fill=(255, 213, 79, 255), width=max(2, int(2.4 * s)))
        draw.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(255, 193, 7, 255))

    def draw_cloud(bx, by, scale=1.0, color=(240, 245, 255, 245)):
        c = scale * s
        draw.ellipse([bx - 14 * c, by - 6 * c, bx + 2 * c, by + 10 * c], fill=color)
        draw.ellipse([bx - 6 * c, by - 13 * c, bx + 12 * c, by + 6 * c], fill=color)
        draw.ellipse([bx + 4 * c, by - 7 * c, bx + 18 * c, by + 9 * c], fill=color)
        draw.rounded_rectangle([bx - 13 * c, by - 1 * c, bx + 17 * c, by + 10 * c], radius=int(5 * c), fill=color)

    if cond_type == "DRY":
        if t_min <= -2:
            # Ayaz / Açık soğuk gökyüzü: Güneş + hafif ince bulut
            draw_sun(cx - 4 * s, cy - 4 * s, 9 * s)
            draw_cloud(cx + 5 * s, cy + 5 * s, scale=0.72, color=(225, 240, 255, 230))
        else:
            draw_sun(cx, cy, 11 * s)

    elif cond_type == "RAIN":
        draw_cloud(cx - 1 * s, cy - 5 * s, scale=1.05, color=(225, 235, 248, 250))
        for dx in (-8, 0, 8):
            x0 = cx + dx * s
            y0 = cy + 9 * s
            draw.line([(x0, y0), (x0 - 3 * s, y0 + 8 * s)], fill=(79, 195, 247, 255), width=max(2, int(2.6 * s)))

    elif cond_type == "SNOW":
        draw_cloud(cx - 1 * s, cy - 6 * s, scale=1.05, color=(235, 242, 255, 250))
        for dx in (-8, 0, 8):
            sx = cx + dx * s
            sy = cy + 12 * s
            r_fl = 3.2 * s
            draw.line([(sx - r_fl, sy), (sx + r_fl, sy)], fill=(255, 255, 255, 255), width=max(1, int(1.8 * s)))
            draw.line([(sx, sy - r_fl), (sx, sy + r_fl)], fill=(255, 255, 255, 255), width=max(1, int(1.8 * s)))
            draw.line([(sx - r_fl * 0.7, sy - r_fl * 0.7), (sx + r_fl * 0.7, sy + r_fl * 0.7)], fill=(187, 222, 251, 255), width=max(1, int(1.5 * s)))

    else:  # MIX (Kar + Yağmur faz dönüşümü)
        draw_cloud(cx - 1 * s, cy - 6 * s, scale=1.05, color=(232, 225, 250, 250))
        # Sol tarafta kar tanesi
        sx, sy, r_fl = cx - 7 * s, cy + 12 * s, 3.2 * s
        draw.line([(sx - r_fl, sy), (sx + r_fl, sy)], fill=(255, 255, 255, 255), width=max(1, int(1.8 * s)))
        draw.line([(sx, sy - r_fl), (sx, sy + r_fl)], fill=(255, 255, 255, 255), width=max(1, int(1.8 * s)))
        # Sağ tarafta yağmur damlası
        rx, ry = cx + 6 * s, cy + 9 * s
        draw.line([(rx, ry), (rx - 3 * s, ry + 8 * s)], fill=(79, 195, 247, 255), width=max(2, int(2.6 * s)))

def _draw_temp_range_bar(draw, x0, y0, width, height, t_min, t_max, global_min, global_max):
    """
    Apple Weather tarzı renk geçişli sıcaklık aralığı çubuğu çizer.
    """
    # Arka plan rayı
    draw.rounded_rectangle([x0, y0, x0 + width, y0 + height], radius=height // 2, fill=(255, 255, 255, 42))

    span = max(1.0, float(global_max - global_min))
    start_ratio = max(0.0, min(1.0, (t_min - global_min) / span))
    end_ratio = max(start_ratio + 0.08, min(1.0, (t_max - global_min) / span))

    bx0 = int(x0 + start_ratio * width)
    bx1 = int(x0 + end_ratio * width)
    bar_w = max(height, bx1 - bx0)

    def temp_to_rgb(temp_val):
        if temp_val <= -4:
            return (66, 165, 245)     # Buz mavisi
        elif temp_val <= 1:
            return (77, 208, 225)     # Turkuaz
        elif temp_val <= 6:
            return (129, 199, 132)    # Ilıman yeşil
        elif temp_val <= 11:
            return (255, 213, 79)     # Sarı
        else:
            return (255, 138, 101)    # Turuncu

    c_start = temp_to_rgb(t_min)
    c_end = temp_to_rgb(t_max)

    for px in range(bar_w):
        ratio = px / max(1, bar_w - 1)
        r = int(c_start[0] + (c_end[0] - c_start[0]) * ratio)
        g = int(c_start[1] + (c_end[1] - c_start[1]) * ratio)
        b = int(c_start[2] + (c_end[2] - c_start[2]) * ratio)
        draw.line([(bx0 + px, y0), (bx0 + px, y0 + height)], fill=(r, g, b, 255))

def generate_mobile_weather_card(all_results, header_title, date_display, live_obs_map=None, output_path="mobile_weather_ui.png"):
    """
    Tüm bölge için gerçek mobil hava durumu uygulaması görünümünde
    yüksek çözünürlüklü PNG arayüzü oluşturur.
    """
    locations = list(all_results.keys())
    sample_days = [d["date"] for d in all_results[locations[0]]["daily"]]

    # Bölge genelindeki en düşük ve en yüksek sıcaklığı bul (sıcaklık çubuğu ölçeği için)
    all_mins = [d["t_min"] for loc in locations for d in all_results[loc]["daily"]]
    all_maxs = [d["t_max"] for loc in locations for d in all_results[loc]["daily"]]
    global_min = min(all_mins) if all_mins else -5
    global_max = max(all_maxs) if all_maxs else 10

    # Baskın hava durumuna göre atmosferik arka plan gradyanı seç
    types_today = [all_results[loc]["daily"][0].get("card_type", "DRY") for loc in locations]
    if "SNOW" in types_today:
        bg_top, bg_mid, bg_bot = (18, 32, 56), (34, 58, 94), (20, 35, 58)
    elif "MIX" in types_today or "RAIN" in types_today:
        bg_top, bg_mid, bg_bot = (22, 42, 68), (39, 68, 102), (24, 44, 70)
    else:
        bg_top, bg_mid, bg_bot = (21, 67, 122), (37, 99, 166), (25, 62, 112)

    W = 1280
    header_h = 225 if live_obs_map else 135
    card_h = 215
    card_gap = 18
    footer_h = 52
    H = header_h + len(locations) * (card_h + card_gap) + footer_h

    canvas = _create_vertical_gradient(W, H, bg_top, bg_mid, bg_bot)

    # Üst köşeye hafif atmosferik ışık halesi
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.ellipse([W - 420, -140, W + 120, 340], fill=(120, 190, 255, 32))
    glow = glow.filter(ImageFilter.GaussianBlur(45))
    canvas = Image.alpha_composite(canvas, glow)

    # Fontlar
    f_title = _load_font(32, bold=True)
    f_sub = _load_font(18, bold=False)
    f_hero_loc = _load_font(20, bold=True)
    f_hero_temp = _load_font(42, bold=True)
    f_hero_meta = _load_font(17, bold=False)
    f_loc_name = _load_font(25, bold=True)
    f_loc_meta = _load_font(16, bold=False)
    f_day_hdr = _load_font(18, bold=True)
    f_temp_val = _load_font(19, bold=True)
    f_phase = _load_font(15, bold=True)
    f_phase_sub = _load_font(14, bold=False)
    f_wind = _load_font(15, bold=False)

    draw = ImageDraw.Draw(canvas)

    # ÜST BAŞLIK
    draw.text((38, 28), f"AFYONKARAHİSAR BÖLGESEL HAVA DURUMU", font=f_title, fill=(255, 255, 255, 255))
    draw.text((40, 68), f"{date_display}  •  {header_title}  •  5 Model Konsensüsü (ECMWF • AIFS • ICON • ARPEGE • GFS)", font=f_sub, fill=(205, 225, 248, 235))

    # CANLI MGM HERO ŞERİDİ (Emirdağ & Bayat)
    curr_y = 106
    if live_obs_map:
        hero_cols = [k for k in ("Emirdağ", "Bayat") if k in live_obs_map]
        if hero_cols:
            col_w = (W - 76 - (len(hero_cols) - 1) * 20) // len(hero_cols)
            for idx, h_loc in enumerate(hero_cols):
                hx0 = 38 + idx * (col_w + 20)
                hx1 = hx0 + col_w
                canvas = _draw_glass_panel(
                    canvas, [hx0, curr_y, hx1, curr_y + 98],
                    radius=20, fill_rgba=(255, 255, 255, 34), border_rgba=(255, 255, 255, 85), border_w=2
                )
                draw = ImageDraw.Draw(canvas)
                obs = live_obs_map[h_loc]

                clock_txt = f"{obs['obs_clock']} MGM CANLI" if obs.get("obs_clock") else "MGM CANLI GÖZLEM"
                draw.text((hx0 + 20, curr_y + 14), f"● {h_loc.upper()}  ({clock_txt})", font=f_hero_loc, fill=(144, 238, 144, 255))

                act_t_str = f"{obs['temp']}°" if obs.get("temp") is not None else "--°"
                draw.text((hx0 + 20, curr_y + 42), act_t_str, font=f_hero_temp, fill=(255, 255, 255, 255))

                pred_t = obs.get("pred_temp")
                dt_str = ""
                if obs.get("temp") is not None and pred_t is not None:
                    diff_t = round(obs["temp"] - pred_t, 1)
                    s_t = "+" if diff_t > 0 else ""
                    dt_str = f"Tahmin: {pred_t}°C  (Sapma: {s_t}{diff_t}°C)"

                rain_txt = f"Bugünkü Yağış: {obs['precip']} mm (Tahmin: {obs.get('pred_precip', 0.0)} mm)"
                wind_txt = f"Rüzgar: {obs.get('wind_dir', '-')} {obs.get('wind_kmh', '-')} km/s  (Tahmin: {obs.get('pred_wind_dir', '-')} {obs.get('pred_wind', '-')} km/s)"

                draw.text((hx0 + 165, curr_y + 42), f"{dt_str}   •   {rain_txt}", font=f_hero_meta, fill=(235, 245, 255, 245))
                draw.text((hx0 + 165, curr_y + 68), wind_txt, font=f_hero_meta, fill=(200, 222, 245, 235))

            curr_y += 116

    # İSTASYON KARTLARI (5 İstasyon x 5 Gün)
    elev_map = {
        "Emirdağ": "980 m • İlçe Merkezi",
        "Bolvadin": "1015 m • Akarçay Ovası",
        "Bayat": "1060 m • Kuzey Geçidi",
        "Kemerkaya": "1150 m • Yamaç Hattı",
        "Avdan (Kemerkaya)": "1350 m • Yüksek Yayla"
    }

    left_panel_w = 245
    grid_x0 = 38 + left_panel_w + 14
    grid_w = W - 38 - grid_x0
    day_col_w = grid_w // len(sample_days)

    for loc in locations:
        res = all_results[loc]
        canvas = _draw_glass_panel(
            canvas, [38, curr_y, W - 38, curr_y + card_h],
            radius=24, fill_rgba=(255, 255, 255, 24), border_rgba=(255, 255, 255, 55), border_w=2
        )
        draw = ImageDraw.Draw(canvas)

        # Sol istasyon bilgi alanı
        disp_name = "AVDAN" if "Avdan" in loc else loc.upper()
        draw.text((58, curr_y + 22), disp_name, font=f_loc_name, fill=(255, 255, 255, 255))
        draw.text((58, curr_y + 56), elev_map.get(loc, ""), font=f_loc_meta, fill=(195, 218, 245, 235))

        # Uzlaşı rozeti
        badge_bbox = [58, curr_y + 92, 215, curr_y + 124]
        draw.rounded_rectangle(badge_bbox, radius=12, fill=(255, 255, 255, 36))
        draw.text((70, curr_y + 99), f"Model Uzlaşısı: %{res['consensus_pct']}", font=f_phase_sub, fill=(230, 245, 255, 255))

        # Bugünün özet ipucu
        today_d = res["daily"][0]
        dom_wind = f"Bugün Rüzgar: {today_d['wind_dir_short']} {today_d['max_wind']} km/s"
        draw.text((58, curr_y + 142), dom_wind, font=f_wind, fill=(210, 230, 250, 235))
        freeze_txt = f"0°C Sınırı: {today_d['min_freezing_m']} m"
        draw.text((58, curr_y + 168), freeze_txt, font=f_wind, fill=(180, 212, 245, 225))

        # Dikey ayırıcı çizgi
        draw.line([(grid_x0 - 8, curr_y + 18), (grid_x0 - 8, curr_y + card_h - 18)], fill=(255, 255, 255, 45), width=2)

        # 5 Gün Sütunları
        for c_idx, d in enumerate(res["daily"]):
            cx0 = grid_x0 + c_idx * day_col_w
            cx1 = cx0 + day_col_w - 8
            mid_x = (cx0 + cx1) // 2

            if c_idx > 0:
                draw.line([(cx0 - 4, curr_y + 22), (cx0 - 4, curr_y + card_h - 22)], fill=(255, 255, 255, 28), width=1)

            # Gün Başlığı
            day_lbl = _translate_short(d["date"])
            tw_day = draw.textlength(day_lbl, font=f_day_hdr)
            draw.text((mid_x - tw_day / 2, curr_y + 14), day_lbl, font=f_day_hdr, fill=(255, 255, 255, 255))

            # Vektörel Hava Durumu İkonu
            c_type = d.get("card_type", "DRY")
            _draw_weather_vector_icon(draw, mid_x, curr_y + 62, 42, c_type, t_min=d["t_min"])

            # Gece / Gündüz Sıcaklık + Apple Tarzı Renkli Bar
            tmin_s = f"{d['t_min']}°"
            tmax_s = f"{d['t_max']}°"
            draw.text((cx0 + 10, curr_y + 94), tmin_s, font=f_temp_val, fill=(165, 214, 255, 255))
            tmax_w = draw.textlength(tmax_s, font=f_temp_val)
            draw.text((cx1 - 10 - tmax_w, curr_y + 94), tmax_s, font=f_temp_val, fill=(255, 224, 130, 255))

            bar_x0 = cx0 + 52
            bar_w = max(36, (cx1 - 52) - bar_x0)
            _draw_temp_range_bar(draw, bar_x0, curr_y + 101, bar_w, 8, d["t_min"], d["t_max"], global_min, global_max)

            # Yağış / Faz Dönüşümü Metni
            c_lines = d.get("card_lines", ["Yağışsız"])
            if c_type == "DRY":
                dry_txt = f"Yağışsız • {d['wind_dir_short']} {d['max_wind']}km/s"
                tw_d = draw.textlength(dry_txt, font=f_phase_sub)
                draw.text((mid_x - tw_d / 2, curr_y + 136), dry_txt, font=f_phase_sub, fill=(195, 220, 240, 220))
            else:
                # 1. satır faz
                l1 = c_lines[0]
                tw1 = draw.textlength(l1, font=f_phase)
                col1 = (255, 245, 157, 255) if c_type == "MIX" else (144, 224, 239, 255)
                draw.text((mid_x - tw1 / 2, curr_y + 128), l1, font=f_phase, fill=col1)

                # 2. satır (varsa dönüşüm saati, yoksa rüzgar)
                if len(c_lines) >= 2:
                    l2 = "➔ " + c_lines[1]
                    tw2 = draw.textlength(l2, font=f_phase_sub)
                    draw.text((mid_x - tw2 / 2, curr_y + 150), l2, font=f_phase_sub, fill=(255, 255, 255, 245))
                else:
                    w_txt = f"Rüzgar: {d['wind_dir_short']} {d['max_wind']} km/s"
                    tww = draw.textlength(w_txt, font=f_phase_sub)
                    draw.text((mid_x - tww / 2, curr_y + 150), w_txt, font=f_phase_sub, fill=(200, 222, 245, 225))

                # 3. satır (varsa 3. faz, yoksa rüzgar)
                if len(c_lines) >= 3:
                    l3 = "➔ " + c_lines[2]
                    tw3 = draw.textlength(l3, font=f_phase_sub)
                    draw.text((mid_x - tw3 / 2, curr_y + 172), l3, font=f_phase_sub, fill=(179, 229, 252, 245))
                elif len(c_lines) == 2:
                    w_txt = f"{d['wind_dir_short']} {d['max_wind']} km/s"
                    tww = draw.textlength(w_txt, font=f_phase_sub)
                    draw.text((mid_x - tww / 2, curr_y + 172), w_txt, font=f_phase_sub, fill=(195, 218, 242, 215))

        curr_y += card_h + card_gap

    # ALT BİLGİ
    footer_txt = "AfyonHavaBot  •  MGM Canlı Gözlem & Yüksek Çözünürlüklü Çoklu Model Konsensüsü"
    fw = draw.textlength(footer_txt, font=f_phase_sub)
    draw.text(((W - fw) / 2, curr_y + 8), footer_txt, font=f_phase_sub, fill=(190, 215, 240, 195))

    rgb_out = canvas.convert("RGB")
    rgb_out.save(output_path, format="PNG", optimize=True)
    return output_path