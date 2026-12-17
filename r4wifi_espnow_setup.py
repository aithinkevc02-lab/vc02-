#!/usr/bin/env python3
"""
Arduino UNO R4 WiFi + ESP-NOW automatic setup (Linux)

What it does:
  1. Installs arduino-cli, esptool, and the needed board cores
  2. Fixes USB permissions (udev rules + dialout group)
  3. Generates a ready project: RA4M1 sketch + ESP32-S3 ESP-NOW bridge firmware
  4. Compiles and uploads the RA4M1 sketch, then guides the ESP32-S3 flash

Usage:
  python3 r4wifi_espnow_setup.py --esp-rx <GPIO> --esp-tx <GPIO>
  python3 r4wifi_espnow_setup.py --setup-only      (install tools + generate project only)

--esp-rx / --esp-tx are the ESP32-S3 GPIOs wired to the RA4M1 UART.
Look them up in the UNO R4 WiFi schematic or the arduino/uno-r4-wifi-usb-bridge repo.
"""
import argparse, json, os, shutil, subprocess, sys, textwrap
from pathlib import Path

HOME = Path.home()
BASE = HOME / "r4wifi-espnow"
BIN = HOME / ".local" / "bin"
CLI = BIN / "arduino-cli"
VENV = BASE / ".venv"
ESP_URL = "https://espressif.github.io/arduino-esp32/package_esp32_index.json"
FQBN_R4 = "arduino:renesas_uno:unor4wifi"
FQBN_ESP = "esp32:esp32:esp32s3"

def run(cmd, check=True, **kw):
    print(f"\n$ {' '.join(map(str, cmd))}")
    return subprocess.run(list(map(str, cmd)), check=check, **kw)

def step(msg): print(f"\n=== {msg} ===")

def install_arduino_cli():
    step("Installing arduino-cli")
    if CLI.exists() or shutil.which("arduino-cli"):
        print("already installed"); return
    BIN.mkdir(parents=True, exist_ok=True)
    run(["bash", "-c",
         f"curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh "
         f"| BINDIR={BIN} sh"])

def cli(*args, **kw):
    exe = str(CLI) if CLI.exists() else "arduino-cli"
    return run([exe, *args], **kw)

def install_cores():
    step("Installing board cores")
    cli("config", "init", check=False)
    cli("config", "add", "board_manager.additional_urls", ESP_URL, check=False)
    cli("core", "update-index")
    cli("core", "install", "arduino:renesas_uno")
    cli("core", "install", "esp32:esp32")

def install_esptool():
    step("Installing esptool")
    if not VENV.exists():
        run([sys.executable, "-m", "venv", VENV])
    run([VENV / "bin" / "pip", "install", "--upgrade", "pip", "esptool", "pyserial"])

def fix_permissions():
    step("USB permissions")
    rules = ('SUBSYSTEM=="tty", ATTRS{idVendor}=="2341", MODE="0666"\n'
             'SUBSYSTEM=="tty", ATTRS{idVendor}=="303a", MODE="0666"\n'
             'SUBSYSTEM=="usb", ATTRS{idVendor}=="2341", MODE="0666"\n'
             'SUBSYSTEM=="usb", ATTRS{idVendor}=="303a", MODE="0666"\n')
    tmp = BASE / "99-arduino-esp.rules"
    tmp.write_text(rules)
    try:
        run(["sudo", "cp", tmp, "/etc/udev/rules.d/99-arduino-esp.rules"])
        run(["sudo", "udevadm", "control", "--reload-rules"])
        run(["sudo", "udevadm", "trigger"])
        run(["sudo", "usermod", "-aG", "dialout", os.getenv("USER", "")], check=False)
    except subprocess.CalledProcessError:
        print("Could not set udev rules (sudo needed). Continuing.")

