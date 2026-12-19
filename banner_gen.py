import io
import math
from PIL import Image, ImageDraw, ImageFont, ImageFilter


def _load_font(size: int, bold: bool = True):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def generate_giveaway_banner(prize_text: str, host_text: str) -> bytes:
    """Create 1280x720 dark wave giveaway banner with PM monogram badge."""
    W, H = 1280, 720
    img = Image.new("RGBA", (W, H), (7, 9, 14, 255))
    draw = ImageDraw.Draw(img)

    # Subtle glowing wave ribbons along bottom
    wave_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    wdraw = ImageDraw.Draw(wave_layer)
    colors = [
        (56, 189, 248, 70),   # light blue
        (52, 211, 153, 60),   # mint green
        (34, 211, 238, 55),   # soft cyan
    ]
    for idx, color in enumerate(colors):
        points = []
        base_y = 530 + idx * 38
        amp = 28 + idx * 8
        for x in range(0, W + 20, 20):
            y = base_y + math.sin((x / 220.0) + idx * 1.1) * amp
            points.append((x, y))
        points.extend([(W, H), (0, H)])
        wdraw.polygon(points, fill=color)
    wave_layer = wave_layer.filter(ImageFilter.GaussianBlur(14))
    img = Image.alpha_composite(img, wave_layer)
    draw = ImageDraw.Draw(img)

    # Top-left label + thin accent line
    label_font = _load_font(26, bold=True)
    prize_font = _load_font(96, bold=True)
    host_font = _load_font(34, bold=False)
    pm_font = _load_font(124, bold=True)
    badge_font = _load_font(22, bold=True)

    draw.text((82, 110), "PAIDSGAME GIVEAWAY", font=label_font, fill=(148, 235, 255, 235))
    draw.rectangle([82, 152, 340, 155], fill=(52, 211, 153, 220))

    # Left-center shortened prize
    short_prize = (prize_text or "100 TON").strip().upper()[:16]
    draw.text((80, 210), short_prize, font=prize_font, fill=(255, 255, 255, 255))

    # Host line below prize
    host_line = f"Hosted by {host_text.strip() or '@Paidsmarkets'}"
    draw.text((82, 340), host_line, font=host_font, fill=(203, 213, 225, 235))

    # Right side: PM monogram rounded-square container with crisp white/semi-transparent outline & glow
    card_x1, card_y1, card_x2, card_y2 = 850, 150, 1160, 460
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.rounded_rectangle(
        [card_x1 - 10, card_y1 - 10, card_x2 + 10, card_y2 + 10],
        radius=54,
        outline=(180, 240, 255, 130),
        width=18,
    )
    glow = glow.filter(ImageFilter.GaussianBlur(22))
    img = Image.alpha_composite(img, glow)
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle(
        [card_x1, card_y1, card_x2, card_y2],
        radius=48,
        fill=(14, 18, 26, 245),
        outline=(255, 255, 255, 215),
        width=4,
    )
    # Centered PM monogram
    bbox = draw.textbbox((0, 0), "PM", font=pm_font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = card_x1 + ((card_x2 - card_x1) - tw) // 2
    ty = card_y1 + ((card_y2 - card_y1) - th) // 2 - 12
    draw.text((tx, ty), "PM", font=pm_font, fill=(255, 255, 255, 255))

    # Subtle AI / Gemini sparkle badge bottom-right
    draw.rounded_rectangle([945, 625, 1215, 675], radius=25, fill=(20, 26, 36, 215), outline=(125, 211, 252, 160), width=2)
    draw.text((972, 637), "✦ AI Banner · PM", font=badge_font, fill=(186, 230, 253, 255))

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG")
    return out.getvalue()
