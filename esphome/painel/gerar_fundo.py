#!/usr/bin/env python3
"""Gera o fundo do painel de parede (800x480): ondas de luz suaves sobre azul-noite.

Baixo contraste de proposito: o texto e os cartoes de vidro ficam legiveis por cima.
Uso: python gerar_fundo.py [saida.png] [semente]
"""
import sys

import numpy as np
from PIL import Image, ImageFilter

W, H = 800, 480
out = sys.argv[1] if len(sys.argv) > 1 else "fundo.png"
rng = np.random.default_rng(int(sys.argv[2]) if len(sys.argv) > 2 else 7)

yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
u, v = xx / W, yy / H

# base: azul-noite com um clarao frio no canto superior direito
topo, base = np.array([12, 16, 40], np.float32), np.array([4, 6, 16], np.float32)
img = topo + (base - topo) * v[..., None]
clarao = np.exp(-(((u - 0.92) / 0.55) ** 2 + ((v - 0.05) / 0.7) ** 2))
img += clarao[..., None] * np.array([18, 26, 60], np.float32)

# fitas de luz: cada uma e uma curva suave com brilho gaussiano em volta
fitas = [  # y0, amplitude, comprimento de onda, fase, largura, cor, intensidade
    (0.78, 0.10, 1.10, 0.4, 46, (88, 64, 220), 0.30),
    (0.70, 0.13, 0.85, 2.1, 30, (30, 160, 200), 0.22),
    (0.88, 0.07, 1.40, 4.0, 60, (60, 80, 230), 0.26),
    (0.58, 0.09, 1.00, 5.2, 22, (120, 90, 255), 0.14),
]
for y0, amp, lam, ph, larg, cor, forca in fitas:
    curva = (y0 + amp * np.sin(2 * np.pi * u / lam + ph) + 0.4 * amp * np.sin(2 * np.pi * u / (lam * 0.43) + ph * 1.7)) * H
    d = (yy - curva) / larg
    brilho = np.exp(-d * d)
    brilho *= 0.55 + 0.45 * np.sin(2 * np.pi * u * 0.9 + ph) ** 2   # a fita respira ao longo do comprimento
    img += brilho[..., None] * forca * np.array(cor, np.float32)

# vinheta para empurrar o olhar ao centro e escurecer as bordas
vig = 1 - 0.38 * (((u - 0.5) / 0.75) ** 2 + ((v - 0.5) / 0.85) ** 2)
img *= np.clip(vig, 0.45, 1)[..., None]

# ruido fino antes de reduzir a 16 bits: evita faixas visiveis nos degrades escuros
img += rng.normal(0, 1.1, img.shape).astype(np.float32)
im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6))
im.save(out, optimize=True)
print(f"ok: {out}  {W}x{H}")
