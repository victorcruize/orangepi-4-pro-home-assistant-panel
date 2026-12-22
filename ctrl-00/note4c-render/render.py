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


def sol(d, cx, cy, r, raios=(5, 13)):
    for k in range(12):
        a = k * math.pi / 6
        d.line([cx + math.cos(a) * (r + raios[0]), cy + math.sin(a) * (r + raios[0]),
                cx + math.cos(a) * (r + raios[1]), cy + math.sin(a) * (r + raios[1])], fill=PR, width=3)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=BR, outline=PR, width=3)


def nuvem(d, cx, cy, s=1.0, fundo=BR):
    def c(x, y, r):
        d.ellipse([cx + (x - r) * s, cy + (y - r) * s, cx + (x + r) * s, cy + (y + r) * s],
                  fill=fundo, outline=PR, width=3)
    c(-14, 4, 11); c(2, -4, 15); c(18, 4, 11)
    d.rectangle([cx - 14 * s, cy, cx + 18 * s, cy + 15 * s], fill=fundo)
    d.line([cx - 24 * s, cy + 15 * s, cx + 29 * s, cy + 15 * s], fill=PR, width=3)


def lua_crescente(im, cx, cy, r, corte=(0.45, -0.35)):
    """Lua crescente: disco claro com um recorte na cor do fundo do circulo (as pontas ficam dentro do disco)."""
    t = Image.new("RGB", (4 * r, 4 * r), AM)
    td = ImageDraw.Draw(t)
    c = 2 * r
    td.ellipse([c - r, c - r, c + r, c + r], fill=BR, outline=PR, width=3)
    ox, oy = corte[0] * r, corte[1] * r
    td.ellipse([c - r + ox, c - r + oy, c + r + ox, c + r + oy], fill=AM, outline=PR, width=3)
    mascara = Image.new("L", t.size, 0)
    ImageDraw.Draw(mascara).ellipse([c - r - 2, c - r - 2, c + r + 2, c + r + 2], fill=255)
    im.paste(t, (cx - c, cy - c), mascara)


def estrela(d, x, y, r=4):
    d.line([x - r, y, x + r, y], fill=PR, width=2)
    d.line([x, y - r, x, y + r], fill=PR, width=2)


def gotas(d, cx, cy, n, comp):
    for i in range(n):
        dx = (i - (n - 1) / 2) * 12
        d.line([cx + dx + 2, cy, cx + dx - 3, cy + comp], fill=VM, width=3)


def raio(d, cx, cy):
    pts = [(2, -2), (-9, 14), (-2, 14), (-7, 28), (9, 8), (2, 8), (7, -2)]
    d.polygon([(cx + x, cy + y) for x, y in pts], fill=VM, outline=PR)


def floco(d, x, y, r=5):
    for a in (0, math.pi / 3, 2 * math.pi / 3):
        d.line([x - math.cos(a) * r, y - math.sin(a) * r, x + math.cos(a) * r, y + math.sin(a) * r], fill=PR, width=2)


def vento(d, cx, cy):
    for yy, x0, x1, rr in ((-13, -26, 10, 7), (0, -30, 22, 0), (13, -22, 6, 6)):
        d.line([cx + x0, cy + yy, cx + x1, cy + yy], fill=PR, width=3)
        if rr:
            d.arc([cx + x1 - 1, cy + yy - 2 * rr, cx + x1 + 2 * rr - 1, cy + yy], 180, 90, fill=PR, width=3)


