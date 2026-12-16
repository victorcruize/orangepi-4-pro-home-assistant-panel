"""Air indicators (CO2, humidity, temperature) for the panel: drawn icon, traffic-light colour and a short reading.

Everything is pure Pillow so it renders the same on the TFT and in a local preview. Icons are drawn at 4x and
averaged down, so their edges stay smooth at 14-22 px.
"""
from PIL import Image, ImageDraw
from theme import font, GREEN, AMBER, RED, CYAN, ORANGE, TEXT, MUTED

SS = 4                                   # icon supersampling
F_VAL, F_UNIT, F_WORD, F_CHIP = font(22, True), font(12), font(12, True), font(12, True)
_icons = {}


def co2_state(ppm):
    """(colour, word): green up to 800 ppm, amber up to 1200, red above, when the room needs fresh air."""
    return (GREEN, "Bom") if ppm < 800 else (AMBER, "Atenção") if ppm < 1200 else (RED, "Ventile")


def hum_state(pct):
    """(colour, word) for relative humidity: 40-60 % is the comfortable band."""
    if pct < 30: return RED, "Muito seco"
    if pct < 40: return AMBER, "Seco"
    if pct <= 60: return GREEN, "Ideal"
    if pct <= 70: return AMBER, "Úmido"
    return RED, "Muito úmido"


def co2_text(ppm): return f"{ppm:.0f}" if ppm < 1000 else f"{ppm / 1000:.1f}k"


def _draw_icon(kind, s, color):
    S = s * SS
    im = Image.new("RGBA", (S, S), color + (0,))
    d = ImageDraw.Draw(im)
    p = lambda v: v * S
    w = max(2, round(S * (.12 if kind == 'air' else .09)))
    if kind == "drop":
        d.polygon([(p(.5), p(.06)), (p(.5 + .2425), p(.48)), (p(.5 - .2425), p(.48))], fill=color)
        d.ellipse([p(.22), p(.34), p(.78), p(.90)], fill=color)
        d.ellipse([p(.34), p(.58), p(.44), p(.70)], fill=(255, 255, 255, 120))          # highlight
    elif kind == "air":                                                                  # three wind lines with curls
        for y, x1, up in ((.34, .58, True), (.52, .84, True), (.70, .48, False)):
            r = .09
            cy = y - r if up else y + r
            d.line([(p(.10), p(y)), (p(x1), p(y))], fill=color, width=w)
            d.arc([p(x1 - r), p(cy - r), p(x1 + r), p(cy + r)], 270, 90, fill=color, width=w)
            d.ellipse([p(.10) - w / 2, p(y) - w / 2, p(.10) + w / 2, p(y) + w / 2], fill=color)
    elif kind == "therm":
        d.rounded_rectangle([p(.36), p(.06), p(.62), p(.72)], radius=p(.10), fill=color)
        d.ellipse([p(.24), p(.52), p(.74), p(1.0)], fill=color)
        d.rounded_rectangle([p(.45), p(.16), p(.53), p(.72)], radius=p(.03), fill=(0, 0, 0, 90))
        for y in (.18, .32, .46): d.line([(p(.70), p(y)), (p(.84), p(y))], fill=color, width=w)
    return im.resize((s, s), Image.LANCZOS)


def paste_icon(img, kind, cx, cy, s, color):
    key = (kind, s, color)
    if key not in _icons: _icons[key] = _draw_icon(kind, s, color)
    ic = _icons[key]
    img.paste(ic, (int(cx - s / 2), int(cy - s / 2)), ic)


def _veil(img, box, radius, color, alpha):
    """Translucent colour laid over whatever is already drawn in `box` (the tile, glass or flat)."""
    x0, y0, x1, y1 = (int(v) for v in box)
    w, h = x1 - x0 + 1, y1 - y0 + 1
    big = Image.new("L", (w * 3, h * 3), 0)
    ImageDraw.Draw(big).rounded_rectangle([0, 0, w * 3 - 1, h * 3 - 1], radius * 3, fill=alpha)
    img.paste(color, (x0, y0), big.resize((w, h), Image.LANCZOS))


def _text_c(d, box, text, f, fill):
    l, t, r, b = d.textbbox((0, 0), text, font=f)
    d.text(((box[0] + box[2] - (r - l)) / 2 - l, (box[1] + box[3] - (b - t)) / 2 - t), text, font=f, fill=fill)


def chips(img, d, x, y, w, items, h=26):
    """Row of compact indicators on a room tile: [icon value] each tinted by its state. items = (kind, text, colour)."""
    if not items: return
    gap = 4
    cw = (w - gap) // 2                      # always half a tile, so the chips line up from one room to the next
    for k, (kind, text, color) in enumerate(items):
        x0 = x + k * (cw + gap)
        _veil(img, (x0, y, x0 + cw, y + h), h // 2, color, 58)
        paste_icon(img, kind, x0 + 12, y + h / 2, 16, color)
        tw = d.textlength(text, font=F_CHIP)
        d.text((x0 + 22 + (cw - 22 - 4 - tw) / 2, y + h / 2 - 7), text, font=F_CHIP, fill=TEXT)


def bar(img, d, box, items, tile, radius=12):
    """Bottom bar of a room: one section per reading, icon in a tinted disc, value, unit and a one-word verdict.

    items = (kind, value, unit, word, colour)."""
    if not items: return
    gap = 6
    x0, y0, x1, y1 = box
    sw = (x1 - x0 - gap * (len(items) - 1)) / len(items)
    for k, (kind, value, unit, word, color) in enumerate(items):
        sx = x0 + k * (sw + gap)
        sec = (int(sx), y0, int(sx + sw), y1)
        calm = color == MUTED                       # temperature has no verdict: neutral, so only the air readings use the traffic light
        d.rounded_rectangle(sec, radius, fill=tile)
        _veil(img, sec, radius, color, 14 if calm else 34)
        cy = (y0 + y1) / 2
        _veil(img, (sx + 8, cy - 17, sx + 8 + 34, cy + 17), 17, color, 40 if calm else 70)
        paste_icon(img, kind, sx + 8 + 17, cy, 20, color)
        tx = sx + 50
        d.text((tx, y0 + 5), value, font=F_VAL, fill=TEXT)
        d.text((tx + d.textlength(value, font=F_VAL) + 4, y0 + 13), unit, font=F_UNIT, fill=MUTED)
        d.text((tx, y0 + 32), word, font=F_WORD, fill=color)
