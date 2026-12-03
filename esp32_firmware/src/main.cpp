#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiManager.h>
#include <Preferences.h>
#include <ArduinoJson.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <OneWire.h>
#include <DallasTemperature.h>

const char* serverUrl = "https://koikoi-pond.onrender.com/api/sensors/upload/";

#define ONE_WIRE_BUS 4
#define LCD_SDA 21
#define LCD_SCL 22
#define BOOT_PIN 0

OneWire oneWire(ONE_WIRE_BUS);
DallasTemperature sensors(&oneWire);
LiquidCrystal_I2C lcd(0x27, 16, 2);
Preferences prefs;

char deviceId[32] = "KOI_POND_01";
bool shouldSaveConfig = false;

void saveConfigCallback() {
  shouldSaveConfig = true;
}

void loadDeviceId() {
  prefs.begin("koi_iot", true);
  String savedId = prefs.getString("device_id", "KOI_POND_01");
  prefs.end();
  savedId.trim();
  if (savedId.length() == 0) savedId = "KOI_POND_01";
  savedId.toCharArray(deviceId, sizeof(deviceId));
}

void saveDeviceId(const char* newId) {
  String cleanId(newId);
  cleanId.trim();
  if (cleanId.length() == 0) cleanId = "KOI_POND_01";
  prefs.begin("koi_iot", false);
  prefs.putString("device_id", cleanId);
  prefs.end();
  cleanId.toCharArray(deviceId, sizeof(deviceId));
}

void checkBootButtonToResetWifi() {
  if (digitalRead(BOOT_PIN) == LOW) {
    unsigned long pressStart = millis();
    while (digitalRead(BOOT_PIN) == LOW) {
      if (millis() - pressStart >= 1000) {
        Serial.println("[TEST TEMP] Nhan BOOT -> Reset Wi-Fi...");
        lcd.clear();
        lcd.setCursor(0, 0);
        lcd.print("Reset WiFi...");
        WiFiManager wmTemp;
        wmTemp.resetSettings();
        WiFi.disconnect(true, true);
        delay(1000);
        ESP.restart();
      }
      delay(20);
    }
  }
}

bool sendToWeb(float tempC, float ph, float tds, float turb) {
  if (WiFi.status() != WL_CONNECTED) {
    WiFi.reconnect();
    return false;
  }

  HTTPClient http;
  http.begin(serverUrl);
  http.addHeader("Content-Type", "application/json");

  StaticJsonDocument<256> doc;
  doc["device_id"] = deviceId;
  doc["temperature"] = tempC;
  doc["ph"] = ph;
  doc["tds"] = tds;
  doc["turbidity"] = turb;

  String body;
  serializeJson(doc, body);

  int code = http.POST(body);
  bool ok = (code > 0 && code < 400);
  Serial.printf("[WEB POST] HTTP %d | Payload: %s\n", code, body.c_str());
  http.end();
  return ok;
}

void setup() {
  Serial.begin(115200);
  delay(200);
  pinMode(BOOT_PIN, INPUT_PULLUP);
  loadDeviceId();

  Wire.begin(LCD_SDA, LCD_SCL);
  lcd.init();
  lcd.backlight();
  lcd.setCursor(0, 0);
  lcd.print("Test Temp GPIO4");
  lcd.setCursor(0, 1);
  lcd.print(deviceId);

  WiFiManager wm;
  wm.setSaveConfigCallback(saveConfigCallback);
  WiFiManagerParameter custom_device_id("device_id", "Device ID", deviceId, sizeof(deviceId) - 1);
  wm.addParameter(&custom_device_id);

  if (!wm.autoConnect("KoiPond_Setup")) {
    delay(2000);
    ESP.restart();
  }

  if (shouldSaveConfig) {
    saveDeviceId(custom_device_id.getValue());
  }

  sensors.begin();
  Serial.printf("Bat dau test DS18B20 (GPIO4) cho device: %s\n", deviceId);
}

void loop() {
  checkBootButtonToResetWifi();

  sensors.requestTemperatures();
  float waterTemp = sensors.getTempCByIndex(0);
  bool sensorOk = (waterTemp != DEVICE_DISCONNECTED_C && waterTemp > -55.0f && waterTemp < 125.0f);

  float tempToSend = sensorOk ? waterTemp : 24.5f;
  float dummyPh = 7.2f;
  float dummyTds = 250.0f;
  float dummyTurb = 15.0f;

  if (sensorOk) {
    Serial.printf("[TEMP TEST] DS18B20 = %.2f C (OK)\n", waterTemp);
  } else {
    Serial.println("[TEMP TEST] Loi doc DS18B20 (kiem tra day DATA GPIO4 & tro keo 4.7k)");
  }

  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("TEST TEMP (G4)");
  lcd.setCursor(0, 1);
  if (sensorOk) {
    lcd.print("Temp: ");
    lcd.print(waterTemp, 2);
    lcd.print(" C");
  } else {
    lcd.print("DS18B20 ERROR!");
  }

  sendToWeb(tempToSend, dummyPh, dummyTds, dummyTurb);
  delay(5000);
}