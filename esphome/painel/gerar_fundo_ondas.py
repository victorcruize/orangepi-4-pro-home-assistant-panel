#!/usr/bin/env python3
"""Fundo de ondas de alta definicao para o painel de 7" (1024x600), no mesmo azul-noite do fundo atual.

Familia de curvas finas e nitidas (superficie de ondas vista de lado) sobre um brilho suave, desenhada em
2x e reduzida para ter bordas sem serrilhado. Baixo contraste: texto e cartoes de vidro continuam legiveis.
Uso: python gerar_fundo_ondas.py [saida.png] [semente]
"""
import sys

import numpy as np
from PIL import Image

W, H, S = 1024, 600, 2                      # tamanho final e superamostragem
out = sys.argv[1] if len(sys.argv) > 1 else "fundo_ondas.png"
rng = np.random.default_rng(int(sys.argv[2]) if len(sys.argv) > 2 else 11)

w, h = W * S, H * S
x = (np.arange(w, dtype=np.float32) / w)[None, :]          # 0..1 na horizontal
y = np.arange(h, dtype=np.float32)[:, None]
u = x
v = y / h

# base: o mesmo azul-noite do fundo atual, com clarao frio no canto superior direito
topo, base = np.array([12, 16, 40], np.float32), np.array([4, 6, 16], np.float32)
img = np.zeros((h, w, 3), np.float32) + (topo + (base - topo) * v[..., None])
img += np.exp(-(((u - 0.92) / 0.55) ** 2 + ((v - 0.05) / 0.7) ** 2))[..., None] * np.array([18, 26, 60], np.float32)

TEAL, AZUL, VIOLETA = np.array([30, 170, 210], np.float32), np.array([70, 90, 235], np.float32), np.array([130, 95, 255], np.float32)


def cor(t):
    """gradiente teal -> azul -> violeta ao longo de t (0..1)"""
    t = np.clip(t, 0, 1)
    return TEAL + (AZUL - TEAL) * min(t * 2, 1) + (VIOLETA - AZUL) * max(t * 2 - 1, 0)


def curva(i, n):
    """posicao vertical (em pixels) da i-esima linha em cada coluna: ondas que se abrem em leque"""
    t = i / (n - 1)
    base = 0.50 + 0.40 * t ** 1.15                               # linhas mais espacadas para baixo (perspectiva)
    amp = 0.030 + 0.085 * (1 - abs(2 * t - 1) ** 1.6)             # as do meio balancam mais
    f1 = 2 * np.pi * (u * 0.95 + 0.00) + 0.9 + 1.9 * t
    f2 = 2 * np.pi * (u * 2.10 + 0.10) + 3.1 - 2.6 * t
    f3 = 2 * np.pi * (u * 0.45) + 5.0 + 0.6 * t
    return (base + amp * np.sin(f1) + 0.45 * amp * np.sin(f2) + 0.9 * amp * np.sin(f3)) * h


# brilho largo por baixo das linhas (da profundidade as ondas)
for i0, forca, larg in ((0.18, 0.20, 70), (0.55, 0.16, 90), (0.85, 0.14, 120)):
    d = (y - curva(int(i0 * 59), 60)) / (larg * S)
    img += np.exp(-d * d)[..., None] * forca * cor(i0)

# as linhas: finas, com brilho que respira ao longo do comprimento
N = 60
for i in range(N):
    t = i / (N - 1)
    c = curva(i, N)
    larg = (0.85 + 0.9 * t) * S                                   # mais grossas na frente
    d = (y - c) / larg
    nucleo = np.exp(-d * d)
    halo = np.exp(-(d / 3.2) ** 2) * 0.22
    respira = 0.40 + 0.60 * np.sin(2 * np.pi * (u * 0.8 + t * 0.9) + 1.3 * t) ** 2
    forca = (0.10 + 0.26 * np.sin(np.pi * min(1, t * 1.15)) ** 1.4) * respira
    img += ((nucleo + halo) * forca)[..., None] * (cor(t) * (0.8 + 0.2 * np.sin(u * 4 + t * 6))[..., None])

# vinheta e ruido fino (evita faixas nos degrades escuros ao reduzir para 16 bits)
img *= np.clip(1 - 0.38 * (((u - 0.5) / 0.75) ** 2 + ((v - 0.5) / 0.85) ** 2), 0.45, 1)[..., None]
img = np.clip(img, 0, 255)
im = Image.fromarray(img.astype(np.uint8)).resize((W, H), Image.LANCZOS)
arr = np.asarray(im).astype(np.float32) + rng.normal(0, 0.9, (H, W, 3)).astype(np.float32)
Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(out, optimize=True)
print(f"ok: {out}  {W}x{H}")
