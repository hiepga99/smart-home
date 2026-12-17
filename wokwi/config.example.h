#pragma once
// ===== Cau hinh cho MO PHONG Wokwi (firmware giu nguyen) =====
#define WIFI_SSID      "Wokwi-GUEST"   // Wi-Fi ao cua Wokwi, co Internet
#define WIFI_PASS      ""

// Cung broker voi server, cong 1883 khong TLS cho nhanh trong mo phong
// (topic dung chung voi cong 8883 ma server dang dung)
#define MQTT_HOST      "broker.emqx.io"
#define MQTT_PORT      1883
#define MQTT_USE_TLS   0
#define MQTT_USER      ""
#define MQTT_PASS      ""

// PHAI GIONG HOME_ID trong server/.env -> web va robo dieu khien duoc board ao
#define HOME_ID        "home-doi-ma-nay"

#define LIGHT_PIN      25
#define FAN_PIN        26
#define RELAY_ACTIVE_LOW 0   // LED noi truc tiep: muc CAO = sang
