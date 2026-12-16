import os
from PIL import Image, ImageDraw

def create_app_icon(path, size=512):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 255))
    draw = ImageDraw.Draw(img)

    # Derin gece/gökyüzü laciverti gradyan arka plan
    top_rgb = (18, 58, 112)
    bot_rgb = (35, 116, 204)
    for y in range(size):
        ratio = y / float(size)
        r = int(top_rgb[0] + (bot_rgb[0] - top_rgb[0]) * ratio)
        g = int(top_rgb[1] + (bot_rgb[1] - top_rgb[1]) * ratio)
        b = int(top_rgb[2] + (bot_rgb[2] - top_rgb[2]) * ratio)
        draw.line([(0, y), (size, y)], fill=(r, g, b, 255))

    # Hafif atmosferik parlama halkası
    glow_r = int(size * 0.34)
    cx_sun, cy_sun = int(size * 0.62), int(size * 0.36)
    for step in range(30, 0, -1):
        rad = int(glow_r * (1 + step * 0.025))
        alpha = int(3 * (31 - step))
        overlay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        od.ellipse([cx_sun - rad, cy_sun - rad, cx_sun + rad, cy_sun + rad], fill=(255, 213, 79, min(alpha, 55)))
        img = Image.alpha_composite(img, overlay)

    draw = ImageDraw.Draw(img)

    # Altın sarısı güneş diski
    sun_r = int(size * 0.17)
    draw.ellipse(
        [cx_sun - sun_r, cy_sun - sun_r, cx_sun + sun_r, cy_sun + sun_r],
        fill=(255, 213, 79, 255)
    )

    # Yumuşak beyaz bulut katmanı
    cloud_overlay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cloud_overlay)
    c1 = (int(size * 0.36), int(size * 0.54), int(size * 0.16))
    c2 = (int(size * 0.52), int(size * 0.49), int(size * 0.19))
    c3 = (int(size * 0.66), int(size * 0.56), int(size * 0.14))
    for cx, cy, cr in (c1, c2, c3):
        cd.ellipse([cx - cr, cy - cr, cx + cr, cy + cr], fill=(248, 252, 255, 245))
    cd.rounded_rectangle(
        [int(size * 0.22), int(size * 0.52), int(size * 0.78), int(size * 0.70)],
        radius=int(size * 0.09),
        fill=(248, 252, 255, 245)
    )
    img = Image.alpha_composite(img, cloud_overlay)
    draw = ImageDraw.Draw(img)

    # Alt kısımda 3 adet buz mavisi yağış/kar damlası
    drop_color = (129, 212, 250, 255)
    for dx in (0.35, 0.50, 0.65):
        x0 = int(size * dx)
        y0 = int(size * 0.76)
        r_d = int(size * 0.026)
        draw.ellipse([x0 - r_d, y0 - r_d, x0 + r_d, y0 + r_d], fill=drop_color)

    # iOS ana ekran ikonu için şeffaflıksız RGB olarak kaydet
    final_rgb = img.convert("RGB")
    final_rgb.save(path, format="PNG", optimize=True)

if __name__ == "__main__":
    create_app_icon("docs/icon.png", size=180)
    create_app_icon("docs/icon-512.png", size=512)