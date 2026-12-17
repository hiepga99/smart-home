// Board loa XiaoZhi MZ01-C3-LCD cho do an AIoT nha thong minh.
// Dua tren doit-ai-02-kit-lcd (SmartArduino/DOIT_AI, MIT), them:
//   - quan ly pin (bao sac, muc pin, giu nguon, tu tat) theo thong so firmware goc
//   - font tieng Viet (Be Vietnam Pro 16px)
//   - giam sang man hinh khi khong dung
#include "wifi_board.h"
#include "audio/codecs/vb6824_audio_codec.h"
#include "display/lcd_display.h"
#include "application.h"
#include "button.h"
#include "config.h"
#include "power_manager.h"
#include "power_save_timer.h"

#include <esp_log.h>
#include <esp_lcd_panel_vendor.h>
#include <driver/spi_common.h>

#include "font_awesome_symbols.h"
#include "settings.h"
#include "assets/lang_config.h"

#define TAG "Mz01C3Lcd"

LV_FONT_DECLARE(font_vi_16_4);
LV_FONT_DECLARE(font_awesome_16_4);

// Bat chan giu nguon cang som cang tot: neu khong, khi chay pin, nha nut nguon la loa tat
static bool HoldPower() {
    gpio_config_t io = {};
    io.pin_bit_mask = 1ULL << POWER_KEEP_GPIO;
    io.mode = GPIO_MODE_OUTPUT;
    gpio_config(&io);
    gpio_set_level(POWER_KEEP_GPIO, POWER_KEEP_LEVEL);
    return true;
}

class Mz01C3Lcd : public WifiBoard {
private:
    bool power_held_;
    Button boot_button_;
    Button volume_up_button_;
    Button volume_down_button_;
    VbAduioCodec audio_codec_;
    LcdDisplay* display_ = nullptr;
    PowerManager* power_manager_ = nullptr;
    PowerSaveTimer* power_save_timer_ = nullptr;

    void InitializePowerManager() {
        power_manager_ = new PowerManager(POWER_CHARGE_DETECT_GPIO, POWER_BATTERY_ADC_CHANNEL,
                                          BATTERY_MV_FULL, BATTERY_MV_EMPTY,
                                          POWER_KEEP_GPIO, POWER_KEEP_LEVEL);
        power_manager_->OnChargingStatusChanged([this](bool charging) {
            // Dang sac thi khong tu tat
            if (power_save_timer_) power_save_timer_->SetEnabled(!charging);
        });
    }

    void InitializePowerSaveTimer() {
        // cpu_max_freq = -1: khong vao light sleep (UART 2 Mbit/s cua VB6824 can chay lien tuc
        // de chip con nghe duoc tu danh thuc)
        power_save_timer_ = new PowerSaveTimer(-1, SECONDS_TO_DIM, SECONDS_TO_POWER_OFF);
        power_save_timer_->OnEnterSleepMode([this]() {
            ESP_LOGI(TAG, "Khong dung -> giam sang man hinh");
            GetDisplay()->SetChatMessage("system", "");
            GetDisplay()->SetEmotion("sleepy");
            GetBacklight()->SetBrightness(10);
        });
        power_save_timer_->OnExitSleepMode([this]() {
            GetDisplay()->SetEmotion("neutral");
            GetBacklight()->RestoreBrightness();
        });
        power_save_timer_->OnShutdownRequest([this]() {
            // Goi moi giay sau moc 30 phut -> chi tat 1 lan (dang cam USB thi loa van chay)
            static bool done = false;
            if (!done && !power_manager_->IsCharging()) {
                done = true;
                power_manager_->PowerOff();
            }
        });
        power_save_timer_->SetEnabled(true);
    }

    void InitializeButtons() {
        boot_button_.OnClick([this]() {
            power_save_timer_->WakeUp();
            Application::GetInstance().ToggleChatState();
        });
        boot_button_.OnPressRepeaDone([this](uint16_t count) {
            if (count >= 3) {
                ResetWifiConfiguration();   // bam nhanh 3 lan -> vao che do cai WiFi
            }
        });

        volume_up_button_.OnClick([this]() {
            power_save_timer_->WakeUp();
            auto codec = GetAudioCodec();
            int volume = codec->output_volume() + 10;
            if (volume > 100) volume = 100;
            codec->SetOutputVolume(volume);
            GetDisplay()->ShowNotification(Lang::Strings::VOLUME + std::to_string(volume));
        });
        volume_up_button_.OnLongPress([this]() {
            power_save_timer_->WakeUp();
            GetAudioCodec()->SetOutputVolume(100);
            GetDisplay()->ShowNotification(Lang::Strings::MAX_VOLUME);
        });

        volume_down_button_.OnClick([this]() {
            power_save_timer_->WakeUp();
            auto codec = GetAudioCodec();
            int volume = codec->output_volume() - 10;
            if (volume < 0) volume = 0;
            codec->SetOutputVolume(volume);
            GetDisplay()->ShowNotification(Lang::Strings::VOLUME + std::to_string(volume));
        });
        volume_down_button_.OnLongPress([this]() {
            power_save_timer_->WakeUp();
            GetAudioCodec()->SetOutputVolume(0);
            GetDisplay()->ShowNotification(Lang::Strings::MUTED);
        });
    }

