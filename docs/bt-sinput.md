# SInput по Bluetooth на стоковой прошивке Cyclone 2 V3.52

Статус (22.12.2026): **работает на железе**.
Образ: `c2fw/backups/stock-btid-ds4-bond3-state.flash.bin` (`5ec426b0…`).
База: `stock-btid-ds4-bond3.flash.bin` (`99027a0a…`, SInput identity/SDP +
bonding fix).

Что работает:

- BT HIDP поднимается как `0005:2E8A:10C6`, hidraw-узел создаётся;
- state report id 1, HIDP payload 65 Б (`Channel: 65 len 65`, ACL dlen 69):
  `A1 01 04 50` + кнопки/d-pad/L3-R3/LB-RB/Start-Back/Guide/Capture,
  лепестки, стики int16, триггеры int16 (нейтраль триггеров `00 80`);
- features reply report id 2 на host-OUT `a2 03 02`:
  `A1 02 02 01 00 ff 02 03 20 b8 0b 04 00 00 08 ff cf 0f 00` + нули;
- стоковая ветка report id 3 пропускается (не вибрирует на LED-командах).

Не сделано: IMU/гироскоп (нули), SInput-команды LED/румble `03 03`/`03 04`/
`03 01` игнорируются, host-OUT haptics не мапятся.

## Сборка

```
python3 tools/sinput/patch-bt-state.py \
    c2fw/backups/stock-btid-ds4-bond3.flash.bin \
    /tmp/opencode/stock-btid-ds4-bond3-state.flash.bin
```

Исходники:

- `tools/sinput/sinput_bt.c` — конвертер состояния (C, 256 Б);
- `tools/sinput/bt33-state.s` — хуки + features reply (ASM, 140 Б);
- `tools/sinput/patch-bt-state.py` — сборка/патч/mkufw verify.

Скрипт проверяет SHA базы, оригинальные байты в точках хуков, собирает ELF с
линкер-скриптом под фиксированные адреса, патчит `app.bin`, собирает ufw с
`--resize` и делает `mkufw.py verify`.

## Карта кода

| что | адрес | примечание |
|---|---|---|
| live state send | `0x1E48C26` | `call 0x1E032A0` в ветке `0x1E48BAA` (long-буфер `0x12142`) |
| hook 1 | `0x1E48C26` | far `call bt_state` (`0x1E72B22`) |
| state converter | `0x1E72B22` | 256 Б C-функции `bt_state`, сразу над boot-RAM копией |
| BT RX report id 3 branch | `0x1E404C2` | в диспетчере `0x1E3F828`: `b[r4+8]=0xA2`, `b[r4+9]=3` |
| hook 2 | `0x1E404C2` | far `goto feat` (`0x1E43F3A`) |
| features reply | `0x1E43F3A` | 140 Б, переиспользован DS4-BT энкодер |
| DS4-BT encoder call | `0x1E481B0` | занулён (`nop`), чтобы регион `0x1E43F3A` был свободен |

Буфер кадра — **long `0x12142`** (не short `0x12D08`):
`[0..1]` HCI handle, `[2..3]` ACL dlen, `[4..5]` L2CAP len, `[6..7]` CID,
`[8..]` HIDP payload. Трамплин `0x1E032A0` зовёт обработчик с
`(2, buf, len)`, где `len = 4 + ACL dlen = 73`.

В state-конвертере:

- заголовок: `[2..3]=69`, `[4..5]=65`; handle/CID уже записаны стоком;
- payload: `A1 01` (HIDP DATA|Input + report id 1), plug 4, battery 80 %,
  кнопки из DS4-отчёта `0xFCAC[5..7]`, лепестки из `0x10788`/`0x1078A`,
  стики int16 из `0xFCAC[1..4]`, триггеры int16 из `0xFCAC[8..9]`;
- вызов `0x1E032A0(buf, 73)`.

В features reply:

- handle: `b[0x10AF4]` + `b[0x10AF5]+32` в `[0..1]`;
- CID: `b[0xF4F6]` → `[6]`, `b[0xF4F5]` → `[7]`;
- payload `A1 02 02 01 00 FF 02 03 20 B8 0B 04 00 00 08 FF CF 0F 00`
  + нули до 65 Б;
- после отправки `goto 0x1E404E0` — пропуск стоковой обработки report id 3.

## Проверка

