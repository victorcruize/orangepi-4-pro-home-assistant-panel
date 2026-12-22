#!/usr/bin/env python3
"""Gera o firmware ESPHome de um painel de parede (Waveshare ESP32-S3-Touch-LCD 800x480) a partir de uma lista de salas.

Uso:
  python gerar_painel.py --salas salas.json --out ../painel-1.yaml --nome painel-1 --amigavel "Painel Sala 1" \
      --tela ESP32-S3-TOUCH-LCD-4.3 --chave painel_1_api_key --clima weather.forecast_home

O arquivo de salas segue o formato abaixo (todos os campos, menos "nome", sao opcionais):
  {"nome": "Sala 1",
   "luz1": "switch.x", "luz2": "switch.y",                       # interruptores (qualquer entidade que ligue e desligue)
   "leds": [{"entidade": "light.x", "nome": "BARRA"}, ...],       # luzes com cor e intensidade (ate 2 por sala)
   "ar": "climate.x",                                             # ar-condicionado completo (modo, ventilacao, aletas)
   "ar_toggle": "input_boolean.x", "ar_setpoint": "input_number.x",   # ou: ar simples (liga/desliga e temperatura)
   "tv": "media_player.x", "temperatura": "sensor.x"}

O arquivo gerado e autonomo: nao precisa de pacotes. Os textos da tela ficam em portugues.
"""
import argparse
import io
import json
import sys

