#pragma once
#include <Arduino.h>
#include <Wire.h>

// SSD1306, 128 x 32, internal charge pump. No external library.
// 16-byte transfers leave the foreground loop free to service the 20 ms clock.
namespace HallDisplay {
static uint8_t address = 0;
static uint8_t pixels[512];
static size_t pos = sizeof pixels;
static bool needsOn = false;

static bool transfer(uint8_t kind, const uint8_t *bytes, size_t count) {
  Wire.beginTransmission(address);
  Wire.write(kind);
  const size_t sent = Wire.write(bytes, count);
  const uint8_t status = Wire.endTransmission();
  if (status != 0 || sent != count) {
    address = 0;  // stop on a failed transfer; RST retries detection
    return false;
  }
  return true;
}

static void begin(int sda, int scl) {
  if (!Wire.begin(sda, scl, 100000)) return;
  Wire.setTimeOut(8);
  delay(100);
  for (uint8_t candidate = 0x3C; candidate <= 0x3D; ++candidate) {
    Wire.beginTransmission(candidate);
    if (Wire.endTransmission() == 0) { address = candidate; break; }
  }
  if (!address) return;
  // Horizontal addressing wraps to column zero after the fourth page.
  const uint8_t config[] = {
    0xAE, 0xD5,0x80, 0xA8,31, 0xD3,0, 0x40, 0x8D,0x14,
    0x20,0, 0xA1,0xC8, 0xDA,0x02, 0x81,0x83, 0xD9,0xF1,
    0xDB,0x40, 0xA4,0xA6,0x2E
  };
  const uint8_t window[] = {0x21,0,127,0x22,0,3};
  if (transfer(0,config,sizeof config) && transfer(0,window,sizeof window))
    needsOn = true; // wait until the entire first image is in RAM
}

static void dot(int x, int y) {
  if (x >= 0 && x < 128 && y >= 0 && y < 32)
    pixels[x + 128*(y/8)] |= uint8_t(1u << (y%8));
}

static void label(int x, int y, const char *s, int scale) {
  static const char keys[] = "0123456789HALDC+-";
  static const uint8_t font[][5] = {
    {62,81,73,69,62},{0,66,127,64,0},{98,81,73,73,70},{34,65,73,73,54},
    {24,20,18,127,16},{39,69,69,69,57},{62,73,73,73,50},{1,113,9,5,3},
    {54,73,73,73,54},{38,73,73,73,62},{127,8,8,8,127},{126,9,9,9,126},
    {127,64,64,64,64},{127,65,65,34,28},{62,65,65,65,34},
    {8,8,62,8,8},{8,8,8,8,8}
  };
  for (; *s; ++s, x += 6*scale) {
    const char *key = strchr(keys,*s);
    if (!key) continue;
    const uint8_t *g = font[key-keys];
    for (int i=0; i<5*scale; ++i)
      for (int j=0; j<7*scale; ++j)
        if (g[i/scale] & (1u << (j/scale))) dot(x+i,y+j);
  }
}

// D is a signed change relative to the first second, not a force measurement.
static void render(int hall, bool ready, int delta) {
  if (!address || pos < sizeof pixels) return;
  memset(pixels,0,sizeof pixels);
  char value[20];
  snprintf(value,sizeof value,"HALL %4d",hall);
  label(2,0,value,2);
  if (ready) snprintf(value,sizeof value,"D %+d",delta);
  else snprintf(value,sizeof value,"D ----");
  label(2,17,value,1);
  label(114,17,address == 0x3C ? "3C" : "3D",1);
  for (int x=1; x<=126; ++x) { dot(x,26); dot(x,31); }
  const int end = constrain(64 + delta*61/512, 3, 125);
  for (int y=27; y<31; ++y) {
    dot(1,y); dot(126,y); dot(64,y);
    if (ready)
      for (int x=3; x<=125; ++x)
        if ((x>=64 && x<=end) || (x<=64 && x>=end)) dot(x,y);
  }
  pos = 0;
}

static void service() {
  if (!address) return;
  if (pos < sizeof pixels) {
    if (transfer(0x40,pixels+pos,16)) pos+=16;
  } else if (needsOn) {
    const uint8_t on = 0xAF;
    transfer(0,&on,1);
    needsOn = false;
  }
}
}
