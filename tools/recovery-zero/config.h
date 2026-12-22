// Waveshare RP2040-Zero JieLi USB_KEY recovery parameters.
#pragma once

#define PIN_DP            0   // target D+ via 220 R, open-drain / input
#define PIN_DM            1   // target D- via 220 R, open-drain / input
#define PIN_PULLUP_DP     2   // D+ pull-up via 1 k: output-high = on, hi-Z = off
#define PIN_PULLUP_DM     3   // D- pull-up via 1 k: independent pin, never shared
#define PIN_BUTTON        4   // optional restart button to GND, internal pull-up

#define POLARITY_DP_CLOCK 0   // D+ clock, D- data: confirmed on C2
#define POLARITY_DM_CLOCK 1   // fallback only
#define DEFAULT_POLARITY_MODE POLARITY_DP_CLOCK

#define USB_KEY_WORD              0x16EF
#define KEY_PIO_HZ                1000000  // 1 PIO cycle = 1 us
#define KEY_BIT_CYCLES            20       // 50 kHz
#define KEY_BITS                  16
#define KEY_PACKET_US             (KEY_BITS * KEY_BIT_CYCLES + 6)
#define KEY_GAP_US                200      // both lines released between packets
#define ACK_SAMPLE_US             10
#define ACK_CANDIDATE_LOW_US      100
#define ACK_MIN_LOW_US            500      // real ACK is about 1000-2000 us
#define ACK_MAX_LOW_US            5000     // a USB host reset is much longer
#define HIGH_PROOFS_REQUIRED      3        // prevents an unpowered target looking like ACK

#define SOF_PIO_HZ                1000000
#define SOF_PERIOD_CYCLES         1000     // 1.000 ms between falling edges
#define SOF_PULSE_CYCLES          4        // D+ driven low for 4 us
#define SOF_DP_HIGH_TIMEOUT_MS    500
#define SOF_SAMPLE_US             100
#define SOF_DONE_LOW_MS           3        // D+ low this long = calibration finished
#define SOF_PHASE_TIMEOUT_MS      6000
