#!/usr/bin/env python3
"""Renderizador da tela do Note4C (e-paper 4 cores, 400x300, 2 bpp).

O Pi desenha a tela com Pillow e serve o quadro pronto em GET /frame.bin?bat=<mV>.
O aparelho so baixa e mostra. Autenticacao por Bearer token; leituras vem do Home Assistant.
Configuracao privada (ambientes, entidades) em /opt/automacao/note4c/config.json - fora do repo.
"""
import hmac, json, math, os, sys, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image, ImageDraw, ImageFont

W, H = 400, 300
BR, PR, VM, AM = (236, 234, 226), (26, 26, 26), (176, 32, 28), (228, 188, 34)
CODIGO = {BR: 1, PR: 0, AM: 2, VM: 3}          # 0 preto, 1 branco, 2 amarelo, 3 vermelho
BASE = os.environ.get("NOTE4C_DIR", "/opt/automacao/note4c")
HA = "http://127.0.0.1:8123"
CO2_ALERTA = 1000

CONDICOES = {
    "sunny": "ensolarado", "clear-night": "céu limpo", "partlycloudy": "parcialmente nublado",
    "cloudy": "nublado", "rainy": "chuva", "pouring": "chuva forte", "lightning-rainy": "tempestade",
    "lightning": "tempestade", "fog": "neblina", "windy": "ventania", "windy-variant": "ventania",
    "snowy": "neve", "hail": "granizo", "exceptional": "tempo severo",
}
DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def fonte(peso, tam):
    return ImageFont.truetype(f"{BASE}/fonts/BarlowCondensed-{peso}.ttf", tam)


def serifa(tam):
    return ImageFont.truetype("/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf", tam)


def txt(d, xy, s, f, fill=PR, anchor="la", spacing=0):
    if not spacing:
        d.text(xy, s, font=f, fill=fill, anchor=anchor)
        return
    x, y = xy
    for ch in s:
        d.text((x, y), ch, font=f, fill=fill, anchor="la")
        x += d.textlength(ch, font=f) + spacing


def bateria(d, x, y, pct):
    cor = VM if pct < 20 else PR
    d.rectangle([x, y, x + 28, y + 14], outline=cor, width=2)
    d.rectangle([x + 29, y + 4, x + 31, y + 10], fill=cor)
    for i in range(max(1 if pct > 4 else 0, round(pct / 100 * 5))):
        d.rectangle([x + 4 + i * 5, y + 4, x + 7 + i * 5, y + 10], fill=cor)
    return cor


def sol(d, cx, cy, r):
    for k in range(12):
        a = k * math.pi / 6
        d.line([cx + math.cos(a) * (r + 5), cy + math.sin(a) * (r + 5),
                cx + math.cos(a) * (r + 13), cy + math.sin(a) * (r + 13)], fill=PR, width=3)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=BR, outline=PR, width=3)


def nuvem(d, cx, cy, s=1.0, fundo=AM):
    def c(x, y, r):
        d.ellipse([cx + (x - r) * s, cy + (y - r) * s, cx + (x + r) * s, cy + (y + r) * s],
                  fill=fundo, outline=PR, width=3)
    c(-14, 4, 11); c(2, -4, 15); c(18, 4, 11)
    d.rectangle([cx - 14 * s, cy, cx + 18 * s, cy + 15 * s], fill=fundo)
    d.line([cx - 24 * s, cy + 15 * s, cx + 29 * s, cy + 15 * s], fill=PR, width=3)


def chuva(d, cx, cy):
    nuvem(d, cx, cy - 6, 1.0, BR)
    for dx in (-14, 0, 14):
        d.line([cx + dx, cy + 14, cx + dx - 5, cy + 26], fill=VM, width=3)


def icone(d, cond, x, y):
    if cond in ("sunny", "clear-night"):
        sol(d, x, y, 17)
    elif cond == "partlycloudy":
        sol(d, x - 12, y - 12, 12)
        nuvem(d, x + 7, y + 9, 1.05, BR)
    elif cond in ("rainy", "pouring", "lightning-rainy", "lightning"):
        chuva(d, x, y + 2)
    else:
        nuvem(d, x, y, 1.3, BR)


def desenhar(dados):
    im = Image.new("RGB", (W, H), BR)
    d = ImageDraw.Draw(im)
    d.fontmode = "1"
    m = 16
    txt(d, (m, 12), dados["data"].upper(), fonte("SemiBold", 17), PR, spacing=2)
    txt(d, (190, 13), f"atualizado {dados['carimbo']}", fonte("Medium", 14))
    pct = dados["pct"]
    cor = bateria(d, W - m - 32, 13, pct)
    txt(d, (W - m - 40, 10), f"{pct}%", fonte("Bold", 19), cor, "ra")
    d.rectangle([m, 36, W - m, 37], fill=PR)
    # hero: temperatura agora
    temp = str(dados["temp"])
    f = fonte("SemiBold", 148)
    txt(d, (m - 3, 152), temp, f, anchor="ls")
    gx = m - 3 + d.textlength(temp, font=f) + 5
    d.ellipse([gx, 50, gx + 26, 76], outline=PR, width=6)
    cx, cy, r = 312, 98, 52
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=AM, outline=PR, width=3)
    icone(d, dados["cond"], cx, cy)
    txt(d, (m, 160), dados["cond_txt"], serifa(22), PR)
    txt(d, (W - m, 160), dados["minmax"], fonte("SemiBold", 20), PR, "ra")
    # faixa da casa
    y0, salas = 196, dados["salas"]
    yc = H - 26                                                      # faixa do CO2
    d.rectangle([0, y0, W, H], fill=AM)                              # toda a area da linha para baixo: amarelo
    d.rectangle([0, y0, W, y0 + 2], fill=PR)
    d.rectangle([0, yc, W, H], fill=PR)                              # faixa do CO2: preta, de lado a lado
    cw = (W - 2 * m) / max(1, len(salas))
    for i, s in enumerate(salas):
        x = m + i * cw
        if i:
            d.rectangle([x - 6, y0 + 14, x - 5, yc - 8], fill=PR)
        txt(d, (x, y0 + 8), s["nome"].upper(), fonte("SemiBold", 15), PR, spacing=1)
        txt(d, (x, y0 + 24), s["temp"], fonte("SemiBold", 46), PR)
        if s["co2"] is None:
            continue
        if s["co2"] >= CO2_ALERTA:
            d.rectangle([x - 6 if i else 0, yc, x + cw - 7 if i < len(salas) - 1 else W, H], fill=VM)
        txt(d, (x, yc + 2), f"CO2 {s['co2']} ppm", fonte("Bold", 18), BR)
    return im


