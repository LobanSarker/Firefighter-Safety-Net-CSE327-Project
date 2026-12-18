# ESP32-CAM live camera

An AI Thinker ESP32-CAM that uploads a picture to the website about once a second. The
website shows it as the camera `CAM-2-1` (Karim Traders Godown, chemical storage zone) on
the owner's, guard's and firefighter's monitoring pages, refreshed every second.

Because the camera sends the pictures itself over Wi-Fi, the computer it is plugged into
only powers it. Any PC, laptop or USB phone charger works.

## How it fits together

| Part | Where |
| --- | --- |
| Firmware (this folder) | joins Wi-Fi, POSTs a JPEG to `/api/devices/CAM-2-1/frame/` with its key |
| Upload and viewing endpoints | `Web/dashboards/devices/api.py` |
| Picture store, keys, signed viewing links | `Web/dashboards/devices/frames.py` |
| Camera tile on the monitoring pages | `Web/dashboards/templates/dashboards/partials/site_monitoring_feeds.html` + `app.js` |
| Which camera may upload, and its key | `CAMERA_TOKENS` setting, e.g. `CAMERA_TOKENS=CAM-2-1=<key>` |

The key in `secrets.h` (`CAMERA_KEY`) must be the same as the one in `CAMERA_TOKENS` on
the website (Render → Environment). Only the newest picture is kept, on the server's disk,
not in the database. The camera counts as online while it uploads.

## Wi-Fi

The camera tries, in order:

1. the network it used last time,
2. the network in `secrets.h`,
3. its own setup hotspot **FireNet-Camera**: join it from a phone, choose the Wi-Fi and
   type the password. The camera remembers it and restarts.

Only 2.4 GHz networks work. A phone hotspot is fine (on iPhone, turn on "Maximize Compatibility").

## Loading the firmware (Arduino IDE)

1. Install the Arduino IDE. In **Boards Manager**, install **esp32 by Espressif Systems**.
   In **Library Manager**, install **WiFiManager by tzapu**.
2. Copy `secrets.example.h` to `secrets.h` and fill it in. Already done on the project PC.
3. Open `esp32cam.ino`. Choose the board **AI Thinker ESP32-CAM** and its COM port
   (the FTDI adapter shows as "USB Serial Port").
4. FTDI wiring: 5V→5V, GND→GND, TX→U0R, RX→U0T. To load firmware, **connect IO0 to GND**,
   then press the board's **RST** button.
5. Click **Upload**. When it says "Hard resetting", **remove the IO0–GND wire** and press
   **RST** again.
6. Open **Serial Monitor** at **115200** baud. You should see "Wi-Fi connected" and then
   "Sent 1 pictures".

## Troubleshooting (Serial Monitor)

| Message | Meaning |
| --- | --- |
| `Camera did not start` | Reseat the camera's ribbon cable. Use a 5 V supply that gives at least 500 mA. |
| Wi-Fi network missing from the list it prints | Network is 5 GHz-only or too far away. |
| `Upload failed: 403` | `CAMERA_KEY` doesn't match `CAMERA_TOKENS` on the website. |
| `Upload failed: -1` / `-11` for a minute | The free website was asleep and is waking up. It keeps retrying. |
| Brownout / keeps restarting | The USB port gives too little power. Use another port or a powered hub. |
