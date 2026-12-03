// 範例：色彩辨識用的相機（串流、拍照，再加上白平衡、曝光的設定網址）
// 開發板選「AI Thinker ESP32-CAM」，序列埠監控視窗的速率選 115200
// 燒錄前先改 WIFI_SSID、WIFI_PASS；只能連 2.4 GHz 的 Wi-Fi
// 開機後序列埠會印出板子的 IP，例如 192.168.1.23：
//   http://192.168.1.23/                        瀏覽器看即時畫面
//   http://192.168.1.23/capture                 拍一張 JPEG（Python 用這個）
//   http://192.168.1.23:81/stream               連續畫面（同時只能一個人看）
//   http://192.168.1.23/status                  目前的白平衡、曝光、增益設定（JSON）
//   http://192.168.1.23/control?var=awb&val=0   改一項設定，例如關掉自動白平衡
//   http://192.168.1.23/control?var=red_led&val=1  點亮背面紅燈（0 關燈，警報回饋用）
// 開機時白平衡、曝光、增益都是自動的：先看看燈光一變，顏色會怎麼跑
// 這些網址沒有密碼，連到同一個 Wi-Fi 的人都打得開，也都改得了設定

#include "esp_camera.h"
#include "esp_http_server.h"
#include <WiFi.h>

const char *WIFI_SSID = "你的 Wi-Fi 名稱";
const char *WIFI_PASS = "你的 Wi-Fi 密碼";

const framesize_t FRAME_SIZE = FRAMESIZE_VGA;  // 640×480；要更順可以改 FRAMESIZE_QVGA（320×240）
const int JPEG_QUALITY = 12;                   // 10–63，數字越小畫質越好、檔案越大
const int RED_LED = 33;                        // 背面紅色 LED，LOW 亮：亮著代表沒連上 Wi-Fi（或警報打開）
const int FLASH_LED = 4;                       // 閃光燈，這個範例不用，保持關閉
bool redLedOn = false;                         // 背面紅燈目前是否由 /control 點亮（預設滅）

// AI Thinker ESP32-CAM 的相機腳位（和官方範例 camera_pins.h 的 CAMERA_MODEL_AI_THINKER 相同）
#define PWDN_GPIO_NUM  32
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM  0
#define SIOD_GPIO_NUM  26
#define SIOC_GPIO_NUM  27
#define Y9_GPIO_NUM    35
#define Y8_GPIO_NUM    34
#define Y7_GPIO_NUM    39
#define Y6_GPIO_NUM    36
#define Y5_GPIO_NUM    21
#define Y4_GPIO_NUM    19
#define Y3_GPIO_NUM    18
#define Y2_GPIO_NUM    5
#define VSYNC_GPIO_NUM 25
#define HREF_GPIO_NUM  23
#define PCLK_GPIO_NUM  22

#define BOUNDARY "frame"

// 首頁：一張串流圖、常用控制按鈕與狀態列
const char INDEX_HTML[] = R"html(<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>ESP32-CAM</title>
<style>body{margin:0;padding:8px;background:#111;color:#eee;font-family:sans-serif;text-align:center}img{max-width:100%}a{color:#f9a}.row{display:flex;flex-wrap:wrap;gap:6px;justify-content:center;margin:8px 0}button{padding:6px 10px;border:1px solid #555;border-radius:6px;background:#262626;color:#eee;cursor:pointer}button:hover{background:#3a3a3a}#st{font-size:12px;color:#bbb;word-break:break-all}</style>
</head><body><img id="v" alt="即時畫面"><p><a href="/capture">拍一張</a>　<a href="/status">目前設定</a></p>
<div class="row">
  <button onclick="ctl('awb',1)">自動白平衡：開</button><button onclick="ctl('awb',0)">自動白平衡：關（固定顏色）</button>
  <button onclick="ctl('aec',1)">自動曝光：開</button><button onclick="ctl('aec',0)">自動曝光：關</button>
  <button onclick="ctl('red_led',1)">背面紅燈：亮</button><button onclick="ctl('red_led',0)">背面紅燈：滅</button>
</div><p id="st">讀取狀態中…</p>
<script>
document.getElementById("v").src="http://"+location.hostname+":81/stream";
async function load(){try{const r=await fetch("/status"),s=await r.json();document.getElementById("st").textContent=`AWB:${s.awb} | AEC:${s.aec} (now:${s.aec_now}) | AGC:${s.agc} | 紅燈:${s.red_led}`;}catch(e){document.getElementById("st").textContent="無法讀取 /status";}}
async function ctl(k,v){try{await fetch("/control?var="+k+"&val="+v);load();}catch(e){document.getElementById("st").textContent="設定失敗";}}
load();
</script></body></html>)html";

