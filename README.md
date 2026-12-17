# Arduino UNO R4 WiFi + ESP-NOW auto-setup (Linux)

A Python script that sets up an Arduino UNO R4 WiFi for ESP-NOW on Linux.

ESP-NOW runs on the board's ESP32-S3, not the RA4M1. The script flashes custom
ESP-NOW bridge firmware onto the ESP32-S3 and loads a sketch on the RA4M1 that
talks to it over a UART.

## What it does
1. Installs `arduino-cli`, `esptool`, and the `arduino:renesas_uno` and `esp32:esp32` cores
2. Sets up udev rules and `dialout` group access
3. Generates the project in `~/r4wifi-espnow` (RA4M1 sketch + ESP32-S3 ESP-NOW bridge)
4. Uploads the RA4M1 sketch, then guides the ESP32-S3 flash

## Usage
```
python3 r4wifi_espnow_setup.py --setup-only
python3 r4wifi_espnow_setup.py --esp-rx <GPIO> --esp-tx <GPIO>
```
Find the ESP32-S3 UART GPIOs in the UNO R4 WiFi schematic or the
`arduino/uno-r4-wifi-usb-bridge` repo.

## Caveats
- Untested on hardware. The UART pins and the RA4M1 `Serial2` assumption need verifying.
- Flashing replaces Arduino's ESP32-S3 bridge firmware (WiFiS3, USB serial passthrough).
  Restore it with Arduino's official firmware updater.
- The ESP32-S3 must be put in download mode manually (short GND to its download pad).

## Chat summary
Built from a conversation with Claude: the request was an automatic Linux Python script
to prepare the R4 WiFi for ESP-NOW; the script, run order, and caveats above came out of it.
