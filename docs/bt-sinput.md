# SInput по Bluetooth на стоковой прошивке Cyclone 2 V3.52

Статус (22.12.2026): **работает на железе**.
Образ: `c2fw/backups/stock-btid-ds4-bond3-state.flash.bin` (`5ec426b0…`).
IMU (timestamp + accel + gyro) добавлен 28.12.2026: образ
`c2fw/backups/stock-btid-ds4-bond3-state-sdp-imu.flash.bin` (`cc187400…`),
**не прошит** — см. раздел «IMU в SInput» ниже.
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
    c2fw/backups/stock-btid-ds4-bond3-state-imu.flash.bin
python3 tools/sinput/patch-bt-sdp.py
```

`patch-bt-state.py` теперь также пересобирает USB-конвертер
(`tools/sinput/sinput.c`, 568 Б в `0x1E71AE8`) и кладёт хелперы в
свободную нулевую щель (`0x1E71DF0` — `.btimu` 170 Б, `0x1E71EB0` —
`.btfeat2` 134 Б; стоковые данные `0x1E71DB2..0x1E71DEB` не тронуты).
`patch-bt-sdp.py` ждёт базу `stock-btid-ds4-bond3-state-imu.flash.bin`
(sha `eda4a4ec…`).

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

## Polling rate по BT (22.12)

- Фактическая частота state-кадров SInput по BT: **~80–110 Гц** (пачки 3–5
  кадров каждые 25–30 мс). На стоковом DS4 по BT в наших логах было так же
  ~95 Гц; 250 Гц — это проводной DS4, 1000 Гц — проводной SInput.
- `state2x` (2 вызова трамплина `0x1E032A0` из одного wakeup-колбэка):
  частота падает до ~35–40 Гц (в полёте держится один отчёт / очередь).
- `direct` (вместо трамплина вызов `0x1E09186`, который читает handle/dlen
  из буфера и зовёт `0x1E07A1A`): кадры идут, но частота та же ~90 Гц и
  пад нестабилен (переподключается). Это тот же HID/L2CAP send path, не
  обход.
- Вывод: ~100 Гц — ограничение стокового цикла отправки/таймера. Для
  ~250–300 Гц нужно найти периодический тик и звать контроллерный ACL-send
  напрямую (аналог `hci_get_outgoing_acl_packet_buffer` +
  `bredr_hci_send_acl_packet` из c2-open); в стоке эти функции по байтам не
  совпали (другой SDK/LTO). Не реализовано.

## Где реально лимит частоты (22.12, вечер)

- Стоковый `joypadtask` получает msg `0x40000C` ~500 Гц (тик 2 мс);
  обработчик доходит до ветки `0x1E48182` ~500 Гц.
- В `0x1E48182` гейт: `b[r7+28] > 1` -> выход `0x1E487FE`; проходит ~22%
  вызовов (~108 Гц). После отправки state `b[r7+28]++` (`0x1E481B4`),
  сброс в `0x1E47B24` по `h[r7+500] >= 251`.
- Принудительное открытие гейта (хук `0x1E48182` возвращает 0) даёт ~500
  попыток/с, но обработчик падает до ~226/с (113 отправок/с): вызов
  трамплина `0x1E032A0` занимает ~8.8 мс (один отчёт в полёте).
- Если звать трамплин 1 раз из 25 тиков, обработчик держит 500 Гц —
  тормозит именно путь отправки, не сборка кадра.
- `0x1E032A0` -> `[0x1E9B0]=0x1E03720` (type 2) -> `0x1E09186` ->
  `0x1E07A1A` -> `0x1E0538C`. Прямой вызов `0x1E09186(b)` на каждом тике
  вешает BT-стек пада (ACL есть, Remote Name/SDP не отвечают).
- `0x20084F2` (из `__usr_timer_add`) — не безопасные «часы»: вызов из
  `bt_state` ломает коннект (dbg9). Не использовать.
- `0x1E036A0` (vtable `0x1E03034+24`) — RX-диспетчер HCI-пакетов: type 2
  постит msg `0x400002` в задачу `btstack` (`0x1E412F2`), её tbb-таблица
  `0x1E41332` (байтовые смещения): msg `0x400002` -> `0x1E413AE` ->
  `0x1E3F828` (диспетчер ACL/L2CAP) + `0x1E095F8` (free буфера). Не TX.
- Экспериментальные образы/исходники: `/tmp/opencode/bt-experiments/`.
  `patch-bt-state.py` возвращён к чистому виду (сборка даёт ровно
  `5ec426b0…`).

## Подключение: SDP-ответ и MTU (23.12)

Симптом: после `bluetoothctl remove` + повторного pairing пад подключается
(ACL, шифрование), но BlueZ не поднимает HIDP: `error updating services:
Input/output error (5)` / `Host is down (112)`, затем disconnect.
Мышь/LE-трафик ни при чём (фрагменты SDP 344+335+122 приходят подряд,
байты ответа те же, что в успешных попытках).

Причина (btmon, 17 попыток): SDP-ответ пада — 797 Б L2CAP SDU. Хост
объявляет MTU в L2CAP Configure Request:
- успех: опция MTU `1013` (`01 02 f5 03`) -> ядро принимает SDU, BlueZ
  шлёт второй SDP-запрос, поднимает HIDP;
- сбой: опции MTU нет (дефолт ядра 672) -> ядро режет 797-байтный SDU,
  SDP висит ~22 с, `Host is down (112)`, disconnect.

Почему MTU разный: BlueZ 5.88 `src/device.c:get_sdp_flags()` включает
`SDP_LARGE_MTU` (1013, `lib/bluetooth/sdp.c`) только если устройство уже
известно как DS4: `vid=0x054c && pid=0x05c4` (из `[DeviceID]` в info или
PnP из SDP). Fallback по имени `Wireless Controller` + class `0x2508`
работает только при выключенном SSP. После `remove` info-файл создаётся
без `[DeviceID]`, PnP по SDP не получить (SDP и падает) — замкнутый круг.
PnP-рекорд пада в SInput — `2e8a:10c6`, не DS4.

Фикс (хост, обратимый): в
`/var/lib/bluetooth/<adapter>/D0:56:80:5C:04:D4/info` добавить

```
[DeviceID]
Source=1
Vendor=1356
Product=1476
Version=256
```

(0x054c:0x05c4) и `systemctl restart bluetooth`. После успешного SDP BlueZ
перезапишет `[DeviceID]` на `2e8a:10c6`, но запишет и кэш ServiceRecords
(`Services=...`, файл `cache`) — при следующих connect HIDP поднимается из
кэша, даже если SDP-refresh снова падает. Если делать `remove` — повторить
добавление `[DeviceID]`.

Проверка после фикса: `Connected: yes`, `Modalias: usb:v2E8Ap10C6d0100`,
`hidraw` с `HID_ID=0005:00002E8A:000010C6`, state-кадры 65 Б идут ~90 Гц.

## Подключение без хаков хоста: SDP в дефолтный MTU (26.12)

Образ: `c2fw/backups/stock-btid-ds4-bond3-state-sdp.flash.bin`
(`af02e4c3…`), app `cc5d7f90…`, сборка `tools/sinput/patch-bt-sdp.py`
(база — `stock-btid-ds4-bond3-state.flash.bin` `4e4be700…`).

Проблема: на стоковой DS4-идентичности BlueZ включает `SDP_LARGE_MTU`
(1013) только для `vid=0x054c && pid=0x05c4`
(`src/device.c:get_sdp_flags`). С идентичностью SInput (`2e8a:10c6`)
хост объявляет дефолтный MTU 672, а SDP-ответ пада в режиме 5 — 797 Б
(шаблон `0x1E63F40`, два рекорда: HID `0x10001` + PnP `0x10002`). Ядро
режет SDU > 672, SDP таймаутит (`Host is down (112)`), HIDP не
поднимается. Отсюда же цикл после `remove`: хак `[DeviceID]` в info
терялся, PnP по SDP получить не удавалось.

Лишний размер давал слот дескриптора 442 Б: 158 Б SInput-дескриптора +
284 Б паддинга `a4 b4`. В режиме 5 таких копий две:

- шаблон кадра `0x1E63F38` (805 Б: ACL+L2CAP+SDP заголовки + оба рекорда)
  — ответ на поиск L2CAP (0x0100), его BlueZ шлёт первым; длины берутся
  из полей самого шаблона, код копирует фикс. 805 Б, но отправляет по
  `ACL dlen`;
- блоб `0x1E6399A` (704 Б, только рекорд `0x10001`) — ответ на поиск HID
  (0x1124) и ServiceAttributeRequest по хендлу; длины зашиты константами
  в `sdp_rec_cb`: `0x1E3E5A2` (`r3 = 704`, начало блоба) и `0x1E3E500`
  (`r3 = 701`, указатель на контент).

Что делает `patch-bt-sdp.py` (база — `…-state.flash.bin`, `5ec426b0…`):

- пересобирает оба блоба с дескриптором ровно 158 Б (без паддинга) и
  пересчётом всех TLV-длин; шаблон — 517 Б, SDP PDU 509 Б (≤ 672),
  блоб B — 417 Б; константы `r3` в `sdp_rec_cb` → 417/414; хвосты
  занулены;
- PnP-рекорд `0x10002` в шаблоне переведён на `2e8a:10c6` (как и
  SDP-PnP `0x1E61000`), чтобы хост не видел 054c:05c4 посреди browse;
- **EIR Device ID** `0x1E61B2E` (`4c 05 c4 05 00 01`) → `8a 2e c6 10 00 01`.
  Это была вторая половина проблемы: при повторном скане хост читал пад
  как DS4 (ядро вешало `hid-playstation` на SInput-кадры), а BlueZ —
  включал большой MTU вместо дефолтного.

Проверено на железе (26.12): `bluetoothctl remove` → скан → pair →
`ServicesResolved: yes`, `Modalias: usb:v2E8Ap10C6d0100`, ядро:
`hid-generic 0005:2E8A:10C6…: BLUETOOTH HID v1.00 Gamepad`, hidraw
`HID_ID=0005:00002E8A:000010C6`, state-кадры 65 Б ~80–100 Гц, хак
`[DeviceID]` в info не нужен. Первый connect сразу после pairing может
отвалиться один раз (пад), повторный — держится.

## Инпут-лаг по BT: очередь TX пада (27.12)

Симптом: в SI по Bluetooth ввод опаздывал на доли секунды (видно и в Steam
Input, и в hardwaretester.com); по USB лага нет. Замер: команда хоста
(`a2 03 02`, features GET) доходила до пада за ~21 мс, а ответ пада
приходил через ~284 мс (btmon), при этом state-кадры шли ~105 Гц пачками
3–5 каждые 25–28 мс.

Причина: стоковый отправитель state гоняет ~108 Гц (гейт в `0x1E48182`:
`b[r7+28] > 1` → пропуск; сброс по `h[r7+500] >= 251` в `0x1E47B2E`), а
радио отдаёт 69-байтные ACL-кадры лишь ~102–105 Гц. Очередь ACL TX пада
постоянно полна (~30 кадров ≈ 285 мс): в ней ждут и state-кадры (лаг
ввода), и ответы на команды хоста. У стокового DS4 по BT кадры короткие
(11 Б) и радио их разгружает быстрее — очереди нет.

Фикс (`patch-bt-sdp.py`, байты в `app.bin`):
- гейт `0x1E48186`: `if (r0 > 1)` → `if (r0 > 0)` (один кадр на окно);
- окно `0x1E47B2E`: `if (r0 < 251)` → `if (r0 < 480)` (≈80 Гц).

Проверено: частота ровно 80 Гц, roundtrip команды хост→пад→хост 8–55 мс
(было 190–250), пользователь подтвердил, что лаг пропал. Образ:
`stock-btid-ds4-bond3-state-sdp.flash.bin` (`07b9d167…`). Диагностические
образы с другими частотами удалены; `patch-bt-sdp.py` воспроизводит
финальный образ байт-в-байт.

## Частота по BT: ужатый репорт, потолок ~116 Гц (27.12)

Замеры после фикса лага: с 69-байтным кадром радио отдаёт 102–105 Гц, и
стоковый гейт (~108 Гц) чуть быстрее — очередь копится, лаг ~300 мс.
Кап 80 Гц убирает лаг, но частота низкая.

`tools/sinput/sinput_bt.c` теперь собирает **20-байтный HIDP-payload**
(ACL 24 Б вместо 69): report id 1 + plug/charge (2 Б) + 4 Б кнопок +
6 осей int16 = 18 Б данных, ровно то, что читает SDL SInput
(`SIN...` offsets: buttons 3..6, axes 7..18). BT-дескриптор в SDP
(`BT_DESC` в `patch-bt-sdp.py`, 126 Б вместо 158) объявляет report id 1
как 18 Б, report id 2/3/4 (features 63 Б input, command 47 Б output,
battery 63 Б) не менялись. USB-дескриптор/репорт не тронуты.

Результат: при мелких кадрах радио справляется, очередь не копится
(roundtrip 8–70 мс, лага нет) даже со стоковым гейтом (кап `--rate-cap`
больше не нужен, по умолчанию выключен).

Что показал разбор BT-стека (`docs/bt-acl-tx-research.md`): стоковый
классический ACL-путь уже асинхронный и многобуферный — трамплин
`0x1E032A0` → `0x1E03720` → `0x1E0F29A` (`lmp_hci_send_packet_standard`),
кадр копируется в TX-пул `[0xEBA0+463*4]` (`0x1AD8C`, 3072 Б ≈ 37
компактных кадров или 23 старых 69-байтных) и ставится в очередь
`link_conn_tx_bulk_avaiable`; «8.6 мс на кадр» — это не фиксированная
пауза, а backpressure: при полном пуле `bredr_tx_bulk_alloc` (`0x1E16E76`)
ждёт семафор `0x10290` (освобождает `bredr_tx_bulk_free`). `0x1E09186` /
`0x1E07A1A` — это LE/LL-ветка (`ll_hdl`-таблица), не классический ACL
(старая заметка про прямой вызов `0x1E09186` неверно трактовала ветку).
`lbuf_alloc` (`0x1E17D02`) неблокирующий — на нём можно сделать
drop-on-full для state-репортов (план в отчёте), но это не главный лимит.

Лимит частоты сейчас — пад/линк: в обоих режимах виден период ~25 мс —
либо 1 кадр за 25 мс (~40–45 Гц), либо пачка 5–7 кадров за те же 25 мс
(~110–116 Гц). Похоже на sniff/энергосбережение линка (в SDK есть
device-initiated sniff, c2-open его отключает `SNIFF_ENABLE 0`; в стоке
триггер не найден). Сколько кадров пад успевает подготовить к окну —
столько и уходит; в простое он отдаёт ~45–70 Гц. Принудительно открытый
гейт (500 попыток/с) частоту НЕ поднимает и **вешает BT-стек пада** — пад
перестаёт подключаться (`br-connection-create-socket`), не повторять.

Открытые вопросы: (1) найти в стоке триггер sniff/энергосбережения (или
подтвердить, что 25 мс — это sniff, сняв Mode Change при коннекте);
(2) понять, почему в простое пад готовит 1 кадр за окно, а в активном
5–7 (гейт `b[r7+28]`/`h[r7+500]`; кто инкрементит `h[r7+500]` — не
найдено); (3) при желании 250+ Гц — drop-on-full cave-хелпер на
`lbuf_alloc` + `link_conn_tx_bulk_avaiable` (план в
`docs/bt-acl-tx-research.md`, §5.3).

## Итог 27.12

Сделано за день:
- SDP-ответ в дефолтный MTU (≤672 Б): ужат шаблон `0x1E63F38` и блоб
  `0x1E6399A`, поправлены две константы длины в `sdp_rec_cb`; EIR Device ID
  `0x1E61B2E` → `2e8a:10c6` (хост перестал видеть DS4, ядро — `hid-generic`);
- убран лаг ввода по BT: причина — переполнение TX-очереди пада (69-байтные
  кадры чуть быстрее радио); сначала кап 80 Гц, затем компактный BT-репорт
  (20 Б HIDP / 24 Б ACL, `BT_DESC` 126 Б) — очередь не копится и со
  стоковым гейтом;
- разобран BT-стек (`docs/bt-acl-tx-research.md`): классический ACL уже
  асинхронный, пул 37 компактных буферов; «8.6 мс» — backpressure пула;
  лимит частоты — пад/линк (период ~25 мс, похоже на sniff).

Итоговый образ: `c2fw/backups/stock-btid-ds4-bond3-state-sdp.flash.bin`
(`af02e4c3…`), app `cc5d7f90…`; база — `stock-btid-ds4-bond3-state.flash.bin`
(`4e4be700…`); воспроизводится `tools/sinput/patch-bt-state.py` +
`tools/sinput/patch-bt-sdp.py` (кап 80 Гц — опцией `--rate-cap`).

На хосте: после pairing — `bluetoothctl trust <dev>` (иначе автопереподключение
режется `Access denied`), `Connectable` при сбросе возвращать
`busctl set-property … Adapter1 Connectable b true`.

Открыто: триггер sniff/low-power в стоке; почему в простое пад готовит
1 кадр за окно; 250+ Гц (drop-on-full cave-хелпер + снятие sniff).

## IMU в SInput (28.12.2026)

Гироскопа в SInput не было нигде: `sinput.c` (USB) и `sinput_bt.c` (BT)
оставляли поля IMU нулями, а BT-дескриптор объявлял report id 1 всего на
18 data-байт. В stock-режимах/на открытой прошивке (`../c2-open-firmware`)
гироскоп работал — оттуда и эталон раскладки.

Что сделано (образы собраны, `mkufw verify` OK, **не прошито**):

- USB `sinput.c`: state offset 19..22 — timestamp u32 µs, 23..28 — accel
  XYZ, 29..34 — gyro XYZ; USB-дескриптор уже объявлял эти поля.
- BT `sinput_bt.c`: HIDP-payload 36 Б (report id 1 + 34 data-байта),
  ACL dlen 40, L2CAP 36, трамплин len 44; `.btstate` 264 Б (лимит 272).
  стики/курки/IMU вынесены в хелпер `bt_imu` (`0x1E71DF0`, 170 Б) —
  `.btstate` 232 Б (лимит 272); в `.btstate` остались кнопки и периодический
  незапрошенный features-ответ `bt_feat_send` (`0x1E71EB0`, 134 Б).
- `patch-bt-sdp.py`: `BT_DESC` 146 Б (было 126): после 6 осей добавлены
  4 Б timestamp (const) и 6 осей IMU (usages 0x40..0x45); шаблон SDP
  505 Б, PDU 497 Б (лимит 672), блоб B 405 Б.

Источник данных:

- RAM `0xEBA0+436..446` (байтовые адреса `0xED54..0xED5E`): шесть s16,
  стоковый порядок `AX, AZ, AY, GX, GZ, GY` (сырые регистры QMI8658;
  пишет IMU-задача `0x1E4316A`, читает I2C `0xD4/0x35`). Масштаб уже
  совпадает с features: 8192 LSB/g (4 g), 16 LSB/(°/s) (2048 dps).
- Кадр SInput (как в c2-open): accel = (−AY, −AX, +AZ), gyro =
  (−GY, −GX, +GZ); SDL мапит его в свой (−X, Z, −Y) = кадр DS4.
- Timestamp: `jiffies_msec()` стока — RAM-код `0x84B2`
  (flash `0x1E6F8E2`, блок `0x1E67430` копируется в RAM 0), µs = мс×1000.

Риски/что проверить на железе: (1) живы ли `h[+436..]` в DS4/BT-режиме
(если нули — искать гейт IMU-задачи); (2) знаки/порядок осей в
Steam/testcontroller; (3) bias не вычтен — возможен дрейф несколько °/s;
(4) BT: кадр 40 Б вместо 24 — следить за частотой/лагом.
Грабли: в USB-буфере состояния смещения 19..34 **нечётные**, поэтому их
нельзя писать как `*(volatile u16*)`/`u32` — pi32v2 не любит
невыровненные записи, и USB-SI «умирает» (нет энумерации). В `sinput.c`
для этих полей используются побайтовые `put16`/`put32`; в BT буфер
(`0x1214A`) чётный и там халфворды можно.

Ловушка SDL по BT: `RetrieveSDLFeatures` пишет `03 02` и ждёт ответ `02 02`
~100 мс; 40-байтные state-кадры и 25-мс окна линка делают ответ
10–75 мс и изредка он теряется — тогда SDL/Steam отваливаются в generic
HID (нет гироскопа и лепестков; в `controller.txt` маппинг без
`*,face:abxy`/`paddle1/2` и без «Controller using HIDAPI driver»). Лечение
как в c2-open: pad сам шлёт незапрошенный features-ответ примерно каждые
40–50 мс (условие `((ms >> 2) & 3) == 0`, заменяет один state-кадр;
условие по `ms & 3` почти не срабатывало — у клока выпадают только
остатки 1..3). Проверено: 25 ответов/с, state ~66 Гц, SDL 30/30. При
смене `BT_DESC` нужно `bluetoothctl remove` + re-pair, иначе BlueZ
держит старый дескриптор (18-байтный state).

Проверено на железе (28.12): USB-SInput `2e8a:10c6` даёт кадры id 1,
state offset 19..34 живые (ts +1000 µs/кадр, accel ~1 g, gyro ~0);
гироскоп по BT пользователь подтвердил в Steam.

Откат: `stock-btid-ds4-bond3-state-sdp.flash.bin` (`af02e4c3…`) или
`stock-btid-ds4-bond3.flash.bin` (`99027a0a…`).
