# ESP32-CAM live camera

An AI Thinker ESP32-CAM that uploads a picture to the website about once a second. The
website shows it as the camera `CAM-2-1` (Karim Traders Godown, chemical storage zone) on
the owner's, guard's and firefighter's monitoring pages, refreshed every second.

Because the camera sends the pictures itself over Wi-Fi, the computer it is plugged into
only powers it. Any PC, laptop or USB phone charger works.

The website checks the pictures for fire and smoke with the project's AI model (see
`AI/README.md`). The ESP32-CAM cannot run the model itself: the model has 11 million
parameters, and the ESP32 has about 0.5 MB of working memory. When the AI is fairly sure
it sees fire (50% or more), an alert opens for the duty operator at once, a few seconds
after the flame appears. Weaker fire and smoke need 3 of its last 5 checks.

A DS18B20 temperature sensor can be wired to the same board (see "Temperature sensor"
below). Its temperature goes with each picture and shows as the zone's heat sensor
`HS-2-1`. When the AI sees fire and the zone is 40 °C or hotter, the alert says
"camera + heat" instead of "camera only".

## How it fits together

| Part | Where |
| --- | --- |
| Firmware (this folder) | joins Wi-Fi, POSTs a JPEG to `/api/devices/CAM-2-1/frame/` with its key |
| Upload and viewing endpoints | `Web/dashboards/devices/api.py` |
| Picture store, keys, signed viewing links | `Web/dashboards/devices/frames.py` |
| Camera tile on the monitoring pages | `Web/dashboards/templates/dashboards/partials/site_monitoring_feeds.html` + `app.js` |
| AI fire/smoke checks and the alert they raise | `Web/dashboards/devices/fire_ai.py` |
| Temperature from the DS18B20 (`X-Temperature-C` header) | `devices/api.py` → `devices/readings.py`, saved on `HS-2-1` |
| Which camera may upload, and its key | `CAMERA_TOKENS` setting, e.g. `CAMERA_TOKENS=CAM-2-1=<key>` |

The key in `secrets.h` (`CAMERA_KEY`) must be the same as the one in `CAMERA_TOKENS` on
the website (Render → Environment). Only the newest picture is kept, on the server's disk,
not in the database. The camera counts as online while it uploads.

## Wi-Fi

The camera tries, in order:

1. the network last chosen from a phone (step 3), if it is in range,
2. every network listed in `secrets.h` that is in range, strongest signal first,
3. its own setup hotspot **FireNet-Camera**: join it from a phone, choose any Wi-Fi and
   type the password. The camera remembers it and restarts.

If Wi-Fi is lost for a minute, the camera restarts and goes through the list again, so
it moves between places (home, university, a phone hotspot) by itself.

**Adding a network.** Either:

- without a computer: start the camera somewhere none of its networks is in range (or
  switch them off for a minute). Then use the **FireNet-Camera** hotspot as in step 3, or
- in `secrets.h`: add a line to `WIFI_NETWORKS` and load the firmware again:

  ```c
  #define WIFI_NETWORKS \
    { "Deadlyland", "password" }, \
    { "My phone", "password" }, \
    { "University-WiFi", "password" }
  ```

Only 2.4 GHz networks work. A phone hotspot is fine (on iPhone, turn on "Maximize
Compatibility"). Networks with a sign-in web page (some university and hotel Wi-Fi) don't
work, because the camera cannot fill in the page. Use a phone hotspot there.

## Temperature sensor (DS18B20)

Unplug the USB cable before changing any wires. No breadboard is needed for the sensor
itself, but it makes the resistor easy to add.

| DS18B20 wire | ESP32-CAM pin |
| --- | --- |
| red (VDD) | **3V3** |
| black (GND) | **GND** |
| yellow (DATA) | **IO13** |

Add a **4.7 kΩ resistor between DATA (yellow) and 3V3**. A DS18B20 "adapter module" board
already has it. Use 3V3, not 5V. Any value from 1 kΩ to 10 kΩ works, e.g. five 220 Ω
resistors in a row (1.1 kΩ). Never a single 220 Ω: the sensor can only pull 4 mA.

Use IO13 only: the other pins are used by the camera or for starting and programming the
board. An analog sensor (LM35, thermistor) will not work, because the ESP32's spare analog
pins can't be read while Wi-Fi is on.

The camera reads the sensor every 2 seconds and the website saves the temperature every
5 seconds. Without a sensor the camera keeps sending pictures only. The sensor can be
plugged in later, but turn the board off first.

## Loading the firmware (Arduino IDE)

1. Install the Arduino IDE. In **Boards Manager**, install **esp32 by Espressif Systems**.
   In **Library Manager**, install **WiFiManager by tzapu**, **OneWire** and
   **DallasTemperature** (for the temperature sensor).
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
| `Failed: wrong password? (reason 15/202/204)` | Check the password in `secrets.h`; it is case-sensitive. |
| `None of the networks in secrets.h is in range` | Names are case-sensitive; compare with the list it prints. |
| `Temperature sensor not found on IO13` | Check the 3 wires and the 4.7 kΩ resistor (DATA to 3V3). The camera still works. |
| `Upload failed: 403` | `CAMERA_KEY` doesn't match `CAMERA_TOKENS` on the website. |
| `Upload failed: -1` / `-11` for a minute | The free website was asleep and is waking up. It keeps retrying. |
| Brownout / keeps restarting | The USB port gives too little power. Use another port or a powered hub. |