```
bluetoothctl info D0:56:80:5C:04:D4 | grep -E 'Connected|Modalias'
for h in /sys/class/hidraw/hidraw*; do grep -h HID_ID "$h/device/uevent"; done | grep 2E8A
btmon -r /tmp/opencode/bt-bond.log > /tmp/opencode/bt.log.txt
grep -E 'a1 01 04 50|a1 02 02|Channel: .* len 65' /tmp/opencode/bt.log.txt
```

Features-запрос можно дёрнуть с хоста через hidraw (нужен ACL, udev-правило):

```
python3 - <<'PY'
import os
pkt = bytes([0x03, 0x02]) + bytes(46)   # output report 0x03, len 47
fd = os.open('/dev/hidrawN', os.O_WRONLY); os.write(fd, pkt); os.close(fd)
PY
```

В btmon: `< BR-ACL ... a2 03 02 ...` и ответ `> BR-ACL ... a1 02 02 01 00 ff …`.

## Грабли, которые уже пройдены

1. **`call`/`rets` в pi32v2.** `call` пишет адрес возврата в спец-регистр
   `rets`, `rts` прыгает на `rets`. Вложенный `call tramp` в пещере без
   сохранения `rets` даёт бесконечный цикл на `rts` (pairing timeout,
   пропажа кадров). Нужно `[--sp] = {rets}` ... `{rets} = [sp++]`, либо
   компилятор C сам сохраняет `rets` для нелистовой функции.
2. **`#` в дизасме — параллельная пара.** Например `r0 = 2390 #` и
   `b[r5+5] = r0` исполняются одновременно: в кадр пишется старый `r0`,
   новый уходит в индекс `b[r7+r0]`. Это не баг дизасма.
3. **`0x1E3F828` — не live state, а диспетчер L2CAP-сигналинга/HIDP RX.**
   Хуки `0x1E3F8F2`/`0x1E3FDA0` били по бирже signaling-кадров и ломали
   pairing. Живой state строится в `0x1E48BAA`.
4. **Буфер.** Short — `0x12D08` (`0x12A60+680`, а не `0x12D28`), но live
   state идёт через **long `0x12142`**. Старший байт L2CAP len `[5]`
   обязательно 0; запись `65` туда даёт `0x4141` и `unexpected start
   frame` в btmon.
5. **Boot-RAM.** Startup копирует `0x1E67430..0x1E72B20` в RAM (V3.52);
   код только выше `0x1E72B20`. Лимит ufw даёт ~220 Б в `0x1E72B60` и
   ~282 Б в `0x1E72B22`; для остального переиспользован DS4-BT энкодер
   `0x1E43F3A..0x1E43FE3` (его единственный вызов `0x1E481B0` занулён).
6. **Bonding.** Патч `0x1E416DE`: `d4 e9 01 d0` → `d4 e9 01 c0`
   (`[sp]=r13` → `[sp]=r12`, `auth_req=4` General Bonding для BT-режимов
   кроме mode 4), плюс на хосте `bluetoothctl pairable on` (иначе ядро
   сбрасывает `auth_req` в No Bonding и BlueZ отвергает HIDP).
7. **Host-OUT report id 3** (`a2 03 02`) приходит в ветку `0x1E404C2`
   диспетчера `0x1E3F828`; `0x1E3ED72` — только DS4 output (report `0x11`).
   Стоковая ветка id 3 на LED-командах `03 03`/`03 04` дёргает вибрацию —
   поэтому после features она пропускается на `0x1E404E0`.

## Прошивка / откат

Пад в USB XInput (`3537:1053`): `enter_bootloader.py --target pad --yes`
через вендорский hidraw, затем:

```
pkexec c2fw/fw-re/jlflash.sh write c2fw/backups/stock-btid-ds4-bond3-state.flash.bin
```

Если вендорского hidraw нет — Home+Menu на кабеле до `4c4a:2342`.
Откат: `c2fw/backups/stock-btid-ds4-bond3.flash.bin` (`99027a0a…`, BT
identity + bonding, стоковые кадры) или полный сток
`c2fw/backups/stock-bt-ns-v2.flash.bin`.

Хронология попыток и старые детали — `docs/handoff-20261221-bt-sinput.md`,
`docs/bt-sinput-investigation.md`. USB-скелет SInput —
`tools/sinput/README.md`, `tools/sinput/sinput.c`.
