"""Esboco da tela do Zectrix Note4C (e-paper 4,2", 400x300, 4 cores BWRY).
Desenha com as 4 cores reais do painel e SEM suavizacao (fontmode "1"), como a tela vai mostrar.
Fontes do esboco sao do Windows; no firmware entram equivalentes abertas."""
import math
from PIL import Image, ImageDraw, ImageFont

W, H = 400, 300
BR = (236, 234, 226)     # papel
PR = (26, 26, 26)        # preto
VM = (176, 32, 28)       # vermelho
AM = (228, 188, 34)      # amarelo
FD = "C:/Windows/Fonts/"


def bah(size, wght=600, wdth=75):
    f = ImageFont.truetype(FD + "bahnschrift.ttf", size)
    try:
        f.set_variation_by_axes([wght, wdth])
    except Exception:
        pass
    return f


def geo(size, italic=False):
    return ImageFont.truetype(FD + ("georgiai.ttf" if italic else "georgia.ttf"), size)


def txt(d, xy, s, f, fill=PR, anchor="la", spacing=0):
    if not spacing:
        d.text(xy, s, font=f, fill=fill, anchor=anchor); return
    x, y = xy
    for ch in s:
        d.text((x, y), ch, font=f, fill=fill, anchor="la"); x += d.textlength(ch, font=f) + spacing


def bateria(d, x, y, pct):
    """icone 30x14 com pontas retas e segmentos; vermelho abaixo de 20%."""
    cor = VM if pct < 20 else PR
    d.rectangle([x, y, x + 28, y + 14], outline=cor, width=2)
    d.rectangle([x + 29, y + 4, x + 31, y + 10], fill=cor)
    seg = max(1 if pct > 4 else 0, round(pct / 100 * 5))
    for i in range(seg):
        d.rectangle([x + 4 + i * 5, y + 4, x + 7 + i * 5, y + 10], fill=cor)
    return cor


def sol(d, cx, cy, r):
    for k in range(12):
        a = k * math.pi / 6
        d.line([cx + math.cos(a) * (r + 5), cy + math.sin(a) * (r + 5), cx + math.cos(a) * (r + 13), cy + math.sin(a) * (r + 13)], fill=PR, width=3)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=BR, outline=PR, width=3)


def nuvem(d, cx, cy, s=1.0, fundo=AM):
    def c(x, y, r): d.ellipse([cx + (x - r) * s, cy + (y - r) * s, cx + (x + r) * s, cy + (y + r) * s], fill=fundo, outline=PR, width=3)
    c(-14, 4, 11); c(2, -4, 15); c(18, 4, 11)
    d.rectangle([cx - 14 * s, cy + 0, cx + 18 * s, cy + 15 * s], fill=fundo)
    d.line([cx - 24 * s, cy + 15 * s, cx + 29 * s, cy + 15 * s], fill=PR, width=3)


def chuva(d, cx, cy):
    nuvem(d, cx, cy - 6, 1.0, BR)
    for dx in (-14, 0, 14):
        d.line([cx + dx, cy + 14, cx + dx - 5, cy + 26], fill=VM, width=3)


def tela(hora, data, pct, temp, cond, minmax, umid, icone):
    im = Image.new("RGB", (W, H), BR)
    d = ImageDraw.Draw(im); d.fontmode = "1"
    m = 16
    # cabecalho: data a esquerda, bateria a direita
    txt(d, (m, 13), data.upper(), bah(15, 600, 85), PR, spacing=2)
    cor = bateria(d, W - m - 32, 13, pct)
    txt(d, (W - m - 40, 11), f"{pct}%", bah(18, 700, 85), cor, "ra")
    d.rectangle([m, 36, W - m, 37], fill=PR)
    # hora: o elemento da tela. O tamanho se ajusta para a hora ocupar toda a largura util.
    hh, mm = hora.split(":")
    area = W - 2 * m
    tam = 150
    for t in range(240, 100, -2):                       # maior tamanho cuja altura dos algarismos cabe acima da faixa
        box = d.textbbox((0, 0), "0", font=bah(t, 560, 75), anchor="la")
        if box[3] - box[1] <= 142:
            tam = t
            break
    for wd in range(100, 74, -1):                       # largura do desenho: o mais aberto que ainda cabe
        f = bah(tam, 560, wd)
        gap = round(tam * 0.17)
        total = d.textlength(hh, font=f) + gap + d.textlength(mm, font=f)
        if total <= area + 2:
            break
    box = d.textbbox((0, 0), "0", font=f, anchor="la")
    topo, base = box[1], box[3]
    y_txt = 44 - topo                      # o topo dos algarismos encosta 7 px abaixo do filete
    x = m + (area - total) / 2
    txt(d, (x, y_txt), hh, f)
    x += d.textlength(hh, font=f)
    alt = base - topo
    cx = x + gap / 2
    q = max(7, round(tam * 0.05))
    for fr in (0.30, 0.70):
        yy = 44 + alt * fr
        d.rectangle([cx - q, yy - q, cx + q, yy + q], fill=VM)
    txt(d, (x + gap, y_txt), mm, f)
    # faixa do tempo: bloco amarelo de sangria total
    y0 = 196
    d.rectangle([0, y0, W, H], fill=AM)
    d.rectangle([0, y0, W, y0 + 2], fill=PR)
    icone(d, 56, y0 + 52)
    txt(d, (104, y0 + 6), f"{temp}", bah(74, 620, 80), PR)
    gx = 104 + d.textlength(f"{temp}", font=bah(74, 620, 80)) + 2
    d.ellipse([gx, y0 + 15, gx + 14, y0 + 29], outline=PR, width=4)
    txt(d, (W - m, y0 + 18), cond, geo(17, True), PR, "ra")
    txt(d, (W - m, y0 + 46), minmax, bah(17, 600, 85), PR, "ra")
    txt(d, (W - m, y0 + 68), f"umidade {umid}%", bah(17, 500, 85), PR, "ra")
    return im


A = tela("20:41", "sáb 14 nov", 87, 27, "parcialmente nublado", "mín 19°  máx 29°", 61,
         lambda d, x, y: (sol(d, x - 12, y - 12, 14), nuvem(d, x + 6, y + 8, 1.0, BR)))
B = tela("06:05", "dom 15 nov", 12, 21, "chuva fraca", "mín 18°  máx 23°", 88, lambda d, x, y: chuva(d, x, y))
A.save("esboco-A.png"); B.save("esboco-B.png")
S = 2
G = 28
comp = Image.new("RGB", (W * S * 2 + G * 3, H * S + G * 2), (214, 212, 204))
for i, im in enumerate((A, B)):
    comp.paste(im.resize((W * S, H * S), Image.NEAREST), (G + i * (W * S + G), G))
comp.save("esboco.png")
print("ok", comp.size)