def empacotar(im):
    """RGB -> 2 bpp, 4 pixels por byte, pixel mais a esquerda nos bits altos."""
    out = bytearray()
    px = im.load()
    for y in range(H):
        for x in range(0, W, 4):
            b = 0
            for k in range(4):
                b = (b << 2) | CODIGO[px[x + k, y]]
            out.append(b)
    return bytes(out)


def pct_bateria(mv):
    curva = [(3300, 0), (3600, 10), (3700, 30), (3800, 50), (3900, 70), (4000, 85), (4100, 95), (4200, 100)]
    if mv <= curva[0][0]:
        return 0
    for (a, pa), (b, pb) in zip(curva, curva[1:]):
        if mv <= b:
            return round(pa + (pb - pa) * (mv - a) / (b - a))
    return 100


def ha(path, token, corpo=None):
    req = urllib.request.Request(HA + path, data=corpo,
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=10))


def estado(token, entidade):
    try:
        return ha("/api/states/" + entidade, token)["state"]
    except Exception:
        return None


def numero(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def coletar(cfg, token, mv):
    agora = time.localtime()
    w = ha("/api/states/" + cfg["clima"], token)
    cond = w["state"]
    temp = numero(w["attributes"].get("temperature"))
    mn = mx = None
    try:
        r = ha("/api/services/weather/get_forecasts?return_response", token,
               json.dumps({"entity_id": cfg["clima"], "type": "daily"}).encode())
        hoje = r["service_response"][cfg["clima"]]["forecast"][0]
        mn, mx = hoje.get("templow"), hoje.get("temperature")
    except Exception:
        pass
    salas = []
    for s in cfg["salas"]:
        t = numero(estado(token, s["temperatura"]))
        c = numero(estado(token, s["co2"])) if s.get("co2") else None
        salas.append({"nome": s["nome"], "temp": "--" if t is None else f"{t:.1f}".replace(".", ",") + "°",
                      "co2": None if c is None else int(c)})
    return {
        "data": f"{DIAS[agora.tm_wday]} {agora.tm_mday} {MESES[agora.tm_mon - 1]}",
        "carimbo": time.strftime("%H:%M", agora), "pct": pct_bateria(mv),
        "temp": "--" if temp is None else round(temp), "cond": cond, "cond_txt": CONDICOES.get(cond, cond),
        "minmax": "" if mn is None else f"mín {round(mn)}°  máx {round(mx)}°", "salas": salas,
    }


def ler_env(caminho, chave):
    for linha in open(caminho):
        if linha.startswith(chave + "="):
            return linha.split("=", 1)[1].strip()
    raise SystemExit(f"{chave} ausente em {caminho}")


class Servidor(BaseHTTPRequestHandler):
    cfg = token_ha = token_cli = None
    trava = threading.Lock()

    def log_message(self, *a):
        pass

    def do_GET(self):
        caminho, _, query = self.path.partition("?")
        if caminho != "/frame.bin":
            return self.send_error(404)
        autor = self.headers.get("Authorization", "")
        if not hmac.compare_digest(autor, "Bearer " + self.token_cli):
            return self.send_error(401)
        mv = 4000
        for par in query.split("&"):
            if par.startswith("bat="):
                try:
                    mv = max(0, min(5000, int(par[4:])))
                except ValueError:
                    pass
        try:
            with self.trava:
                quadro = empacotar(desenhar(coletar(self.cfg, self.token_ha, mv)))
        except Exception as e:
            print("erro ao renderizar:", e, file=sys.stderr, flush=True)
            return self.send_error(503)
        print(f"quadro entregue a {self.client_address[0]} (bateria {mv} mV)", flush=True)
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(quadro)))
        self.end_headers()
        self.wfile.write(quadro)


def main():
    if "--png" in sys.argv:        # previa: render.py --png saida.png [mV]
        cfg = json.load(open(f"{BASE}/config.json"))
        tok = ler_env("/opt/automacao/.env", "HA_TOKEN")
        mv = int(sys.argv[3]) if len(sys.argv) > 3 else 4000
        desenhar(coletar(cfg, tok, mv)).save(sys.argv[2])
        return
    Servidor.cfg = json.load(open(f"{BASE}/config.json"))
    Servidor.token_ha = ler_env("/opt/automacao/.env", "HA_TOKEN")
    Servidor.token_cli = ler_env(f"{BASE}/server.env", "NOTE4C_TOKEN")
    ThreadingHTTPServer(("0.0.0.0", 8099), Servidor).serve_forever()


if __name__ == "__main__":
    main()
