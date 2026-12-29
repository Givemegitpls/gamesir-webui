# SInput USB skeleton for the stock Cyclone 2

Experimental replacement of the stock **DS4** mode with an **SInput** gamepad
(`2E8A:10C6`) on top of the V3.52 stock firmware. Builds on the ABXY v2 image,
so the NS/Bluetooth ABXY fix is kept.

Status: **USB skeleton works on hardware** (10.12.2026):
`2e8a:10c6`, 158-byte report descriptor, buttons/d-pad, sticks and triggers.
IMU (timestamp + accel + gyro) added 28.12.2026, **not flashed yet**;
battery fields are fixed (80 %).

**Bluetooth SInput работает** (22.12.2026) на образе
`stock-btid-ds4-bond3-state.flash.bin` (`5ec426b0…`): SInput state/features
по BT, реальные поля из DS4-отчёта. Сборка и карта адресов —
`docs/bt-sinput.md`, `tools/sinput/patch-bt-state.py` (`sinput_bt.c`,
`bt33-state.s`). Хронология попыток bt1..bt32 —
`docs/handoff-20261221-bt-sinput.md` и `docs/bt-sinput-investigation.md`.

## Build

```
# from the clean V3.52 stock:
tools/build-sinput-skeleton.sh

# on top of the ABXY v2 image (what was tested):
BASE_FLASH=c2fw/backups/stock-bt-ns-v2.flash.bin \
  tools/build-sinput-skeleton.sh
```

Outputs (in `c2fw/backups/`, gitignored):

| file | sha256 | note |
|---|---|---|
| `stock-bt-ns-v2-sinput.flash.bin` | `801a5925…` | current: stick scale `*256`, paddle bits natural (left→0x40) |
| `app-bt-ns-v2-sinput.bin` | `adf55a33…` | |
| `stock-bt-ns-v2-sinput-desc.flash.bin` | `78293a9f…` | diagnostic: descriptors only, no code |
| `stock-bt-ns-v2-sinput-conv.flash.bin` | `20927a20…` | diagnostic: converter, no host-OUT |

`mkufw.py build/verify` is part of the script; the app size does not change.

## Flash / recover

The pad must be in the JieLi bootloader (`4c4a:2342`). In XInput the script
enters it by itself through the vendor HID command; otherwise use the
GameSir combo (Home + Menu at power-on).

```
pkexec c2fw/fw-re/jlflash.sh write c2fw/backups/stock-bt-ns-v2-sinput.flash.bin
pkexec c2fw/fw-re/jlflash.sh write c2fw/backups/stock-bt-ns-v2.flash.bin  # rollback
```

Full-chip backup from 2026-12-10: `c2fw/backups/full-20261210.bin`
(1 MB, includes the ABXY v2 image).

## udev

`packaging/70-gamesir.rules` now also matches `2e8a:10c6`, so SDL/Steam can
open the SInput hidraw node:

```
sudo packaging/setup-udev.sh
```

## Patch layout (V3.52, app base `0x1E00120`)

| what | address | patch |
|---|---|---|
| device descriptor | `0x1E5AC8C` | `2E8A:10C6`, bcd `0x0100` |
| report descriptor (mode 0) | `0x1E59CE0[0]` | `0x1E71A38` (158 B) |
| report length | `0x1E59D20[0]` | `158` |
| report-builder case 0 | `0x1E4EC7C` | `call stub` (stock copy tail stays) |
| host-OUT case 0 | `0x1E3368A` / `0x1E3368E` | `call out` + `goto return` |
| code | `0x1E71AD8…` | stub, converter (`0x1E71AE8`, 568 B), helpers (`0x1E71DF0` 170 B + `0x1E71EB0` 134 B), OUT handler (`0x1E7205C`) |
| descriptors | `0x1E71A38` | SInput report descriptor |

Stock has a zero cave at `0x1E71A38..0x1E72092` (free for the SInput code;
`0x1E71DB2..0x1E71DEB` holds 57 stock data bytes — keep helpers out of that).
BT helpers: `.btimu` `0x1E71DF0` (170 B, sticks/triggers + IMU), `.btfeat2`
`0x1E71EB0` (134 B, unasked features reply).

The stock builder dispatcher (`0x1E4EC3A`) selects per `DAT_0000EBA3`;
mode 0 is DS4. The converter reads the stock 64-byte DS4 report at `0xFCAC`,
writes the 64-byte SInput state, and returns it; the stock tail copies it into
`0xE1A4` and the stock sender transmits it.

### Two bugs worth remembering