ap = argparse.ArgumentParser()
ap.add_argument("--salas", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--nome", required=True)
ap.add_argument("--amigavel", required=True)
ap.add_argument("--tela", default="ESP32-S3-TOUCH-LCD-4.3")
ap.add_argument("--chave", required=True, help="nome do segredo com a chave da API (secrets.yaml)")
ap.add_argument("--clima", default="weather.forecast_home")
ap.add_argument("--bpp", type=int, default=4, choices=(1, 2, 4, 8), help="niveis de suavizacao das fontes (8 = mais nitido em telas grandes)")
ap.add_argument("--densidade", type=float, default=1.0, help="escala dos textos e icones (0,85 para telas de 7 pol., que tem menos pixels por centimetro)")
ap.add_argument("--hub", action="store_true", help="paginas do Hub (Pi): saude do Pi e comandos de manutencao")
ap.add_argument("--controladores", default="", help='ex.: "esp_01=Garagem:bipe,esp_02=Estúdio" (nome no HA = ambiente[:bipe])')
ap.add_argument("--placa", default="s3", choices=("s3", "p4"), help="p4 = Guition JC1060P470 1024x600 (layout_p4.py)")
ap.add_argument("--diagnostico", action="store_true", help="p4: alterna as telas sozinho e registra a taxa de quadros no log")
ap.add_argument("--fundo", default="fundo_p4.png", help="p4: imagem de fundo (1024x600) em fundos/ no servidor")
ap.add_argument("--buffer", default="100%", help="p4: tamanho do buffer de desenho do LVGL (parcial, ex. 13%%, cabe no cache L2)")
ap.add_argument("--turbo", action="store_true", help="p4: codigo e dados na PSRAM, CPU a 400 MHz e cache L2 maior")
ap.add_argument("--bateria", type=int, default=0, help="GPIO do ADC que le a bateria de litio por um divisor (Waveshare 7pol: 6 = conector Sensor AD); 0 = sem bateria")
ap.add_argument("--bateria-divisor", type=float, default=3.0, help="relacao do divisor de tensao (200k+100k = 3)")
ap.add_argument("--fluido", action="store_true", help="p4: entrada em cascata, toque com transicao e cartoes de vidro (fluido.h)")
ap.add_argument("--som", action="store_true", help="p4, com --fluido: clique nos botoes pelo alto-falante da placa")
ap.add_argument("--marca", default="HUB", help="texto da tela de abertura (nome da marca/instalacao)")
ap.add_argument("--sem-abertura", action="store_true", help="nao toca a animacao de abertura ao ligar")
args = ap.parse_args()
if args.placa == "p4":
    import layout_p4
    args.densidade, args.tela = 1.25, "JC1060P470"
CTRLS = []
for it in filter(None, (c.strip() for c in args.controladores.split(","))):
    ident, _, resto = it.partition("=")
    nome_c, *caps = resto.split(":")
    CTRLS.append((ident.strip(), nome_c.strip() or ident.strip(), set(caps)))
if len(CTRLS) > 4:
    sys.exit("a lista de controladores comporta ate 4")
PADROES_AR = ["Samsung", "Elgin", "Midea", "Gree", "LG", "Daikin", "Fujitsu", "Consul", "Coolix"]
XS = ""                          # scripts extras (hub e controladores)

SALAS = json.load(io.open(args.salas, encoding="utf-8"))
if not 1 <= len(SALAS) <= 8:
    sys.exit("a tela de ambientes comporta de 1 a 8 salas")


def T(s, **kw):
    for k, v in kw.items():
        s = s.replace("@" + k + "@", str(v))
    return s


# ---- icones (Material Design Icons; codigos conferidos no arquivo de estilos da propria fonte)
IC = dict(luz="F0335", led="F1051", ar="F001B", tv="F0502", cfg="F0493", wifi="F05A9", home="F02DC", voltar="F004D",
          temp="F050F", brilho="F00DF", reiniciar="F0709", chip="F061A", power="F0425", grade="F11D9", buscar="F0450",
          olho="F0208", ok="F012C", mais="F0415", menos="F0374", seta="F0142", sol="F0599", noite="F0594",
          parcial="F0595", parcial_noite="F0F31", nublado="F0590", chuva="F0597", pancada="F0596", raio="F0593", raiochuva="F067E",
          neblina="F0591", neve="F0598", vento="F059D", granizo="F0592", sono="F04B2", umid="F058E", servidor="F048B", antena="F0003", volume="F057E",
          cima="F0143", baixo="F0140", esq="F0141", mudo="F0581", menu="F035C", volmenos="F075E", volmais="F075D",
          mare="F078D", lua_nova="F0F64", lua_c1="F0F67", lua_q1="F0F61", lua_g1="F0F68", lua_cheia="F0F62", lua_g2="F0F66", lua_q2="F0F63", lua_c2="F0F65")

if args.bateria:
    IC.update(bat0="F008E", bat1="F007A", bat2="F007B", bat3="F007C", bat4="F007D", bat5="F007E", bat6="F007F", bat7="F0080", bat8="F0081",
              bat9="F0082", bat10="F0079", bat_alerta="F0083", bat_c0="F089F", bat_c1="F089C", bat_c2="F0086", bat_c3="F0087",
              bat_c4="F0088", bat_c5="F089D", bat_c6="F0089", bat_c7="F089E", bat_c8="F008A", bat_c9="F008B", bat_c10="F0085")


def tv_cmd(r, key):
    if key == "KEY_POWER":
        # TV desligada de vez nao ouve o remote: liga por media_player.turn_on (HA envia WoL + KEY_POWER); ligada, KEY_POWER desliga
        k = SALAS.index(r) + 1
        return (f'if: {{ condition: {{ lambda: "return id(r{k}_tvs).state;" }}, '
                f'then: [homeassistant.action: {{ action: remote.send_command, data: {{ entity_id: "{r["tv_remote"]}", command: KEY_POWER }} }}], '
                f'else: [homeassistant.action: {{ action: media_player.turn_on, data: {{ entity_id: "{r["tv"]}" }} }}] }}')
    return f'homeassistant.action: {{ action: remote.send_command, data: {{ entity_id: "{r["tv_remote"]}", command: {key} }} }}'


def g(n):
    return "\\U000" + IC[n]


MUTED_ICON = "0x7A859F"
# Semaforo do ar (mesmos limites da tela do Pi): CO2 verde ate 800 ppm, ambar ate 1200, vermelho acima;
# umidade ideal entre 40 e 60 %.
COR_CO2 = "x < 800 ? 0x40D680 : x < 1200 ? 0xFFB020 : 0xFF5454"
COR_UMID = "x < 30 ? 0xFF5454 : x < 40 ? 0xFFB020 : x <= 60 ? 0x40D680 : x <= 70 ? 0xFFB020 : 0xFF5454"
PAL_CO2 = 'x < 800 ? "Bom" : x < 1200 ? "Atenção" : "Ventile"'
PAL_UMID = 'x < 30 ? "Muito seco" : x < 40 ? "Seco" : x <= 60 ? "Ideal" : x <= 70 ? "Úmido" : "Muito úmido"'
AR_MEDIDAS = {"u": ("umidade", "umid", COR_UMID, PAL_UMID, "", '"%.0f%%"'),
              "c": ("co2", "vento", COR_CO2, PAL_CO2, "ppm", '"%.0f"')}
AMBAR, AMBAR2 = "0xFFB020", "0xFFD27A"
CIANO, CIANO2 = "0x40C4FF", "0xA3E4FF"
VERDE, VERDE2 = "0x40D680", "0xA0F0C0"
VIOLETA, VIOLETA2 = "0xA78BFA", "0xD0C2FF"
MODES = [("auto", "AUTO", "heat_cool"), ("cool", "FRIO", "cool"), ("heat", "CALOR", "heat"), ("dry", "SECO", "dry"), ("fan", "VENTIL.", "fan_only")]
FANS = [("auto", "AUTO", "auto"), ("low", "BAIXA", "low"), ("med", "MÉDIA", "medium"), ("high", "ALTA", "high")]
SWING = [("off", "PARADA", "off"), ("vert", "VERTICAL", "vertical")]

GLASS = "bg_color: 0xFFFFFF, bg_opa: 12%, border_width: 1, border_color: 0xFFFFFF, border_opa: 24%, radius: 24, shadow_width: 0"
# as telas sao transparentes: o fundo (degrade que acompanha a hora do dia) fica numa camada atras de todas
PAGE = "bg_opa: TRANSP"

BS, TS, SN = [], [], []          # sensores do Home Assistant
CLOCKS = []                      # ids das etiquetas de hora (atualizadas juntas)
FRAGS = []                       # trechos do bloco "pages"
GLOBALS = []


def emit(s):
    FRAGS.append(s)


def kids_yaml(kids):
    return "[" + ", ".join(kids) + "]" if kids else "[]"


def gbtn(i, x, y, w, h, kids, on=None, checkable=False, acc=AMBAR, acc2=AMBAR2, extra="", align=None):
    """Botao de vidro. Quando ligado (checked) fica na cor de destaque."""
    pos = f"align: {align}, x: {x}, y: {y}" if align else f"x: {x}, y: {y}"
    ident = f"id: {i}, " if i else ""
    chk = ", checkable: true" if checkable else ""
    chd = f", checked: {{ bg_color: {acc}, bg_opa: COVER, border_color: {acc2}, text_color: 0x0B0D12 }}" if checkable else ""
    onc = f", on_click: [{on}]" if on else ""
    return (f"        - button:\n            {{ {ident}{pos}, width: {w}, height: {h}{chk}{chd}{extra},\n"
            f"              widgets: {kids_yaml(kids)}{onc} }}\n")


def lab(text, font="f_texto", al="CENTER", x=0, y=0, color=None, ident=None, w=None, extra=""):
    parts = [f"align: {al}"]
    if ident:
        parts.insert(0, f"id: {ident}")
    if x:
        parts.append(f"x: {x}")
    if y:
        parts.append(f"y: {y}")
    if w:
        parts.append(f"width: {w}")
    parts += [f'text: "{text}"', f"text_font: {font}"]
    if color:
        parts.append(f"text_color: {color}")
    if extra:
        parts.append(extra)
    return "label: { " + ", ".join(parts) + " }"


def free_label(text, x, y, font="f_texto", color="0xA6B0C6", ident=None, w=None, extra=""):
    parts = []
    if ident:
        parts.append(f"id: {ident}")
    parts += [f"x: {x}", f"y: {y}"]
    if w:
        parts.append(f"width: {w}")
    parts += [f'text: "{text}"', f"text_font: {font}", f"text_color: {color}"]
    if extra:
        parts.append(extra)
    return "        - label: { " + ", ".join(parts) + " }\n"


def page(pid, extra=""):
    estilo = "".join(f"      {kv}\n" for kv in PAGE.split(", "))
    emit(f"    - id: {pid}\n      scrollable: false\n{estilo}{extra}      widgets:\n")


def header(pid, titulo, back, right=None, ident=None):
    emit(gbtn(None, 20, 14, 64, 56, [lab(g("voltar"), "ic_p")], f"lvgl.page.show: {back}"))
    emit(free_label(titulo, 100, 22, "f_titulo", "0xF2F5FF", ident))
    ck = "hc_" + pid
    CLOCKS.append(ck)
    emit(free_label("--:--", 0, 24, "f_texto", "0xA6B0C6", ck, extra="align: TOP_RIGHT").replace("x: 0, y: 24", "x: -28, y: 24"))
    if right:
        emit(right)


# ======================================================================== sensores por sala
def lig_expr(n, ids):
    return " || ".join(f"id({i}).state" for i in ids) or "false"


for n, r in enumerate(SALAS, 1):
    r["n"] = n
    luzes, leds = [], r.get("leds", [])[:2]
    for k in (1, 2):
        e = r.get(f"luz{k}")
        if e:
            i = f"r{n}_luz{k}"
            luzes.append(i)
            BS.append(T("""  - platform: homeassistant
    id: @i@
    entity_id: "@e@"
    on_state:
      - lvgl.widget.update: { id: r@n@_c_luz@k@, state: { checked: !lambda return x; } }
""", i=i, e=e, n=n, k=k))
    for k, led in enumerate(leds, 1):
        i = f"r{n}_led{k}"
        luzes.append(i)
        BS.append(T("""  - platform: homeassistant
    id: @i@
    entity_id: "@e@"
    on_state:
      - lvgl.widget.update: { id: r@n@_c_led, state: { checked: !lambda 'return @expr@;' } }
""", i=i, e=led["entidade"], n=n, expr=" || ".join(f"id(r{n}_led{j}).state" for j in range(1, len(leds) + 1))))
    r["_luzes"] = luzes
    ar, art = r.get("ar"), r.get("ar_toggle")
    tem_ar = bool(ar or art)
    r["_tem_ar"] = tem_ar
    # icone de luz da tela de ambientes: segue qualquer luz da sala
    for i in luzes:
        pass
    if luzes:
        acao_luz = T("      - lvgl.widget.update: { id: t@n@_ic_luz, text_color: !lambda 'return (@e@) ? lv_color_hex(0xFFB020) : lv_color_hex(0x7A859F);' }\n",
                     n=n, e=lig_expr(n, luzes))
        for blk in range(len(BS)):
            pass
        r["_acao_luz"] = acao_luz
    if ar:
        TS.append(T("""  - platform: homeassistant
    id: r@n@_ar
    entity_id: "@e@"
    on_value:
      - lvgl.widget.update: { id: r@n@_c_ar, state: { checked: !lambda 'return x != "off" && x != "unavailable" && x != "unknown";' } }
      - lvgl.widget.update: { id: r@n@_pw, state: { checked: !lambda 'return x != "off" && x != "unavailable" && x != "unknown";' } }
      - lvgl.widget.update: { id: t@n@_ic_ar, text_color: !lambda 'return (x != "off" && x != "unavailable" && x != "unknown") ? lv_color_hex(0x40C4FF) : lv_color_hex(0x7A859F);' }
@modos@""", n=n, e=ar, modos="\n".join(
            f"      - lvgl.widget.update: {{ id: r{n}_m_{k}, state: {{ checked: !lambda 'return x == \"{v}\";' }} }}" for k, _, v in MODES) + "\n"))
        TS.append(T("""  - platform: homeassistant
    id: r@n@_fan
    entity_id: "@e@"
    attribute: fan_mode
    on_value:
@l@""", n=n, e=ar, l="\n".join(
            f"      - lvgl.widget.update: {{ id: r{n}_f_{k}, state: {{ checked: !lambda 'return x == \"{v}\";' }} }}" for k, _, v in FANS) + "\n"))
        TS.append(T("""  - platform: homeassistant
    id: r@n@_swing
    entity_id: "@e@"
    attribute: swing_mode
    on_value:
@l@""", n=n, e=ar, l="\n".join(
            f"      - lvgl.widget.update: {{ id: r{n}_s_{k}, state: {{ checked: !lambda 'return x == \"{v}\";' }} }}" for k, _, v in SWING) + "\n"))
        SN.append(T("""  - platform: homeassistant
    id: r@n@_sp
    entity_id: "@e@"
    attribute: temperature
    on_value:
      - lvgl.label.update: { id: r@n@_lbl_sp, text: !lambda 'return str_sprintf("%.0f°", x);' }
      - lvgl.label.update: { id: r@n@_lbl_sp2, text: !lambda 'return str_sprintf("%.0f°", x);' }
""", n=n, e=ar))
    elif art:
        BS.append(T("""  - platform: homeassistant
    id: r@n@_art
    entity_id: "@e@"
    on_state:
      - lvgl.widget.update: { id: r@n@_c_ar, state: { checked: !lambda return x; } }
      - lvgl.widget.update: { id: t@n@_ic_ar, text_color: !lambda 'return x ? lv_color_hex(0x40C4FF) : lv_color_hex(0x7A859F);' }
""", n=n, e=art))
        SN.append(T("""  - platform: homeassistant
    id: r@n@_sp
    entity_id: "@e@"
    on_value:
      - lvgl.label.update: { id: r@n@_lbl_sp, text: !lambda 'return str_sprintf("%.0f°", x);' }
""", n=n, e=r.get("ar_setpoint", "input_number.indefinido")))
    if r.get("tv") and r.get("tv_remote"):
        BS.append(T("""  - platform: homeassistant
    id: r@n@_tvs
    entity_id: "@e@"
""", n=n, e=r["tv"]))
    if r.get("tv") and not r.get("tv_remote"):
        BS.append(T("""  - platform: homeassistant
    id: r@n@_tv
    entity_id: "@e@"
    on_state:
      - lvgl.widget.update: { id: r@n@_c_tv, state: { checked: !lambda return x; } }
""", n=n, e=r["tv"]))
    if r.get("temperatura"):
        SN.append(T("""  - platform: homeassistant
    id: r@n@_t
    entity_id: "@e@"
    on_value:
@info@      - lvgl.label.update: { id: t@n@_temp, text: !lambda 'return str_sprintf("%.1f°", x);' }
      - lvgl.label.update: { id: r@n@_hdr_temp, text: !lambda 'return str_sprintf("%.1f°", x);' }
@barra@""", n=n, e=r["temperatura"],
           info=("" if any(r.get(m[0]) for m in AR_MEDIDAS.values()) else
                 "      - lvgl.label.update: { id: r%d_lbl_temp, text: !lambda 'return str_sprintf(\"%%.1f°\", x);' }\n" % n),
           barra=("      - lvgl.label.update: { id: r%d_bv_t, text: !lambda 'return str_sprintf(\"%%.1f°\", x);' }\n" % n)
           if any(r.get(m[0]) for m in AR_MEDIDAS.values()) else ""))
    for k, (chave, icone, cor, pal, unid, fmt) in AR_MEDIDAS.items():
        if not r.get(chave):
            continue
        txt_chip = "str_sprintf(%s, x)" % fmt if k == "u" else "x < 1000 ? str_sprintf(\"%.0f\", x) : str_sprintf(\"%.1fk\", x / 1000.0)"
        SN.append(T("""  - platform: homeassistant
    id: r@n@_@k@
    entity_id: "@e@"
    on_value:
      - lvgl.label.update: { id: t@n@_ch_@k@_v, text: !lambda 'return @txt@;' }
      - lvgl.widget.update: { id: t@n@_ch_@k@, bg_color: !lambda 'return lv_color_hex(@cor@);' }
      - lvgl.widget.update: { id: t@n@_ch_@k@_i, text_color: !lambda 'return lv_color_hex(@cor@);' }
      - lvgl.label.update: { id: r@n@_bv_@k@, text: !lambda 'return str_sprintf("@bvf@", x);' }
      - lvgl.label.update: { id: r@n@_bw_@k@, text: !lambda 'return str_sprintf("@pre@%s", @pal@);' }
      - lvgl.widget.update: { id: r@n@_bs_@k@, bg_color: !lambda 'return lv_color_hex(@cor@);' }
      - lvgl.widget.update: { id: r@n@_bd_@k@, bg_color: !lambda 'return lv_color_hex(@cor@);' }
      - lvgl.widget.update: { id: r@n@_bi_@k@, text_color: !lambda 'return lv_color_hex(@cor@);' }
      - lvgl.widget.update: { id: r@n@_bw_@k@, text_color: !lambda 'return lv_color_hex(@cor@);' }
""", n=n, k=k, e=r[chave], cor=cor, pal=pal, pre=(unid + "  ·  ") if unid else "", bvf=("%.0f%%" if k == "u" else "%.0f"), txt=txt_chip))
    for k, led in enumerate(leds, 1):
        SN.append(T("""  - platform: homeassistant
    id: r@n@_br@k@
    entity_id: "@e@"
    attribute: brightness
    on_value:
      - if:
          condition: { lambda: 'return id(alvo_@n@) == "@e@";' }
          then:
            - lvgl.slider.update: { id: r@n@_sl, value: !lambda 'return x * 100 / 255;' }
            - lvgl.label.update: { id: r@n@_lbl_br, text: !lambda 'return str_sprintf("%.0f%%", x * 100 / 255);' }
""", n=n, k=k, e=led["entidade"]))
    if leds:
        GLOBALS.append(f"  - {{ id: alvo_{n}, type: std::string, initial_value: '\"{leds[0]['entidade']}\"' }}")
        GLOBALS.append(f"  - {{ id: roda_{n}, type: bool, initial_value: 'false' }}")

# o icone de luz da tela de ambientes acompanha as luzes da sala: injeta a atualizacao em cada sensor de luz
for n, r in enumerate(SALAS, 1):
    if not r["_luzes"]:
        continue
    extra = r["_acao_luz"]
    for idx, blk in enumerate(BS):
        if any(f"id: {i}\n" in blk for i in r["_luzes"]):
            BS[idx] = blk + extra

# ======================================================================== telas
# ---- inicio
ABERTURA = not args.sem_abertura
if ABERTURA:
    zz = lambda v: round(v * args.densidade)
    # abertura: o logo entra suavemente sobre o fundo, o nome aparece e uma linha de progresso enche; depois a tela inicial surge
    page("abertura")
    emit("        - button:\n            { x: 0, y: 0, width: 100%, height: 100%, bg_opa: TRANSP, border_width: 0, shadow_width: 0,\n"
         "              on_click: [script.stop: abertura_anim, lvgl.page.show: { id: inicio, animation: FADE_IN, time: 400ms }] }\n")
    emit(f"        - image: {{ id: ab_logo, src: img_abertura, align: CENTER, x: 0, y: {-zz(52)}, opa: 0%, clickable: false }}\n")
    emit("        - " + lab(args.marca, "f_titulo", "CENTER", 0, zz(92), "0xF2F5FF", "ab_nome", None, "text_opa: 0%") + "\n")
    emit("        - " + lab("automação local", "f_pequeno", "CENTER", 0, zz(130), "0xA6B0C6", "ab_sub", None, "text_opa: 0%") + "\n")
    emit(f"        - obj:\n            {{ align: CENTER, x: 0, y: {zz(176)}, width: {zz(220)}, height: {max(3, zz(4))}, radius: {max(2, zz(2))}, bg_color: 0xFFFFFF, bg_opa: 16%,\n"
         f"              border_width: 0, pad_all: 0, clickable: false, scrollable: false,\n"
         f"              widgets: [obj: {{ id: ab_barra, align: LEFT_MID, width: 0, height: {max(3, zz(4))}, radius: {max(2, zz(2))}, bg_color: 0xFFB020, bg_opa: COVER, border_width: 0, clickable: false }}] }}\n")
    XS += f"""  - id: abertura_anim
    mode: single
    then:
      - delay: 300ms
      - repeat:
          count: 8
          then:
            - lvgl.widget.update: {{ id: ab_logo, opa: !lambda 'return (iteration + 1) / 8.0f;' }}
            - delay: 45ms
      - repeat:
          count: 6
          then:
            - lvgl.widget.update: {{ id: ab_nome, text_opa: !lambda 'return (iteration + 1) / 6.0f;' }}
            - lvgl.widget.update: {{ id: ab_sub, text_opa: !lambda 'return (iteration + 1) / 6.0f * 0.8f;' }}
            - delay: 45ms
      - repeat:
          count: 24
          then:
            - lvgl.widget.update: {{ id: ab_barra, width: !lambda 'return (iteration + 1) * {zz(220)} / 24;' }}
            - delay: 60ms
      - delay: 250ms
      - lvgl.page.show: {{ id: inicio, animation: FADE_IN, time: 600ms }}
"""
page("inicio")
# grade unica: margem de 32 px nos quatro lados; linha de cima 32..272, linha de baixo 304..448.
# Coluna da esquerda distribui saudacao, relogio e data em intervalos iguais ao longo dos 240 px de altura.
emit(free_label("Boa noite", 36, 32, "f_titulo", AMBAR, "lbl_saudacao"))
emit(free_label("--:--", 30, 59, "f_relogio", "0xF2F5FF", "lbl_relogio"))
emit(free_label("", 36, 240, "f_titulo", "0xA6B0C6", "lbl_data", w=470))
emit(f"        - obj:\n            {{ x: 472, y: 32, width: 296, height: 240, {GLASS}, scrollable: false, pad_all: 20,\n"
     f"              widgets: [{lab(g('nublado'), 'ic_g', 'TOP_LEFT', -6, -8, '0xFFD27A', 'lbl_clima_ic')},\n"
     f"                        {lab('--', 'f_numero', 'TOP_RIGHT', 0, 0, '0xF2F5FF', 'lbl_clima_temp')},\n"
     f"                        {lab('', 'f_pequeno', 'TOP_LEFT', 0, 92, '0xA6B0C6', 'lbl_clima', 256, 'long_mode: DOT')},\n"
     f"                        {lab(g('umid'), 'ic_p', 'BOTTOM_LEFT', 0, -40, CIANO2)},\n"
     f"                        {lab('--', 'f_texto', 'BOTTOM_LEFT', 44, -42, '0xF2F5FF', 'lbl_clima_umid')},\n"
     f"                        {lab(g('vento'), 'ic_p', 'BOTTOM_LEFT', 0, 0, CIANO2)},\n"
     f"                        {lab('--', 'f_texto', 'BOTTOM_LEFT', 44, -2, '0xF2F5FF', 'lbl_clima_vento')},\n"
     f"                        {lab(g('lua_cheia'), 'ic_p', 'BOTTOM_LEFT', 150, -40, CIANO2, 'lbl_clima_lua_i')},\n"
     f"                        {lab('--', 'f_texto', 'BOTTOM_LEFT', 194, -42, '0xF2F5FF', 'lbl_clima_lua')},\n"
     f"                        {lab(g('mare'), 'ic_p', 'BOTTOM_LEFT', 150, 0, CIANO2)},\n"
     f"                        {lab('--', 'f_texto', 'BOTTOM_LEFT', 194, -2, '0xF2F5FF', 'lbl_clima_mare')}] }}\n")
emit(gbtn("bt_ini_amb", 32, 304, 736, 144,
          [lab(g("grade"), "ic_g", "LEFT_MID", 16, 0), lab("AMBIENTES", "f_rotulo", "CENTER", 0, 0)],
          "lvgl.page.show: ambientes", extra=", pad_all: 10"))

# ---- ambientes
page("ambientes")
header("ambientes", "Ambientes", "inicio")
for n, r in enumerate(SALAS, 1):
    c, rw = (n - 1) % 4, (n - 1) // 4
    x, y = 15 + c * 195, 86 + rw * 196
    ar_chaves = [k for k, m in AR_MEDIDAS.items() if r.get(m[0])]
    kids = [lab(r["nome"], "f_texto", "TOP_LEFT", 0, 0, None, f"t{n}_nome", 150, "long_mode: DOT"),
            lab("--" if r.get("temperatura") else "", "f_titulo", "LEFT_MID", 0, -14 if ar_chaves else 6, None, f"t{n}_temp")]
    for j, k in enumerate(ar_chaves):
        kids.append(f"obj: {{ id: t{n}_ch_{k}, align: BOTTOM_LEFT, x: {j * 82}, y: -44, width: 76, height: 30, radius: 15, "
                    f"bg_color: {MUTED_ICON}, bg_opa: 34%, border_width: 0, pad_all: 0, scrollable: false, clickable: false, "
                    f"widgets: [{lab(g(AR_MEDIDAS[k][1]), 'ic_s', 'LEFT_MID', 10, 0, MUTED_ICON, f't{n}_ch_{k}_i')}, "
                    f"{lab('--', 'f_pequeno', 'RIGHT_MID', -10, 0, '0xF2F5FF', f't{n}_ch_{k}_v')}] }}")
    kids.append(lab(g("luz"), "ic_p", "BOTTOM_LEFT", 0, 0, MUTED_ICON, f"t{n}_ic_luz"))
    if r["_tem_ar"]:
        kids.append(lab(g("ar"), "ic_p", "BOTTOM_LEFT", 46, 0, MUTED_ICON, f"t{n}_ic_ar"))
    emit(gbtn(f"t{n}", x, y, 185, 184, kids, f"lvgl.page.show: sala{n}"))
# Ajustes mora aqui: ocupa o proximo espaco livre da grade (ou um botao no cabecalho se as 8 vagas estiverem cheias)
if len(SALAS) < 8:
    c, rw = len(SALAS) % 4, len(SALAS) // 4
    emit(gbtn("bt_amb_aj", 15 + c * 195, 86 + rw * 196, 185, 184,
              [lab(g("cfg"), "ic_g", "TOP_LEFT"), lab("Ajustes", "f_texto", "BOTTOM_LEFT")],
              "lvgl.page.show: ajustes"))
else:
    emit(gbtn("bt_amb_aj", 560, 14, 64, 56, [lab(g("cfg"), "ic_p")], "lvgl.page.show: ajustes"))

# ---- cada sala
for n, r in enumerate(SALAS, 1):
    leds = r.get("leds", [])[:2]
    ar, art = r.get("ar"), r.get("ar_toggle")
    cells = []   # (tipo, ...)
    for k in (1, 2):
        if r.get(f"luz{k}"):
            cells.append(("luz", k))
    if leds:
        cells.append(("led",))
    if ar or art:
        cells.append(("ar",))
    if r.get("tv"):
        cells.append(("tv",))
    ar_chaves = [k for k, m in AR_MEDIDAS.items() if r.get(m[0])]
    if r.get("temperatura") and not ar_chaves:
        cells.append(("info",))              # com sensores de ar, a temperatura vai para a barra inferior
    nc = len(cells)
    alt = 292 if ar_chaves else 384           # altura util dos cartoes: a barra inferior ocupa 390..468
    meia = (alt - 10) // 2
    if nc <= 3:
        w, h = (770 if nc == 1 else 380 if nc == 2 else 250), alt
        pos = [(15 + i * (w + 10), 84) for i in range(nc)]
    else:
        w, h = (380, meia) if nc == 4 else (250, meia)
        cols = 2 if nc == 4 else 3
        pos = [(15 + (i % cols) * (w + 10), 84 + (i // cols) * (meia + 10)) for i in range(nc)]
    big = h > 250
    icf, nmf = ("ic_g", "f_titulo") if big else ("ic_m", "f_rotulo")
    right = None
    if r.get("temperatura"):
        right = free_label("--", 0, 24, "f_texto", "0xFFD27A", f"r{n}_hdr_temp", extra="align: TOP_RIGHT").replace("x: 0, y: 24", "x: -130, y: 24")
    page(f"sala{n}")
    header(f"sala{n}", r["nome"], "ambientes", right, f"hn_sala{n}")
    for (tipo, *rest), (x, y) in zip(cells, pos):
        if tipo == "luz":
            k = rest[0]
            e = r[f"luz{k}"]
            emit(gbtn(f"r{n}_c_luz{k}", x, y, w, h, [lab(g("luz"), icf, "TOP_LEFT"), lab(f"LUZ {k}" if r.get("luz2") else "LUZ", nmf, "BOTTOM_LEFT")],
                      f'homeassistant.action: {{ action: homeassistant.toggle, data: {{ entity_id: "{e}" }} }}', True))
        elif tipo == "led":
            emit(gbtn(f"r{n}_c_led", x, y, w, h, [lab(g("led"), icf, "TOP_LEFT"), lab("LED", nmf, "BOTTOM_LEFT"), lab(g("seta"), "ic_p", "BOTTOM_RIGHT")],
                      f"lvgl.page.show: leds{n}", True, VIOLETA, VIOLETA2))
        elif tipo == "tv":
            if r.get("tv_remote"):
                # sem depender do estado da TV: botao liga/desliga + volume no cartao, toque abre o controle completo
                bw, bh = (96, 76) if big else (68, 52)
                vm = (f"button: {{ align: BOTTOM_LEFT, width: {bw}, height: {bh}, bg_color: 0x000000, bg_opa: 30%, border_width: 0, "
                      f"widgets: [{lab(g('volmenos'), 'ic_p')}], on_click: [{tv_cmd(r, 'KEY_VOLDOWN')}] }}")
                vp = (f"button: {{ align: BOTTOM_RIGHT, width: {bw}, height: {bh}, bg_color: 0x000000, bg_opa: 30%, border_width: 0, "
                      f"widgets: [{lab(g('volmais'), 'ic_p')}], on_click: [{tv_cmd(r, 'KEY_VOLUP')}] }}")
                pw = (f"button: {{ align: TOP_RIGHT, width: 56, height: 56, bg_color: 0x000000, bg_opa: 30%, border_width: 0, "
                      f"widgets: [{lab(g('power'), 'ic_p')}], on_click: [{tv_cmd(r, 'KEY_POWER')}] }}")
                emit(gbtn(f"r{n}_c_tv", x, y, w, h, [lab(g("tv"), icf, "TOP_LEFT"), lab("TV", nmf, "CENTER", 0, 4), vm, vp, pw],
                          f"lvgl.page.show: tv{n}", False))
            else:
                emit(gbtn(f"r{n}_c_tv", x, y, w, h, [lab(g("tv"), icf, "TOP_LEFT"), lab("TV", nmf, "BOTTOM_LEFT")],
                          f'homeassistant.action: {{ action: media_player.toggle, data: {{ entity_id: "{r["tv"]}" }} }}', True, VERDE, VERDE2))
        elif tipo == "info":
            emit(f"        - obj:\n            {{ x: {x}, y: {y}, width: {w}, height: {h}, {GLASS}, scrollable: false,\n"
                 f"              widgets: [{lab(g('temp'), icf, 'TOP_LEFT', 0, 0, '0xFFD27A')},\n"
                 f"                        {lab('--', 'f_numero', 'CENTER', 0, 20, '0xF2F5FF', f'r{n}_lbl_temp')},\n"
                 f"                        {lab('temperatura', 'f_texto', 'BOTTOM_LEFT', 0, 0, '0xA6B0C6')}] }}\n")
        elif tipo == "ar":
            bw, bh = (96, 76) if big else (68, 52)
            if ar:
                tap = f"lvgl.page.show: ar{n}"
                dec = (f'homeassistant.action: {{ action: climate.set_temperature, data: {{ entity_id: "{ar}" }}, '
                       f'data_template: {{ temperature: "{{{{ t }}}}" }}, variables: {{ t: !lambda \'return id(r{n}_sp).state - 1;\' }} }}')
                inc = dec.replace("- 1;", "+ 1;")
            else:
                sp = r.get("ar_setpoint", "")
                tap = f'homeassistant.action: {{ action: homeassistant.toggle, data: {{ entity_id: "{art}" }} }}'
                dec = (f'homeassistant.action: {{ action: input_number.set_value, data: {{ entity_id: "{sp}" }}, '
                       f'data_template: {{ value: "{{{{ t }}}}" }}, variables: {{ t: !lambda \'return id(r{n}_sp).state - 1;\' }} }}')
                inc = dec.replace("- 1;", "+ 1;")
            mm = (f"button: {{ align: BOTTOM_LEFT, width: {bw}, height: {bh}, bg_color: 0x000000, bg_opa: 30%, border_width: 0, "
                  f"widgets: [{lab(g('menos'), 'ic_p')}], on_click: [{dec}] }}")
            pp = (f"button: {{ align: BOTTOM_RIGHT, width: {bw}, height: {bh}, bg_color: 0x000000, bg_opa: 30%, border_width: 0, "
                  f"widgets: [{lab(g('mais'), 'ic_p')}], on_click: [{inc}] }}")
            kids = [lab(g("ar"), icf, "TOP_LEFT"), lab("--", "f_numero", "CENTER", 0, 4, None, f"r{n}_lbl_sp"), mm, pp]
            if ar:
                kids.append(
                    f"button: {{ align: TOP_RIGHT, width: 56, height: 56, bg_color: 0x000000, bg_opa: 30%, border_width: 0, "
                    f"widgets: [{lab(g('power'), 'ic_p')}], on_click: [homeassistant.action: {{ action: climate.toggle, data: {{ entity_id: \"{ar}\" }} }}] }}")
            emit(gbtn(f"r{n}_c_ar", x, y, w, h, kids, tap, True, CIANO, CIANO2))

    # ---- barra inferior com as leituras do ar (temperatura, umidade, CO2), cada uma com icone e cor de semaforo
    if ar_chaves:
        ordem = (["t"] if r.get("temperatura") else []) + ar_chaves
        sw = (770 - 10 * (len(ordem) - 1)) // len(ordem)
        for j, k in enumerate(ordem):
            sx = 15 + j * (sw + 10)
            icone = g("temp") if k == "t" else g(AR_MEDIDAS[k][1])
            palavra = "temperatura" if k == "t" else "--"
            emit(f"        - obj:\n            {{ id: r{n}_bs_{k}, x: {sx}, y: 390, width: {sw}, height: 78, radius: 22, bg_color: {MUTED_ICON}, bg_opa: 20%, "
                 f"border_width: 1, border_color: 0xFFFFFF, border_opa: 24%, shadow_width: 0, scrollable: false, clickable: false, pad_all: 0,\n"
                 f"              widgets: [obj: {{ id: r{n}_bd_{k}, align: LEFT_MID, x: 14, width: 52, height: 52, radius: 26, bg_color: {MUTED_ICON}, bg_opa: 38%, "
                 f"border_width: 0, pad_all: 0, scrollable: false, clickable: false, widgets: [{lab(icone, 'ic_p', 'CENTER', 0, 0, MUTED_ICON, f'r{n}_bi_{k}')}] }},\n"
                 f"                        {lab('--', 'f_titulo', 'TOP_LEFT', 82, 10, '0xF2F5FF', f'r{n}_bv_{k}')},\n"
                 f"                        {lab(palavra, 'f_pequeno', 'TOP_LEFT', 82, 46, '0xA6B0C6', f'r{n}_bw_{k}')}] }}\n")

    # ---- LED
    if leds:
        ids = [l["entidade"] for l in leds]
        nomes = [l.get("nome", f"LED {i}") for i, l in enumerate(leds, 1)]
        page(f"leds{n}")
        header(f"leds{n}", f"LED  ·  {r['nome']}", f"sala{n}", None, f"hn_leds{n}")
        # roda de cores de verdade: gradiente conico (matiz) + gradiente radial branco por cima (saturacao)
        emit(f"        - obj:\n            {{ id: r{n}_roda, x: 40, y: 96, width: 320, height: 320, radius: 160, bg_grad: g_roda, bg_opa: COVER,\n"
             f"              border_width: 2, border_color: 0xFFFFFF, border_opa: 40%, clickable: false, scrollable: false }}\n")
        emit(T("""        - obj:
            id: r@n@_roda_s
            x: 40
            y: 96
            width: 320
            height: 320
            radius: 160
            bg_grad: g_sat
            bg_opa: COVER
            border_width: 0
            clickable: true
            scrollable: false
            on_release:
              - lambda: |-
                  lv_point_t p; lv_indev_get_point(lv_indev_active(), &p);
                  lv_area_t ar; lv_obj_get_coords(id(r@n@_roda_s), &ar);
                  const float R = 160.0f;
                  float dx = p.x - (ar.x1 + R), dy = p.y - (ar.y1 + R), d = sqrtf(dx * dx + dy * dy);
                  if (d > R) { dx *= R / d; dy *= R / d; d = R; }
                  float h = fmodf(atan2f(dy, dx) * 57.29578f + 360.0f, 360.0f) / 60.0f;
                  float s = d / (0.85f * R); if (s > 1) s = 1;
                  float f = h - floorf(h), pp = 1 - s, q = 1 - s * f, t = 1 - s * (1 - f), r, g, b;
                  switch ((int) h % 6) { case 0: r=1; g=t; b=pp; break; case 1: r=q; g=1; b=pp; break; case 2: r=pp; g=1; b=t; break;
                                         case 3: r=pp; g=q; b=1; break; case 4: r=t; g=pp; b=1; break; default: r=1; g=pp; b=q; }
                  id(cor_r) = r * 255; id(cor_g) = g * 255; id(cor_b) = b * 255;
                  lv_obj_set_pos(id(r@n@_mk), 40 + R + dx - 15, 96 + R + dy - 15);
              - homeassistant.action:
                  action: light.turn_on
                  data_template:
                    entity_id: "{{ e }}"
                    rgb_color: "[{{ r }}, {{ g }}, {{ b }}]"
                  variables:
                    e: !lambda 'return id(alvo_@n@);'
                    r: !lambda 'return id(cor_r);'
                    g: !lambda 'return id(cor_g);'
                    b: !lambda 'return id(cor_b);'
""", n=n))
        emit(f"        - obj:\n            {{ id: r{n}_mk, x: 185, y: 241, width: 30, height: 30, radius: 15, bg_opa: TRANSP, border_width: 4,\n"
             f"              border_color: 0xFFFFFF, shadow_width: 0, clickable: false, scrollable: false }}\n")
        emit(free_label("Toque na roda: o centro é branco.", 40, 430, "f_pequeno", "0xA6B0C6", w=320))
        # painel de comandos
        if len(leds) == 2:
            for k in (1, 2):
                outro = 2 if k == 1 else 1
                emit(gbtn(f"r{n}_al{k}", 400 + (k - 1) * 195, 96, 185, 56, [lab(nomes[k - 1], "f_pequeno")],
                          f"lambda: 'id(alvo_{n}) = \"{ids[k - 1]}\";', lvgl.widget.update: {{ id: r{n}_al{k}, state: {{ checked: true }} }}, "
                          f"lvgl.widget.update: {{ id: r{n}_al{outro}, state: {{ checked: false }} }}, "
                          f"lvgl.slider.update: {{ id: r{n}_sl, value: !lambda 'return id(r{n}_br{k}).has_state() ? id(r{n}_br{k}).state * 100 / 255 : 0;' }}",
                          True, VIOLETA, VIOLETA2, ", state: { checked: true }" if k == 1 else ""))
        else:
            emit(free_label(nomes[0], 404, 106, "f_rotulo", "0xF2F5FF"))
        emit(gbtn(None, 400, 164, 380, 84, [lab(g("power"), "ic_p", "LEFT_MID", 8, 0), lab("LIGAR / DESLIGAR", "f_texto", "CENTER", 18, 0)],
                  f"homeassistant.action: {{ action: homeassistant.toggle, data_template: {{ entity_id: \"{{{{ e }}}}\" }}, variables: {{ e: !lambda 'return id(alvo_{n});' }} }}"))
        emit(free_label("intensidade", 404, 266, "f_texto", "0xA6B0C6"))
        emit(free_label("--", 620, 260, "f_rotulo", "0xF2F5FF", f"r{n}_lbl_br", 160, "text_align: RIGHT"))
        emit(f"        - slider:\n            {{ id: r{n}_sl, x: 404, y: 308, width: 372, height: 34, min_value: 1, max_value: 100, value: 50,\n"
             f"              on_release: [ homeassistant.action: {{ action: light.turn_on, data_template: {{ entity_id: \"{{{{ e }}}}\", brightness_pct: \"{{{{ b }}}}\" }},\n"
             f"                  variables: {{ e: !lambda 'return id(alvo_{n});', b: !lambda 'return (int) x;' }} }} ] }}\n")
        for i, pct in enumerate((25, 50, 75, 100)):
            emit(gbtn(None, 400 + i * 97, 356, 89, 50, [lab(f"{pct}%", "f_pequeno")],
                      f"homeassistant.action: {{ action: light.turn_on, data_template: {{ entity_id: \"{{{{ e }}}}\", brightness_pct: \"{pct}\" }}, variables: {{ e: !lambda 'return id(alvo_{n});' }} }}"))
        for xx, nome, kel in ((400, "BRANCO QUENTE", 2700), (595, "BRANCO FRIO", 6500)):
            emit(gbtn(None, xx, 414, 185, 50, [lab(nome, "f_pequeno")],
                      f"homeassistant.action: {{ action: light.turn_on, data_template: {{ entity_id: \"{{{{ e }}}}\", color_temp_kelvin: \"{kel}\" }}, variables: {{ e: !lambda 'return id(alvo_{n});' }} }}"))

    # ---- AR (somente ar completo)
    if ar:
        page(f"ar{n}")
        header(f"ar{n}", f"AR  ·  {r['nome']}", f"sala{n}", None, f"hn_ar{n}")
        emit(gbtn(f"r{n}_pw", 20, 90, 250, 110, [lab(g("power"), "ic_m", "LEFT_MID", 4, 0), lab("LIGAR", "f_texto", "CENTER", 22, 0)],
                  f'homeassistant.action: {{ action: climate.toggle, data: {{ entity_id: "{ar}" }} }}', True, CIANO, CIANO2))
        dec = (f'homeassistant.action: {{ action: climate.set_temperature, data: {{ entity_id: "{ar}" }}, data_template: {{ temperature: "{{{{ t }}}}" }}, '
               f"variables: {{ t: !lambda 'return id(r{n}_sp).state - 1;' }} }}")
        emit(gbtn(None, 300, 90, 110, 110, [lab(g("menos"), "ic_m")], dec))
        emit(free_label("--", 420, 96, "f_numero", "0xF2F5FF", f"r{n}_lbl_sp2", 150, "text_align: CENTER"))
        emit(free_label("temperatura", 420, 166, "f_texto", "0xA6B0C6", None, 150, "text_align: CENTER"))
        emit(gbtn(None, 580, 90, 110, 110, [lab(g("mais"), "ic_m")], dec.replace("- 1;", "+ 1;")))

        def linha(titulo, itens, yy, servico, campo, pre):
            emit(free_label(titulo, 24, yy + 18, "f_texto", AMBAR))
            m = len(itens)
            x0 = 150
            ww = (780 - x0 - 10 * (m - 1)) // m
            for kk, (sid, txt, val) in enumerate(itens):
                emit(gbtn(f"r{n}_{pre}_{sid}", x0 + kk * (ww + 10), yy, ww, 64, [lab(txt, "f_texto")],
                          f'homeassistant.action: {{ action: {servico}, data: {{ entity_id: "{ar}", {campo}: "{val}" }} }}', True))
        linha("Modo", MODES, 230, "climate.set_hvac_mode", "hvac_mode", "m")
        linha("Ventil.", FANS, 310, "climate.set_fan_mode", "fan_mode", "f")
        linha("Aletas", SWING, 390, "climate.set_swing_mode", "swing_mode", "s")

    # ---- TV: controle remoto completo (so quando a sala tem o remote da TV)
    if r.get("tv") and r.get("tv_remote"):
        page(f"tv{n}")
        header(f"tv{n}", f"TV  ·  {r['nome']}", f"sala{n}", None, f"hn_tv{n}")

        def tecla(x, y, w, h, kids, key):
            emit(gbtn(None, x, y, w, h, kids, tv_cmd(r, key)))

        for (xx, yy, ic, key) in ((155, 90, "cima", "KEY_UP"), (45, 176, "esq", "KEY_LEFT"), (265, 176, "seta", "KEY_RIGHT"), (155, 262, "baixo", "KEY_DOWN")):
            tecla(xx, yy, 100, 80, [lab(g(ic), "ic_m")], key)
        tecla(155, 176, 100, 80, [lab("OK", "f_rotulo")], "KEY_ENTER")
        tecla(45, 352, 150, 80, [lab(g("voltar"), "ic_p", "LEFT_MID", 14, 0), lab("Voltar", "f_texto", "CENTER", 18, 0)], "KEY_RETURN")
        tecla(215, 352, 150, 80, [lab(g("home"), "ic_p", "LEFT_MID", 14, 0), lab("Início", "f_texto", "CENTER", 18, 0)], "KEY_HOME")
        tecla(420, 90, 170, 80, [lab(g("power"), "ic_p", "LEFT_MID", 14, 0), lab("Ligar", "f_texto", "CENTER", 18, 0)], "KEY_POWER")
        tecla(610, 90, 170, 80, [lab(g("mudo"), "ic_p", "LEFT_MID", 14, 0), lab("Mudo", "f_texto", "CENTER", 18, 0)], "KEY_MUTE")
        tecla(420, 176, 170, 80, [lab(g("volmenos"), "ic_m")], "KEY_VOLDOWN")
        tecla(610, 176, 170, 80, [lab(g("volmais"), "ic_m")], "KEY_VOLUP")
        tecla(420, 262, 170, 80, [lab("CH", "f_rotulo", "CENTER", -22, 0), lab(g("baixo"), "ic_p", "CENTER", 24, 0)], "KEY_CHDOWN")
        tecla(610, 262, 170, 80, [lab("CH", "f_rotulo", "CENTER", -22, 0), lab(g("cima"), "ic_p", "CENTER", 24, 0)], "KEY_CHUP")
        tecla(420, 352, 170, 80, [lab(g("menu"), "ic_p", "LEFT_MID", 14, 0), lab("Menu", "f_texto", "CENTER", 18, 0)], "KEY_MENU")
        tecla(610, 352, 170, 80, [lab(g("tv"), "ic_p", "LEFT_MID", 14, 0), lab("Fonte", "f_texto", "CENTER", 18, 0)], "KEY_SOURCE")

# ---- ajustes
page("ajustes")
header("ajustes", "Ajustes", "ambientes")
ITENS = [("Tela", "brilho", "lvgl.page.show: aj_tela"), ("Rede", "wifi", "lvgl.page.show: aj_rede"),
         ("Sistema", "chip", "script.execute: atualiza_sistema, lvgl.page.show: aj_sistema"),
         ("Reiniciar", "reiniciar", "lvgl.page.show: aj_reiniciar")]
if args.hub: ITENS.insert(3, ("Hub (Pi)", "servidor", "lvgl.page.show: aj_hub"))
if CTRLS: ITENS.insert(4 if args.hub else 3, ("Controladores", "antena", "script.execute: atualiza_ctrl, lvgl.page.show: aj_ctrl"))
if len(ITENS) == 4:
    for (txt, ic, dest), (xx, yy) in zip(ITENS, ((20, 92), (410, 92), (20, 278), (410, 278))):
        emit(gbtn(None, xx, yy, 370, 170, [lab(g(ic), "ic_g", "TOP_LEFT"), lab(txt, "f_rotulo", "BOTTOM_LEFT")], dest))
else:      # tres colunas: cabem ate 6 cartoes
    for (txt, ic, dest), (xx, yy) in zip(ITENS, ((20, 92), (280, 92), (540, 92), (20, 278), (280, 278), (540, 278))):
        emit(gbtn(None, xx, yy, 240, 170, [lab(g(ic), "ic_g", "TOP_LEFT"), lab(txt, "f_texto", "BOTTOM_LEFT")], dest))


def slider_row(titulo, lid, sid, yy, vmin, vmax, num):
    emit(free_label(titulo, 28, yy, "f_texto", "0xA6B0C6"))
    emit(free_label("--", 520, yy - 4, "f_rotulo", "0xF2F5FF", lid, 252, "text_align: RIGHT"))
    emit(f"        - slider:\n            {{ id: {sid}, x: 34, y: {yy + 44}, width: 732, height: 32, min_value: {vmin}, max_value: {vmax},\n"
         f"              on_release: [number.set: {{ id: {num}, value: !lambda 'return x;' }}] }}\n")


page("aj_tela")
header("aj_tela", "Tela", "ajustes")
slider_row("Brilho", "lbl_aj_brilho", "sl_aj_brilho", 92, 5, 100, "n_brilho")
slider_row("Apagar a tela após (0 = nunca)", "lbl_aj_apagar", "sl_aj_apagar", 184, 0, 30, "n_apagar")
slider_row("Voltar à tela inicial após", "lbl_aj_voltar", "sl_aj_voltar", 276, 10, 300, "n_voltar")


def info_row(titulo, lid, yy, texto="--"):
    emit(free_label(titulo, 28, yy, "f_texto", AMBAR))
    emit(free_label(texto, 280, yy, "f_texto", "0xF2F5FF", lid, 500, "long_mode: DOT"))


page("aj_rede", "      on_load: [script.execute: atualiza_sistema]\n")
header("aj_rede", "Rede", "ajustes")
info_row("Rede Wi-Fi", "lbl_r_ssid", 100)
info_row("Sinal", "lbl_r_sinal", 156)
info_row("Endereço IP", "lbl_r_ip", 212)
info_row("Home Assistant", "lbl_r_ha", 268)
emit(gbtn(None, 20, 346, 370, 110, [lab(g("wifi"), "ic_m", "LEFT_MID", 6, 0), lab("TROCAR REDE", "f_texto", "CENTER", 30, 0)],
          "lvgl.page.show: aj_wifi"))
emit(gbtn(None, 410, 346, 370, 110, [lab(g("reiniciar"), "ic_m", "LEFT_MID", 6, 0), lab("REDE PADRÃO", "f_texto", "CENTER", 30, 0)],
          "lvgl.page.show: aj_wifi_padrao"))

page("aj_wifi", "      on_load:\n        - lambda: |-\n            lv_roller_set_options(id(rl_redes)->obj, \"buscando redes...\", LV_ROLLER_MODE_NORMAL);\n"
                "            wifi::global_wifi_component->start_scanning();\n")
header("aj_wifi", "Escolher rede", "aj_rede")
emit("        - roller:\n            { id: rl_redes, x: 20, y: 90, width: 560, height: 360, options: [\"buscando redes...\"], visible_row_count: 5,\n"
     "              text_font: f_texto, selected: { bg_color: 0xFFB020, text_color: 0x0B0D12 }, bg_color: 0xFFFFFF, bg_opa: 12%,\n"
     "              border_width: 1, border_color: 0xFFFFFF, border_opa: 24%, radius: 24, text_color: 0xF2F5FF }\n")
emit(gbtn(None, 600, 90, 180, 110, [lab(g("buscar"), "ic_m", "TOP_MID"), lab("BUSCAR", "f_pequeno", "BOTTOM_MID")],
          "lambda: 'wifi::global_wifi_component->start_scanning();'"))
emit(gbtn(None, 600, 216, 180, 110, [lab(g("ok"), "ic_m", "TOP_MID"), lab("ESCOLHER", "f_pequeno", "BOTTOM_MID")],
          "script.execute: escolhe_rede", False, VERDE, VERDE2))
emit(free_label("A lista leva alguns segundos.", 600, 346, "f_pequeno", "0xA6B0C6", None, 180, "long_mode: WRAP"))

page("aj_wifi_senha", "      on_load:\n        - lambda: 'lv_textarea_set_text(id(ta_senha), \"\");'\n")
header("aj_wifi_senha", "Senha da rede", "aj_wifi")
emit("        - textarea:\n            { id: ta_senha, x: 20, y: 80, width: 520, height: 60, one_line: true, password_mode: true,\n"
     "              placeholder_text: \"senha\", max_length: 63, text_font: f_texto, bg_color: 0xFFFFFF, bg_opa: 14%,\n"
     "              border_width: 1, border_color: 0xFFFFFF, border_opa: 30%, radius: 16, text_color: 0xF2F5FF }\n")
emit(gbtn(None, 552, 80, 96, 60, [lab(g("olho"), "ic_p")],
          "lambda: 'lv_textarea_set_password_mode(id(ta_senha), !lv_textarea_get_password_mode(id(ta_senha)));'"))
emit(gbtn(None, 660, 80, 120, 60, [lab("OK", "f_texto")], "script.execute: aplica_wifi", False, VERDE, VERDE2))
emit("        - keyboard:\n            { id: kb_senha, x: 0, y: 150, width: 800, height: 330, mode: TEXT_LOWER, textarea: ta_senha,\n"
     "              items: { text_font: montserrat_24 } }\n")

page("aj_wifi_aguarde")
emit(free_label(g("wifi"), 0, 120, "ic_g", "0xFFD27A", None, None, "align: TOP_MID"))
emit(free_label("Conectando à nova rede...", 0, 250, "f_titulo", "0xF2F5FF", None, None, "align: TOP_MID"))
emit(free_label("O painel vai reiniciar. Se a senha estiver errada, ele volta sozinho para a rede padrão.", 80, 310, "f_texto", "0xA6B0C6", None, 640, "long_mode: WRAP, text_align: CENTER"))

page("aj_wifi_padrao")
header("aj_wifi_padrao", "Rede padrão", "aj_rede")
emit(free_label("Voltar para a rede configurada de fábrica?", 0, 140, "f_titulo", "0xF2F5FF", None, None, "align: TOP_MID"))
emit(free_label("O painel reinicia em seguida.", 0, 190, "f_texto", "0xA6B0C6", None, None, "align: TOP_MID"))
emit(gbtn(None, 120, 290, 260, 120, [lab("Cancelar", "f_texto")], "lvgl.page.show: aj_rede"))
emit(gbtn(None, 420, 290, 260, 120, [lab("Voltar à padrão", "f_texto")], "script.execute: rede_padrao", False, VERDE, VERDE2))

page("aj_sistema", "      on_load: [script.execute: atualiza_sistema]\n" if args.bateria else "")
header("aj_sistema", "Sistema", "ajustes")
_dy = 48 if args.bateria else 56
_y0 = 84 if args.bateria else 100
info_row("Placa", "lbl_s_placa", _y0, "ESP32-S3  ·  16 MB flash  ·  8 MB PSRAM")
info_row("Tela", "lbl_s_tela", _y0 + _dy, args.tela + "  ·  800 × 480")
info_row("Endereço MAC", "lbl_r_mac", _y0 + 2 * _dy)
info_row("Ligado há", "lbl_s_ligado", _y0 + 3 * _dy)
info_row("Memória interna", "lbl_s_mem", _y0 + 4 * _dy)
info_row("Memória externa", "lbl_s_psram", _y0 + 5 * _dy)
if args.bateria:
    emit(free_label("Bateria", 28, _y0 + 6 * _dy, "f_texto", AMBAR))
    emit(free_label("\\U000F008E", 280, _y0 + 6 * _dy - 4, "ic_p", "0xF2F5FF", "lbl_s_bat_i"))
    emit(free_label("--", 326, _y0 + 6 * _dy, "f_texto", "0xF2F5FF", "lbl_s_bat", 450, "long_mode: DOT"))

page("aj_reiniciar")
header("aj_reiniciar", "Reiniciar", "ajustes")
emit(free_label("Reiniciar o painel agora?", 0, 140, "f_titulo", "0xF2F5FF", None, None, "align: TOP_MID"))
emit(free_label("Ele volta em cerca de 20 segundos.", 0, 190, "f_texto", "0xA6B0C6", None, None, "align: TOP_MID"))
emit(gbtn(None, 120, 290, 260, 120, [lab("Cancelar", "f_texto")], "lvgl.page.show: ajustes"))
emit(gbtn(None, 420, 290, 260, 120, [lab("Reiniciar", "f_rotulo")], "button.press: reiniciar", False, "0xE05A5A", "0xFF9A9A"))

# ======================================================================== lua e mare no widget da tela inicial (S3)
if args.placa != "p4":
    TS.append("""  - platform: homeassistant
    id: st_lua_fase
    entity_id: sensor.lua_fase
    on_value:
      - lvgl.label.update:
          id: lbl_clima_lua_i
          text: !lambda |-
            // hemisferio sul: a parte iluminada da lua crescente fica a esquerda
            static const char *k[] = {"nova", "crescente_inicial", "quarto_crescente", "crescente_final", "cheia", "minguante_inicial", "quarto_minguante", "minguante_final"};
            static const char *g[] = {"\\U000F0F64", "\\U000F0F65", "\\U000F0F63", "\\U000F0F66", "\\U000F0F62", "\\U000F0F68", "\\U000F0F61", "\\U000F0F67"};
            for (int i = 0; i < 8; i++) if (x == k[i]) return std::string(g[i]);
            return std::string("\\U000F0F62");
""")
    SN.append("""  - platform: homeassistant
    id: st_mare_alt
    entity_id: sensor.mare_altura
    on_value:
      - lvgl.label.update:
          id: lbl_clima_mare
          text: !lambda |-
            if (std::isnan(x)) return std::string("--");
            std::string t = str_sprintf("%.1f m", x);
            for (auto &c : t) if (c == '.') c = ',';
            return t;
  - platform: homeassistant
    id: st_lua_ilum
    entity_id: sensor.lua_iluminacao
    on_value:
      - lvgl.label.update: { id: lbl_clima_lua, text: !lambda 'return str_sprintf("%.0f%%", x);' }
""")

# ======================================================================== bateria de litio (so com --bateria)
if args.bateria:
    GLOBALS.append("  - { id: bat_ref, type: float, initial_value: '0' }")
    GLOBALS.append("  - { id: bat_modo, type: int, initial_value: '0' }      # 0 medindo, 1 carregando, 2 na bateria")
    SN.append(f"""  - platform: adc
    pin: GPIO{args.bateria}
    id: bat_v
    name: "Bateria tensao"
    unit_of_measurement: V
    accuracy_decimals: 2
    attenuation: 12db
    update_interval: 5s
    filters:
      - multiply: {args.bateria_divisor}
      - sliding_window_moving_average: {{ window_size: 12, send_every: 3 }}
    on_value:
      - lambda: |-
          static const float v[] = {{3.30f, 3.45f, 3.55f, 3.61f, 3.67f, 3.70f, 3.72f, 3.74f, 3.77f, 3.79f, 3.82f, 3.84f, 3.87f, 3.91f, 3.95f, 3.98f, 4.02f, 4.08f, 4.11f, 4.15f, 4.20f}};
          static const float p[] = {{0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100}};
          float pct = 100;
          if (x <= v[0]) pct = 0;
          else for (int i = 1; i < 21; i++) if (x <= v[i]) {{ pct = p[i - 1] + (p[i] - p[i - 1]) * (x - v[i - 1]) / (v[i] - v[i - 1]); break; }}
          id(bat_pct).publish_state(pct);
      - script.execute: atualiza_bateria
  - platform: template
    id: bat_pct
    name: "Bateria"
    unit_of_measurement: "%"
    device_class: battery
    accuracy_decimals: 0
    state_class: measurement
""")
    TS.append("""  - platform: template
    id: bat_estado
    name: "Bateria estado"
""")
    XS += """  - id: atualiza_bateria
    then:
      - lambda: |-
          const float v = id(bat_v).state;
          const char *e = (std::isnan(v) || v < 2.8f || v > 4.5f) ? "sem leitura" : (v >= 4.17f && id(bat_modo) != 2) ? "cheia" : id(bat_modo) == 1 ? "carregando" : id(bat_modo) == 2 ? "na bateria" : "medindo";
          if (id(bat_estado).state != e) id(bat_estado).publish_state(e);
      - lvgl.label.update:
          id: lbl_s_bat
          text: !lambda |-
            const float v = id(bat_v).state;
            if (std::isnan(v) || v < 2.8f || v > 4.5f) return std::string("sem leitura (ligar fio do TP1 ao conector Sensor AD)");
            std::string t = str_sprintf("%.0f%%  ·  %.2f V  ·  ", id(bat_pct).state, v);
            for (auto &c : t) if (c == '.') c = ',';
            return t + id(bat_estado).state;
      - lvgl.label.update:
          id: lbl_s_bat_i
          text: !lambda |-
            static const char *n[] = {"\\U000F008E", "\\U000F007A", "\\U000F007B", "\\U000F007C", "\\U000F007D", "\\U000F007E", "\\U000F007F", "\\U000F0080", "\\U000F0081", "\\U000F0082", "\\U000F0079"};
            static const char *c[] = {"\\U000F089F", "\\U000F089C", "\\U000F0086", "\\U000F0087", "\\U000F0088", "\\U000F089D", "\\U000F0089", "\\U000F089E", "\\U000F008A", "\\U000F008B", "\\U000F0085"};
            const float v = id(bat_v).state;
            if (std::isnan(v) || v < 2.8f || v > 4.5f) return std::string("\\U000F0091");
            int b = (int) (id(bat_pct).state / 10.0f + 0.5f); if (b > 10) b = 10; if (b < 0) b = 0;
            return std::string(id(bat_modo) == 1 || (v >= 4.17f && id(bat_modo) != 2) ? c[b] : n[b]);
  - id: bateria_tendencia
    then:
      - lambda: |-
          const float v = id(bat_v).state;
          if (std::isnan(v)) return;
          if (id(bat_ref) > 0) {
            const float d = v - id(bat_ref);
            if (d > 0.015f) id(bat_modo) = 1; else if (d < -0.015f) id(bat_modo) = 2;
          }
          id(bat_ref) = v;
      - script.execute: atualiza_bateria
"""

# ======================================================================== hub (Pi) e controladores
if args.hub: GLOBALS.append("  - { id: hub_visto, type: uint32_t, initial_value: '0' }")
SEG = ("uint32_t s = (uint32_t) x; if (s >= 86400) return str_sprintf(\"%u d  %u h\", s / 86400, (s % 86400) / 3600); "
       "if (s >= 3600) return str_sprintf(\"%u h  %u min\", s / 3600, (s % 3600) / 60); return str_sprintf(\"%u min\", s / 60);")
VERM = "0xE05A5A"


def botao_icone(x, y, w, h, icone, texto, acao):
    emit(gbtn(None, x, y, w, h, [lab(g(icone), "ic_m", "TOP_MID"), lab(texto, "f_pequeno", "BOTTOM_MID")], acao))


if args.hub:
    page("aj_hub", "      on_load: [script.execute: hub_frescor]\n")
    header("aj_hub", "Hub (Pi)", "ajustes")
    emit(free_label("", 330, 30, "f_pequeno", "0xFF5454", "lbl_h_alerta", 360, "text_align: RIGHT"))
    for i, (t, l) in enumerate((("Processador", "lbl_h_temp"), ("Carga", "lbl_h_carga"), ("Memória", "lbl_h_ram"),
                                ("Disco", "lbl_h_disco"), ("Ligado há", "lbl_h_up"), ("Rede do Pi", "lbl_h_rede"))):
        info_row(t, l, 86 + 48 * i)
    for xx, texto, ic, dest in ((20, "REINICIAR TELA", "reiniciar", "aj_hub_tela"), (280, "REINICIAR PI", "reiniciar", "aj_hub_pi_reiniciar"),
                                (540, "DESLIGAR PI", "power", "aj_hub_pi_desligar")):
        emit(gbtn(None, xx, 384, 240, 80, [lab(g(ic), "ic_p", "LEFT_MID", 6, 0), lab(texto, "f_pequeno", "CENTER", 18, 0)], f"lvgl.page.show: {dest}"))

    def confirma(pid, titulo, pergunta, aviso, botao, helper):
        page(pid)
        header(pid, titulo, "aj_hub")
        emit(free_label(pergunta, 0, 120, "f_titulo", "0xF2F5FF", None, None, "align: TOP_MID"))
        emit(free_label(aviso, 80, 180, "f_texto", "0xA6B0C6", None, 640, "long_mode: WRAP, text_align: CENTER"))
        emit(gbtn(None, 120, 290, 260, 120, [lab("Cancelar", "f_texto")], "lvgl.page.show: aj_hub"))
        emit(gbtn(None, 420, 290, 260, 120, [lab(botao, "f_rotulo")],
                  f"homeassistant.action: {{ action: input_button.press, data: {{ entity_id: input_button.{helper} }} }}, lvgl.page.show: aj_hub_feito",
                  False, VERM, "0xFF9A9A"))

    confirma("aj_hub_tela", "Reiniciar a tela do Pi", "Reiniciar a tela do Pi?", "Só o serviço da tela de 3,5 polegadas reinicia. A casa e este painel não são afetados.", "Reiniciar", "hub_reiniciar_tela")
    confirma("aj_hub_pi_reiniciar", "Reiniciar o Pi", "Reiniciar o Pi?", "Home Assistant e automações ficam fora por 1 a 2 minutos. Este painel perde a conexão e volta sozinho.", "Reiniciar", "hub_reiniciar_pi")
    confirma("aj_hub_pi_desligar", "Desligar o Pi", "Desligar o Pi?", "Para ligar de novo é preciso tirar e recolocar a energia do Pi. Sem ele, nada da casa responde por este painel.", "Desligar", "hub_desligar_pi")
    page("aj_hub_feito")
    emit(free_label(g("ok"), 0, 110, "ic_g", "0x40D680", None, None, "align: TOP_MID"))
    emit(free_label("Comando enviado", 0, 230, "f_titulo", "0xF2F5FF", None, None, "align: TOP_MID"))
    emit(free_label("Se o Pi reiniciar, este painel perde a conexão por cerca de 1 minuto e volta sozinho.", 80, 290, "f_texto", "0xA6B0C6", None, 640, "long_mode: WRAP, text_align: CENTER"))
    emit(gbtn(None, 270, 380, 260, 70, [lab("OK", "f_rotulo")], "lvgl.page.show: ajustes"))

    for ident, ent, fmt in (("hub_temp", "sensor.hub_temperatura", ("lbl_h_temp", 'return str_sprintf("%.0f °C  ·  %s", x, x < 60 ? "ótimo" : x < 75 ? "normal" : "quente");')),
                            ("hub_carga", "sensor.hub_carga", ("lbl_h_carga", 'return str_sprintf("%.2f  ·  %s", x, x < 2 ? "leve" : x < 4 ? "moderada" : "alta");')),
                            ("hub_ram", "sensor.hub_ram", ("lbl_h_ram", 'return str_sprintf("%.0f%% em uso", x);')),
                            ("hub_disco", "sensor.hub_disco", ("lbl_h_disco", 'return str_sprintf("%.0f%% em uso", x);')),
                            ("hub_ligado", "sensor.hub_ligado", ("lbl_h_up", SEG))):
        SN.append(f"  - platform: homeassistant\n    id: {ident}\n    entity_id: {ent}\n    on_value:\n"
                  f"      - lvgl.label.update: {{ id: {fmt[0]}, text: !lambda '{fmt[1]}' }}\n")
    SN.append("  - platform: homeassistant\n    id: hub_pulso\n    entity_id: sensor.hub_pulso\n    on_value:\n"
              "      - lambda: 'id(hub_visto) = id(relogio).now().timestamp;'\n      - script.execute: hub_frescor\n")
    TS.append("  - platform: homeassistant\n    id: hub_rede\n    entity_id: sensor.hub_rede\n    on_value:\n"
              "      - lvgl.label.update: { id: lbl_h_rede, text: !lambda 'return x;' }\n")
    XS += ("  # avisa quando o agente do Pi parou de publicar (sem novidade ha mais de 45 s)\n"
           "  - id: hub_frescor\n    then:\n      - lvgl.label.update:\n          id: lbl_h_alerta\n          text: !lambda |-\n"
           "            auto t = id(relogio).now();\n            if (!t.is_valid()) return std::string(\"\");\n"
           "            return (id(hub_visto) == 0 || (uint32_t) t.timestamp - id(hub_visto) > 45) ? std::string(\"sem dados do Pi\") : std::string(\"\");\n")

if CTRLS:
    page("aj_ctrl", "      on_load: [script.execute: atualiza_ctrl]\n")
    header("aj_ctrl", "Controladores", "ajustes")
    for i, (n, nome_c, caps) in enumerate(CTRLS):
        rot = n.replace("_", "-").upper()
        emit(gbtn(None, 20, 90 + 96 * i, 760, 84,
                  [lab(f"{rot}  ·  {nome_c}", "f_rotulo", "TOP_LEFT", 8, 2, None, f"cn_{n}"), lab("--", "f_texto", "BOTTOM_LEFT", 8, -2, None, f"cl_{n}_st"),
                   lab(g("seta"), "ic_p", "RIGHT_MID", -6, 0)], f"lvgl.page.show: aj_ctrl_{n}"))
    for n, nome_c, caps in CTRLS:
        rot = n.replace("_", "-").upper()
        page(f"aj_ctrl_{n}", "      on_load: [script.execute: atualiza_ctrl]\n")
        header(f"aj_ctrl_{n}", f"{rot}  ·  {nome_c}", "aj_ctrl", None, f"hn_ctrl_{n}")
        info_row("Estado", f"lbl_c_{n}_estado", 82)
        info_row("Rede", f"lbl_c_{n}_rede", 124)
        info_row("Ligado há", f"lbl_c_{n}_up", 166)
        if "ar" in caps: info_row("Padrão do ar", f"lbl_c_{n}_ar", 208)
        acoes = [("IDENTIFICAR", "led", f"script.execute: ident_{n}")]
        if "bipe" in caps: acoes.append(("BIPE", "volume", f"homeassistant.action: {{ action: button.press, data: {{ entity_id: button.{n}_bipe }} }}"))
        acoes.append(("TESTAR IR", "ar", f"homeassistant.action: {{ action: button.press, data: {{ entity_id: button.{n}_testar_emissor_ir }} }}"))
        if "ar" in caps: acoes.append(("PADRÃO DO AR", "cfg", f"lvgl.page.show: aj_ctrl_{n}_ar"))
        w = (760 - 20 * (len(acoes) - 1)) // len(acoes)
        for i, (t, ic, a) in enumerate(acoes):
            botao_icone(20 + i * (w + 20), 300, w, 84, ic, t, a)
        emit(gbtn(None, 20, 246, 760, 44, [lab("Ambiente", "f_texto", "LEFT_MID", 12, 0, "0xA6B0C6"), lab(nome_c, "f_texto", "RIGHT_MID", -52, 0, "0xF2F5FF", f"lbl_c_{n}_amb"),
                  lab(g("seta"), "ic_p", "RIGHT_MID", -8, 0)], f"lvgl.page.show: aj_ctrl_{n}_ren"))
        emit(gbtn(None, 20, 394, 760, 66, [lab(g("reiniciar"), "ic_p", "LEFT_MID", 6, 0), lab(f"REINICIAR {rot}", "f_texto", "CENTER", 18, 0)],
                  f"homeassistant.action: {{ action: button.press, data: {{ entity_id: button.{n}_reiniciar }} }}"))
        XS += (f"  - id: ident_{n}\n    mode: restart\n    then:\n      - repeat:\n          count: 6\n          then:\n"
               f"            - homeassistant.action: {{ action: light.turn_on, data: {{ entity_id: \"light.{n}_led_da_placa\" }}, data_template: {{ rgb_color: \"[255, 255, 255]\", brightness: \"255\" }} }}\n"
               f"            - delay: 350ms\n"
               f"            - homeassistant.action: {{ action: light.turn_off, data: {{ entity_id: \"light.{n}_led_da_placa\" }} }}\n"
               f"            - delay: 350ms\n")
        BS.append(f"  - platform: homeassistant\n    id: cs_{n}_on\n    entity_id: binary_sensor.{n}_online\n    on_state:\n      - script.execute: atualiza_ctrl\n")
        SN.append(f"  - platform: homeassistant\n    id: cs_{n}_sig\n    entity_id: sensor.{n}_sinal_wi_fi\n    on_value:\n      - script.execute: atualiza_ctrl\n")
        SN.append(f"  - platform: homeassistant\n    id: cs_{n}_up\n    entity_id: sensor.{n}_tempo_ligado\n    on_value:\n      - script.execute: atualiza_ctrl\n")
        TS.append(f"  - platform: homeassistant\n    id: cs_{n}_ip\n    entity_id: sensor.{n}_ip\n    on_value:\n      - script.execute: atualiza_ctrl\n")
    for n, nome_c, caps in CTRLS:
        if "ar" not in caps: continue
        rot = n.replace("_", "-").upper()
        page(f"aj_ctrl_{n}_ar")
        header(f"aj_ctrl_{n}_ar", f"Padrão do ar  ·  {rot}", f"aj_ctrl_{n}")
        for k, op in enumerate(PADROES_AR):
            sub_t = [lab("testado em aparelho", "f_pequeno", "BOTTOM_MID", 0, 0)] if op in ("Samsung", "Elgin") else []
            emit(gbtn(f"ar_{n}_{op.lower()}", 20 + (k % 3) * 260, 90 + (k // 3) * 112, 240, 100,
                      [lab(op, "f_texto", "CENTER" if not sub_t else "TOP_MID", 0, 8 if sub_t else 0)] + sub_t,
                      f"homeassistant.action: {{ action: select.select_option, data: {{ entity_id: select.{n}_padrao_do_ar, option: \"{op}\" }} }}",
                      True, VERDE, VERDE2))
        emit(free_label("Define qual controle remoto o controlador imita.", 20, 428, "f_pequeno", "0xA6B0C6", None, 760, "long_mode: WRAP"))
        atual = "".join(f"      - lvgl.widget.update: {{ id: ar_{n}_{op.lower()}, state: {{ checked: !lambda 'return x == \"{op}\";' }} }}\n" for op in PADROES_AR)
        TS.append(f"  - platform: homeassistant\n    id: cs_{n}_ar\n    entity_id: select.{n}_padrao_do_ar\n    on_value:\n"
                  f"      - lvgl.label.update: {{ id: lbl_c_{n}_ar, text: !lambda 'return x;' }}\n" + atual)
    corpo = "  - id: atualiza_ctrl\n    then:\n"
    for n, nome_c, caps in CTRLS:
        on = f"id(cs_{n}_on).state"
        corpo += (f"      - lvgl.label.update:\n          id: cl_{n}_st\n          text: !lambda |-\n"
                  f"            if (!{on}) return std::string(\"sem comunicação\");\n            if (std::isnan(id(cs_{n}_sig).state)) return std::string(\"online\");\n"
                  f"            return str_sprintf(\"online  ·  %.0f dBm\", id(cs_{n}_sig).state);\n"
                  f"      - lvgl.widget.update: {{ id: cl_{n}_st, text_color: !lambda 'return {on} ? lv_color_hex(0x40D680) : lv_color_hex(0xFF5454);' }}\n"
                  f"      - lvgl.label.update: {{ id: lbl_c_{n}_estado, text: !lambda 'return {on} ? std::string(\"online\") : std::string(\"sem comunicação\");' }}\n"
                  f"      - lvgl.widget.update: {{ id: lbl_c_{n}_estado, text_color: !lambda 'return {on} ? lv_color_hex(0x40D680) : lv_color_hex(0xFF5454);' }}\n"
                  f"      - lvgl.label.update:\n          id: lbl_c_{n}_rede\n          text: !lambda |-\n"
                  f"            std::string ip = id(cs_{n}_ip).state; if (ip.empty() || ip == \"unknown\" || ip == \"unavailable\") ip = \"--\";\n"
                  f"            if (std::isnan(id(cs_{n}_sig).state)) return ip;\n            return str_sprintf(\"%s  ·  %.0f dBm\", ip.c_str(), id(cs_{n}_sig).state);\n"
                  f"      - lvgl.label.update:\n          id: lbl_c_{n}_up\n          text: !lambda |-\n"
                  f"            float x = id(cs_{n}_up).state; if (std::isnan(x)) return std::string(\"--\");\n            {SEG}\n")
    XS += corpo

# ======================================================================== nomes e vinculo (Home Assistant)
# Nome de cada ambiente: input_text.ambiente_N_nome (editavel pela tela do controlador).
# Vinculo controlador -> ambiente: input_number.ctrl_<esp>_ambiente (0 = nenhum, 1..N = posicao na lista).
for r_ in SALAS:
    assert "'" not in r_["nome"] and '"' not in r_["nome"], "nome de ambiente nao pode ter aspas"


def esc(t):
    return t.replace("\\", "\\\\").replace('"', '\\"')


def NM(k):
    st = esc(SALAS[k - 1]["nome"])
    return (f'((id(nm_{k}).state.empty() || id(nm_{k}).state == "unknown" || id(nm_{k}).state == "unavailable") '
            f'? std::string("{st}") : id(nm_{k}).state)')


def NMA(n, fallback):
    casos = "".join(f"case {k}: return {NM(k)}; " for k in range(1, len(SALAS) + 1))
    return f'switch (id(amb_{n})) {{ {casos}default: return std::string("{esc(fallback)}"); }}'


def upd(lid, expr):
    return f"      - lvgl.label.update: {{ id: {lid}, text: !lambda 'return {expr};' }}\n"


DOT = "\u00b7"
corpo = "  - id: atualiza_nomes\n    then:\n"
for k, r_ in enumerate(SALAS, 1):
    TS.append(f"  - platform: homeassistant\n    id: nm_{k}\n    entity_id: input_text.ambiente_{k}_nome\n    on_value:\n      - script.execute: atualiza_nomes\n")
    corpo += upd(f"t{k}_nome", NM(k)) + upd(f"hn_sala{k}", NM(k))
    if r_.get("leds"):
        corpo += upd(f"hn_leds{k}", f'std::string("LED  {DOT}  ") + {NM(k)}')
    if r_.get("ar"):
        corpo += upd(f"hn_ar{k}", f'std::string("AR  {DOT}  ") + {NM(k)}')
for n, nome_c, caps in CTRLS:
    rot = n.replace("_", "-").upper()
    idx = next((i for i, r_ in enumerate(SALAS, 1) if r_["nome"] == nome_c), 0)
    GLOBALS.append(f"  - {{ id: amb_{n}, type: int, initial_value: '{idx}' }}")
    SN.append(f"  - platform: homeassistant\n    id: amb_in_{n}\n    entity_id: input_number.ctrl_{n}_ambiente\n    on_value:\n"
              f"      - lambda: 'id(amb_{n}) = (int) x;'\n      - script.execute: atualiza_nomes\n")
    nma = NMA(n, nome_c)
    corpo += (f"      - lvgl.label.update:\n          id: cn_{n}\n          text: !lambda |-\n            return std::string(\"{rot}  {DOT}  \") + ([&]() -> std::string {{ {nma} }})();\n"
              f"      - lvgl.label.update:\n          id: hn_ctrl_{n}\n          text: !lambda |-\n            return std::string(\"{rot}  {DOT}  \") + ([&]() -> std::string {{ {nma} }})();\n"
              f"      - lvgl.label.update:\n          id: lbl_c_{n}_amb\n          text: !lambda |-\n            {nma}\n")
    # pagina de renomear: campo de texto + teclado na tela
    page(f"aj_ctrl_{n}_ren", f"      on_load: [lvgl.textarea.update: {{ id: ta_ren_{n}, text: !lambda '{nma}' }}]\n")
    header(f"aj_ctrl_{n}_ren", "Renomear ambiente", f"aj_ctrl_{n}")
    emit(f"        - textarea: {{ id: ta_ren_{n}, x: 20, y: 84, width: 610, height: 56, one_line: true, max_length: 24, text_font: f_texto, "
         f"text_color: 0xF2F5FF, bg_color: 0x1A2140, bg_opa: COVER, border_color: 0x5B6B9A, border_width: 2, radius: 14, pad_left: 14 }}\n")
    salvar = (f"if: {{ condition: {{ lambda: 'return id(amb_{n}) > 0;' }}, then: [homeassistant.action: {{ action: input_text.set_value, "
              f"data_template: {{ entity_id: \"input_text.ambiente_{{{{ k }}}}_nome\", value: \"{{{{ v }}}}\" }}, "
              f"variables: {{ k: !lambda 'return id(amb_{n});', v: !lambda 'return std::string(lv_textarea_get_text(id(ta_ren_{n})));' }} }}] }}, "
              f"lvgl.page.show: aj_ctrl_{n}")
    emit(gbtn(None, 640, 84, 140, 56, [lab("SALVAR", "f_texto")], salvar, False, VERDE, VERDE2))
    emit(f"        - keyboard: {{ id: kb_ren_{n}, x: 0, y: 150, width: 800, height: 330, mode: TEXT_LOWER, textarea: ta_ren_{n}, text_font: montserrat_24, "
         f"bg_color: 0x0B0F24, bg_opa: COVER, border_width: 0, items: {{ bg_color: 0x1E2748, text_color: 0xF2F5FF, border_width: 0, shadow_width: 0 }} }}\n")
XS += corpo

# ======================================================================== arquivo
if args.placa == "p4":
    layout_p4.preparar(globals())
GLYPHS = ", ".join(f'"{g(k)}"' for k in IC)
OPA = "return (int) ((100 - id(n_brilho).state) * 2.2f);"
clock_updates = "\n".join(f"            - lvgl.label.update: {{ id: {c}, text: !lambda 'return id(relogio).now().strftime(\"%H:%M\");' }}" for c in CLOCKS + ["lbl_relogio"])

CABECALHO = T("""# Painel de parede (@amig@) - GERADO por esphome/painel/gerar_painel.py a partir de uma lista de salas.
# Nao edite a mao: altere o arquivo de salas e gere de novo.
# Placa: Waveshare ESP32-S3-Touch-LCD 800x480 (ESP32-S3 N16R8, tela RGB, toque GT911, expansor CH422G).
substitutions:
  nome: @nome@
  ssid_padrao: !secret wifi_ssid
  senha_padrao: !secret wifi_password

esphome:
  name: ${nome}
  friendly_name: @amig@
  comment: Painel de parede (@tela@)
  platformio_options:
    board_build.flash_mode: dio
  on_boot:
    priority: -100
    then:
      - lambda: 'id(ui_pronta) = true;'
      - script.execute: aplica_ajustes
      - script.execute: atualiza_relogio
      - script.execute: verifica_wifi_nova

esp32:
  board: esp32-s3-devkitc-1
  flash_size: 16MB
  framework:
    type: esp-idf
    sdkconfig_options:
      CONFIG_ESP32S3_DATA_CACHE_64KB: y
      CONFIG_SPIRAM_FETCH_INSTRUCTIONS: y
      CONFIG_SPIRAM_RODATA: y

psram:
  mode: octal
  speed: 80MHz

logger:

api:
  encryption:
    key: !secret @chave@

ota:
  - platform: esphome
    password: !secret ota_password

# Rede de fabrica vinda de secrets.yaml; a tela de Ajustes pode gravar outra (fica na memoria da placa).
wifi:
  ssid: !secret wifi_ssid
  password: !secret wifi_password
  ap:
    ssid: ${nome}-config

# Se nenhuma rede funcionar, a placa abre uma rede propria (${nome}-config) com uma pagina para informar a rede.
captive_portal:

i2c:
  sda: GPIO8
  scl: GPIO9
  scan: false

ch422g:
  - id: expansor

display:
  - platform: mipi_rgb
    id: tela
    model: @tela@
    update_interval: never
    auto_clear_enabled: false
    color_order: RGB

touchscreen:
  - platform: gt911
    id: toque
    interrupt_pin: GPIO4
    reset_pin:
      ch422g: expansor
      number: 1
    on_release:
      - if:
          condition: lvgl.is_paused
          then:
            - lvgl.resume:
            - script.execute: aplica_ajustes
            - lvgl.page.show: inicio
            - lvgl.widget.redraw:

time:
  - platform: homeassistant
    id: relogio
    on_time_sync:
      - script.execute: atualiza_relogio
    on_time:
      - seconds: 0
        then:
          - script.execute: atualiza_relogio

# Imagem de fundo (esphome/painel/gerar_fundo.py gera o arquivo; copie para fundos/fundo.png ao lado deste YAML).
image:
  - { file: "fundos/fundo.png", id: img_fundo, type: RGB565, resize: 800x480, dither: FLOYDSTEINBERG }

# Fontes: Inter para texto (com acentos) e Material Design Icons para os icones.
font:
  - { file: "gfonts://Inter@500", id: f_texto, size: @z_f_texto@, bpp: @bpp@, glyphsets: [GF_Latin_Core] }
  - { file: "gfonts://Inter@500", id: f_pequeno, size: @z_f_pequeno@, bpp: @bpp@, glyphsets: [GF_Latin_Core] }
  - { file: "gfonts://Inter@700", id: f_titulo, size: @z_f_titulo@, bpp: @bpp@, glyphsets: [GF_Latin_Core] }
  - { file: "gfonts://Inter@700", id: f_rotulo, size: @z_f_rotulo@, bpp: @bpp@, glyphsets: [GF_Latin_Core] }
  - { file: "gfonts://Inter@300", id: f_numero, size: @z_f_numero@, bpp: @bpp@, glyphsets: [GF_Latin_Core] }
  - { file: "gfonts://Inter@200", id: f_relogio, size: @z_f_relogio@, bpp: @bpp@, glyphs: "0123456789:-" }
  - { file: "fontes/mdi.ttf", id: ic_s, size: @z_ic_s@, bpp: @bpp@, glyphs: [@glyphs@] }
  - { file: "fontes/mdi.ttf", id: ic_p, size: @z_ic_p@, bpp: @bpp@, glyphs: [@glyphs@] }
  - { file: "fontes/mdi.ttf", id: ic_m, size: @z_ic_m@, bpp: @bpp@, glyphs: [@glyphs@] }
  - { file: "fontes/mdi.ttf", id: ic_g, size: @z_ic_g@, bpp: @bpp@, glyphs: [@glyphs@] }

""", amig=args.amigavel, nome=args.nome, tela=args.tela, chave=args.chave, glyphs=GLYPHS, bpp=args.bpp, z_f_texto=round(22*args.densidade),z_f_pequeno=round(18*args.densidade),z_f_titulo=round(30*args.densidade),z_f_rotulo=round(26*args.densidade),z_f_numero=round(56*args.densidade),z_f_relogio=round(160*args.densidade),z_ic_s=round(20*args.densidade),z_ic_p=round(30*args.densidade),z_ic_m=round(46*args.densidade),z_ic_g=round(88*args.densidade))

GLOBAIS = ("globals:\n"
           "  - { id: ui_pronta, type: bool, initial_value: 'false' }\n"
           "  - { id: cor_r, type: int, initial_value: '255' }\n"
           "  - { id: cor_g, type: int, initial_value: '255' }\n"
           "  - { id: cor_b, type: int, initial_value: '255' }\n"
           "  - { id: sel_ssid, type: std::string, initial_value: '\"\"' }\n"
           "  - { id: rede_pendente, type: bool, restore_value: true, initial_value: 'false' }\n" + "\n".join(GLOBALS) + "\n")

BODY = T("""
binary_sensor:
@bs@
text_sensor:
@ts@
  - platform: homeassistant
    id: st_clima
    entity_id: "@clima@"
    on_value:
      - lvgl.label.update:
          id: lbl_clima
          text: !lambda |-
            static const char *k[] = {"sunny", "clear-night", "partlycloudy", "cloudy", "rainy", "pouring", "lightning",
                                      "lightning-rainy", "fog", "windy", "windy-variant", "snowy", "hail", "exceptional"};
            static const char *v[] = {"Ensolarado", "Noite limpa", "Parcialmente nublado", "Nublado", "Chuva", "Chuva forte",
                                      "Trovoadas", "Tempestade", "Neblina", "Ventando", "Ventando", "Neve", "Granizo", "Tempo instável"};
            for (int i = 0; i < 14; i++) if (x == k[i]) return std::string(v[i]);
            return x;
      - lvgl.label.update:
          id: lbl_clima_ic
          text: !lambda |-
            static const char *k[] = {"sunny", "clear-night", "partlycloudy", "cloudy", "rainy", "pouring", "lightning",
                                      "lightning-rainy", "fog", "windy", "windy-variant", "snowy", "hail"};
            static const char *d[] = {"\\U000F0599", "\\U000F0594", "\\U000F0595", "\\U000F0590", "\\U000F0597", "\\U000F0596",
                                      "\\U000F0593", "\\U000F067E", "\\U000F0591", "\\U000F059D", "\\U000F059D", "\\U000F0598", "\\U000F0592"};
            const bool noite = id(st_sol).state == "below_horizon";
            for (int i = 0; i < 13; i++) if (x == k[i]) {
              if (noite && i == 0) return std::string("\\U000F0594");
              if (noite && i == 2) return std::string("\\U000F0F31");
              return std::string(d[i]);
            }
            return std::string("\\U000F0590");
  - platform: wifi_info
    ssid: { id: ti_ssid, on_value: [lvgl.label.update: { id: lbl_r_ssid, text: !lambda 'return x;' }] }
    ip_address: { id: ti_ip, on_value: [lvgl.label.update: { id: lbl_r_ip, text: !lambda 'return x;' }] }
    mac_address: { id: ti_mac, on_value: [lvgl.label.update: { id: lbl_r_mac, text: !lambda 'return x;' }] }
    scan_results:
      id: ti_scan
      on_value:
        - lambda: |-
            std::string out; int n = 0; size_t p = 0;
            while (p < x.size() && n < 14) {
              size_t e = x.find('\\n', p); if (e == std::string::npos) e = x.size();
              std::string linha = x.substr(p, e - p); p = e + 1;
              if (linha.empty()) continue;
              size_t c = linha.rfind(": ");
              std::string ssid = linha.substr(0, c == std::string::npos ? linha.size() : c);
              if (out.find(ssid + ": ") != std::string::npos) continue;
              if (n) out += "\\n";
              out += linha; n++;
            }
            if (n == 0) out = "nenhuma rede encontrada";
            lv_roller_set_options(id(rl_redes)->obj, out.c_str(), LV_ROLLER_MODE_NORMAL);

  - platform: homeassistant
    id: st_sol
    entity_id: sun.sun
    on_value:
      - lvgl.label.update:
          id: lbl_clima_ic
          text: !lambda |-
            const std::string &c = id(st_clima).state;
            const bool noite = x == "below_horizon";
            if (c == "sunny") return std::string(noite ? "\\U000F0594" : "\\U000F0599");
            if (c == "partlycloudy") return std::string(noite ? "\\U000F0F31" : "\\U000F0595");
            return std::string(lv_label_get_text(id(lbl_clima_ic)));

sensor:
@sn@
  - platform: homeassistant
    id: st_clima_temp
    entity_id: "@clima@"
    attribute: temperature
    on_value:
      - lvgl.label.update: { id: lbl_clima_temp, text: !lambda 'return str_sprintf("%.0f°", x);' }
  - platform: homeassistant
    id: st_clima_umid
    entity_id: "@clima@"
    attribute: humidity
    on_value:
      - lvgl.label.update: { id: lbl_clima_umid, text: !lambda 'return str_sprintf("%.0f%%", x);' }
  - platform: homeassistant
    id: st_clima_vento
    entity_id: "@clima@"
    attribute: wind_speed
    on_value:
      - lvgl.label.update: { id: lbl_clima_vento, text: !lambda 'return str_sprintf("%.0f km/h", x);' }
  - platform: wifi_signal
    id: sinal
    name: Sinal Wi-Fi
    update_interval: 30s
    on_value:
      - lvgl.label.update:
          id: lbl_r_sinal
          text: !lambda 'return str_sprintf("%.0f dBm  ·  %s", x, x > -60 ? "ótimo" : x > -70 ? "bom" : x > -80 ? "fraco" : "muito fraco");'

# ---- ajustes guardados na placa (tambem aparecem no Home Assistant, em Configuracao)
number:
  - platform: template
    id: n_brilho
    name: Brilho da tela
    icon: mdi:brightness-6
    entity_category: config
    unit_of_measurement: "%"
    min_value: 5
    max_value: 100
    step: 5
    optimistic: true
    restore_value: true
    initial_value: 100
    on_value: [if: { condition: { lambda: 'return id(ui_pronta);' }, then: [script.execute: aplica_ajustes] }]
  - platform: template
    id: n_apagar
    name: Apagar a tela após
    icon: mdi:monitor-off
    entity_category: config
    unit_of_measurement: min
    min_value: 0
    max_value: 30
    step: 1
    optimistic: true
    restore_value: true
    initial_value: 0
    on_value: [if: { condition: { lambda: 'return id(ui_pronta);' }, then: [script.execute: aplica_ajustes] }]
  - platform: template
    id: n_voltar
    name: Voltar ao início após
    icon: mdi:home-clock
    entity_category: config
    unit_of_measurement: s
    min_value: 10
    max_value: 300
    step: 10
    optimistic: true
    restore_value: true
    initial_value: 60
    on_value: [if: { condition: { lambda: 'return id(ui_pronta);' }, then: [script.execute: aplica_ajustes] }]

button:
  - platform: restart
    id: reiniciar
    name: Reiniciar

script:
  - id: aplica_ajustes
    then:
      - lvgl.widget.update: { id: ov_escuro, bg_opa: !lambda '@opa@' }
      - lvgl.slider.update: { id: sl_aj_brilho, value: !lambda 'return id(n_brilho).state;' }
      - lvgl.slider.update: { id: sl_aj_apagar, value: !lambda 'return id(n_apagar).state;' }
      - lvgl.slider.update: { id: sl_aj_voltar, value: !lambda 'return id(n_voltar).state;' }
      - lvgl.label.update: { id: lbl_aj_brilho, text: !lambda 'return str_sprintf("%.0f%%", id(n_brilho).state);' }
      - lvgl.label.update: { id: lbl_aj_apagar, text: !lambda 'return id(n_apagar).state < 1 ? std::string("nunca") : str_sprintf("%.0f min", id(n_apagar).state);' }
      - lvgl.label.update: { id: lbl_aj_voltar, text: !lambda 'return id(n_voltar).state >= 60 ? str_sprintf("%.0f min %.0f s", floorf(id(n_voltar).state / 60), fmodf(id(n_voltar).state, 60)) : str_sprintf("%.0f s", id(n_voltar).state);' }
  - id: atualiza_relogio
    then:
      - if:
          condition: { lambda: 'return id(relogio).now().is_valid();' }
          then:
@clocks@
            - lvgl.label.update:
                id: lbl_saudacao
                text: !lambda |-
                  int h = id(relogio).now().hour;
                  return std::string(h >= 5 && h < 12 ? "Bom dia" : h >= 12 && h < 18 ? "Boa tarde" : "Boa noite");
            - lvgl.label.update:
                id: lbl_data
                text: !lambda |-
                  static const char *d[] = {"domingo", "segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado"};
                  static const char *m[] = {"janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
                                            "setembro", "outubro", "novembro", "dezembro"};
                  auto t = id(relogio).now();
                  return str_sprintf("%s, %d de %s", d[t.day_of_week - 1], t.day_of_month, m[t.month - 1]);
  - id: atualiza_sistema
    then:
      - lvgl.label.update:
          id: lbl_s_ligado
          text: !lambda |-
            uint32_t s = millis() / 1000;
            if (s >= 86400) return str_sprintf("%u d  %u h", s / 86400, (s % 86400) / 3600);
            if (s >= 3600) return str_sprintf("%u h  %u min", s / 3600, (s % 3600) / 60);
            return str_sprintf("%u min", s / 60);
      - lvgl.label.update: { id: lbl_s_mem, text: !lambda 'return str_sprintf("%u KB livres", (unsigned) (heap_caps_get_free_size(MALLOC_CAP_INTERNAL) / 1024));' }
      - lvgl.label.update: { id: lbl_s_psram, text: !lambda 'return str_sprintf("%u KB livres de 8 MB", (unsigned) (heap_caps_get_free_size(MALLOC_CAP_SPIRAM) / 1024));' }
      - lvgl.label.update: { id: lbl_r_ha, text: !lambda 'return api::global_api_server->is_connected() ? std::string("conectado") : std::string("sem conexão");' }
@xs@  # rede escolhida na lista -> pede a senha
  - id: escolhe_rede
    then:
      - lambda: |-
          char buf[96]; lv_roller_get_selected_str(id(rl_redes)->obj, buf, sizeof(buf));
          std::string s(buf); size_t c = s.rfind(": ");
          id(sel_ssid) = s.substr(0, c == std::string::npos ? s.size() : c);
      - if:
          condition: { lambda: 'return id(sel_ssid).size() > 0 && id(sel_ssid) != "buscando redes..." && id(sel_ssid) != "nenhuma rede encontrada";' }
          then: [lvgl.page.show: aj_wifi_senha]
  # grava a rede nova e reinicia; se nao conectar em 60 s no proximo boot, volta para a rede padrao
  - id: aplica_wifi
    then:
      - lambda: |-
          id(rede_pendente) = true;
          wifi::global_wifi_component->save_wifi_sta(id(sel_ssid), std::string(lv_textarea_get_text(id(ta_senha))));
      - lvgl.page.show: aj_wifi_aguarde
      - delay: 2s
      - button.press: reiniciar
  - id: verifica_wifi_nova
    then:
      - if:
          condition: { lambda: 'return id(rede_pendente);' }
          then:
            - delay: 60s
            - if:
                condition: wifi.connected
                then: [lambda: 'id(rede_pendente) = false;']
                else:
                  - lambda: |-
                      id(rede_pendente) = false;
                      wifi::global_wifi_component->save_wifi_sta("${ssid_padrao}", "${senha_padrao}");
                  - delay: 1s
                  - button.press: reiniciar
  - id: rede_padrao
    then:
      - lambda: |-
          id(rede_pendente) = false;
          wifi::global_wifi_component->save_wifi_sta("${ssid_padrao}", "${senha_padrao}");
      - lvgl.page.show: aj_wifi_aguarde
      - delay: 2s
      - button.press: reiniciar

# volta ao inicio e apaga a tela pelos tempos dos ajustes
interval:
  - interval: 5s
    then:
      - if:
          condition:
            and:
              - lambda: 'return lv_display_get_inactive_time(nullptr) > id(n_voltar).state * 1000;'
              - not: { lvgl.page.is_showing: inicio }
          then: [lvgl.page.show: inicio]
      - if:
          condition:
            and:
              - lambda: 'return id(n_apagar).state >= 1 && lv_display_get_inactive_time(nullptr) > id(n_apagar).state * 60000;'
              - not: lvgl.is_paused
          then:
            - lvgl.widget.update: { id: ov_escuro, bg_opa: COVER }
            - delay: 300ms
            - lvgl.pause:
                show_snow: false
  - interval: 10s
    then: [script.execute: atualiza_sistema@hubf@]

# ---- interface (LVGL): fundo em degrade, cartoes de vidro, icones
lvgl:
  displays: [tela]
  touchscreens: [toque]
  buffer_size: 100%
  color_depth: 16
  bg_color: 0x161C3F
  default_font: f_texto
  gradients:
    # roda de cores: matiz em volta (conico) + branco no centro que some para a borda (radial)
    - id: g_roda
      direction: CONICAL
      conical: { center_x: 50%, center_y: 50%, start_angle: 0, end_angle: 360 }
      stops:
        - { color: 0xFF0000, position: 0% }
        - { color: 0xFFFF00, position: 16.6% }
        - { color: 0x00FF00, position: 33.3% }
        - { color: 0x00FFFF, position: 50% }
        - { color: 0x0000FF, position: 66.6% }
        - { color: 0xFF00FF, position: 83.3% }
        - { color: 0xFF0000, position: 100% }
    - id: g_sat
      direction: RADIAL
      radial: { center_x: 50%, center_y: 50%, to_x: 100%, to_y: 50% }
      stops:
        - { color: 0xFFFFFF, opa: 100%, position: 0% }
        - { color: 0xFFFFFF, opa: 0%, position: 85% }
  theme:
    button:
      bg_color: 0xFFFFFF
      bg_opa: 12%
      radius: 24
      border_width: 1
      border_color: 0xFFFFFF
      border_opa: 24%
      shadow_width: 0
      text_color: 0xF2F5FF
      pad_all: 14
      checked:
        bg_color: 0xFFB020
        bg_opa: COVER
        border_color: 0xFFD27A
        text_color: 0x0B0D12
      pressed:
        bg_opa: 26%
    slider:
      main: { bg_color: 0xFFFFFF, bg_opa: 18% }
      indicator: { bg_color: 0xFFB020 }
      knob: { bg_color: 0xF2F5FF, pad_all: 10 }
  # camada atras de todas as telas: imagem de fundo estatica (gerada por gerar_fundo.py)
  bottom_layer:
    widgets:
      - image: { id: fundo, src: img_fundo, x: 0, y: 0, clickable: false }
  # camada por cima de tudo: escurece a imagem (brilho) e apaga a tela; nao recebe toques
  top_layer:
    widgets:
      - obj: { id: ov_escuro, x: 0, y: 0, width: 800, height: 480, bg_color: 0x000000, bg_opa: TRANSP,
               border_width: 0, radius: 0, clickable: false, scrollable: false }
  pages:
@pages@""", bs="\n".join(BS), ts="\n".join(TS), sn="\n".join(SN), clima=args.clima, opa=OPA, clocks=clock_updates, pages="".join(FRAGS), xs=XS, hubf=", script.execute: hub_frescor" if args.hub else "")

def seguir_seletor(txt):
    """O ar de um controlador (climate.esp_NN_ar_<padrao>) segue o seletor "Padrao do ar" dele:
    comandos vao para o climate escolhido (template do HA) e o estado vem do sensor espelho sensor.esp_NN_ar_ativo
    (pacote ar_seguir.yaml no Home Assistant)."""
    import re
    vistos = set()

    def tpl(c):
        return "climate.%s_ar_{{ states('select.%s_padrao_do_ar') | lower }}" % (c, c)

    def f_temp(m):
        vistos.add(m.group(1)); return 'data_template: { entity_id: "%s", temperature:' % tpl(m.group(1))
    txt = re.sub(r'data: \{ entity_id: "climate\.(esp_\d+)_ar_[a-z]+" \}, data_template: \{ temperature:', f_temp, txt)

    def f_campo(m):
        vistos.add(m.group(1)); return 'data_template: { entity_id: "%s", %s' % (tpl(m.group(1)), m.group(2))
    txt = re.sub(r'data: \{ entity_id: "climate\.(esp_\d+)_ar_[a-z]+", (\w+: "[^"]*" \})', f_campo, txt)

    def f_toggle(m):
        vistos.add(m.group(1)); return 'data_template: { entity_id: "%s" }' % tpl(m.group(1))
    txt = re.sub(r'data: \{ entity_id: "climate\.(esp_\d+)_ar_[a-z]+" \}', f_toggle, txt)

    def f_sub(m):
        vistos.add(m.group(2)); return '%sentity_id: "sensor.%s_ar_ativo"' % (m.group(1), m.group(2))
    txt = re.sub(r'(\n    )entity_id: "climate\.(esp_\d+)_ar_[a-z]+"', f_sub, txt)
    return txt, sorted(vistos)


_base = CABECALHO + GLOBAIS + BODY
if ABERTURA:
    _tam = round(240 * args.densidade)
    _base = _base.replace("dither: FLOYDSTEINBERG }\n", "dither: FLOYDSTEINBERG }\n  - { file: \"fundos/abertura_logo.png\", id: img_abertura, type: RGB565, transparency: alpha_channel, resize: %dx%d }\n" % (_tam, _tam), 1)
    _base = _base.replace("      - script.execute: verifica_wifi_nova\n", "      - script.execute: verifica_wifi_nova\n      - script.execute: abertura_anim\n", 1)
if args.placa == "p4":
    _base = layout_p4.finalizar(globals(), _base)
else:
    if args.fundo != "fundo_p4.png":      # imagem de fundo escolhida (padrao do 800x480: fundos/fundo.png)
        _base = _base.replace('file: "fundos/fundo.png"', 'file: "fundos/%s"' % args.fundo, 1)
_txt, _seguem = seguir_seletor(_base)
if args.bateria:      # tendencia da tensao a cada 2 min: subindo = carregando, caindo = na bateria
    _txt = _txt.replace("interval:\n  - interval: 5s", "interval:\n  - interval: 120s\n    then: [script.execute: bateria_tendencia]\n  - interval: 5s", 1)
io.open(args.out, "w", encoding="utf-8", newline="\n").write(_txt)
if _seguem:
    print("ar segue o seletor de:", ", ".join(_seguem), "(precisa de sensor.<esp>_ar_ativo no HA)")
print(f"ok: {args.out}  ({len(SALAS)} salas)")
