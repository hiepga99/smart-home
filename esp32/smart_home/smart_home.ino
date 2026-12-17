// Smart home ESP32: LED den + LED quat + LCD, dieu khien qua MQTT.
// Topic:
//   aiot/<HOME_ID>/cmd     <- {"device":"light|fan|all|ping","state":"on|off|toggle"}
//   aiot/<HOME_ID>/state   -> {"light":"on","fan":"off","rssi":..,"uptime":..} (retained)
//   aiot/<HOME_ID>/online  -> "1" / "0" (retained, LWT)
// Thu vien can cai: PubSubClient (Nick O'Leary), ArduinoJson (v7), LiquidCrystal_I2C

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include "config.h"

//========================= Chan LCD I2C
#define LCD_SDA     16
#define LCD_SCL     17

LiquidCrystal_I2C lcd(0x27, 16, 2);

WiFiClientSecure tlsClient;
WiFiClient plainClient;
PubSubClient mqtt;

String topicCmd, topicState, topicOnline, clientId;

//========================= Trang thai
bool lightOn = false;
bool fanOn = false;
bool stateDirty = true;    // can gui trang thai len MQTT

unsigned long lastMqttTry = 0;
unsigned long lastHeartbeat = 0;

//========================= LED den / quat
void setRelay(int pin, bool on)
{
  bool level = RELAY_ACTIVE_LOW ? !on : on;
  digitalWrite(pin, level ? HIGH : LOW);
}

void applyOutputs()
{
  setRelay(LIGHT_PIN, lightOn);
  setRelay(FAN_PIN, fanOn);
}

//========================= LCD
void updateLcd()
{
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("SmartHome");
  lcd.setCursor(10, 0);
  lcd.print(mqtt.connected() ? "NET:OK" : "NET:--");
  lcd.setCursor(0, 1);
  lcd.print(lightOn ? "Den:ON " : "Den:OFF");
  lcd.setCursor(8, 1);
  lcd.print(fanOn ? "Quat:ON" : "Quat:OFF");
}

//========================= Xu ly lenh (tu MQTT hoac Serial)
bool nextState(const String &st, bool cur)
{
  if (st == "on") return true;
  if (st == "off") return false;
  if (st == "toggle") return !cur;
  return cur;
}

void handleCommand(String dev, String st)
{
  dev.toLowerCase();
  st.toLowerCase();
  Serial.printf("CMD %s -> %s\n", dev.c_str(), st.c_str());

  if (dev == "light" || dev == "all") lightOn = nextState(st, lightOn);
  if (dev == "fan" || dev == "all") fanOn = nextState(st, fanOn);

  applyOutputs();
  updateLcd();
  stateDirty = true;   // ke ca "ping" cung tra trang thai
}

void onMqttMessage(char *topic, byte *payload, unsigned int len)
{
  JsonDocument doc;
  if (deserializeJson(doc, payload, len))
  {
    Serial.println("JSON loi");
    return;
  }
  String dev = doc["device"] | "";
  String st = doc["state"] | "";
  handleCommand(dev, st);
}

void publishState()
{
  JsonDocument d;
  d["light"] = lightOn ? "on" : "off";
  d["fan"] = fanOn ? "on" : "off";
  d["rssi"] = WiFi.RSSI();
  d["uptime"] = millis() / 1000;
  char buf[256];
  size_t n = serializeJson(d, buf, sizeof(buf));
  if (mqtt.publish(topicState.c_str(), (const uint8_t *)buf, n, true))
  {
    stateDirty = false;
    lastHeartbeat = millis();
  }
}

//========================= Ket noi
void connectMqtt()
{
  if (WiFi.status() != WL_CONNECTED) return;
  if (millis() - lastMqttTry < 5000) return;
  lastMqttTry = millis();

  Serial.printf("MQTT -> %s:%d ...", MQTT_HOST, MQTT_PORT);
  const char *user = strlen(MQTT_USER) ? MQTT_USER : nullptr;
  const char *pass = strlen(MQTT_PASS) ? MQTT_PASS : nullptr;
  if (mqtt.connect(clientId.c_str(), user, pass, topicOnline.c_str(), 1, true, "0"))
  {
    Serial.println(" OK");
    mqtt.publish(topicOnline.c_str(), "1", true);
    mqtt.subscribe(topicCmd.c_str(), 1);
    stateDirty = true;
    updateLcd();
  }
  else
  {
    Serial.printf(" loi rc=%d\n", mqtt.state());
  }
}

void readSerial()
{
  // Test khong can mang: go "light on", "fan toggle", "all off"
  if (!Serial.available()) return;
  String line = Serial.readStringUntil('\n');
  line.trim();
  int sp = line.indexOf(' ');
  if (sp > 0) handleCommand(line.substring(0, sp), line.substring(sp + 1));
}

void service()
{
  if (!mqtt.connected()) connectMqtt();
  mqtt.loop();
  if (millis() - lastHeartbeat > 30000) stateDirty = true;
  if (stateDirty && mqtt.connected()) publishState();
  readSerial();
}

//========================= Setup / Loop
void setup()
{
  Serial.begin(115200);

  // Dat muc TAT truoc khi bat OUTPUT de relay khong bi "nhay" luc khoi dong
  setRelay(LIGHT_PIN, false);
  setRelay(FAN_PIN, false);
  pinMode(LIGHT_PIN, OUTPUT);
  pinMode(FAN_PIN, OUTPUT);


  Wire.setPins(LCD_SDA, LCD_SCL);
  lcd.init();
  lcd.backlight();
  lcd.setCursor(0, 0);
  lcd.print("SMART HOME AIOT");
  lcd.setCursor(0, 1);
  lcd.print("Ket noi WiFi...");

  topicCmd = String("aiot/") + HOME_ID + "/cmd";
  topicState = String("aiot/") + HOME_ID + "/state";
  topicOnline = String("aiot/") + HOME_ID + "/online";
  clientId = String("esp32-") + HOME_ID + "-" + String((uint32_t)ESP.getEfuseMac(), HEX);

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  unsigned long t = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t < 15000) delay(250);
  Serial.printf("WiFi: %s IP=%s\n", WiFi.status() == WL_CONNECTED ? "OK" : "CHUA",
                WiFi.localIP().toString().c_str());

  if (MQTT_USE_TLS)
  {
    tlsClient.setInsecure();   // ma hoa nhung khong kiem chung chi broker (du cho bai hoc)
    mqtt.setClient(tlsClient);
  }
  else
  {
    mqtt.setClient(plainClient);
  }
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(onMqttMessage);
  mqtt.setBufferSize(512);
  mqtt.setKeepAlive(30);

  updateLcd();
}

void loop()
{
  service();
  delay(20);
}
