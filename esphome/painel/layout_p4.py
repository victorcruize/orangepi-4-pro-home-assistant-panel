"""Layout 1024x600 para o Guition JC1060P470 (ESP32-P4, MIPI-DSI, Wi-Fi pelo ESP32-C6).

Usado por gerar_painel.py --placa p4. Duas telas sao desenhadas nativamente (repouso e ambientes); as demais
paginas sao as mesmas do painel 800x480 ampliadas em 1,25x e centradas (1000 x 600).
"""
import json
import os
import re

ESCALA = 1.25
AQUI = os.path.dirname(os.path.abspath(__file__))
VIDRO = "bg_color: 0xFFFFFF, bg_opa: 8%, border_width: 1, border_color: 0xFFFFFF, border_opa: 15%, radius: 22, shadow_width: 0"
LIMPO = "bg_opa: TRANSP, border_width: 0, shadow_width: 0, pad_all: 0, radius: 0, scrollable: false"
REPOUSO_ANIM = "lvgl.page.show: { id: inicio, animation: MOVE_BOTTOM, time: 450ms }"


def _luzes(r):
    ids = [r[k] for k in ("luz1", "luz2") if r.get(k)] + [x["entidade"] for x in r.get("leds", [])[:2]]
    uteis = [e for e in ids if not e.endswith("led_da_placa")]      # o LED da placa nao e luz do ambiente
    return uteis or ids


def _label(text, font, color, x, y, ident=None, extra=""):
    i = f"id: {ident}, " if ident else ""
    return f'label: {{ {i}x: {x}, y: {y}, text: "{text}", text_font: {font}, text_color: {color}{extra} }}'


def _faixa(g):
    """Tres pilulas no pe do repouso: umidade, mare atual e fase da lua."""
    gl = g["g"]
    itens = [(62, "umid", "0xA3E4FF", "lbl_rep_umid", "--", "Umidade", "lbl_rep_umid_c", "lbl_rep_umid_i"),
             (366, "mare", "0x7FD1FF", "lbl_rep_mare", "--", "Maré", "lbl_rep_mare_c", "lbl_rep_mare_i"),
             (670, "lua_q1", "0xE8DDB5", "lbl_rep_lua", "--", "Lua", "lbl_rep_lua_c", "lbl_rep_lua_i")]
    w = []
    for x, ic, cor, vid, vtxt, cap, cid, iid in itens:
        w.append(f"obj: {{ x: {x}, y: 518, width: 292, height: 64, pad_all: 0, scrollable: false, shadow_width: 0, radius: 32, bg_color: 0xFFFFFF, "
                 f"bg_opa: 7%, border_width: 1, border_color: 0xFFFFFF, border_opa: 14%, clickable: false }}")
        w.append(f'label: {{ id: {iid}, x: {x + 22}, y: 531, text: "{gl(ic)}", text_font: h_ic_r, text_color: {cor} }}')
        w.append(f'label: {{ id: {vid}, x: {x + 70}, y: 526, text: "{vtxt}", text_font: h_chipb, text_color: 0xF2F5FF, width: 210, long_mode: DOT }}')
        w.append(f'label: {{ id: {cid}, x: {x + 70}, y: 553, text: "{cap}", text_font: h_meta, text_color: 0xA6B0C6, width: 210, long_mode: DOT }}')
    return w


def _repouso(g):
    ic = g["g"]("nublado")
    return ["    - id: inicio\n      scrollable: false\n      bg_opa: TRANSP\n      widgets:\n",
            "        - obj:\n            { x: 0, y: 0, width: 1024, height: 600, " + LIMPO + ", clickable: true,\n"
            "              on_click: [lvgl.page.show: { id: ambientes, animation: MOVE_TOP, time: 450ms }],\n"
            "              widgets: [label: { id: lbl_rep_hora, align: CENTER, y: -64, text: \"--:--\", text_font: h_repouso, text_color: 0xF2F5FF },\n"
            f"                        label: {{ id: lbl_rep_ic, align: CENTER, x: -80, y: 142, text: \"{ic}\", text_font: h_ic_g, text_color: 0xFFD27A }},\n"
            "                        label: { id: lbl_rep_temp, align: CENTER, x: 52, y: 142, text: \"--\", text_font: h_ext, text_color: 0xF2F5FF },\n                        "
            + ",\n                        ".join(_faixa(g)) + "] }\n"]


