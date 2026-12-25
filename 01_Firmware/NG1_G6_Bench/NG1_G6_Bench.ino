// ISOLATED TEST FIXTURE ONLY. No EMG module, electrodes or body connection.
// G6 input is a passive test divider. Never use this as a training source.
// NeuroGrip NG1 | GOOUUU ESP32-S3 V3 | Arduino-ESP32 4.0.0
// Hall + SSD1306 bench build. Confirm permission to replace existing firmware first.
// Use the OTG connector, Hardware CDC and JTAG, CDC On Boot Enabled. Disconnect EMG board and electrodes.
#include <Arduino.h>
#include "HallDisplay.h"
#if !defined(CONFIG_IDF_TARGET_ESP32S3)
#error "Select an ESP32-S3 board"
#endif

#if !ARDUINO_USB_CDC_ON_BOOT || !ARDUINO_USB_MODE
#error "Tools: USB CDC On Boot = Enabled, USB Mode = Hardware CDC and JTAG"
#endif

constexpr int HALL_PIN = 4;
constexpr int FSR_PIN  = 5;
constexpr int BENCH_PIN = 6; // jumper to 0 V or midpoint of a 10k/10k jig ONLY
constexpr int OLED_SDA = 8, OLED_SCL = 9; // optional, no display library required
constexpr bool FSR_INSTALLED = false; // enable only after divider verification
constexpr uint32_t PERIOD_MS = 20;
uint32_t due, seq = 0;
uint32_t referenceSum = 0;
int referenceCount = 0, reference = 0;
uint32_t lastDraw = 0;

void setup() {
  Serial.begin(115200);
  analogReadResolution(12);
  pinMode(HALL_PIN, INPUT);
  pinMode(BENCH_PIN, INPUT);
  if (FSR_INSTALLED) pinMode(FSR_PIN, INPUT);
  HallDisplay::begin(OLED_SDA, OLED_SCL);
  due = millis();
}

void loop() {
  const uint32_t now = millis();
  const int32_t late = (int32_t)(now - due);
  if (late < 0) {
    // Keep an I2C timeout away from the next sampling deadline.
    if (late <= -11) HallDisplay::service();
    delay(1);
    return;
  }
  // Skip delayed time slots instead of repeating a sample.
  const uint32_t skipped = (uint32_t)late / PERIOD_MS;
  seq += skipped;
  due += (skipped + 1U) * PERIOD_MS;
  const int hall = analogRead(HALL_PIN);
  const int fsr = FSR_INSTALLED ? analogRead(FSR_PIN) : -1;
  const int fixture = analogRead(BENCH_PIN);
  Serial.printf("NG1,%lu,%lu,%d,%d,%d\n",
                 (unsigned long)now, (unsigned long)seq, hall, fsr, fixture);
  ++seq;
  // Only the OLED uses the startup reference. Keep NG1 raw values unchanged.
  if (referenceCount < 50) {
    referenceSum += hall;
    if (++referenceCount == 50) reference = (referenceSum + 25) / 50;
  }
  if (seq == 1 || now - lastDraw >= 200) {
    HallDisplay::render(hall, referenceCount == 50, hall - reference);
    lastDraw = now;
  }
}

