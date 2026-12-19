// Copy this file to secrets.h (same folder) and fill it in. secrets.h is ignored by git,
// so the Wi-Fi password and the camera key never end up on GitHub.

// The Wi-Fi networks the camera may use, as { "name", "password" } pairs, as many as you
// like. It tries the ones in range, strongest first. 2.4 GHz only (the ESP32 cannot use
// 5 GHz); a phone hotspot works too. Names and passwords are case-sensitive.
// Any other network can be chosen later from a phone, without reflashing, through the
// camera's "FireNet-Camera" setup hotspot.
#define WIFI_NETWORKS \
  { "home-wifi-name", "home-wifi-password" }, \
  { "phone-hotspot-name", "phone-hotspot-password" }

// The website, without a slash at the end.
#define SERVER_URL "https://firefighter-safety-net.onrender.com"

// Which camera on the website this board is, and its secret key. The website must have the
// same pair in its CAMERA_TOKENS setting, e.g. CAMERA_TOKENS=CAM-2-1=the-same-key
#define CAMERA_ID "CAM-2-1"
#define CAMERA_KEY "the-same-key"