class Escala:
    """Desenha como o ImageDraw, mas amplia as coordenadas em torno de (cx, cy): os icones nascem em escala 1 e crescem sem perder o traco."""

    def __init__(self, d, cx, cy, k):
        self.d, self.cx, self.cy, self.k = d, cx, cy, k

    def p(self, x, y):
        return (self.cx + (x - self.cx) * self.k, self.cy + (y - self.cy) * self.k)

    def pts(self, xy):
        xy = list(xy)
        if xy and not isinstance(xy[0], (tuple, list)):
            xy = list(zip(xy[0::2], xy[1::2]))
        return [self.p(*q) for q in xy]

    def line(self, xy, **kw):
        self.d.line(self.pts(xy), **kw)

    def polygon(self, xy, **kw):
        self.d.polygon(self.pts(xy), **kw)

    def ellipse(self, box, **kw):
        (a, b), (c, e) = self.pts([(box[0], box[1]), (box[2], box[3])])
        self.d.ellipse([a, b, c, e], **kw)

    def rectangle(self, box, **kw):
        (a, b), (c, e) = self.pts([(box[0], box[1]), (box[2], box[3])])
        self.d.rectangle([a, b, c, e], **kw)

    def arc(self, box, start, end, **kw):
        (a, b), (c, e) = self.pts([(box[0], box[1]), (box[2], box[3])])
        self.d.arc([a, b, c, e], start, end, **kw)


def icone(d, cond, x, y, noite=False, im=None, k=1.0):
    if k != 1.0:
        e = Escala(d, x, y, k)
        lua = im and (lambda i, lx, ly, r, *a: lua_crescente(i, round(x + (lx - x) * k), round(y + (ly - y) * k), round(r * k), *a))
        return _icone(e, cond, x, y, noite, im, lua)
    return _icone(d, cond, x, y, noite, im, lua_crescente)


def _icone(d, cond, x, y, noite, im, lua_crescente):
    """Icone do tempo dentro do circulo (raio 42): cabe tudo em +-30 px do centro. Dia e noite para todas as condicoes."""
    if cond in ("sunny", "clear-night"):
        if noite or cond == "clear-night":
            lua_crescente(im, x - 2, y + 1, 20)
            estrela(d, x + 22, y - 18); estrela(d, x + 12, y + 20, 3); estrela(d, x - 24, y - 20, 3)
        else:
            sol(d, x, y, 17)
    elif cond == "partlycloudy":
        if noite:
            lua_crescente(im, x - 12, y - 11, 13)
        else:
            sol(d, x - 12, y - 12, 10, (4, 9))
        nuvem(d, x + 4, y + 7, 0.95)
    elif cond in ("fog",):
        for yy, x0, x1 in ((-20, -22, 20), (-7, -28, 26), (6, -22, 24), (19, -26, 16)):
            d.line([x + x0, y + yy, x + x1, y + yy], fill=PR, width=4)
    elif cond in ("windy", "windy-variant"):
        vento(d, x, y)
    elif cond == "exceptional":
        d.polygon([(x, y - 26), (x + 27, y + 20), (x - 27, y + 20)], fill=BR, outline=PR)
        d.line([x, y - 10, x, y + 6], fill=PR, width=4)
        d.ellipse([x - 3, y + 10, x + 3, y + 16], fill=PR)
    else:
        # nuvem com precipitacao; a noite uma lua pequena espia atras
        if noite and im is not None:
            lua_crescente(im, x - 18, y - 21, 10)
        topo = cond in ("rainy", "pouring", "lightning", "lightning-rainy", "snowy", "snowy-rainy", "hail")
        cy = y - 9 if topo else y + 1
        if cond == "cloudy":
            nuvem(d, x - 11, y - 6, 0.8)
        nuvem(d, x + (6 if cond == "cloudy" else 0), cy + (6 if cond == "cloudy" else 0), 1.05 if cond == "cloudy" else 1.0)
        if cond == "rainy":
            gotas(d, x, y + 12, 3, 12)
        elif cond == "pouring":
            gotas(d, x, y + 12, 5, 16)
        elif cond == "lightning":
            raio(d, x + 1, y + 3)
        elif cond == "lightning-rainy":
            raio(d, x - 4, y + 3)
            gotas(d, x + 16, y + 12, 2, 12)
        elif cond == "snowy":
            for dx in (-14, 0, 14):
                floco(d, x + dx, y + 20)
        elif cond == "snowy-rainy":
            gotas(d, x - 10, y + 12, 2, 12)
            floco(d, x + 12, y + 20)
        elif cond == "hail":
            for dx, dy in ((-12, 20), (0, 25), (12, 20)):
                d.ellipse([x + dx - 4, y + dy - 4, x + dx + 4, y + dy + 4], fill=BR, outline=PR, width=2)


