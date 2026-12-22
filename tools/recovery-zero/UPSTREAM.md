# Provenance

- Protocol: [kagaimiq's JieLi USB_KEY notes](https://kagaimiq.github.io/jielie/isp/usb/usb-key.html).
- Open-drain PIO approach and SOF state-machine design:
  [ip2k/lunar-modulator `dongle/firmware`](https://github.com/ip2k/lunar-modulator/tree/main/dongle/firmware),
  MIT license. This implementation was independently adapted for Waveshare RP2040-Zero,
  GameSir Cyclone 2 / BR23, stronger ACK filtering, new pin mapping and no relay.
- Independent RP2040 hardware evidence:
  [FM-1-transporter](https://github.com/kurogedelic/FM-1-transporter) and
  [czietz's Pico dongle](https://gist.github.com/czietz/9a94cf3c3e68f2ceb45fab682e1cbbd5).
- Cyclone 2 Reset/handoff reference:
  [c2-open-firmware Mega 2560 recovery report](https://github.com/muhchaudhary/c2-open-firmware/blob/main/tools/usbkey-mega2560/README.md).

Upstream ip2k dongle license: MIT, copyright 2026 ip2k and contributors.
The adapted sources here carry the same MIT terms; see LICENSE.

No file from `tools/recovery/` is used by this implementation.

Hardware status: host-side model and firmware build are testable here. RP2040-Zero with
Cyclone 2 / BR23 still requires a hardware validation run; do not describe it as proven.
