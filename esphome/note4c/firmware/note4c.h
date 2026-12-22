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
#include "esp_netif.h"
#include "esp_random.h"
#include "esp_attr.h"
#include "mbedtls/md.h"
#include "lwip/sockets.h"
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

// ---- achar o Pi sem depender do IP -------------------------------------------------------------
// O endereco do Pi pode mudar (DHCP). Quem quer a senha precisa antes provar que a conhece:
// GET /ola?n=<nonce> -> HMAC-SHA256(token, "ola:" + nonce). So entao o token e enviado.
RTC_DATA_ATTR static char ultimo_host[16] = "";  // sobrevive ao deep sleep

struct Texto { char b[128]; int len; };
inline esp_err_t on_texto(esp_http_client_event_t *e) {
  Texto *t = (Texto *) e->user_data;
  if (e->event_id == HTTP_EVENT_ON_DATA && t->len + e->data_len < (int) sizeof(t->b)) {
    memcpy(t->b + t->len, e->data, e->data_len);
    t->len += e->data_len;
  }
  return ESP_OK;
}

inline bool e_o_pi(const std::string &host, int porta, const std::string &token) {
  char nonce[33];
  for (int i = 0; i < 4; i++) snprintf(nonce + i * 8, 9, "%08lx", (unsigned long) esp_random());
  std::string msg = std::string("ola:") + nonce;
  uint8_t mac[32];
  if (mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), (const uint8_t *) token.data(), token.size(),
                      (const uint8_t *) msg.data(), msg.size(), mac) != 0) return false;
  char esperado[65];
  for (int i = 0; i < 32; i++) snprintf(esperado + i * 2, 3, "%02x", mac[i]);
  std::string url = "http://" + host + ":" + std::to_string(porta) + "/ola?n=" + nonce;
  Texto t{{0}, 0};
  esp_http_client_config_t c = {};
  c.url = url.c_str(); c.event_handler = on_texto; c.user_data = &t; c.timeout_ms = 3000;
  esp_http_client_handle_t h = esp_http_client_init(&c);
  esp_err_t r = esp_http_client_perform(h);
  int st = esp_http_client_get_status_code(h);
  esp_http_client_cleanup(h);
  return r == ESP_OK && st == 200 && t.len == 64 && memcmp(t.b, esperado, 64) == 0;
}

// Varre a /24 procurando a porta do painel, em lotes pequenos (o lwIP tem poucos sockets).
inline std::string procura_pi(int porta, const std::string &token) {
  esp_netif_ip_info_t ip;
  esp_netif_t *n = esp_netif_get_handle_from_ifkey("WIFI_STA_DEF");
  if (n == nullptr || esp_netif_get_ip_info(n, &ip) != ESP_OK) return "";
  const uint32_t meu = ntohl(ip.ip.addr), rede = meu & 0xFFFFFF00u;
  constexpr int LOTE = 6;
  for (int base = 1; base < 255; base += LOTE) {
    int fd[LOTE];
    fd_set escrita;
    FD_ZERO(&escrita);
    int maior = -1;
    for (int k = 0; k < LOTE; k++) {
      fd[k] = -1;
      const uint32_t alvo = rede | (uint32_t) (base + k);
      if (base + k > 254 || alvo == meu) continue;
      int s = socket(AF_INET, SOCK_STREAM, IPPROTO_IP);
      if (s < 0) continue;
      fcntl(s, F_SETFL, fcntl(s, F_GETFL, 0) | O_NONBLOCK);
      sockaddr_in a = {};
      a.sin_family = AF_INET; a.sin_port = htons(porta); a.sin_addr.s_addr = htonl(alvo);
      connect(s, (sockaddr *) &a, sizeof(a));
      fd[k] = s; FD_SET(s, &escrita);
      if (s > maior) maior = s;
    }
    timeval tv = {0, 350000};
    vTaskDelay(pdMS_TO_TICKS(350));  // da tempo de todos responderem antes de conferir
    tv.tv_usec = 0;
    if (maior >= 0) select(maior + 1, nullptr, &escrita, nullptr, &tv);
    std::vector<std::string> abertos;
    for (int k = 0; k < LOTE; k++) {
      if (fd[k] < 0) continue;
      int erro = 1;
      socklen_t tam = sizeof(erro);
      if (FD_ISSET(fd[k], &escrita) && getsockopt(fd[k], SOL_SOCKET, SO_ERROR, &erro, &tam) == 0 && erro == 0) {
        in_addr a;
        a.s_addr = htonl(rede | (uint32_t) (base + k));
        abertos.push_back(inet_ntoa(a));
      }
      close(fd[k]);
    }
    for (auto &h : abertos)
      if (e_o_pi(h, porta, token)) return h;
  }
  return "";
}

// Baixa a imagem: ultimo endereco que funcionou, o gravado no firmware e, por fim, uma busca na rede.
inline bool baixa(const std::string &url, const std::string &token, int bat_mv, uint8_t *img) {
  const size_t a = url.find("//") + 2, p = url.find(':', a), b = url.find('/', p);
  const std::string gravado = url.substr(a, p - a), resto = url.substr(b);
  const int porta = atoi(url.substr(p + 1, b - p - 1).c_str());
  auto tenta = [&](const std::string &h) {
    if (h.empty() || !e_o_pi(h, porta, token)) return false;
    if (!fetch("http://" + h + ":" + std::to_string(porta) + resto, token, bat_mv, img)) return false;
    snprintf(ultimo_host, sizeof(ultimo_host), "%s", h.c_str());
    return true;
  };
  if (tenta(ultimo_host) || tenta(gravado)) return true;
  ESP_LOGW(TAG, "Pi fora do endereco conhecido, procurando na rede");
  return tenta(procura_pi(porta, token));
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
  if (esphome::wifi::global_wifi_component->is_connected()) ok = baixa(j->url, j->token, j->mv, img);
  if (!ok) test_pattern(img);
  show(img);
  ESP_LOGI(TAG, "tela atualizada (%s), dormindo", ok ? "imagem do Pi" : "padrao de teste");
  sleep_now(ok ? 1800 : 300);
}
inline void start(const char *url, const char *token, int mv) {
  xTaskCreate(cycle_task, "n4c", 12288, new Job{url, token, mv}, 5, nullptr);
}

}  // namespace note4c
