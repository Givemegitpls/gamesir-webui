#!/usr/bin/env python3
"""JieLi USB_KEY (0x16EF) sender for RP2040 — recovers a pad whose firmware
dies before USB (nothing in dmesg, no bootloader combo).

Port of c2-open-firmware/tools/usbkey-mega2560. The BR23 boot ROM checks the
USB data lines for a bit-serial key at every boot; on ACK it holds both lines
low for 1-2 ms, skips the firmware and comes up as 4c4a:2342.

Wiring and the full procedure are in tools/recovery/README.md. In short: the
data lines run straight through the cut cable, each tapped through 220 Ohm to
an ADC pin, and each tap node is pulled up to 3V3 through 1 kOhm from a spare
GPIO (the chip and the PC hold both lines down through 15 kOhm, so a weak
internal pull-up cannot sense the ACK).

    D-  ПК--пад (сквозь), ответвление --220Ω-- N-;  N- -> GP26, N- --1кΩ-- GP0
    D+  ПК--пад (сквозь), ответвление --220Ω-- N+;  N+ -> GP27, N+ --1кΩ-- GP1
    GND кабеля -- GND Pico;   VBUS не трогаем.

Pins: GP26/GP27 are the only ADC-capable ones on the header (GP2/GP3 will not
work for sensing). Never drive a line high; the script only pulls low or
releases, and turns the pull-ups off on ACK.

Usage: run this file on the Pico (MicroPython), open the REPL at 115200.
  'r' — key again        '1'..'3' — lock one speed     'a' — rotate speeds

Status: untested on hardware (the Mega sketch was the tested one). Start with
the 30 us mode ('3') if the default rotation finds nothing.
"""

import time

from machine import ADC, Pin

D_MINUS = 26          # ADC0, tapped to USB D- (drive low / sense)
D_PLUS = 27           # ADC1, tapped to USB D+ (clock / sense)

# Strong external pull-ups are required: the chip and the PC each hold the
# lines down through 15 kOhm, so an internal ~50 kOhm pull-up reads low and a
# real ACK cannot be told apart. Each pin drives its 1 kOhm pull-up to 3V3
# while keying and is released (input) on ACK (kagaimiq/jielie, USB_KEY).
PU_MINUS = 0          # GP0 -- 1 kOhm --> D- node
PU_PLUS = 1           # GP1 -- 1 kOhm --> D+ node
KEY = 0x16EF

HALF_US = (3, 10, 30)     # both ACK line orders seen at 3 or 30 us
WORDS_PER_BURST = 24

# 16-bit ADC at 3.3 V: low < ~1.3 V, high > ~2.5 V
ADC_LOW = 26000
ADC_HIGH = 49000


def release(pin_no: int) -> None:
    Pin(pin_no, Pin.IN)


def pullups_on() -> None:
    Pin(PU_MINUS, Pin.OUT, value=1)
    Pin(PU_PLUS, Pin.OUT, value=1)


def pullups_off() -> None:
    Pin(PU_MINUS, Pin.IN)
    Pin(PU_PLUS, Pin.IN)


def low(pin_no: int) -> None:
    Pin(pin_no, Pin.OUT, value=0)


def sense(pin_no: int) -> str | None:
    """Release the line and sample it: 'high', 'low' or None (mixed)."""
    release(pin_no)
    time.sleep_us(8)
    adc = ADC(Pin(pin_no))
    highs = lows = 0
    for _ in range(8):
        v = adc.read_u16()
        if v < ADC_LOW:
            lows += 1
        elif v > ADC_HIGH:
            highs += 1
    low(pin_no)
    if highs == 8:
        return "high"
    if lows == 8:
        return "low"
    return None


def send_key(half_us: int) -> None:
    for i in range(15, -1, -1):
        if (KEY >> i) & 1:
            release(D_MINUS)
        else:
            low(D_MINUS)
        time.sleep_us(half_us)
        release(D_PLUS)            # rising edge: the ROM samples here
        time.sleep_us(half_us)
        low(D_PLUS)


def low_duration_us() -> int | None:
    """Keep both lines released and time how long D- stays low."""
    release(D_MINUS)
    release(D_PLUS)
    adc = ADC(Pin(D_MINUS))
    t0 = time.ticks_us()
    while time.ticks_diff(time.ticks_us(), t0) < 50_000:
        if adc.read_u16() > ADC_HIGH:
            return time.ticks_diff(time.ticks_us(), t0)
    return None


def idle_levels() -> tuple[int, int]:
    pullups_on()
    release(D_MINUS)
    release(D_PLUS)
    time.sleep_us(50)
    return ADC(Pin(D_MINUS)).read_u16(), ADC(Pin(D_PLUS)).read_u16()


def ack() -> None:
    pullups_off()
    release(D_MINUS)
    release(D_PLUS)
    print("\nACK received. This board is off the bus.")
    print("On the PC: lsusb | grep 4c4a  ->  c2fw/fw-re/jlflash.sh write <image>")


def key(mode: int | None) -> bool:
    dm, dp = idle_levels()
    print(f"idle: D- {dm} D+ {dp} (high > {ADC_HIGH} means the chip is powered)")
    print("keying 0x16EF; reset or power the controller now")
    highs = 0
    burst = 0
    pullups_on()
    while True:
        half = HALF_US[mode if mode is not None else burst % len(HALF_US)]
        low(D_PLUS)
        low(D_MINUS)
        time.sleep_us(half)
        for _ in range(WORDS_PER_BURST):
            send_key(half)
            s = sense(D_MINUS)
            if s == "high":
                highs += 1
            elif s == "low" and highs >= 3:
                dur = low_duration_us()
                if dur is None:
                    print("line low > 50 ms: host reset, not an ACK")
                elif 500 <= dur <= 5000:
                    ack()
                    return True
                else:
                    print(f"line low {dur} us: not an ACK")
                highs = 0
        if mode is None:
            burst += 1
        if mode is not None and burst > 1000:
            return False


def main() -> None:
    print(__doc__)
    mode: int | None = None
    while True:
        if key(mode):
            mode = None
        print("send 'r' to key again, '1'..'3' to lock a speed")
        while True:
            c = input("> ").strip().lower()
            if c == "r":
                break
            if c in ("1", "2", "3"):
                mode = int(c) - 1
                break


if __name__ == "__main__":
    main()