def _botao(ident, x, acao, filhos):
    return (f"button: {{ id: {ident}, x: {x}, y: 12, width: 68, height: 106, pad_all: 0, radius: 16, bg_color: 0x000000, bg_opa: 28%, "
            f"border_width: 0, text_color: 0x7A859F, widgets: [{', '.join(filhos)}], on_click: [{acao}] }}")


def _cartao(g, n, r, x, y):
    gl = g["g"]
    kids = [_label(r["nome"], "h_nome", "0xC9D1E6", 18, 11, f"t{n}_nome", ", width: 150, long_mode: DOT"),
            _label("--" if r.get("temperatura") else "", "h_temp", "0xF2F5FF", 17, 33, f"t{n}_temp")]
    if r.get("umidade"):
        kids.append(f"obj: {{ id: t{n}_ch_u, x: 18, y: 99, width: 62, height: 22, {LIMPO}, clickable: false, widgets: ["
                    + _label(gl("umid"), "h_ic_s", "0x7A859F", 0, 1, f"t{n}_ch_u_i") + ", "
                    + _label("--", "h_meta", "0xA6B0C6", 18, 0, f"t{n}_ch_u_v") + "] }")
    if r.get("co2"):
        kids.append(f"obj: {{ id: t{n}_ch_c, x: 84, y: 105, width: 8, height: 8, radius: 4, bg_color: 0x7A859F, bg_opa: COVER, border_width: 0, clickable: false }}")
        kids.append(_label("CO2", "h_meta", "0x7A859F", 97, 99, f"t{n}_ch_c_i"))
        kids.append(_label("--", "h_meta", "0xF2F5FF", 130, 99, f"t{n}_ch_c_v"))
    luzes = _luzes(r)
    if luzes:
        alvo = ", ".join(luzes)
        estados = " || ".join(f"id({i}).state" for i in r["_luzes"])
        acao = (f"if: {{ condition: {{ lambda: 'return {estados};' }}, "
                f"then: [homeassistant.action: {{ action: homeassistant.turn_off, data: {{ entity_id: \"{alvo}\" }} }}], "
                f"else: [homeassistant.action: {{ action: homeassistant.turn_on, data: {{ entity_id: \"{alvo}\" }} }}] }}")
        kids.append(_botao(f"h{n}_lz", 178 if r["_tem_ar"] else 254, acao,
                           [f'label: {{ align: CENTER, text: "{gl("luz")}", text_font: h_ic_m }}']))
    if r["_tem_ar"]:
        if r.get("ar"):
            acao = f'homeassistant.action: {{ action: climate.toggle, data: {{ entity_id: "{r["ar"]}" }} }}'
        else:
            acao = f'homeassistant.action: {{ action: homeassistant.toggle, data: {{ entity_id: "{r["ar_toggle"]}" }} }}'
        kids.append(_botao(f"h{n}_ar", 254, acao, [f'label: {{ align: CENTER, y: -14, text: "{gl("ar")}", text_font: h_ic_m }}',
                                                   f'label: {{ id: h{n}_ar_t, align: CENTER, y: 22, text: "off", text_font: h_meta }}']))
    return (f"        - button:\n            {{ id: t{n}, x: {x}, y: {y}, width: 338, height: 132, pad_all: 0, {VIDRO}, scrollable: false,\n"
            f"              widgets: [{', '.join(kids)}], on_click: [lvgl.page.show: sala{n}] }}\n")