httpd_handle_t webServer = NULL;     // 80 埠：首頁、拍照、設定
httpd_handle_t streamServer = NULL;  // 81 埠：串流

bool initCamera() {
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = Y2_GPIO_NUM;
  c.pin_d1 = Y3_GPIO_NUM;
  c.pin_d2 = Y4_GPIO_NUM;
  c.pin_d3 = Y5_GPIO_NUM;
  c.pin_d4 = Y6_GPIO_NUM;
  c.pin_d5 = Y7_GPIO_NUM;
  c.pin_d6 = Y8_GPIO_NUM;
  c.pin_d7 = Y9_GPIO_NUM;
  c.pin_xclk = XCLK_GPIO_NUM;
  c.pin_pclk = PCLK_GPIO_NUM;
  c.pin_vsync = VSYNC_GPIO_NUM;
  c.pin_href = HREF_GPIO_NUM;
  c.pin_sccb_sda = SIOD_GPIO_NUM;
  c.pin_sccb_scl = SIOC_GPIO_NUM;
  c.pin_pwdn = PWDN_GPIO_NUM;
  c.pin_reset = RESET_GPIO_NUM;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;     // 相機直接輸出 JPEG
  c.frame_size = FRAME_SIZE;
  c.jpeg_quality = JPEG_QUALITY;
  c.fb_count = 2;                      // 兩個畫面緩衝區，放在 PSRAM
  c.fb_location = CAMERA_FB_IN_PSRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;    // 永遠拿最新的畫面
  esp_err_t err = esp_camera_init(&c);
  if (err != ESP_OK) {
    Serial.printf("相機啟動失敗：0x%x（排線沒插好，或開發板選錯）\n", err);
    return false;
  }
  return true;
}

// 每個回應都加上這兩行：瀏覽器、Python 不要用舊的快取；別的網頁也能讀
void addCommonHeaders(httpd_req_t *req) {
  httpd_resp_set_hdr(req, "Cache-Control", "no-store");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
}

esp_err_t sendText(httpd_req_t *req, const char *status, const char *text) {
  httpd_resp_set_status(req, status);
  httpd_resp_set_type(req, "text/plain; charset=utf-8");
  addCommonHeaders(req);
  return httpd_resp_send(req, text, HTTPD_RESP_USE_STRLEN);
}

// http://IP/
esp_err_t indexHandler(httpd_req_t *req) {
  httpd_resp_set_type(req, "text/html; charset=utf-8");
  return httpd_resp_send(req, INDEX_HTML, HTTPD_RESP_USE_STRLEN);
}

// http://IP/capture：回傳一張 JPEG
esp_err_t captureHandler(httpd_req_t *req) {
  camera_fb_t *fb = esp_camera_fb_get();
  if (!fb) {
    httpd_resp_send_500(req);
    return ESP_FAIL;
  }
  httpd_resp_set_type(req, "image/jpeg");
  addCommonHeaders(req);
  esp_err_t res = httpd_resp_send(req, (const char *)fb->buf, fb->len);
  esp_camera_fb_return(fb);
  return res;
}

// 能改的設定：名稱、最小值、最大值（範圍照 esp32-camera 的 sensor.h）
struct Control {
  const char *name;
  int minVal;
  int maxVal;
};
const Control CONTROLS[] = {
  {"awb", 0, 1},          // 自動白平衡
  {"awb_gain", 0, 1},     // 自動白平衡增益
  {"wb_mode", 0, 4},      // 白平衡模式：0 自動、1 晴天、2 陰天、3 辦公室、4 居家
  {"aec", 0, 1},          // 自動曝光
  {"aec_value", 0, 1200}, // 手動曝光時間（aec 關掉才有用）
  {"ae_level", -2, 2},    // 自動曝光的亮暗偏好
  {"agc", 0, 1},          // 自動增益
  {"agc_gain", 0, 30},    // 手動增益（agc 關掉才有用）
  {"saturation", -2, 2},  // 飽和度
  {"red_led", 0, 1},      // 背面紅燈：1 亮、0 滅
};

