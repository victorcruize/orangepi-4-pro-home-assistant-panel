// Zectrix Note4C - painel e-paper 4 cores (SSD2683, 400x300, 2 bpp).
// Ciclo: acorda -> Wi-Fi -> baixa imagem pronta do Pi -> atualiza tela -> dorme.
#pragma once
#include <cstring>
#include <string>
#include <vector>
#include "esphome/components/wifi/wifi_component.h"
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_http_client.h"
#include "esp_sleep.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

namespace note4c {

static const char *const TAG = "note4c";
constexpr gpio_num_t PIN_DC = GPIO_NUM_10, PIN_CS = GPIO_NUM_11, PIN_SCK = GPIO_NUM_12,
                     PIN_MOSI = GPIO_NUM_13, PIN_RST = GPIO_NUM_9, PIN_BUSY = GPIO_NUM_8,
                     PIN_EPD_PWR = GPIO_NUM_6, PIN_VBAT = GPIO_NUM_17,
                     PIN_LED = GPIO_NUM_3;  // LED verde: anodo em 3V3, acende com nivel baixo
constexpr int W = 400, H = 300, ROW = W * 2 / 8, SIZE = ROW * H;  // 100 B/linha, 30000 B

static spi_device_handle_t spi = nullptr;

inline void hold_level(gpio_num_t pin, int level) {
  gpio_hold_dis(pin);
  gpio_set_direction(pin, GPIO_MODE_OUTPUT);
  gpio_set_level(pin, level);
  gpio_hold_en(pin);
}

inline void tx(const uint8_t *buf, size_t len, int dc) {
  gpio_set_level(PIN_DC, dc);
  gpio_set_level(PIN_CS, 0);
  spi_transaction_t t = {};
  t.length = 8 * len;
  t.tx_buffer = buf;
  spi_device_polling_transmit(spi, &t);
  gpio_set_level(PIN_CS, 1);
}
inline void cmd(uint8_t c, int arg = -1) {
  tx(&c, 1, 0);
  if (arg >= 0) { uint8_t a = (uint8_t) arg; tx(&a, 1, 1); }
}

// BUSY: nivel 0 = ocupado. Devolve false em timeout.
inline bool busy_wait(uint32_t timeout_ms) {
  uint32_t t = 0;
  while (gpio_get_level(PIN_BUSY) == 0) {
    vTaskDelay(pdMS_TO_TICKS(20));
    t += 20;
    if (t >= timeout_ms) { ESP_LOGE(TAG, "BUSY timeout"); return false; }
  }
  return true;
}

inline void hw_init() {
  hold_level(PIN_LED, 1);  // apaga o LED verde (ativo em baixo)
  hold_level(PIN_VBAT, 1);
  hold_level(PIN_EPD_PWR, 1);
  gpio_config_t o = {};
  o.mode = GPIO_MODE_OUTPUT;
  o.pin_bit_mask = (1ULL << PIN_DC) | (1ULL << PIN_CS) | (1ULL << PIN_RST);
  gpio_config(&o);
  gpio_config_t i = {};
  i.mode = GPIO_MODE_INPUT;
  i.pin_bit_mask = 1ULL << PIN_BUSY;
  gpio_config(&i);
  gpio_set_level(PIN_CS, 1);
  gpio_set_level(PIN_RST, 1);

  spi_bus_config_t b = {};
  b.mosi_io_num = PIN_MOSI; b.miso_io_num = -1; b.sclk_io_num = PIN_SCK;
  b.quadwp_io_num = -1; b.quadhd_io_num = -1; b.max_transfer_sz = ROW * 4;
  spi_bus_initialize(SPI3_HOST, &b, SPI_DMA_CH_AUTO);
  spi_device_interface_config_t d = {};
  d.clock_speed_hz = 20 * 1000 * 1000; d.mode = 0; d.spics_io_num = -1; d.queue_size = 4;
  spi_bus_add_device(SPI3_HOST, &d, &spi);
}

inline void panel_reset() {
  vTaskDelay(pdMS_TO_TICKS(10));
  gpio_set_level(PIN_RST, 1); vTaskDelay(pdMS_TO_TICKS(10));
  gpio_set_level(PIN_RST, 0); vTaskDelay(pdMS_TO_TICKS(20));
  gpio_set_level(PIN_RST, 1); vTaskDelay(pdMS_TO_TICKS(10));
  busy_wait(120000);
  cmd(0xE9, 0x01);  // init OTP (painel 4 cores)
}

// Envia o quadro (30000 B, 2 bpp, MSB primeiro; 0=preto 1=branco 2=amarelo 3=vermelho) e atualiza.
inline void show(const uint8_t *img) {
  panel_reset();
  cmd(0x10);
  busy_wait(120000);
  for (int y = 0; y < H; y++) {
    tx(img + y * ROW, ROW, 1);
    if ((y & 15) == 15) vTaskDelay(1);
  }
  cmd(0x04); busy_wait(120000); vTaskDelay(pdMS_TO_TICKS(10));
  cmd(0x12, 0x00); vTaskDelay(pdMS_TO_TICKS(10)); busy_wait(120000);  // refresh (~15-25 s)
  cmd(0x02, 0x00); busy_wait(120000);
  vTaskDelay(pdMS_TO_TICKS(20));
  cmd(0x07, 0xA5);  // deep sleep do controlador
  hold_level(PIN_EPD_PWR, 0);
}

// Faixas de teste: preto | branco | vermelho | amarelo
inline void test_pattern(uint8_t *img) {
  const uint8_t c[4] = {0x00, 0x55, 0xFF, 0xAA};  // preto, branco, vermelho, amarelo
  for (int y = 0; y < H; y++)
    for (int x = 0; x < ROW; x++) img[y * ROW + x] = c[x * 4 / ROW];
}

struct Download { uint8_t *buf; int len; };
inline esp_err_t on_http(esp_http_client_event_t *e) {
  Download *d = (Download *) e->user_data;
  if (e->event_id == HTTP_EVENT_ON_DATA && d->len + e->data_len <= SIZE) {
    memcpy(d->buf + d->len, e->data, e->data_len);
    d->len += e->data_len;
  }
  return ESP_OK;
}

// GET com token; true se vieram exatamente SIZE bytes.
inline bool fetch(const std::string &url, const std::string &token, int bat_mv, uint8_t *img) {
  std::string full = url + "?bat=" + std::to_string(bat_mv);
  Download d{img, 0};
  esp_http_client_config_t c = {};
  c.url = full.c_str(); c.event_handler = on_http; c.user_data = &d; c.timeout_ms = 15000;
  esp_http_client_handle_t h = esp_http_client_init(&c);
  esp_http_client_set_header(h, "Authorization", ("Bearer " + token).c_str());
  esp_err_t r = esp_http_client_perform(h);
  int st = esp_http_client_get_status_code(h);
  esp_http_client_cleanup(h);
  ESP_LOGI(TAG, "HTTP %d, %d bytes (err=%d)", st, d.len, (int) r);
  return r == ESP_OK && st == 200 && d.len == SIZE;
}

// Dorme: timer + botoes (GPIO0 e GPIO18, ativo em nivel baixo).
inline void sleep_now(uint64_t seconds) {
  hold_level(PIN_VBAT, 1);
  hold_level(PIN_LED, 1);
  gpio_deep_sleep_hold_en();  // mantem VBAT/LED/energia do EPD durante o deep sleep
  esp_sleep_enable_timer_wakeup(seconds * 1000000ULL);
  esp_sleep_enable_ext1_wakeup_io((1ULL << 0) | (1ULL << 18), ESP_EXT1_WAKEUP_ANY_LOW);
  esp_deep_sleep_start();
}

struct Job { std::string url, token; int mv; };
inline void cycle_task(void *p) {
  Job *j = (Job *) p;
  static uint8_t img[SIZE];
  hw_init();
  bool ok = false;
  for (int i = 0; i < 250 && !esphome::wifi::global_wifi_component->is_connected(); i++)
    vTaskDelay(pdMS_TO_TICKS(100));
  if (esphome::wifi::global_wifi_component->is_connected()) ok = fetch(j->url, j->token, j->mv, img);
  if (!ok) test_pattern(img);
  show(img);
  ESP_LOGI(TAG, "tela atualizada (%s), dormindo", ok ? "imagem do Pi" : "padrao de teste");
  sleep_now(ok ? 1800 : 300);
}
inline void start(const char *url, const char *token, int mv) {
  xTaskCreate(cycle_task, "n4c", 8192, new Job{url, token, mv}, 5, nullptr);
}

}  // namespace note4c