ESP_SKETCH = r'''
// ESP32-S3 side: ESP-NOW <-> UART bridge to the RA4M1
#include <WiFi.h>
#include <esp_now.h>

#define RA_RX __ESP_RX__   // ESP32-S3 GPIO receiving from RA4M1
#define RA_TX __ESP_TX__   // ESP32-S3 GPIO sending to RA4M1

uint8_t BROADCAST[6] = {0xFF,0xFF,0xFF,0xFF,0xFF,0xFF};

void onRecv(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  Serial1.write(data, len);
}

void setup() {
  Serial1.begin(115200, SERIAL_8N1, RA_RX, RA_TX);
  WiFi.mode(WIFI_STA);
  if (esp_now_init() != ESP_OK) return;
  esp_now_register_recv_cb(onRecv);
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, BROADCAST, 6);
  peer.channel = 0;
  peer.encrypt = false;
  esp_now_add_peer(&peer);
}

void loop() {
  uint8_t buf[250];
  int n = 0;
  while (Serial1.available() && n < (int)sizeof(buf)) buf[n++] = Serial1.read();
  if (n) esp_now_send(BROADCAST, buf, n);
  delay(5);
}
'''

R4_SKETCH = r'''
// RA4M1 side: talks to the ESP32-S3 over its internal UART (Serial2 on UNO R4 WiFi)
void setup() {
  Serial.begin(115200);
  Serial2.begin(115200);
}

unsigned long last = 0;
void loop() {
  if (millis() - last > 2000) {
    Serial2.println("hello from R4");   // goes out via ESP-NOW broadcast
    last = millis();
  }
  while (Serial2.available()) Serial.write(Serial2.read());  // received via ESP-NOW
}
'''

def generate_project(rx, tx):
    step("Generating project")
    (BASE / "esp32_espnow_bridge").mkdir(parents=True, exist_ok=True)
    (BASE / "r4_espnow_app").mkdir(parents=True, exist_ok=True)
    esp = ESP_SKETCH.replace("__ESP_RX__", str(rx if rx is not None else -1)) \
                    .replace("__ESP_TX__", str(tx if tx is not None else -1))
    (BASE / "esp32_espnow_bridge" / "esp32_espnow_bridge.ino").write_text(esp)
    (BASE / "r4_espnow_app" / "r4_espnow_app.ino").write_text(R4_SKETCH)
    print(f"Project in {BASE}")

def find_port(vid_hint):
    out = subprocess.run([str(CLI), "board", "list", "--format", "json"],
                         capture_output=True, text=True).stdout
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return None
    ports = data.get("detected_ports", data) if isinstance(data, dict) else data
    for p in ports:
        props = p.get("port", {}).get("properties", {})
        if props.get("vid", "").lower().endswith(vid_hint):
            return p["port"]["address"]
    return None

def upload_r4():
    step("Compile + upload RA4M1 sketch")
    port = find_port("2341")
    if not port:
        print("UNO R4 WiFi not detected. Plug it in (double-tap reset if needed) and rerun.")
        return
    sk = BASE / "r4_espnow_app"
    cli("compile", "--fqbn", FQBN_R4, sk)
    cli("upload", "-p", port, "--fqbn", FQBN_R4, sk)

def flash_esp():
    step("Flash ESP32-S3 ESP-NOW firmware")
    sk = BASE / "esp32_espnow_bridge"
    cli("compile", "--fqbn", f"{FQBN_ESP}:CDCOnBoot=cdc", sk)
    print(textwrap.dedent("""
        Put the ESP32-S3 in download mode now:
          1. Unplug USB.
          2. Short the GND pin to the ESP32 download/boot pad (see Arduino's
             'UNO R4 WiFi firmware update' guide for its location).
          3. Plug USB back in. Keep the short in place.
    """))
    input("Press Enter when the board is in download mode... ")
    port = find_port("303a")
    if not port:
        print("No ESP32-S3 in download mode found (expected USB ID 303a). Aborting flash.")
        return
    cli("upload", "-p", port, "--fqbn", FQBN_ESP, sk)
    print("\nDone. Remove the short and replug the board.")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--esp-rx", type=int)
    ap.add_argument("--esp-tx", type=int)
    ap.add_argument("--setup-only", action="store_true")
    a = ap.parse_args()
    if not sys.platform.startswith("linux"):
        sys.exit("Linux only.")
    BASE.mkdir(parents=True, exist_ok=True)
    install_arduino_cli(); install_cores(); install_esptool(); fix_permissions()
    generate_project(a.esp_rx, a.esp_tx)
    if a.setup_only:
        print("Setup finished."); return
    if a.esp_rx is None or a.esp_tx is None:
        sys.exit("Provide --esp-rx and --esp-tx (ESP32-S3 GPIOs wired to the RA4M1 UART).")
    upload_r4()
    flash_esp()
    print("\nAll done. Log out/in once so the dialout group takes effect.")

if __name__ == "__main__":
    main()