// 依名稱呼叫對應的函式，成功回傳 0
int applyControl(sensor_t *s, const char *name, int val) {
  if (!strcmp(name, "awb")) return s->set_whitebal(s, val);
  if (!strcmp(name, "awb_gain")) return s->set_awb_gain(s, val);
  if (!strcmp(name, "wb_mode")) return s->set_wb_mode(s, val);
  if (!strcmp(name, "aec")) return s->set_exposure_ctrl(s, val);
  if (!strcmp(name, "aec_value")) return s->set_aec_value(s, val);
  if (!strcmp(name, "ae_level")) return s->set_ae_level(s, val);
  if (!strcmp(name, "agc")) return s->set_gain_ctrl(s, val);
  if (!strcmp(name, "agc_gain")) return s->set_agc_gain(s, val);
  if (!strcmp(name, "saturation")) return s->set_saturation(s, val);
  if (!strcmp(name, "red_led")) {
    redLedOn = (val != 0);
    digitalWrite(RED_LED, redLedOn ? LOW : HIGH);
    return 0;
  }
  return -1;
}

// http://IP/control?var=名稱&val=整數：改一項相機設定
esp_err_t controlHandler(httpd_req_t *req) {
  char query[64], name[24], value[12];
  if (httpd_req_get_url_query_str(req, query, sizeof(query)) != ESP_OK ||
      httpd_query_key_value(query, "var", name, sizeof(name)) != ESP_OK ||
      httpd_query_key_value(query, "val", value, sizeof(value)) != ESP_OK) {
    return sendText(req, "400 Bad Request", "要有 var 和 val，例如 /control?var=awb&val=0");
  }

  const Control *ctrl = NULL;
  for (const Control &c : CONTROLS) {
    if (!strcmp(name, c.name)) ctrl = &c;
  }
  if (!ctrl) return sendText(req, "400 Bad Request", "不認得這個設定名稱");

  // val 必須整串都是整數，而且在範圍內
  char *end;
  long val = strtol(value, &end, 10);
  if (end == value || *end != '\0' || val < ctrl->minVal || val > ctrl->maxVal) {
    char msg[64];
    snprintf(msg, sizeof(msg), "%s 的值要是 %d 到 %d 的整數", ctrl->name, ctrl->minVal, ctrl->maxVal);
    return sendText(req, "400 Bad Request", msg);
  }

  sensor_t *s = esp_camera_sensor_get();
  if (applyControl(s, ctrl->name, (int)val) != 0) {
    return sendText(req, "500 Internal Server Error", "相機沒有接受這個設定");
  }
  Serial.printf("設定 %s = %ld\n", ctrl->name, val);
  return sendText(req, "200 OK", "ok");
}

// 從感測器暫存器讀出「現在」的曝光時間（只有 OV2640）
// status.aec_value 只記得上次手動設定的值，自動曝光時不會跟著變；
// 這裡直接讀暫存器 REG45、AEC、REG04 拼起來（0x1xx 代表感測器那一組暫存器）
int readExposureNow(sensor_t *s) {
  if (s->id.PID != OV2640_PID) return -1;
  int high = s->get_reg(s, 0x145, 0x3F);
  int mid = s->get_reg(s, 0x110, 0xFF);
  int low = s->get_reg(s, 0x104, 0x03);
  if (high < 0 || mid < 0 || low < 0) return -1;
  return (high << 10) | (mid << 2) | low;
}

// http://IP/status：目前的設定，JSON 格式
esp_err_t statusHandler(httpd_req_t *req) {
  sensor_t *s = esp_camera_sensor_get();
  camera_status_t &st = s->status;
  char json[256];
  snprintf(json, sizeof(json),
           "{\"awb\":%u,\"awb_gain\":%u,\"wb_mode\":%u,"
           "\"aec\":%u,\"aec_value\":%u,\"ae_level\":%d,"
           "\"agc\":%u,\"agc_gain\":%u,\"saturation\":%d,"
           "\"aec_now\":%d,\"red_led\":%u}",
           st.awb, st.awb_gain, st.wb_mode,
           st.aec, st.aec_value, st.ae_level,
           st.agc, st.agc_gain, st.saturation,
           readExposureNow(s), redLedOn ? 1 : 0);
  httpd_resp_set_type(req, "application/json");
  addCommonHeaders(req);
  return httpd_resp_send(req, json, HTTPD_RESP_USE_STRLEN);
}

