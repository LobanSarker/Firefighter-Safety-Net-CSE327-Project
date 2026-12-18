// Firefighter Safety Net - ESP32-CAM (AI Thinker board) live camera.
//
// The camera joins Wi-Fi by itself and uploads a JPEG picture to the website about once a
// second, so any computer, laptop or phone charger can power it: nothing has to run on
// the computer it is plugged into. The website shows the newest picture on the owner's,
// guard's and firefighter's monitoring pages (see Web/dashboards/devices/frames.py).
//
// Wi-Fi, in this order:
//   1. the network it used last time (remembered in the board's flash memory)
//   2. the network in secrets.h (WIFI_SSID / WIFI_PASSWORD)
//   3. if neither works within about 35 seconds: it opens its own Wi-Fi hotspot called
//      "FireNet-Camera". Join it from a phone, pick the venue's Wi-Fi and type its
//      password. The camera remembers that network and restarts. (2.4 GHz networks only.)
//
// Setup: copy secrets.example.h to secrets.h and fill it in (secrets.h is not in git).
// Serial Monitor at 115200 baud shows what the camera is doing.

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <WiFiManager.h>  // library "WiFiManager" by tzapu
#include "esp_camera.h"
#include "secrets.h"

// ---------- Settings ----------
const unsigned long UPLOAD_EVERY_MS = 1000;      // one picture a second
const unsigned long SAVED_WIFI_WAIT_MS = 15000;  // step 1 above
const unsigned long SECRETS_WIFI_WAIT_MS = 20000;  // step 2 above
const unsigned long SETUP_HOTSPOT_SECONDS = 180; // step 3: restart if nobody sets it up
const char *SETUP_HOTSPOT_NAME = "FireNet-Camera";
const int FLASH_LED_PIN = 4;  // the bright white LED; kept off

// ---------- AI Thinker ESP32-CAM camera pins ----------
#define PWDN_GPIO_NUM 32
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM 0
#define SIOD_GPIO_NUM 26
#define SIOC_GPIO_NUM 27
#define Y9_GPIO_NUM 35
#define Y8_GPIO_NUM 34
#define Y7_GPIO_NUM 39
#define Y6_GPIO_NUM 36
#define Y5_GPIO_NUM 21
#define Y4_GPIO_NUM 19
#define Y3_GPIO_NUM 18
#define Y2_GPIO_NUM 5
#define VSYNC_GPIO_NUM 25
#define HREF_GPIO_NUM 23
#define PCLK_GPIO_NUM 22

WiFiClientSecure tlsClient;
HTTPClient http;
String uploadUrl;
unsigned long lastUpload = 0;
unsigned long wifiLostSince = 0;
unsigned long sent = 0, failed = 0;

bool startCamera() {
  camera_config_t config = {};
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;
  config.frame_size = FRAMESIZE_VGA;  // 640x480: about 20-40 KB a picture
  config.jpeg_quality = 12;           // 10 = better picture, 20 = smaller file
  config.fb_count = psramFound() ? 2 : 1;
  config.fb_location = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;
  config.grab_mode = CAMERA_GRAB_LATEST;  // always send the newest picture, never an old one

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("Camera did not start (error 0x%x). Check the camera ribbon cable.\n", err);
    return false;
  }
  return true;
}

bool waitForWifi(unsigned long ms) {
  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < ms) {
    delay(500);
    Serial.print(".");
  }
  Serial.println();
  return WiFi.status() == WL_CONNECTED;
}

void listNearbyNetworks() {
  Serial.println("Wi-Fi networks the camera can see (2.4 GHz only):");
  int n = WiFi.scanNetworks();
  for (int i = 0; i < n; i++) {
    Serial.printf("  %-32s signal %d dBm\n", WiFi.SSID(i).c_str(), WiFi.RSSI(i));
  }
  if (n <= 0) Serial.println("  (none found)");
  WiFi.scanDelete();
}

void connectWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);  // steadier uploads
  listNearbyNetworks();

  // 1. The network that worked last time (saved by step 3, or by an earlier start).
  Serial.println("Joining the saved Wi-Fi network");
  WiFi.begin();
  if (waitForWifi(SAVED_WIFI_WAIT_MS)) return;

  // 2. The network written in secrets.h. Not saved, so a network chosen in the setup
  //    hotspot stays the remembered one.
  Serial.printf("Joining \"%s\" from secrets.h\n", WIFI_SSID);
  WiFi.persistent(false);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  bool joined = waitForWifi(SECRETS_WIFI_WAIT_MS);
  WiFi.persistent(true);
  if (joined) return;

  // 3. Let someone choose a network from a phone.
  Serial.printf("No Wi-Fi. Join the hotspot \"%s\" from a phone to choose a network.\n", SETUP_HOTSPOT_NAME);
  WiFiManager setup;
  setup.setConfigPortalTimeout(SETUP_HOTSPOT_SECONDS);
  if (!setup.startConfigPortal(SETUP_HOTSPOT_NAME)) {
    Serial.println("Nobody chose a network. Restarting.");
    ESP.restart();
  }
}

void uploadPicture() {
  camera_fb_t *picture = esp_camera_fb_get();
  if (!picture) {
    Serial.println("Could not take a picture");
    return;
  }
  http.begin(tlsClient, uploadUrl);  // keeps the HTTPS connection open between pictures
  http.addHeader("Content-Type", "image/jpeg");
  http.addHeader("X-Device-Token", CAMERA_KEY);
  int status = http.POST(picture->buf, picture->len);
  size_t bytes = picture->len;
  esp_camera_fb_return(picture);

  if (status == 204) {
    sent++;
    if (sent == 1 || sent % 30 == 0) Serial.printf("Sent %lu pictures (last: %u bytes)\n", sent, bytes);
  } else {
    failed++;
    // 403 = the key in secrets.h does not match CAMERA_TOKENS on the website.
    // Negative numbers are connection problems (the free server may be waking up).
    Serial.printf("Upload failed: %d %s\n", status, status > 0 ? http.getString().c_str() : http.errorToString(status).c_str());
  }
  http.end();
}

void setup() {
  Serial.begin(115200);
  Serial.println("\nFirefighter Safety Net camera " CAMERA_ID);
  pinMode(FLASH_LED_PIN, OUTPUT);
  digitalWrite(FLASH_LED_PIN, LOW);

  if (!startCamera()) {
    delay(5000);
    ESP.restart();
  }
  connectWifi();
  Serial.printf("Wi-Fi connected: %s, address %s\n", WiFi.SSID().c_str(), WiFi.localIP().toString().c_str());

  uploadUrl = String(SERVER_URL) + "/api/devices/" + CAMERA_ID + "/frame/";
  // The connection is encrypted, but the server's certificate is not checked, to keep the
  // firmware simple for this project. Check it (setCACert) before real-world use.
  tlsClient.setInsecure();
  http.setReuse(true);
  http.setTimeout(20000);
  Serial.println("Uploading to " + uploadUrl);
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    if (wifiLostSince == 0) {
      wifiLostSince = millis();
      Serial.println("Wi-Fi lost, reconnecting");
      WiFi.reconnect();
    } else if (millis() - wifiLostSince > 60000) {
      ESP.restart();  // start again from step 1
    }
    delay(500);
    return;
  }
  wifiLostSince = 0;

  if (millis() - lastUpload >= UPLOAD_EVERY_MS) {
    lastUpload = millis();
    uploadPicture();
  }
  delay(10);
}
