// Quan ly pin cho loa MZ01-C3-LCD.
// Thong so lay tu firmware goc v1.8.14 (dich nguoc lop PowerManager cua hang):
//   - Chan bao sac: muc 1 = dang sac
//   - Do ap pin qua ADC1 (atten 12 dB, co hieu chinh), lay trung binh 20 mau,
//     doc moi giay cho toi khi du 3 mau, sau do moi 60 giay
//   - Dien ap tai chan ADC: 680 mV = day, 557 mV = can
//   - Pin <= 2% va khong sac trong 10 lan kiem tra lien tiep -> nha chan giu nguon (tu tat)
#pragma once

#include <functional>
#include <vector>

#include <driver/gpio.h>
#include <esp_adc/adc_cali.h>
#include <esp_adc/adc_cali_scheme.h>
#include <esp_adc/adc_oneshot.h>
#include <esp_log.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

class PowerManager {
public:
    PowerManager(gpio_num_t charging_pin, adc_channel_t adc_channel, int mv_full, int mv_empty,
                 gpio_num_t keep_pin, int keep_level)
        : charging_pin_(charging_pin), adc_channel_(adc_channel), mv_full_(mv_full),
          mv_empty_(mv_empty), keep_pin_(keep_pin), keep_level_(keep_level) {
        if (charging_pin_ != GPIO_NUM_NC) {
            gpio_config_t io = {};
            io.pin_bit_mask = 1ULL << charging_pin_;
            io.mode = GPIO_MODE_INPUT;
            gpio_config(&io);
        }

        adc_oneshot_unit_init_cfg_t unit_cfg = {};
        unit_cfg.unit_id = ADC_UNIT_1;
        ESP_ERROR_CHECK(adc_oneshot_new_unit(&unit_cfg, &adc_handle_));
        adc_oneshot_chan_cfg_t chan_cfg = {};
        chan_cfg.atten = ADC_ATTEN_DB_12;
        chan_cfg.bitwidth = ADC_BITWIDTH_12;
        ESP_ERROR_CHECK(adc_oneshot_config_channel(adc_handle_, adc_channel_, &chan_cfg));

        adc_cali_curve_fitting_config_t cali_cfg = {};
        cali_cfg.unit_id = ADC_UNIT_1;
        cali_cfg.chan = adc_channel_;
        cali_cfg.atten = ADC_ATTEN_DB_12;
        cali_cfg.bitwidth = ADC_BITWIDTH_12;
        calibrated_ = adc_cali_create_scheme_curve_fitting(&cali_cfg, &cali_handle_) == ESP_OK;
        if (!calibrated_) {
            ESP_LOGW("PowerManager", "ADC chua hieu chinh, muc pin se kem chinh xac");
        }

        esp_timer_create_args_t args = {};
        args.callback = [](void* arg) { static_cast<PowerManager*>(arg)->CheckBattery(); };
        args.arg = this;
        args.name = "battery_check";
        ESP_ERROR_CHECK(esp_timer_create(&args, &timer_));
        ESP_ERROR_CHECK(esp_timer_start_periodic(timer_, 1000000));
    }

    bool IsCharging() const { return charging_; }
    bool IsDischarging() const { return !charging_; }
    int GetBatteryLevel() const { return level_; }
    int GetBatteryMillivolts() const { return millivolts_; }

    void OnChargingStatusChanged(std::function<void(bool)> cb) { on_charging_changed_ = cb; }
    void OnLowBattery(std::function<void(bool)> cb) { on_low_battery_ = cb; }

    // Nha chan giu nguon -> mach nguon ngat (chi co tac dung khi dang chay bang pin;
    // dang cam USB thi loa van chay)
    void PowerOff() {
        if (keep_pin_ == GPIO_NUM_NC || powered_off_) return;
        powered_off_ = true;
        ESP_LOGW("PowerManager", "Tat nguon");
        gpio_set_level(keep_pin_, !keep_level_);
    }

private:
    static constexpr int kWindow = 20;          // so mau lay trung binh
    static constexpr int kFastSamples = 3;      // so mau doc moi giay luc moi bat
    static constexpr int kSlowPeriod = 60;      // sau do doc moi 60 giay
    static constexpr int kLowLevel = 20;        // canh bao pin yeu
    static constexpr int kCriticalLevel = 2;    // tu tat
    static constexpr int kCriticalChecks = 10;

    gpio_num_t charging_pin_;
    adc_channel_t adc_channel_;
    int mv_full_, mv_empty_;
    gpio_num_t keep_pin_;
    int keep_level_;

    adc_oneshot_unit_handle_t adc_handle_ = nullptr;
    adc_cali_handle_t cali_handle_ = nullptr;
    bool calibrated_ = false;
    esp_timer_handle_t timer_ = nullptr;

    std::vector<int> samples_;
    int ticks_ = 0;
    int critical_count_ = 0;
    int level_ = 100;
    int millivolts_ = 0;
    bool charging_ = false;
    bool low_ = false;
    bool powered_off_ = false;
    std::function<void(bool)> on_charging_changed_;
    std::function<void(bool)> on_low_battery_;

    void ReadAdc() {
        int raw = 0, mv = 0;
        if (adc_oneshot_read(adc_handle_, adc_channel_, &raw) != ESP_OK) return;
        if (!calibrated_ || adc_cali_raw_to_voltage(cali_handle_, raw, &mv) != ESP_OK) {
            mv = raw * 2500 / 4095;   // uoc luong khi khong co hieu chinh
        }
        samples_.push_back(mv);
        if ((int)samples_.size() > kWindow) samples_.erase(samples_.begin());

        long sum = 0;
        for (int v : samples_) sum += v;
        millivolts_ = sum / (long)samples_.size();
        int level = (millivolts_ - mv_empty_) * 100 / (mv_full_ - mv_empty_);
        level_ = level < 0 ? 0 : (level > 100 ? 100 : level);
    }

    void CheckBattery() {
        bool charging = charging_pin_ != GPIO_NUM_NC && gpio_get_level(charging_pin_) == 1;
        if (charging != charging_) {
            charging_ = charging;
            if (on_charging_changed_) on_charging_changed_(charging);
        }

        ticks_++;
        if ((int)samples_.size() < kFastSamples || ticks_ % kSlowPeriod == 0) {
            ReadAdc();
        }
        if ((int)samples_.size() < kFastSamples) return;

        bool low = level_ <= kLowLevel && !charging_;
        if (low != low_) {
            low_ = low;
            if (on_low_battery_) on_low_battery_(low);
        }

        if (level_ <= kCriticalLevel && !charging_) {
            if (++critical_count_ >= kCriticalChecks) {
                ESP_LOGW("PowerManager", "Pin can (%d mV) va khong sac -> tat may", millivolts_);
                PowerOff();
            }
        } else {
            critical_count_ = 0;
        }
    }
};