def selo_lua(d, cx, cy, r, ilum, crescendo):
    """Fase da lua: disco escuro com a parte iluminada em amarelo (hemisferio sul: crescente ilumina a esquerda)."""
    k = max(0.0, min(1.0, ilum / 100))
    for dy in range(-r, r + 1):
        w = math.sqrt(max(0, r * r - dy * dy))
        lim = w * (2 * k - 1)
        for dx in range(-int(w), int(w) + 1):
            aceso = (dx <= lim) if crescendo else (dx >= -lim)
            d.point((cx + dx, cy + dy), fill=BR if aceso else PR)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=PR, width=3)


def icone_mare(d, cx, cy, subindo):
    """Icone de mare: duas ondas e uma seta (para cima = enchendo, para baixo = vazando)."""
    for yy in (cy + 6, cy + 17):
        pts = [(cx - 20 + i, yy + 4 * math.sin(i / 40 * 4 * math.pi)) for i in range(0, 41)]
        d.line(pts, fill=PR, width=3)
    ay = cy - 14
    d.line([cx, ay - 12, cx, ay + 12], fill=PR, width=4)
    if subindo:
        d.polygon([(cx - 10, ay - 4), (cx + 10, ay - 4), (cx, ay - 17)], fill=PR)
    else:
        d.polygon([(cx - 10, ay + 4), (cx + 10, ay + 4), (cx, ay + 17)], fill=PR)


NOMES_LUA = {"nova": "nova", "crescente_inicial": "crescente", "quarto_crescente": "quarto", "crescente_final": "gibosa",
             "cheia": "cheia", "minguante_inicial": "gibosa", "quarto_minguante": "quarto", "minguante_final": "minguante"}


def extremos(serie, agora):
    """Proximas mares alta e baixa (HH:MM) a partir da serie horaria publicada pelo Pi."""
    ep, al = serie.get("epoch") or [], serie.get("sea_level_height_msl") or []
    alta = baixa = None
    for i in range(1, len(ep) - 1):
        if ep[i] <= agora or None in (al[i - 1], al[i], al[i + 1]):
            continue
        hh = time.strftime("%H:%M", time.localtime(ep[i]))
        if alta is None and al[i] >= al[i - 1] and al[i] > al[i + 1]:
            alta = hh
        elif baixa is None and al[i] <= al[i - 1] and al[i] < al[i + 1]:
            baixa = hh
    return alta, baixa


