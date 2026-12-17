#pragma once
// ================== SUA CHO PHU HOP ==================

// WiFi nha ban (ESP32 chi ho tro 2.4GHz)
#define WIFI_SSID      "TEN_WIFI"
#define WIFI_PASS      "MAT_KHAU_WIFI"

// MQTT broker tren cloud. Phai GIONG voi server/.env
// Mac dinh: broker cong cong EMQX (khong can dang ky) qua TLS.
// Nen dung HiveMQ Cloud (free) co user/pass de an toan hon.
#define MQTT_HOST      "broker.emqx.io"
#define MQTT_PORT      8883
#define MQTT_USE_TLS   1
#define MQTT_USER      ""
#define MQTT_PASS      ""

// Ma rieng cua nha ban -> topic "aiot/<HOME_ID>/..."
// Phai GIONG HOME_ID trong server/.env
#define HOME_ID        "home-doi-ma-nay"

// Chan LED den / quat (GPIO -> dien tro 220 ohm -> LED -> GND)
#define LIGHT_PIN      25
#define FAN_PIN        26
#define RELAY_ACTIVE_LOW 0   // LED noi truc tiep: muc CAO = sang
