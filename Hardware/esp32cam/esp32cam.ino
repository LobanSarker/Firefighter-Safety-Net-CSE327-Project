// Firefighter Safety Net - ESP32-CAM (AI Thinker board) live camera.
//
// The camera joins Wi-Fi by itself and uploads a JPEG picture to the website about once a
// second, so any computer, laptop or phone charger can power it: nothing has to run on
// the computer it is plugged into. The website shows the newest picture on the owner's,
// guard's and firefighter's monitoring pages (see Web/dashboards/devices/frames.py).
//
// Wi-Fi, in this order (2.4 GHz networks only):
//   1. the network last chosen from a phone in step 3 (remembered in the board's flash)
//   2. the networks listed in secrets.h (WIFI_NETWORKS), strongest signal first; only
//      those in range are tried, so one list can hold home, phone hotspot, venue, ...
//   3. if none works: it opens its own Wi-Fi hotspot called "FireNet-Camera". Join it
//      from a phone, pick any Wi-Fi and type its password. The camera remembers that
//      network (step 1) and restarts.
// If Wi-Fi is lost for a minute, the camera restarts and goes through the list again.
//
// Temperature (optional): a DS18B20 sensor wired to the board (DATA on IO13, see README)
// is read every 2 seconds and its temperature is sent with each picture. The website
// saves it on the heat sensor in the camera's zone (CAM-2-1 -> HS-2-1). Without a sensor
// the camera simply sends pictures only.
//
// Setup: copy secrets.example.h to secrets.h and fill it in (secrets.h is not in git).
// Serial Monitor at 115200 baud shows what the camera is doing.

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <WiFiManager.h>  // library "WiFiManager" by tzapu
#include <OneWire.h>            // library "OneWire"
#include <DallasTemperature.h>  // library "DallasTemperature" (the DS18B20 sensor)
#include "esp_camera.h"
#include "secrets.h"

// ---------- Settings ----------
const unsigned long UPLOAD_EVERY_MS = 1000;      // one picture a second
const unsigned long SAVED_WIFI_WAIT_MS = 15000;    // step 1 above
const unsigned long SECRETS_WIFI_WAIT_MS = 15000;  // step 2 above, per network
const unsigned long SETUP_HOTSPOT_SECONDS = 180; // step 3: restart if nobody sets it up
const char *SETUP_HOTSPOT_NAME = "FireNet-Camera";
const int FLASH_LED_PIN = 4;  // the bright white LED; kept off
const int TEMP_SENSOR_PIN = 13;                  // DS18B20 DATA wire (yellow)
const unsigned long TEMP_READ_EVERY_MS = 2000;   // one temperature reading every 2 seconds
const unsigned long TEMP_CONVERSION_MS = 800;    // the sensor needs 750 ms to measure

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

// ---------- DS18B20 temperature sensor ----------
OneWire oneWire(TEMP_SENSOR_PIN);
DallasTemperature tempSensor(&oneWire);
float latestTempC = NAN;            // NAN = no sensor reading (nothing is sent then)
bool measuring = false;             // true while the sensor is measuring
unsigned long measureStartedAt = 0;
unsigned long lastTempRead = 0;
bool sensorWasMissing = false;      // to print "not found" only once, not every 2 seconds

// Reads the sensor without stopping the pictures: ask it to measure, come back 800 ms
// later for the result. Called from loop().
void updateTemperature() {
  if (!measuring) {
    if (millis() - lastTempRead < TEMP_READ_EVERY_MS) return;
    tempSensor.requestTemperatures();  // returns at once (setWaitForConversion(false))
    measuring = true;
    measureStartedAt = millis();
    return;
  }
  if (millis() - measureStartedAt < TEMP_CONVERSION_MS) return;
  measuring = false;
  lastTempRead = millis();

  float reading = tempSensor.getTempCByIndex(0);  // looks for the sensor again each time,
                                                  // so it can be plugged in later
  if (reading == DEVICE_DISCONNECTED_C) {
    latestTempC = NAN;
    if (!sensorWasMissing) Serial.println("Temperature sensor not found on IO13 (check the wiring and the 4.7k resistor)");
    sensorWasMissing = true;
    return;
  }
  if (reading == 85.0) return;  // the value a DS18B20 shows before its first measurement
  if (isnan(latestTempC) || sensorWasMissing) Serial.printf("Temperature sensor found: %.1f C\n", reading);
  sensorWasMissing = false;
  latestTempC = reading;
}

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

// ---------- Wi-Fi ----------
// The networks from secrets.h. WIFI_NETWORKS lists any number of { "name", "password" }
// pairs; an older secrets.h with a single WIFI_SSID / WIFI_PASSWORD still works.
struct WifiNetwork {
  const char *ssid;
  const char *password;
};
#ifndef WIFI_NETWORKS
#define WIFI_NETWORKS { WIFI_SSID, WIFI_PASSWORD }
#endif
const WifiNetwork KNOWN_NETWORKS[] = { WIFI_NETWORKS };
const int KNOWN_NETWORK_COUNT = sizeof(KNOWN_NETWORKS) / sizeof(KNOWN_NETWORKS[0]);

// Why the router last refused the camera (ESP-IDF reason code), for the Serial Monitor.
volatile uint8_t lastRefusal = 0;

