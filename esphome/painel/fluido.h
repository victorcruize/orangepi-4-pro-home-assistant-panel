// Movimento e vidro do painel P4 (opcao --fluido do gerar_painel.py).
// Em vez de arrastar a tela inteira (1024x600 redesenhado a cada quadro), a pagina troca na hora e
// so os blocos sobem em cascata: a resposta e imediata e a area redesenhada e pequena.
#pragma once
#include <initializer_list>
#include <cmath>
#include <lvgl.h>

namespace fluido {

static constexpr int SUBIDA = 28;       // px percorridos na entrada
static constexpr uint32_t ENTRADA = 260; // ms de cada bloco
static constexpr uint32_t PASSO = 28;    // ms entre um bloco e o seguinte

static lv_style_t solto, apertado;
static void (*ao_tocar)() = nullptr;

// clique: 14 ms de senoide em 1,9 kHz com queda rapida (PCM 16 bit mono, 16 kHz)
static constexpr int AMOSTRAS = 224;
static int16_t clique[AMOSTRAS];

static void gera_clique() {
  for (int i = 0; i < AMOSTRAS; i++) {
    const float t = i / 16000.0f;
    clique[i] = (int16_t) (9000.0f * std::sin(6.2831853f * 1900.0f * t) * std::exp(-t * 420.0f));
  }
}
static const uint8_t *clique_dados() { return reinterpret_cast<const uint8_t *>(clique); }
static constexpr size_t CLIQUE_BYTES = AMOSTRAS * sizeof(int16_t);

static void soa(lv_event_t *e) {
  if (ao_tocar != nullptr) ao_tocar();
}

static void desloca(void *o, int32_t v) { lv_obj_set_style_translate_y((lv_obj_t *) o, v, LV_PART_MAIN); }

static void entra(lv_event_t *e) {
  lv_obj_t *alvo = (lv_obj_t *) lv_event_get_user_data(e);
  // tela com um unico bloco (repouso): anima o conteudo dele
  if (lv_obj_get_child_count(alvo) == 1) alvo = lv_obj_get_child(alvo, 0);
  const uint32_t n = lv_obj_get_child_count(alvo);
  for (uint32_t i = 0; i < n; i++) {
    lv_anim_t a;
    lv_anim_init(&a);
    lv_anim_set_var(&a, lv_obj_get_child(alvo, i));
    lv_anim_set_exec_cb(&a, desloca);
    lv_anim_set_values(&a, SUBIDA, 0);
    lv_anim_set_duration(&a, ENTRADA);
    lv_anim_set_delay(&a, (i < 9 ? i : 9) * PASSO);
    lv_anim_set_path_cb(&a, lv_anim_path_ease_out);
    lv_anim_start(&a);
  }
}

static void veste(lv_obj_t *o) {
  if (lv_obj_check_type(o, &lv_button_class)) {
    lv_obj_add_style(o, &solto, LV_PART_MAIN);
    lv_obj_add_style(o, &apertado, (lv_style_selector_t) LV_PART_MAIN | (lv_style_selector_t) LV_STATE_PRESSED);
    lv_obj_add_event_cb(o, soa, LV_EVENT_CLICKED, nullptr);
    // cartoes grandes: luz vinda de cima, como um vidro
    if (lv_obj_get_style_width(o, LV_PART_MAIN) >= 300) {
      lv_obj_set_style_bg_opa(o, 36, LV_PART_MAIN);
      lv_obj_set_style_bg_grad_dir(o, LV_GRAD_DIR_VER, LV_PART_MAIN);
      lv_obj_set_style_bg_grad_color(o, lv_color_white(), LV_PART_MAIN);
      lv_obj_set_style_bg_grad_opa(o, 70, LV_PART_MAIN);
    }
  }
  for (uint32_t i = 0; i < lv_obj_get_child_count(o); i++) veste(lv_obj_get_child(o, i));
}

static void instala(std::initializer_list<lv_obj_t *> paginas, void (*tocar)() = nullptr) {
  ao_tocar = tocar;
  gera_clique();
  static const lv_style_prop_t props[] = {LV_STYLE_TRANSLATE_Y, LV_STYLE_BG_OPA, (lv_style_prop_t) 0};
  static lv_style_transition_dsc_t volta, ida;
  lv_style_transition_dsc_init(&ida, props, lv_anim_path_ease_out, 80, 0, nullptr);
  lv_style_transition_dsc_init(&volta, props, lv_anim_path_ease_out, 240, 0, nullptr);
  lv_style_init(&solto);
  lv_style_set_transition(&solto, &volta);
  lv_style_init(&apertado);
  lv_style_set_transition(&apertado, &ida);
  lv_style_set_translate_y(&apertado, 3);
  lv_style_set_bg_opa(&apertado, 80);
  for (lv_obj_t *p : paginas) {
    veste(p);
    lv_obj_add_event_cb(p, entra, LV_EVENT_SCREEN_LOAD_START, p);
  }
}

}  // namespace fluido
