// JieLi USB_KEY recovery dongle for Waveshare RP2040-Zero.
//
// Sends 0x16EF open-drain on D+/D-, validates the ROM acknowledge, generates
// the 1 ms SOF edges used for PLL calibration, then releases every line.
// This firmware never reads or writes target flash. See UPSTREAM.md.

#include <stdbool.h>
#include <stdint.h>
#include <stdarg.h>
#include <stdio.h>

#include "hardware/clocks.h"
#include "hardware/gpio.h"
#include "hardware/pio.h"
#include "pico/stdlib.h"

#include "config.h"
#include "usb_key.pio.h"

static PIO pio = pio0;
static uint sm_key, sm_sof, off_key, off_sof;
static int polarity_mode = DEFAULT_POLARITY_MODE;
static uint64_t t0;

static const uint PULLUP_PINS[2] = {PIN_PULLUP_DP, PIN_PULLUP_DM};

static void dlog(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void dlog(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    printf("[%9llu us] ", (unsigned long long)(time_us_64() - t0));
    vprintf(fmt, ap);
    printf("\n");
    va_end(ap);
}

static bool dp(void) { return gpio_get(PIN_DP); }
static bool dm(void) { return gpio_get(PIN_DM); }
static bool button_pressed(void) { return !gpio_get(PIN_BUTTON); }

static void pullups(bool on) {
    for (int i = 0; i < 2; i++) {
        if (on) {
            gpio_set_dir(PULLUP_PINS[i], GPIO_OUT);
            gpio_put(PULLUP_PINS[i], 1);
        } else {
            gpio_set_dir(PULLUP_PINS[i], GPIO_IN);
        }
    }
}

static void lines_release(void) {
    pio_sm_set_enabled(pio, sm_key, false);
    pio_sm_set_enabled(pio, sm_sof, false);
    gpio_set_function(PIN_DP, GPIO_FUNC_SIO);
    gpio_set_dir(PIN_DP, GPIO_IN);
    gpio_set_function(PIN_DM, GPIO_FUNC_SIO);
    gpio_set_dir(PIN_DM, GPIO_IN);
}

static const char *pol_name(int pol) {
    return pol == POLARITY_DP_CLOCK ? "A(D+clk,D-data)" : "B(D-clk,D+data)";
}

// Configure the key state machine: SET pin = clock, OUT pin = data.
static void key_start(int pol) {
    uint clock_pin = pol == POLARITY_DP_CLOCK ? PIN_DP : PIN_DM;
    uint data_pin = pol == POLARITY_DP_CLOCK ? PIN_DM : PIN_DP;
    pio_sm_set_enabled(pio, sm_key, false);
    pio_gpio_init(pio, PIN_DP);
    pio_gpio_init(pio, PIN_DM);

    pio_sm_config c = usb_key_program_get_default_config(off_key);
    sm_config_set_set_pins(&c, clock_pin, 1);
    sm_config_set_out_pins(&c, data_pin, 1);
    sm_config_set_out_shift(&c, false, false, KEY_BITS);
    sm_config_set_clkdiv(&c, (float)clock_get_hz(clk_sys) / (float)KEY_PIO_HZ);
    pio_sm_init(pio, sm_key, off_key, &c);

    uint32_t mask = (1u << PIN_DP) | (1u << PIN_DM);
    pio_sm_set_pins_with_mask(pio, sm_key, 0, mask);      // output value latched low
    pio_sm_set_pindirs_with_mask(pio, sm_key, 0, mask);   // both lines released
    pio_sm_clear_fifos(pio, sm_key);
    pio_sm_set_enabled(pio, sm_key, true);
}

static void key_send_packet(void) {
    uint32_t word = ((uint32_t)(~USB_KEY_WORD) & 0xFFFFu) << 16;
    pio_sm_put_blocking(pio, sm_key, word);
    sleep_us(KEY_PACKET_US);
}

static void sof_start(void) {
    pio_gpio_init(pio, PIN_DP);
    pio_sm_config c = sof_pulse_program_get_default_config(off_sof);
    sm_config_set_set_pins(&c, PIN_DP, 1);
    sm_config_set_clkdiv(&c, (float)clock_get_hz(clk_sys) / (float)SOF_PIO_HZ);
    pio_sm_init(pio, sm_sof, off_sof, &c);
    pio_sm_set_pins_with_mask(pio, sm_sof, 0, 1u << PIN_DP);
    pio_sm_set_pindirs_with_mask(pio, sm_sof, 0, 1u << PIN_DP);
    pio_sm_set_enabled(pio, sm_sof, true);
}

// Return how long both lines stayed low, capped at ACK_MAX_LOW_US + 1000.
// The caller has already seen the first ACK_CANDIDATE_LOW_US microseconds.
static uint32_t measure_low_us(void) {
    uint32_t low_us = ACK_CANDIDATE_LOW_US;
    uint64_t start = time_us_64();
    while (time_us_64() - start < (ACK_MAX_LOW_US + 1000) * 1000ULL) {
        if (dp() || dm()) return low_us;
        sleep_us(ACK_SAMPLE_US);
        low_us += ACK_SAMPLE_US;
    }
    return low_us;
}

// Sample one released inter-packet gap. Report consecutive high/low runs.
static void gap_levels(uint32_t *high_us, uint32_t *low_us) {
    *high_us = *low_us = 0;
    for (int elapsed = 0; elapsed < KEY_GAP_US; elapsed += ACK_SAMPLE_US) {
        if (dp() && dm()) *high_us += ACK_SAMPLE_US;
        else *high_us = 0;
        if (!dp() && !dm()) *low_us += ACK_SAMPLE_US;
        else *low_us = 0;
        sleep_us(ACK_SAMPLE_US);
    }
}

static bool selftest(void) {
    lines_release();
    pullups(true);
    sleep_ms(2);
    bool ok = dp() && dm();
    dlog("SELFTEST %s (D+=%d D-=%d with pull-ups on)",
         ok ? "ok" : "FAULT: a line reads low - check wiring/pull-ups", dp(), dm());
    return ok;
}

// Returns the working polarity, or -1 on button abort / false attempts.
static int key_phase(void) {
    int pol = polarity_mode == POLARITY_DM_CLOCK ? POLARITY_DM_CLOCK : POLARITY_DP_CLOCK;
    uint32_t packets = 0, high_proofs = 0;
    uint64_t start = time_us_64();
    pullups(true);
    key_start(pol);
    dlog("KEY start: %s, %d kHz. Reset/power the controller now", pol_name(pol),
         KEY_PIO_HZ / KEY_BIT_CYCLES / 1000);

    for (;;) {
        key_send_packet();
        packets++;
        uint32_t high_us, low_us;
        gap_levels(&high_us, &low_us);

        if (low_us >= ACK_CANDIDATE_LOW_US) {
            if (high_proofs < HIGH_PROOFS_REQUIRED) {
                dlog("low line ignored: no prior high evidence (D+=%d D-=%d)", dp(), dm());
                high_proofs = 0;
                key_start(pol);
                continue;
            }

            lines_release();
            pullups(true);
            uint32_t ack_low_us = measure_low_us();
            if (ack_low_us >= ACK_MIN_LOW_US && ack_low_us <= ACK_MAX_LOW_US) {
                dlog("ACK polarity=%s after %lu packets, low for %lu us", pol_name(pol),
                     (unsigned long)packets, (unsigned long)ack_low_us);
                return pol;
            }

            dlog("low for %lu us: not ACK (host reset or absent target), resuming",
                 (unsigned long)ack_low_us);
            high_proofs = 0;
            key_start(pol);
            continue;
        }

        if (high_us >= 50) {
            if (high_proofs < HIGH_PROOFS_REQUIRED) high_proofs++;
        } else {
            high_proofs = 0;
        }
        if (button_pressed()) {
            dlog("KEY aborted by button");
            return -1;
        }
        if (time_us_64() - start > 30ULL * 60 * 1000000) {
            dlog("KEY still running, %lu packets", (unsigned long)packets);
            start = time_us_64();
        }
    }
}

static bool wait_dp_high(uint32_t timeout_ms) {
    uint64_t deadline = time_us_64() + (uint64_t)timeout_ms * 1000;
    while (time_us_64() < deadline) {
        if (dp() && !dm()) return true;
        sleep_us(50);
    }
    return false;
}

static bool sof_phase(void) {
    pullups(false);  // the ROM's own D+ pull-up must be visible
    lines_release();
    if (!wait_dp_high(SOF_DP_HIGH_TIMEOUT_MS)) {
        dlog("SOF: no ROM pull-up within %d ms (D+=%d D-=%d)",
             SOF_DP_HIGH_TIMEOUT_MS, dp(), dm());
        return false;
    }

    dlog("SOF: D+ high, generating %d us pulses every %d us",
         SOF_PULSE_CYCLES, SOF_PERIOD_CYCLES);
    sof_start();
    uint64_t start = time_us_64();
    uint32_t low_run = 0;
    while (time_us_64() - start < (uint64_t)SOF_PHASE_TIMEOUT_MS * 1000) {
        sleep_us(SOF_SAMPLE_US);
        if (!dp()) {
            low_run++;
            if (low_run * SOF_SAMPLE_US >= SOF_DONE_LOW_MS * 1000) {
                dlog("SOF: D+ released after %.1f ms - calibration done",
                     (time_us_64() - start) / 1000.0);
                // Keep the 1 ms pulses running. The JieLi ROM gives up and
                // boots flash if SOFs stop before a USB host takes over.
                dlog("state=READY: disconnect the fixture from the controller, then connect the controller to the PC");
                for (;;) sleep_ms(1000);
            }
        } else {
            low_run = 0;
        }
    }

    dlog("SOF: timeout after %d ms (D+=%d)", SOF_PHASE_TIMEOUT_MS, dp());
    lines_release();
    return false;
}

int main(void) {
    stdio_init_all();
    for (int i = 0; i < 2; i++) {
        gpio_init(PULLUP_PINS[i]);
        gpio_disable_pulls(PULLUP_PINS[i]);
    }
    pullups(false);
    gpio_init(PIN_BUTTON);
    gpio_set_dir(PIN_BUTTON, GPIO_IN);
    gpio_pull_up(PIN_BUTTON);
    gpio_init(PIN_DP);
    gpio_init(PIN_DM);
    gpio_disable_pulls(PIN_DP);
    gpio_disable_pulls(PIN_DM);
    gpio_set_dir(PIN_DP, GPIO_IN);
    gpio_set_dir(PIN_DM, GPIO_IN);

    off_key = pio_add_program(pio, &usb_key_program);
    off_sof = pio_add_program(pio, &sof_pulse_program);
    sm_key = pio_claim_unused_sm(pio, true);
    sm_sof = pio_claim_unused_sm(pio, true);

    sleep_ms(1500);  // allow the USB console to attach
    t0 = time_us_64();
    printf("\nRP2040-Zero JieLi USB_KEY dongle. Key 0x%04X, %d kHz, open-drain.\n",
           USB_KEY_WORD, KEY_PIO_HZ / KEY_BIT_CYCLES / 1000);
    printf("No target flash commands are implemented.\n");

    if (button_pressed()) {
        polarity_mode = POLARITY_DM_CLOCK;
        dlog("button held at boot: fallback polarity %s", pol_name(POLARITY_DM_CLOCK));
        while (button_pressed()) sleep_ms(10);
    }

    for (;;) {
        bool ok = false;
        if (selftest()) {
            int pol = key_phase();
            if (pol >= 0) ok = sof_phase();
        }

        pullups(false);
        lines_release();
        dlog("state=%s - press button to restart (reset the controller first)",
             ok ? "DONE: connect the controller to the PC now" : "FAILED");
        while (!button_pressed()) sleep_ms(50);
        while (button_pressed()) sleep_ms(10);
    }
}
