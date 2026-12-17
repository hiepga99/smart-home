// Loa XiaoZhi MZ01-C3-LCD (ESP32-C3 + VB6824 + ST7789 240x240 + pin Li-ion).
// Chan cam doc tu firmware goc v1.8.14: trung board doit-ai-02-kit-lcd, them 3 chan nguon.
#ifndef _BOARD_CONFIG_H_
#define _BOARD_CONFIG_H_

#include <driver/gpio.h>
#include <esp_adc/adc_oneshot.h>

#define BOOT_BUTTON_GPIO        GPIO_NUM_9
#define VOLUME_UP_BUTTON_GPIO   GPIO_NUM_8
#define VOLUME_DOWN_BUTTON_GPIO GPIO_NUM_7

// Chip am thanh VB6824 (UART 2 Mbit/s): mic, loa, tu danh thuc "你好小智"
#define CODEC_TX_GPIO           GPIO_NUM_20
#define CODEC_RX_GPIO           GPIO_NUM_10

// Nguon (khoa "charge" / "adc" / "keep" trong cau hinh JSON cua hang)
#define POWER_CHARGE_DETECT_GPIO GPIO_NUM_21     // muc 1 = dang sac
#define POWER_BATTERY_ADC_GPIO   GPIO_NUM_4      // = ADC1 kenh 4
#define POWER_BATTERY_ADC_CHANNEL ADC_CHANNEL_4
#define POWER_KEEP_GPIO          GPIO_NUM_13     // giu nguon khi chay bang pin
#define POWER_KEEP_LEVEL         1
#define BATTERY_MV_FULL          680             // mV tai chan ADC (sau cau chia ap)
#define BATTERY_MV_EMPTY         557
#define SECONDS_TO_DIM           60              // khong dung -> giam sang man hinh
#define SECONDS_TO_POWER_OFF     1800            // khong dung 30 phut (chay pin) -> tat may

#define DISPLAY_BACKLIGHT_PIN GPIO_NUM_5
#define DISPLAY_MOSI_PIN      GPIO_NUM_1
#define DISPLAY_CLK_PIN       GPIO_NUM_3
#define DISPLAY_DC_PIN        GPIO_NUM_0
#define DISPLAY_RST_PIN       GPIO_NUM_2
#define DISPLAY_CS_PIN        GPIO_NUM_12

#define DISPLAY_WIDTH   240
#define DISPLAY_HEIGHT  240
// Man hinh lap xoay 270 do (khoa "lcd.angle" = 270 trong firmware goc): firmware goc xoay LVGL 90 do
// (phan cung: doi truc X/Y + lat Y) va dich 80 px vi bo nho ST7789 la 240x320
#define DISPLAY_MIRROR_X false
#define DISPLAY_MIRROR_Y true
#define DISPLAY_SWAP_XY true
#define DISPLAY_INVERT_COLOR    true
#define DISPLAY_RGB_ORDER  LCD_RGB_ELEMENT_ORDER_RGB
#define DISPLAY_OFFSET_X  80
#define DISPLAY_OFFSET_Y  0
#define DISPLAY_BACKLIGHT_OUTPUT_INVERT false

#endif // _BOARD_CONFIG_H_