def desenhar(dados):
    im = Image.new("RGB", (W, H), BR)
    d = ImageDraw.Draw(im)
    d.fontmode = "1"
    m = 16
    txt(d, (m, 12), dados["data"].upper(), fonte("SemiBold", 17), PR, spacing=2)
    txt(d, (W // 2, 14), f"atual. {dados['carimbo']}", fonte("Medium", 15), PR, "ma")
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
    cx, cy, r = 341, 96, 47
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=AM, outline=PR, width=3)
    icone(d, dados["cond"], cx, cy, dados.get("noite", False), im, 1.15)
    ix, tx = 196, 224                       # coluna dos icones (centro) e coluna dos textos (borda esquerda)
    if dados.get("lua"):
        fase, ilum, cresc = dados["lua"]
        selo_lua(d, ix, 64, 15, ilum, cresc)
        txt(d, (tx, 55), f"{round(ilum)}%", fonte("SemiBold", 26), PR, "lm")
        txt(d, (tx, 77), NOMES_LUA.get(fase, ""), fonte("Medium", 17), PR, "lm")
    if dados.get("mare"):
        alt, subindo, alta, baixa = dados["mare"]
        icone_mare(Escala(d, ix, 124, 0.8), ix, 124, subindo)
        for yy, cima, hh in ((114, True, alta), (135, False, baixa)):
            pts = [(tx, yy + 5), (tx + 11, yy + 5), (tx + 5.5, yy - 5)] if cima else [(tx, yy - 5), (tx + 11, yy - 5), (tx + 5.5, yy + 5)]
            d.polygon(pts, fill=PR)
            txt(d, (tx + 17, yy), hh or "--:--", fonte("SemiBold", 19), PR, "lm")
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


def coletar_vivo(cfg, token, mv):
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
    noite = estado(token, "sun.sun") == "below_horizon"
    fase, ilum, alt, prox = (estado(token, e) for e in ("sensor.lua_fase", "sensor.lua_iluminacao", "sensor.mare_altura", "sensor.mare_proxima"))
    lua = mare = None
    if fase and numero(ilum) is not None:
        lua = (fase, numero(ilum), fase.startswith(("crescente", "quarto_crescente")))
    if numero(alt) is not None and prox and prox.startswith(("cheia", "vazante")):
        try:
            serie = ha("/api/states/sensor.mare_serie", token)["attributes"]
        except Exception:
            serie = {}
        alta, baixa = extremos(serie, time.time())
        mare = (numero(alt), prox.startswith("cheia"), alta, baixa)
    return {
        "noite": noite, "lua": lua, "mare": mare,
        "data": f"{DIAS[agora.tm_wday]} {agora.tm_mday} {MESES[agora.tm_mon - 1]}",
        "carimbo": time.strftime("%H:%M", agora), "pct": pct_bateria(mv),
        "temp": "--" if temp is None else round(temp), "cond": cond, "cond_txt": CONDICOES.get(cond, cond),
        "minmax": "" if mn is None else f"mín {round(mn)}°  máx {round(mx)}°", "salas": salas,
    }


ULTIMO = f"{BASE}/ultimo.json"


def coletar(cfg, token, mv):
    """Dados atuais; sem dados do HA (ou sem temperatura externa) mantem o ultimo quadro bom e o horario dele."""
    agora = time.localtime()
    try:
        dados = coletar_vivo(cfg, token, mv)
    except Exception as e:
        print("sem dados do HA:", e, file=sys.stderr, flush=True)
        dados = None
    antigo = None
    try:
        antigo = json.load(open(ULTIMO))
    except Exception:
        pass
    if dados is None or dados["temp"] == "--":
        if antigo is None:
            raise RuntimeError("sem dados e sem quadro anterior")
        antigo["pct"] = pct_bateria(mv)
        antigo["data"] = f"{DIAS[agora.tm_wday]} {agora.tm_mday} {MESES[agora.tm_mon - 1]}"
        return antigo                                   # carimbo continua sendo o da ultima leitura boa
    if antigo:                                          # sala sem leitura agora: mostra a ultima
        velhas = {x["nome"]: x for x in antigo.get("salas", [])}
        for x in dados["salas"]:
            v = velhas.get(x["nome"])
            if v and x["temp"] == "--":
                x["temp"], x["co2"] = v["temp"], v["co2"]
        for k in ("lua", "mare"):
            if not dados.get(k) and antigo.get(k):
                dados[k] = antigo[k]
    try:
        json.dump(dados, open(ULTIMO, "w"))
    except Exception:
        pass
    return dados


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
        if caminho == "/ola":       # a placa confirma que este e o Pi antes de mandar o token
            nonce = query[2:] if query.startswith("n=") else ""
            if len(nonce) != 32 or any(c not in "0123456789abcdef" for c in nonce):
                return self.send_error(400)
            prova = hmac.new(self.token_cli.encode(), ("ola:" + nonce).encode(), "sha256").hexdigest().encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(prova)))
            self.end_headers()
            return self.wfile.write(prova)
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