def _ambientes(g):
    gl, salas = g["g"], g["SALAS"]
    f = ["    - id: ambientes\n      scrollable: false\n      bg_opa: TRANSP\n      widgets:\n",
         f"        - obj:\n            {{ x: 0, y: 0, width: 324, height: 600, {LIMPO}, clickable: true, on_click: [{REPOUSO_ANIM}],\n"
         "              widgets: [" + ",\n                        ".join([
             _label("Boa noite", "h_saud", "0xFFB020", 32, 24, "lbl_saudacao"),
             _label("", "h_data", "0xA6B0C6", 32, 54, "lbl_data", ", width: 280, long_mode: DOT"),
             _label("--", "h_hora", "0xF2F5FF", 0, 46, "lbl_relogio_h", ", width: 324, text_align: CENTER"),
             _label("--", "h_hora", "0xF2F5FF", 0, 216, "lbl_relogio_m", ", width: 324, text_align: CENTER"),
             "obj: { x: 32, y: 412, width: 272, height: 1, bg_color: 0xFFFFFF, bg_opa: 14%, border_width: 0, clickable: false }",
             _label(gl("nublado"), "h_ic_g", "0xFFD27A", 32, 424, "lbl_clima_ic"),
             'label: { id: lbl_clima_temp, align: TOP_RIGHT, x: -22, y: 420, text: "--", text_font: h_ext, text_color: 0xF2F5FF }',
             _label("", "h_cond", "0xC9D1E6", 32, 504, "lbl_clima", ", width: 272, long_mode: DOT"),
             "obj: { x: 32, y: 544, width: 134, height: 40, pad_all: 0, scrollable: false, shadow_width: 0, radius: 20, bg_color: 0xFFFFFF, bg_opa: 8%, border_width: 1, border_color: 0xFFFFFF, border_opa: 15%, clickable: false }",
             "obj: { x: 170, y: 544, width: 134, height: 40, pad_all: 0, scrollable: false, shadow_width: 0, radius: 20, bg_color: 0xFFFFFF, bg_opa: 8%, border_width: 1, border_color: 0xFFFFFF, border_opa: 15%, clickable: false }",
             _label(gl("umid"), "h_ic_c", "0xA3E4FF", 46, 552),
             _label("--", "h_chip", "0xF2F5FF", 76, 553, "lbl_clima_umid"),
             _label(gl("vento"), "h_ic_c", "0xA3E4FF", 184, 552),
             _label("--", "h_chip", "0xF2F5FF", 214, 553, "lbl_clima_vento", ", width: 86, long_mode: DOT")]) + "] }\n"]
    vagas = [(324 + (i % 2) * 350, 18 + (i // 2) * 144) for i in range(8)]
    for n, r in enumerate(salas, 1):
        f.append(_cartao(g, n, r, *vagas[n - 1]))
    if len(salas) < 8:
        x, y = vagas[len(salas)]
        f.append(f"        - button:\n            {{ id: bt_amb_aj, x: {x}, y: {y}, width: 338, height: 132, {VIDRO}, text_color: 0xC9D1E6,\n"
                 f"              widgets: [label: {{ align: CENTER, x: -46, text: \"{gl('cfg')}\", text_font: h_ic_m }}, "
                 "label: { align: CENTER, x: 20, text: \"Ajustes\", text_font: h_nome }], on_click: [lvgl.page.show: ajustes] }\n")
    else:
        f.append(f"        - button: {{ x: 262, y: 24, width: 52, height: 48, widgets: [label: {{ align: CENTER, text: \"{gl('cfg')}\", text_font: h_ic_m }}], on_click: [lvgl.page.show: ajustes] }}\n")
    return f


def _amplia(txt):
    return re.sub(r"(?<![A-Za-z_])(x|y|width|height|radius|pad_all|pad_left): (-?\d+)(?![\d%.])",
                  lambda m: f"{m.group(1)}: {round(int(m.group(2)) * ESCALA)}", txt)


def _cartoes_script(salas):
    s = "  - id: atualiza_cartoes\n    then:\n"
    for n, r in enumerate(salas, 1):
        if _luzes(r):
            est = " || ".join(f"id({i}).state" for i in r["_luzes"])
            s += (f"      - lvgl.widget.update: {{ id: h{n}_lz, bg_color: !lambda 'return lv_color_hex(({est}) ? 0xFFB020 : 0x000000);', "
                  f"bg_opa: !lambda 'return ({est}) ? 1.0f : 0.28f;', text_color: !lambda 'return lv_color_hex(({est}) ? 0x0B0D12 : 0x7A859F);' }}\n")
        if not r["_tem_ar"]:
            continue
        if r.get("ar"):
            on = (f'(id(r{n}_ar).has_state() && id(r{n}_ar).state != "off" && id(r{n}_ar).state != "unavailable" '
                  f'&& id(r{n}_ar).state != "unknown")')
        else:
            on = f"id(r{n}_art).state"
        s += (f"      - lvgl.widget.update: {{ id: h{n}_ar, bg_color: !lambda 'return lv_color_hex({on} ? 0x40C4FF : 0x000000);', "
              f"bg_opa: !lambda 'return {on} ? 1.0f : 0.28f;', text_color: !lambda 'return lv_color_hex({on} ? 0x0B0D12 : 0x7A859F);' }}\n")
        s += (f"      - lvgl.label.update:\n          id: h{n}_ar_t\n          text: !lambda |-\n"
              f"            if (!({on})) return std::string(\"off\");\n"
              f"            return std::isnan(id(r{n}_sp).state) ? std::string(\"on\") : str_sprintf(\"%.0f°\", id(r{n}_sp).state);\n")
    return s


def preparar(g):
    """Ajusta sensores, paginas e scripts antes de montar o arquivo."""
    # os icones dos cartoes antigos deram lugar a botoes: cada mudanca de estado redesenha os botoes
    for lista in (g["BS"], g["TS"], g["SN"]):
        for i, bloco in enumerate(lista):
            dono = re.search(r"id: r\d+_(luz\d|led\d|ar|art|sp)\n", bloco)
            bloco = "".join(l for l in bloco.splitlines(True) if "_ic_luz," not in l and "_ic_ar," not in l)
            if dono:
                bloco = bloco.rstrip("\n") + "\n      - script.execute: atualiza_cartoes\n"
            lista[i] = bloco
    g["XS"] += _cartoes_script(g["SALAS"])
    paginas = []
    for frag in g["FRAGS"]:
        if frag.startswith("    - id: "):
            paginas.append([frag.split("\n", 1)[0][len("    - id: "):], [frag]])
        else:
            paginas[-1][1].append(frag)
    saida = []
    for pid, frags in paginas:
        if pid == "abertura":
            saida += frags
        elif pid == "inicio":
            saida += _repouso(g)
        elif pid == "ambientes":
            saida += _ambientes(g)
        else:
            cab = frags[0].replace("      widgets:\n", "      pad_left: 10\n      pad_right: 10\n      pad_top: 0\n      pad_bottom: 0\n      widgets:\n")
            # a roda de cores calcula a posicao do marcador em pixels
            corpo = ("".join(frags[1:]).replace("const float R = 160.0f;", "const float R = 200.0f;")
                     .replace("40 + R + dx - 15, 96 + R + dy - 15", "50 + R + dx - 19, 120 + R + dy - 19"))
            # o cabecalho (pad) ja esta na escala final: so o conteudo e ampliado
            saida.append(cab + _amplia(corpo))
    g["FRAGS"][:] = saida
    g["CLOCKS"].remove("hc_ambientes")
    g["CLOCKS"].append("lbl_rep_hora")


TURBO = """    advanced:
      execute_from_psram: true
    sdkconfig_options:
      CONFIG_CACHE_L2_CACHE_256KB: y
      CONFIG_CACHE_L2_CACHE_LINE_128B: y
"""

# medicao: tempo de cada quadro desenhado, quadros por intervalo e memoria livre (so com --diagnostico)
DIAG = """      - lambda: |-
          lv_display_add_event_cb(lv_display_get_default(), [](lv_event_t *e) { id(perf_t0) = millis(); }, LV_EVENT_REFR_START, nullptr);
          lv_display_add_event_cb(lv_display_get_default(), [](lv_event_t *e) {
            uint32_t d = millis() - id(perf_t0); id(perf_n)++; id(perf_soma) += d; if (d > id(perf_max)) id(perf_max) = d; }, LV_EVENT_REFR_READY, nullptr);
          lv_display_add_event_cb(lv_display_get_default(), [](lv_event_t *e) { id(perf_r0) = micros(); }, LV_EVENT_RENDER_START, nullptr);
          lv_display_add_event_cb(lv_display_get_default(), [](lv_event_t *e) { id(perf_render) += micros() - id(perf_r0); }, LV_EVENT_RENDER_READY, nullptr);
          lv_display_add_event_cb(lv_display_get_default(), [](lv_event_t *e) { id(perf_f0) = micros(); }, LV_EVENT_FLUSH_START, nullptr);
          lv_display_add_event_cb(lv_display_get_default(), [](lv_event_t *e) { id(perf_flush) += micros() - id(perf_f0); }, LV_EVENT_FLUSH_FINISH, nullptr);
"""
DIAG_GLOBAIS = "".join(f"  - {{ id: {n}, type: uint32_t, initial_value: '0' }}\n"
                       for n in ("perf_t0", "perf_n", "perf_soma", "perf_max", "perf_r0", "perf_render", "perf_f0", "perf_flush"))
DIAG_INTERVALOS = """interval:
  - interval: 6s
    then:
      - if:
          condition: { lvgl.page.is_showing: inicio }
          then: [lvgl.page.show: { id: ambientes, animation: MOVE_TOP, time: 450ms }]
          else: [lvgl.page.show: { id: inicio, animation: MOVE_BOTTOM, time: 450ms }]
  - interval: 2s
    then:
      - lambda: |-
          ESP_LOGW("perf", "quadros=%u media=%ums max=%ums desenho=%ums envio=%ums interna=%uKB psram=%uKB", (unsigned) id(perf_n),
                   (unsigned) (id(perf_n) ? id(perf_soma) / id(perf_n) : 0), (unsigned) id(perf_max),
                   (unsigned) (id(perf_render) / 1000), (unsigned) (id(perf_flush) / 1000),
                   (unsigned) (heap_caps_get_free_size(MALLOC_CAP_INTERNAL) / 1024), (unsigned) (heap_caps_get_free_size(MALLOC_CAP_SPIRAM) / 1024));
          id(perf_n) = 0; id(perf_soma) = 0; id(perf_max) = 0; id(perf_render) = 0; id(perf_flush) = 0;
  - interval: 1s"""


def _hardware(turbo=False):
    with open(os.path.join(AQUI, "p4_init.json"), encoding="utf-8") as arq:
        init = json.load(arq)
    linhas = []
    for cmd, dados, espera in init:
        if cmd in (0x11, 0x29, 0x3A):      # sleep-out, display-on e formato de pixel: o ESPHome ja envia
            continue
        linhas.append("      - [" + ", ".join(f"0x{b:02X}" for b in [cmd] + dados) + "]")
        if espera:
            linhas.append(f"      - delay {espera}ms")
    esp = """esp32:
  variant: esp32p4
  engineering_sample: false
  flash_size: 16MB
  cpu_frequency: @CPU@
  framework:
    type: esp-idf
@TURBO@
psram:
  speed: 200MHz

esp_ldo:
  - { channel: 3, voltage: 2.5V }

# Wi-Fi: o P4 nao tem radio; usa o ESP32-C6 da placa por SDIO.
esp32_hosted:
  variant: esp32c6
  reset_pin: GPIO54
  cmd_pin: GPIO19
  clk_pin: GPIO18
  d0_pin: GPIO14
  d1_pin: GPIO15
  d2_pin: GPIO16
  d3_pin: GPIO17
  active_high: true
""".replace("@CPU@", "400MHz" if turbo else "360MHz").replace("@TURBO@", TURBO if turbo else "")
    perif = """i2c:
  sda: GPIO7
  scl: GPIO8
  scan: true

# Tela JD9165 1024x600: sequencia de inicializacao extraida do firmware de fabrica desta placa.
display:
  - platform: mipi_dsi
    id: tela
    model: CUSTOM
    dimensions: { width: 1024, height: 600 }
    color_order: RGB
    reset_pin: GPIO27
    pclk_frequency: 52MHz
    lane_bit_rate: 750Mbps
    hsync_pulse_width: 24
    hsync_back_porch: 136
    hsync_front_porch: 160
    vsync_pulse_width: 2
    vsync_back_porch: 21
    vsync_front_porch: 12
    update_interval: never
    auto_clear_enabled: false
    init_sequence:
      - delay 120ms
""" + "\n".join(linhas) + """

output:
  - { platform: ledc, id: luz_tela, pin: GPIO23, frequency: 20000Hz }

touchscreen:
  - platform: gt911
    id: toque
    interrupt_pin: GPIO21
    reset_pin: GPIO22
    on_release:
      - if:
          condition: lvgl.is_paused
          then:
            - lvgl.resume:
            - script.execute: aplica_ajustes
            - lvgl.page.show: inicio
            - lvgl.widget.redraw:
"""
    return esp, perif


MARE_LUA_TS = """  - platform: homeassistant
    id: st_mare_prox
    entity_id: sensor.mare_proxima
    on_value:
      - lvgl.label.update:
          id: lbl_rep_mare_c
          text: !lambda |-
            if (x.size() < 7 || x == "unknown" || x == "unavailable") return std::string("sem dados");
            const bool cheia = x.rfind("cheia", 0) == 0;
            return std::string(cheia ? "Enchendo  ·  cheia " : "Vazando  ·  baixa ") + x.substr(x.find(' ') + 1);
  - platform: homeassistant
    id: st_lua_fase
    entity_id: sensor.lua_fase
    on_value:
      - lvgl.label.update:
          id: lbl_rep_lua
          text: !lambda |-
            static const char *k[] = {"nova", "crescente_inicial", "quarto_crescente", "crescente_final", "cheia", "minguante_inicial", "quarto_minguante", "minguante_final"};
            static const char *v[] = {"Lua nova", "Crescente", "Quarto crescente", "Gibosa crescente", "Lua cheia", "Gibosa minguante", "Quarto minguante", "Minguante"};
            for (int i = 0; i < 8; i++) if (x == k[i]) return std::string(v[i]);
            return std::string("--");
      - lvgl.label.update:
          id: lbl_rep_lua_i
          text: !lambda |-
            // hemisferio sul: a parte iluminada da lua crescente fica a esquerda (icones espelhados)
            static const char *k[] = {"nova", "crescente_inicial", "quarto_crescente", "crescente_final", "cheia", "minguante_inicial", "quarto_minguante", "minguante_final"};
            static const char *g[] = {"\\U000F0F64", "\\U000F0F65", "\\U000F0F63", "\\U000F0F66", "\\U000F0F62", "\\U000F0F68", "\\U000F0F61", "\\U000F0F67"};
            for (int i = 0; i < 8; i++) if (x == k[i]) return std::string(g[i]);
            return std::string("\\U000F0F62");
"""

MARE_LUA_SN = """  - platform: homeassistant
    id: st_mare_alt
    entity_id: sensor.mare_altura
    on_value:
      - lvgl.label.update:
          id: lbl_rep_mare
          text: !lambda |-
            if (std::isnan(x)) return std::string("--");
            std::string t = str_sprintf("%.1f m", x);
            for (auto &c : t) if (c == '.') c = ',';
            return t;
  - platform: homeassistant
    id: st_lua_ilum
    entity_id: sensor.lua_iluminacao
    on_value:
      - lvgl.label.update: { id: lbl_rep_lua_c, text: !lambda 'return str_sprintf("%.0f%% iluminada", x);' }
"""


def _fontes(g):
    gl, bpp = g["GLYPHS"], g["args"].bpp
    t = ""
    for ident, peso, tam in (("h_saud", 700, 20), ("h_data", 500, 18), ("h_nome", 700, 17), ("h_meta", 500, 15),
                             ("h_temp", 300, 52), ("h_ext", 300, 70)):
        t += f'  - {{ file: "gfonts://Inter@{peso}", id: {ident}, size: {tam}, bpp: {bpp}, glyphsets: [GF_Latin_Core] }}\n'
    for ident, peso, tam in (("h_cond", 500, 22), ("h_chip", 600, 20), ("h_chipb", 600, 22)):
        t += f'  - {{ file: "gfonts://Inter@{peso}", id: {ident}, size: {tam}, bpp: {bpp}, glyphsets: [GF_Latin_Core] }}\n'
    for ident, tam in (("h_hora", 192), ("h_repouso", 290)):
        t += f'  - {{ file: "gfonts://Inter@200", id: {ident}, size: {tam}, bpp: 4, glyphs: "0123456789:-" }}\n'
    for ident, tam in (("h_ic_s", 17), ("h_ic_c", 22), ("h_ic_r", 30), ("h_ic_m", 28), ("h_ic_g", 64)):
        t += f'  - {{ file: "fontes/mdi.ttf", id: {ident}, size: {tam}, bpp: {bpp}, glyphs: [{gl}] }}\n'
    return t


def _instala(objs, som):
    if not som:
        return f"fluido::instala({{{objs}}});"
    return ("id(amp).turn_on();\n          "
            f"fluido::instala({{{objs}}}, []() {{ if (id(som_toque).state) id(alto_falante).play(fluido::clique_dados(), fluido::CLIQUE_BYTES); }});")


# Audio da placa: codec ES8311 (I2C) + amplificador (GPIO11); o microfone fica em GPIO48, ainda sem uso
SOM = """i2s_audio:
  - { id: barramento_audio, i2s_lrclk_pin: GPIO10, i2s_bclk_pin: GPIO12, i2s_mclk_pin: GPIO13 }

audio_dac:
  - { platform: es8311, id: codec, bits_per_sample: 16bit, sample_rate: 16000 }

speaker:
  - platform: i2s_audio
    id: alto_falante
    i2s_audio_id: barramento_audio
    i2s_dout_pin: GPIO9
    dac_type: external
    audio_dac: codec
    sample_rate: 16000
    bits_per_sample: 16bit
    channel: left
    timeout: 2s

switch:
  - platform: template
    id: som_toque
    name: Som de toque
    icon: mdi:volume-high
    optimistic: true
    restore_mode: RESTORE_DEFAULT_ON

"""


def finalizar(g, txt):
    """Troca o hardware do 800x480 pelo do P4 e ajusta o que depende do tamanho da tela."""
    def troca(antigo, novo):
        nonlocal txt
        assert antigo in txt, "trecho nao encontrado: " + antigo[:60]
        txt = txt.replace(antigo, novo, 1)

    def bloco(inicio, fim, novo):
        nonlocal txt
        a, b = txt.index(inicio), txt.index(fim)
        txt = txt[:a] + novo + txt[b:]

    esp, perif = _hardware(g["args"].turbo)
    troca("# Placa: Waveshare ESP32-S3-Touch-LCD 800x480 (ESP32-S3 N16R8, tela RGB, toque GT911, expansor CH422G).",
          "# Placa: Guition JC1060P470 (ESP32-P4 + ESP32-C6, tela MIPI-DSI 1024x600, toque GT911).")
    troca("  platformio_options:\n    board_build.flash_mode: dio\n", "")
    bloco("esp32:\n", "logger:\n", esp + "\n")
    bloco("i2c:\n", "time:\n", perif + "\n")
    # o scan do C6 (firmware de fabrica antigo) volta vazio: conecta direto na rede, sem procurar antes
    troca("  password: !secret wifi_password\n  ap:\n", "  password: !secret wifi_password\n  fast_connect: true\n  ap:\n")
    troca("id: img_fundo, type: RGB565, resize: 800x480", "id: img_fundo, type: RGB565, resize: 1024x600")
    troca('file: "fundos/fundo.png"', 'file: "fundos/%s"' % g["args"].fundo)
    troca("font:\n", "font:\n" + _fontes(g))
    # brilho pelo backlight de verdade (PWM), sem escurecer a imagem
    troca("      - lvgl.widget.update: { id: ov_escuro, bg_opa: !lambda '" + g["OPA"] + "' }\n",
          "      - lvgl.widget.update: { id: ov_escuro, bg_opa: TRANSP }\n"
          "      - output.set_level: { id: luz_tela, level: !lambda 'return id(n_brilho).state / 100.0f;' }\n")
    troca("            - delay: 300ms\n            - lvgl.pause:", "            - output.turn_off: luz_tela\n            - delay: 300ms\n            - lvgl.pause:")
    troca("  buffer_size: 100%\n", "  buffer_size: %s\n" % g["args"].buffer)
    troca("x: 0, y: 0, width: 800, height: 480, bg_color: 0x000000", "x: 0, y: 0, width: 1024, height: 600, bg_color: 0x000000")
    # volta ao repouso com a transicao inversa, conferindo a cada segundo
    troca("interval:\n  - interval: 5s", DIAG_INTERVALOS if g["args"].diagnostico else "interval:\n  - interval: 1s")
    if g["args"].diagnostico:
        troca("      - lambda: 'id(ui_pronta) = true;'\n", "      - lambda: 'id(ui_pronta) = true;'\n" + DIAG)
        troca("globals:\n", "globals:\n" + DIAG_GLOBAIS)
    troca("          then: [lvgl.page.show: inicio]\n", f"          then: [{REPOUSO_ANIM}]\n")
    # o repouso acompanha o clima
    marca = "      - lvgl.label.update:\n          id: lbl_clima_ic\n"
    a = txt.index(marca)
    b = txt.index("  - platform: wifi_info", a)
    txt = txt[:b] + txt[a:b].replace("lbl_clima_ic", "lbl_rep_ic") + txt[b:]
    # o icone do repouso tambem troca dia/noite quando o sol nasce ou se poe
    i_sol = txt.index("    id: st_sol")
    a2 = txt.index("      - lvgl.label.update:\n          id: lbl_clima_ic\n", i_sol)
    b2 = txt.index("\nsensor:\n", a2) + 1
    txt = txt[:b2] + txt[a2:b2].replace("lbl_clima_ic", "lbl_rep_ic") + txt[b2:]
    linha = """      - lvgl.label.update: { id: lbl_clima_temp, text: !lambda 'return str_sprintf("%.0f°", x);' }\n"""
    troca(linha, linha + linha.replace("lbl_clima_temp", "lbl_rep_temp"))
    # hora (em cima) e minutos (embaixo) na coluna do menu
    txt = re.sub(r"( *)- lvgl\.label\.update: \{ id: lbl_relogio, text: !lambda 'return id\(relogio\)\.now\(\)\.strftime\(\"%H:%M\"\);' \}",
                 lambda m: (m.group(1) + '- lvgl.label.update: { id: lbl_relogio_h, text: !lambda \'return id(relogio).now().strftime("%H");\' }\n'
                            + m.group(1) + '- lvgl.label.update: { id: lbl_relogio_m, text: !lambda \'return id(relogio).now().strftime("%M");\' }'), txt)
    assert "id: lbl_relogio," not in txt, "relogio nao trocado"
    # repouso: umidade, mare e lua
    troca("    id: st_clima_umid\n    entity_id: \"" + g["args"].clima + "\"\n    attribute: humidity\n    on_value:\n",
          "    id: st_clima_umid\n    entity_id: \"" + g["args"].clima + "\"\n    attribute: humidity\n    on_value:\n"
          "      - lvgl.label.update: { id: lbl_rep_umid, text: !lambda 'return str_sprintf(\"%.0f%%\", x);' }\n")
    troca("  - platform: wifi_info\n", MARE_LUA_TS + "  - platform: wifi_info\n")
    troca("  - platform: wifi_signal\n    id: sinal\n", MARE_LUA_SN + "  - platform: wifi_signal\n    id: sinal\n")
    troca('"ESP32-S3  ·  16 MB flash  ·  8 MB PSRAM"', '"ESP32-P4  ·  16 MB flash  ·  32 MB PSRAM"')
    troca("  ·  800 × 480", "  ·  1024 × 600")
    troca("KB livres de 8 MB", "KB livres de 32 MB")
    if g["args"].fluido:
        # entrada em cascata e toque com transicao (fluido.h); a tela deixa de ser arrastada inteira
        txt = re.sub(r"animation: MOVE_(TOP|BOTTOM), time: 450ms", "animation: NONE", txt)
        paginas = re.findall(r"^    - id: (\w+)$", txt[txt.index("  pages:\n"):], re.M)
        objs = ", ".join(f"id({p})->obj" for p in paginas if p != "abertura")
        troca("  on_boot:\n", "  includes: [fluido.h]\n  on_boot:\n")
        troca("      - lambda: 'id(ui_pronta) = true;'\n",
              f"      - lambda: 'id(ui_pronta) = true;'\n      - lambda: |-\n          {_instala(objs, g['args'].som)}\n")
        if g["args"].som:
            troca("output:\n", "output:\n  - { platform: gpio, id: amp, pin: GPIO11 }\n")
            troca("touchscreen:\n", SOM + "touchscreen:\n")
    return txt
