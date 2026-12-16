"""Esboco 2 do Note4C: o que muda devagar. Hero = tempo agora; faixa = leituras da casa; hora so como carimbo."""
import importlib.util
from PIL import Image, ImageDraw
spec = importlib.util.spec_from_file_location("e1", "esboco.py")
src = open("esboco.py", encoding="utf-8").read().split("A = tela(")[0]
ns = {}
exec(compile(src, "esboco.py", "exec"), ns)
bah, geo, txt, bateria, sol, nuvem, chuva = (ns[k] for k in ("bah", "geo", "txt", "bateria", "sol", "nuvem", "chuva"))
W, H, BR, PR, VM, AM = (ns[k] for k in ("W", "H", "BR", "PR", "VM", "AM"))


def tela(data, carimbo, pct, temp, cond, minmax, icone, salas):
    im = Image.new("RGB", (W, H), BR)
    d = ImageDraw.Draw(im); d.fontmode = "1"
    m = 16
    txt(d, (m, 13), data.upper(), bah(15, 600, 85), PR, spacing=2)
    txt(d, (178, 14), f"atualizado {carimbo}", bah(13, 500, 90), PR)
    cor = bateria(d, W - m - 32, 13, pct)
    txt(d, (W - m - 40, 11), f"{pct}%", bah(18, 700, 85), cor, "ra")
    d.rectangle([m, 36, W - m, 37], fill=PR)
    # hero: o tempo agora
    f = bah(150, 560, 75)
    txt(d, (m - 3, 28), f"{temp}", f)
    gx = m - 3 + d.textlength(f"{temp}", font=f) + 4
    d.ellipse([gx, 52, gx + 26, 78], outline=PR, width=6)
    # disco amarelo com o icone, a direita
    cx, cy, r = 312, 98, 52
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=AM, outline=PR, width=3)
    icone(d, cx, cy)
    txt(d, (m, 160), cond, geo(20, True), PR)
    txt(d, (W - m, 160), minmax, bah(18, 600, 85), PR, "ra")
    # faixa da casa
    y0 = 196
    d.rectangle([0, y0, W, y0 + 2], fill=PR)
    n = len(salas)
    cw = (W - 2 * m) / n
    for i, (nome, t, ppm) in enumerate(salas):
        x = m + i * cw
        if i:
            d.rectangle([x - 6, y0 + 14, x - 5, y0 + 70], fill=PR)
        txt(d, (x, y0 + 10), nome.upper(), bah(13, 600, 85), PR, spacing=1)
        txt(d, (x, y0 + 28), f"{t}°", bah(38, 600, 80), PR)
        alerta = ppm >= 1000
        c = VM if alerta else PR
        if alerta:
            d.rectangle([x, y0 + 72, x + cw - 14, y0 + 92], fill=VM)
            txt(d, (x + 5, y0 + 74), f"CO2 {ppm} ppm", bah(15, 700, 85), BR)
        else:
            txt(d, (x, y0 + 74), f"CO2 {ppm} ppm", bah(15, 600, 85), c)
    return im


ic_sol = lambda d, x, y: (sol(d, x - 12, y - 12, 12), nuvem(d, x + 7, y + 9, 1.05, BR))
ic_chuva = lambda d, x, y: chuva(d, x, y + 2)
A = tela("sáb 14 nov", "20:40", 87, 27, "parcialmente nublado", "mín 19°  máx 29°", ic_sol,
         [("Garagem", "24,8", 540), ("Ambiente 5", "25,5", 466), ("Escritório", "23,1", 612)])
B = tela("dom 15 nov", "06:30", 12, 21, "chuva fraca", "mín 18°  máx 23°", ic_chuva,
         [("Garagem", "22,0", 1180), ("Ambiente 5", "22,4", 760), ("Escritório", "21,6", 590)])
S, G = 2, 28
comp = Image.new("RGB", (W * S * 2 + G * 3, H * S + G * 2), (214, 212, 204))
for i, im in enumerate((A, B)):
    comp.paste(im.resize((W * S, H * S), Image.NEAREST), (G + i * (W * S + G), G))
comp.save("esboco2.png"); print("ok")