    void InitializeSpi() {
        spi_bus_config_t buscfg = {};
        buscfg.mosi_io_num = DISPLAY_MOSI_PIN;
        buscfg.miso_io_num = GPIO_NUM_NC;
        buscfg.sclk_io_num = DISPLAY_CLK_PIN;
        buscfg.quadwp_io_num = GPIO_NUM_NC;
        buscfg.quadhd_io_num = GPIO_NUM_NC;
        buscfg.max_transfer_sz = DISPLAY_WIDTH * DISPLAY_HEIGHT * sizeof(uint16_t);
        ESP_ERROR_CHECK(spi_bus_initialize(SPI2_HOST, &buscfg, SPI_DMA_CH_AUTO));
    }

    void InitializeLcdDisplay() {
        esp_lcd_panel_io_handle_t panel_io = nullptr;
        esp_lcd_panel_handle_t panel = nullptr;
        esp_lcd_panel_io_spi_config_t io_config = {};
        io_config.cs_gpio_num = DISPLAY_CS_PIN;
        io_config.dc_gpio_num = DISPLAY_DC_PIN;
        io_config.spi_mode = 3;
        io_config.pclk_hz = 80 * 1000 * 1000;
        io_config.trans_queue_depth = 10;
        io_config.lcd_cmd_bits = 8;
        io_config.lcd_param_bits = 8;
        ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi(SPI2_HOST, &io_config, &panel_io));

        esp_lcd_panel_dev_config_t panel_config = {};
        panel_config.reset_gpio_num = DISPLAY_RST_PIN;
        panel_config.rgb_ele_order = DISPLAY_RGB_ORDER;
        panel_config.bits_per_pixel = 16;
        ESP_ERROR_CHECK(esp_lcd_new_panel_st7789(panel_io, &panel_config, &panel));

        esp_lcd_panel_reset(panel);
        vTaskDelay(pdMS_TO_TICKS(100));
        esp_lcd_panel_reset(panel);
        esp_lcd_panel_init(panel);
        esp_lcd_panel_invert_color(panel, DISPLAY_INVERT_COLOR);
        esp_lcd_panel_swap_xy(panel, DISPLAY_SWAP_XY);
        esp_lcd_panel_mirror(panel, DISPLAY_MIRROR_X, DISPLAY_MIRROR_Y);
        display_ = new SpiLcdDisplay(panel_io, panel,
                                     DISPLAY_WIDTH, DISPLAY_HEIGHT, DISPLAY_OFFSET_X, DISPLAY_OFFSET_Y,
                                     DISPLAY_MIRROR_X, DISPLAY_MIRROR_Y, DISPLAY_SWAP_XY,
                                     {
                                         .text_font = &font_vi_16_4,
                                         .icon_font = &font_awesome_16_4,
                                         .emoji_font = font_emoji_64_init(),
                                     });
    }

public:
    Mz01C3Lcd()
        : power_held_(HoldPower()),
          boot_button_(BOOT_BUTTON_GPIO, false),
          volume_up_button_(VOLUME_UP_BUTTON_GPIO),
          volume_down_button_(VOLUME_DOWN_BUTTON_GPIO),
          audio_codec_(CODEC_TX_GPIO, CODEC_RX_GPIO) {
        InitializePowerManager();
        InitializePowerSaveTimer();
        InitializeButtons();
        InitializeSpi();
        InitializeLcdDisplay();
        GetBacklight()->RestoreBrightness();

        // Tu danh thuc nam trong chip VB6824 (khong doi duoc): chip gui lai cau lenh da nhan
        audio_codec_.OnWakeUp([this](const std::string& command) {
            power_save_timer_->WakeUp();
            if (command == std::string(vb6824_get_wakeup_word())) {
                if (Application::GetInstance().GetDeviceState() != kDeviceStateListening) {
                    Application::GetInstance().WakeWordInvoke("你好小智");
                }
            } else if (command == "开始配网") {   // lenh "bat dau cai mang" cua chip
                ResetWifiConfiguration();
            }
        });
    }

    AudioCodec* GetAudioCodec() override { return &audio_codec_; }

    Display* GetDisplay() override { return display_; }

    Backlight* GetBacklight() override {
        static PwmBacklight backlight(DISPLAY_BACKLIGHT_PIN, DISPLAY_BACKLIGHT_OUTPUT_INVERT);
        return &backlight;
    }

    bool GetBatteryLevel(int& level, bool& charging, bool& discharging) override {
        level = power_manager_->GetBatteryLevel();
        charging = power_manager_->IsCharging();
        discharging = power_manager_->IsDischarging();
        return true;
    }

    void SetPowerSaveMode(bool enabled) override {
        if (!enabled) {
            power_save_timer_->WakeUp();
        }
        WifiBoard::SetPowerSaveMode(enabled);
    }
};

DECLARE_BOARD(Mz01C3Lcd);