1. **Nested `call` in the stub.** The stub called the C builder without saving
   `rets`; the C prologue restored the call's return address, so `rts` looped on
   the stub and the watchdog reset the pad after ~4 s. Fix:
   `[--sp] = rets` / `{rets} = [sp++]` around the call.
2. **int16 wrap at full left.** Sticks were scaled `(byte-128)*257`:
   `-128*257 = -32896` wraps to `+32640`, so full left read as right.
   Fix: `*256` (`-32768…32512`).

Diagnostic images isolate layers: `-desc` (descriptors only) was stable, which
proved the crash was in the code, not the descriptors.

## Host-OUT / features

- SInput output report `0x03`, 48 bytes, on the interrupt OUT endpoint.
- `03 02` sets a flag; the converter sends the features report `0x02` as the
  next IN report (SDL drops the device without it).
- `03 01` type-2 haptics map to the stock rumble variables (`0xEBA0+95/96`).

## IMU (28.12.2026)

- USB state offsets 19..34 are odd: write them byte-wise (`put16`/`put32`
  in `sinput.c`); an unaligned `*(volatile u16*)` store there hangs USB-SI.
- State offsets 19..34: u32 IMU timestamp (µs) from the stock ms clock
  (`jiffies_msec`, RAM `0x84B2`) ×1000, then accel X Y Z and gyro X Y Z
  (int16). Raw sensor units already match features (4 g = 8192 LSB/g,
  2048 dps = 16 LSB/dps); no rescaling.
- Source: stock IMU sample buffer RAM `0xEBA0+436..446` (six s16 in stock
  order AX, AZ, AY, GX, GZ, GY — read from the QMI8658 by the stock task).
- Frame: SInput = (−AY, −AX, +AZ) for accel, (−GY, −GX, +GZ) for gyro, as
  `../c2-open-firmware` (`boards/c2/gamepad_c2.c`); SDL maps it to its own
  (−X, Z, −Y), which matches the stock DS4 frame.
- Gyro bias: raw values (no stock calibration offset subtracted) — expect a
  few °/s drift; c2-open's bias learning is not ported yet.
- BT payload: report id 1 = 34 data bytes, ACL dlen 40, L2CAP 36, trampoline
  len 44 (`sinput_bt.c`; descriptor in `patch-bt-sdp.py`).
- Unasked features reply: every ~40–50 ms (`((jiffies_msec >> 2) & 3) == 0`)
  one state frame is replaced by the features reply (`bt_feat_send`), as
  c2-open does. Needed because SDL's `RetrieveSDLFeatures` only waits ~100 ms
  over BT; missing it drops to generic HID (no gyro, no paddles).

## Still missing

- Battery: plug/percent fixed (4, 80 %). Stock source: `0xEBDD`.
- Bluetooth SInput identity/SDP (the USB descriptor tables have a second set
  at `+0x20`, likely BT).
- Buttons/paddles in a real game. Paddles come from the stock slots
  `0x10788`/`0x1078A`: left→`0x40`, right→`0x80`. SDL's mapping tokens keep
  the SDL2 numbering, so `paddle2` (0x40) is `LEFT_PADDLE1` and `paddle1`
  (0x80) is `RIGHT_PADDLE1` (`SDL_oldnames.h`). Verified over SDL:
  left → `LEFT_PADDLE1`, right → `RIGHT_PADDLE1`. Swapping the bits inverts
  that and was reverted.

## BT bonding (21.12.2026)

Статус: bonding-фикс и BT SInput доведены до рабочего образа
`stock-btid-ds4-bond3-state.flash.bin` (`5ec426b0…`): SInput-идентичность
по BT + bonding + реальные state-кадры + features reply. Подробно —
`docs/bt-sinput.md`. Ниже — исходный bonding-патч и база `bond3`
(`99027a0a…`, только identity/SDP + bonding, кадры ещё стоковые).

Патч bonding: в `01e3f828` (обработчик IO Capability Request, событие 0x31)
для BT-режимов кроме mode 4 уходил `auth_req = r13 = 0`; `0x1E416DE`
`[sp] = r13` (`d4 e9 01 d0`) → `[sp] = r12` (`d4 e9 01 c0`), где
`r12 = 4` (General Bonding). Плюс на хосте нужен `Pairable: yes`
(`bluetoothctl pairable on`): при `Pairable: no` ядро принудительно
сбрасывает `auth_req` в No Bonding и BlueZ отвергает HIDP
(`Rejected connection from !bonded device`).

Подробности и следующие шаги — `docs/handoff-20261221-bt-sinput.md`.
