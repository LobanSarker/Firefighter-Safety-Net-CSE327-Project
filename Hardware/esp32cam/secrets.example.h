// Copy this file to secrets.h (same folder) and fill it in. secrets.h is ignored by git,
// so the Wi-Fi password and the camera key never end up on GitHub.

// A 2.4 GHz Wi-Fi network (the ESP32 cannot use 5 GHz). Another network can be chosen
// later from a phone through the camera's "FireNet-Camera" setup hotspot.
#define WIFI_SSID "your-wifi-name"
#define WIFI_PASSWORD "your-wifi-password"

// The website, without a slash at the end.
#define SERVER_URL "https://firefighter-safety-net.onrender.com"

// Which camera on the website this board is, and its secret key. The website must have the
// same pair in its CAMERA_TOKENS setting, e.g. CAMERA_TOKENS=CAM-2-1=the-same-key
#define CAMERA_ID "CAM-2-1"
#define CAMERA_KEY "the-same-key"