const char *refusalText(uint8_t reason) {
  switch (reason) {
    case 2: case 15: case 202: case 204: return "wrong password?";
    case 201: return "network not found";
    case 203: case 205: return "the router did not accept the camera";
    case 210: case 211: return "the network's security type is not supported";
    default: return "disconnected";
  }
}

bool waitForWifi(unsigned long ms) {
  lastRefusal = 0;
  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < ms) {
    delay(500);
    Serial.print(".");
  }
  Serial.println();
  if (WiFi.status() == WL_CONNECTED) return true;
  Serial.printf("  Failed: %s (reason %d)\n", refusalText(lastRefusal), lastRefusal);
  return false;
}

// Stop the previous attempt; otherwise the ESP32 refuses new network settings
// ("sta is connecting, cannot set config").
void stopJoining() {
  WiFi.disconnect();
  delay(200);
}

// The strongest signal of a network in the last scan, or 0 when it is not in range.
int signalOf(const char *ssid, int scanned) {
  int best = 0;
  for (int i = 0; i < scanned; i++) {
    if (WiFi.SSID(i) == ssid && (best == 0 || WiFi.RSSI(i) > best)) best = WiFi.RSSI(i);
  }
  return best;
}

void connectWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);  // steadier uploads
  WiFi.onEvent([](WiFiEvent_t event, WiFiEventInfo_t info) {
    lastRefusal = info.wifi_sta_disconnected.reason;
  }, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);

  Serial.println("Wi-Fi networks the camera can see (2.4 GHz only):");
  int scanned = WiFi.scanNetworks();
  for (int i = 0; i < scanned; i++) {
    Serial.printf("  %-32s signal %d dBm\n", WiFi.SSID(i).c_str(), WiFi.RSSI(i));
  }
  if (scanned <= 0) Serial.println("  (none found)");

  // The order to try: the networks from secrets.h that are in range, strongest first.
  int order[KNOWN_NETWORK_COUNT];
  int signal[KNOWN_NETWORK_COUNT];
  int inRange = 0;
  for (int k = 0; k < KNOWN_NETWORK_COUNT; k++) {
    int strength = signalOf(KNOWN_NETWORKS[k].ssid, scanned);
    if (strength == 0) continue;
    int at = inRange++;
    while (at > 0 && signal[at - 1] < strength) {  // insertion sort, strongest first
      order[at] = order[at - 1];
      signal[at] = signal[at - 1];
      at--;
    }
    order[at] = k;
    signal[at] = strength;
  }
  String saved = WiFi.SSID();  // the network chosen in the setup hotspot last time
  bool savedInRange = saved.length() > 0 && signalOf(saved.c_str(), scanned) != 0;
  WiFi.scanDelete();

  // 1. The network chosen from a phone last time (step 3), if it is in range.
  if (savedInRange) {
    Serial.printf("Joining the saved Wi-Fi network \"%s\"\n", saved.c_str());
    WiFi.begin();
    if (waitForWifi(SAVED_WIFI_WAIT_MS)) return;
    if (strcmp(refusalText(lastRefusal), "wrong password?") == 0) {
      Serial.println("  Forgetting it (its password has changed)");
      WiFi.disconnect(false, true);  // also erase the remembered network
      delay(200);
    } else {
      stopJoining();
    }
  }

  // 2. The networks in secrets.h. Not saved, so a network chosen from a phone stays
  //    the remembered one.
  if (inRange == 0) Serial.println("None of the networks in secrets.h is in range");
  WiFi.persistent(false);
  for (int i = 0; i < inRange; i++) {
    const WifiNetwork &network = KNOWN_NETWORKS[order[i]];
    Serial.printf("Joining \"%s\" from secrets.h (signal %d dBm)\n", network.ssid, signal[i]);
    WiFi.begin(network.ssid, network.password);
    if (waitForWifi(SECRETS_WIFI_WAIT_MS)) {
      WiFi.persistent(true);
      return;
    }
    stopJoining();
  }
  WiFi.persistent(true);

  // 3. Let someone choose any network from a phone. The camera remembers it (step 1).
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
  if (!isnan(latestTempC)) http.addHeader("X-Temperature-C", String(latestTempC, 2));
  int status = http.POST(picture->buf, picture->len);
  size_t bytes = picture->len;
  esp_camera_fb_return(picture);

  if (status == 204) {
    sent++;
    if (sent == 1 || sent % 30 == 0) {
      if (isnan(latestTempC)) Serial.printf("Sent %lu pictures (last: %u bytes, no temperature)\n", sent, bytes);
      else Serial.printf("Sent %lu pictures (last: %u bytes, %.1f C)\n", sent, bytes, latestTempC);
    }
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

  // The ESP32's own weak pull-up on the DATA line. The 4.7k resistor is still the
  // reliable way; this only helps short wires work without it.
  pinMode(TEMP_SENSOR_PIN, INPUT_PULLUP);
  tempSensor.begin();
  tempSensor.setWaitForConversion(false);  // don't pause the pictures while it measures
  Serial.printf("Temperature sensors found on IO%d: %d\n", TEMP_SENSOR_PIN, tempSensor.getDeviceCount());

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

  updateTemperature();
  if (millis() - lastUpload >= UPLOAD_EVERY_MS) {
    lastUpload = millis();
    uploadPicture();
  }
  delay(10);
}