// http://IP:81/stream：一張接一張送 JPEG，直到對方關掉
esp_err_t streamHandler(httpd_req_t *req) {
  httpd_resp_set_type(req, "multipart/x-mixed-replace;boundary=" BOUNDARY);
  addCommonHeaders(req);
  char head[80];
  while (true) {
    camera_fb_t *fb = esp_camera_fb_get();
    if (!fb) return ESP_FAIL;
    int n = snprintf(head, sizeof(head),
                     "\r\n--" BOUNDARY "\r\nContent-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n", fb->len);
    esp_err_t res = httpd_resp_send_chunk(req, head, n);
    if (res == ESP_OK) res = httpd_resp_send_chunk(req, (const char *)fb->buf, fb->len);
    esp_camera_fb_return(fb);
    if (res != ESP_OK) return res;  // 瀏覽器或 Python 關掉了
  }
}

void startServers() {
  httpd_config_t config = HTTPD_DEFAULT_CONFIG();
  httpd_uri_t indexUri = {.uri = "/", .method = HTTP_GET, .handler = indexHandler, .user_ctx = NULL};
  httpd_uri_t captureUri = {.uri = "/capture", .method = HTTP_GET, .handler = captureHandler, .user_ctx = NULL};
  httpd_uri_t controlUri = {.uri = "/control", .method = HTTP_GET, .handler = controlHandler, .user_ctx = NULL};
  httpd_uri_t statusUri = {.uri = "/status", .method = HTTP_GET, .handler = statusHandler, .user_ctx = NULL};
  httpd_uri_t streamUri = {.uri = "/stream", .method = HTTP_GET, .handler = streamHandler, .user_ctx = NULL};

  if (httpd_start(&webServer, &config) == ESP_OK) {
    httpd_register_uri_handler(webServer, &indexUri);
    httpd_register_uri_handler(webServer, &captureUri);
    httpd_register_uri_handler(webServer, &controlUri);
    httpd_register_uri_handler(webServer, &statusUri);
  }
  // 串流會一直佔著伺服器，所以另外開一個在 81 埠
  config.server_port += 1;
  config.ctrl_port += 1;
  if (httpd_start(&streamServer, &config) == ESP_OK) {
    httpd_register_uri_handler(streamServer, &streamUri);
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(RED_LED, OUTPUT);
  digitalWrite(RED_LED, LOW);
  pinMode(FLASH_LED, OUTPUT);
  digitalWrite(FLASH_LED, LOW);

  if (!initCamera()) {
    while (true) delay(1000);  // 相機壞了就停在這裡，紅燈一直亮
  }

  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);  // 關掉 Wi-Fi 省電模式，畫面延遲比較小
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("連線 Wi-Fi");
  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED) {
    if (millis() - start > 20000) {
      Serial.println("\n連不上 Wi-Fi：檢查名稱、密碼，以及是不是 2.4 GHz。5 秒後重新開機");
      delay(5000);
      ESP.restart();
    }
    delay(500);
    Serial.print(".");
  }
  digitalWrite(RED_LED, HIGH);

  startServers();
  String ip = WiFi.localIP().toString();
  Serial.println();
  Serial.println("即時畫面：http://" + ip + "/");
  Serial.println("拍一張：  http://" + ip + "/capture");
  Serial.println("串流：    http://" + ip + ":81/stream");
  Serial.println("目前設定：http://" + ip + "/status");
}

void loop() {
  // 網頁伺服器在背景執行，這裡只顯示 Wi-Fi 狀態
  static bool wasConnected = true;
  bool connected = WiFi.status() == WL_CONNECTED;
  if (connected != wasConnected) {
    if (connected) {
      Serial.println("Wi-Fi 重新連上了，IP：" + WiFi.localIP().toString());  // IP 可能和之前不同
    } else {
      Serial.println("Wi-Fi 斷線，自動重連中");
    }
    digitalWrite(RED_LED, connected ? (redLedOn ? LOW : HIGH) : LOW);
    wasConnected = connected;
  }
  delay(1000);
}
