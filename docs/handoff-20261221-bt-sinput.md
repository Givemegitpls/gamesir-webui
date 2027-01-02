# Handoff: BT SInput — identity + bonding работают, кадры ещё стоковые (21.12.2026)

> Исторический документ (передача 21.12.2026). Итог: SInput по BT и IMU
> работают на `stock-btid-ds4-bond3-state-sdp-imu.flash.bin` (`cc187400…`);
> руководство — [`steam-input.md`](steam-input.md), карта адресов —
> [`bt-sinput.md`](bt-sinput.md). Ниже — хронология до 21.12 включительно.

Продолжение `docs/handoff-20261213-bt-sinput.md`. Сессия: нашли и починили
bonding по BT; HIDP стабильно поднимается с SInput-идентичностью. Кадры
SInput по BT ещё не сделаны. **Пад в работе у пользователя — не прошивать
без явной просьбы.**

## 0. Что на паде и на хосте сейчас

- На паде: `c2fw/backups/stock-btid-ds4-bond3.flash.bin`
  (sha256 `99027a0a4e6f03adcca7934ee3b5d3f354198f19f1b4b2f090c6bb084ce35f9a`,
  app `c2fw/backups/app-btid-ds4-bond3.bin`, `mkufw verify` OK).
  Это база `stock-bt-ns-v2-sinput-btid-ds4.flash.bin` (`b43a1109…`) +
  один патч bonding: `0x1E416DE` `d4 e9 01 d0` → `d4 e9 01 c0`.
- На хосте: `bluetoothctl pairable on` (было `Pairable: no`). После этого
  pairing даёт `Bonded: yes`, HIDP создаёт `0005:2E8A:10C6` (`hidraw4`),
  SDP отдаёт SInput-дескриптор.
- По BT идут стоковые короткие кадры 10 байт:
  `01 80 80 80 80 0f 00 00 00 00` (report id 1 + 9 байт, как DS4 bytes
  1..9). Дескриптор при этом SInput → SDL/Steam читает кнопки мусором.
  Это ожидаемое состояние после identity-only; не регрессия.

## 1. Bonding: настоящая причина и фикс

### 1.1 Хост

`btmon` показал в IO Capability Request Reply хоста:
`Authentication: No Bonding (0x00)`, а в Link Key Notification —
`Store hint: No (0x00)`. В `hci_io_capability_request_evt` ядро при
`!HCI_BONDABLE` принудительно делает `conn->auth_type &= HCI_AT_NO_BONDING_MITM`.
У адаптера было `Pairable: no` (`bluetoothctl show`), поэтому ядро
сбрасывало auth_req в 0 и не сохраняло ключ; BlueZ потом отвечал
`hidp_add_connection(): Rejected connection from !bonded device`.
`bluetoothctl pairable on` включает Pairable/Bondable; после этого
pairing сохраняет ключ (`Bonded: yes`) и HIDP открывается. Это не кеш и не
«сломанный стек» — это флаг адаптера. В логе `btmon` это видно по
`Authentication` в `IO Capability Request Reply` хоста.

### 1.2 Пад

Стоковый GameSir в `01e3f828` (обработчик HCI-события `0x31`,
IO Capability Request) отвечает шаблоном `0x042b` (таблица
`0x1E59FD8`, формат `0x1E5734F` = `"B111"`):

- `0x1E41314`: `r12 = 4` (General Bonding), `r13 = 0`.
- `0x1E41624`: `if (r0 != 4) goto 0x1E416D6`, где `r0 = b[0xA420]`
  (BT-режим).
- mode 4 (BT NS): `[sp] = r12` → auth_req = 4;
- остальные BT-режимы (DS4/Steam/SInput, mode 5/6): `[sp] = r13` →
  auth_req = 0 (No Bonding).

Патч: `0x1E416DE`: `[sp] = r13` (`d4 e9 01 d0`) → `[sp] = r12`
(`d4 e9 01 c0`). Теперь пад во всех BT-режимах отвечает General Bonding
(в `btmon`: `Authentication: General Bonding - MITM not required (0x04)`).
В сочетании с `pairable on` на хосте это даёт `Bonded: yes` и HIDP.

Ошибочная гипотеза, которую не повторять: патчи данных
`0x1E723BC`/`0x1E723C0` (похоже на `stack_configs_app` из c2-open) не
влияли на pairing: в стоке этот путь не используется для ответа на
IO Capability Request. Образы `bond` и `bond2` — тупик.

## 2. Что подтверждено по BT сейчас

- `Pairing successful`, `Bonded: yes`, `ServicesResolved: yes`,
  `Modalias: usb:v2E8Ap10C6d0100`.
- `/sys/bus/hid/devices/0005:2E8A:10C6.007C`: `hidraw4`,
  `report_descriptor` = 442 байта: 158 валидных SInput-байт до `c0` +
  паддинг `a4 b4` (ядро парсит до End Collection, это ок).
- Кадры на interrupt-канале: `a1 01 80 80 80 80 0f 00 00 00 00`
  (11 байт HIDP-payload, L2CAP len 15) — стоковый short path.

## 3. Следующие шаги (по приоритету)

1. **Гейт «HIDP interrupt-канал открыт» найден в стоке** (сабагент,
   21.12): диспетчер `0x1E3F828` для события PSM `19` (`0x13`) в ветке
   `0x1E3F8A2` → `0x1E3FC58` сохраняет CID interrupt-канала в
   **`0xF4F5/0xF4F6`** (`r5 = 0xEBA0+2389`) и пишет state
   `b[0xEBA0+2398] = 0xF4FE = 19`; control-канал PSM `0x11` (`17`) —
   ветка `0x1E3FD04`, CID `0xF4F3/0xF4F4`, state `0xF4FE=17`. Все
   энкодеры берут CID из `0xF4F5/0xF4F6`. Проверка в пещере:
   `h[0xF4F5] != 0` (доп. `b[0xF4FE] == 0x13`); проверить на железе,
   обнуляется ли CID при disconnect. `0x10AF4` (ACL handle) — НЕ гейт:
   он есть уже во время SDP.
2. Предпочтительно **long path** с гейтом (меньше риск для SDP):
   форс ветки `0x1E481AA` (`60 ff 01 00 fd 04` → `r0=1` + nops, как в
   `tools/sinput/bt24-long.s`) + хук `0x1E43FCC` (`call tramp` →
   `call cave`, стек сбалансирован) + пещера `0x1E72B60`; в пещере
   `if (h[0xF4F5] == 0) -> стоковый путь`, иначе SInput.
3. **Уточнённая раскладка long-буфера `0x12142`** (по `0x1E43F58-78`,
   `0x1E3F41E-43E`, `0x1E4112E-44`):
   - `[0..1]` HCI ACL handle (LE16 из `0xEBA0+8020` = `0x10AF4`; PB=2 в
     старшем байте — не затирать);
   - `[2..3]` ACL data length = `4 + L2CAP len` (DS4 `0x53`=83,
     SInput `0x45`=69);
   - `[4..5]` L2CAP length = длина HIDP payload (DS4 79, SInput 65);
   - `[6..7]` L2CAP CID interrupt-канала из `0xF4F5/0xF4F6`
     (`[6]=b[0xF4F6]`, `[7]=b[0xF4F5]`) — это НЕ счётчик, не затирать;
   - `[8..]` HIDP payload: `A1 01` + 63 байта.
   Вызов трамплина с `len = 69` (L2CAP len для SInput? сверить с bt9/bt24).
4. Альтернатива: short path `0x1E3F8F2` с тем же гейтом `h[0xF4F5]` и
   строгим фильтром (буфер `0x12D28` общий с service/SDP/HIDP-ответами;
   bt27 с `b[buf+9]==1` сломал SDP). Long path предпочтительнее.
5. Кодировать состояние SInput: короткий кадр несёт DS4 bytes 1..9 (см.
   `tools/sinput/sinput.c`, `sinput_build`); лепестки `0x10788`/`0x1078A`,
   IMU `0xEDF0`, батарея `0xEBDD`, timestamp от `jiffies_msec()` в µs.
   Features `02 02` — по запросу и unasked (первые 10 с каждый 5-й тик,
   затем каждые 40 мс; SDL ждёт ≤100 мс). Батарея `0x04` — при изменении
   и раз в 60 с. BT host-OUT `0x1E3ED72` (парсер HIDP payload, `r4=buf+9`):
   разбирать SInput `03 01/02/03/04`.
6. `[0x1E9B0]` (обработчик, который читает трамплин `0x1E032A0`) реально
   указывает на `0x1E03720` (устанавливается в `0x1E03522` через таблицу
   `0x1E03034+16` → сеттер `0x1E03692`), а не на `0x1E036A0`.
7. Отдельно проверить: с `Pairable: no` на хосте pairing снова даст
   `Bonded: no` — это не регрессия прошивки.

## 4. Запреты (в силе)

- Не патчить код в boot-RAM блоке `0x1E67430..0x1E72B20`.
- Не хукать `0x1E036A0`/трамплин `0x1E032A0` без понимания аргументов.
- Не подменять кадры в общей очереди широким фильтром.
- Перед прошивкой: `mkufw.py verify` + проверка адресного плана; откат
  под рукой (`b43a1109…`, `801a5925…`, `2a168f52…`).
- **Пад пользователя сейчас нужен в работе — не прошивать без просьбы.**

## 5. Артефакты

- `c2fw/backups/stock-btid-ds4-bond3.flash.bin` (`99027a0a…`)
- `c2fw/backups/app-btid-ds4-bond3.bin`
- `/tmp/opencode/bt-bond.log` — `btmon`-лог пары pairing (эфемерный).

## 6. Подготовлено оффлайн (21.12, не прошито)

- `c2fw/backups/stock-btid-ds4-bond3-long-gate.flash.bin`
  (sha256 `472fc95621fea5bde675701204433b322a8e69b472db8db008256a6af69749a1`)
  + `c2fw/backups/app-btid-ds4-bond3-long-gate.bin`.
- База `bond3` + `tools/sinput/bt28-long-gate.s`:
  - `0x1E481AA`: `60ff0100fd04` → `402100000000` (форс DS4-BT энкодера);
  - `0x1E43FCC`: `call tramp` → `call cave` (пещера `0x1E72B60`, 90 Б);
  - гейт `h[0xF4F5] == 0` → кадр не отправляется (rts без трамплина);
  - иначе SInput-кадр в `0x12142` (нейтральное состояние `A1 01 04 50`),
    вызов трамплина с `len = 73`.
- `mkufw verify` OK; **не прошито** — пад нужен пользователю.
- Следующее после проверки транспорта: реальные поля состояния в пещере,
  features reply `02 02`, host-OUT `03`.

## 7. Проверка long-gate на железе (21.12, провал) и откат

- Образ `stock-btid-ds4-bond3-long-gate.flash.bin` (`472fc956…`) прошит и
  **не работает**:
  - по BT хост подключается, HIDP создаёт hidraw, но SInput-кадров нет;
    хост шлёт `a2 03 02` (features request), пад не отвечает;
    `hidp_report_req_timeout`, затем disconnect по `Connection Timeout (0x08)`
    в цикле;
  - в XInput по USB пропал vendor hidraw (HID-интерфейс не регистрирует
    hidraw), поэтому вендорская команда бутлоадера недоступна.
- Вывод: форс ветки `0x1E481AA` + гейт по `h[0xF4F5]` в long-пути ломают
  общий путь (вероятно, гейт не тот/не открывается, либо форс энкодера
  влияет на USB/очередь). Эту ветку не повторять в таком виде.
- Пад откачен на `stock-btid-ds4-bond3.flash.bin` (`99027a0a…`), загрузился
  `3537:1053` (XInput). Для проводного SInput переключить в DS4 (синий LED)
  → `2e8a:10c6`.
- Следующий заход: не форсить long-энкодер; либо short-path `0x1E3F8F2` с
  проверенным гейтом (сначала подтвердить `h[0xF4F5]` на железе), либо
  выяснить, почему форс ломает USB/HIDP.

## 8. Исправление адреса short-буфера и образ short-gate (21.12, оффлайн)

- **Найдена ошибка в старых заметках:** short-буфер — это **`0x12D08`**
  (`0x12A60 + 680`; 680 = `0x2A8`), а не `0x12D28` (старый опечаточный
  `0x12D28` разошёлся по докам/ASM bt23/bt27). В дизасме `0x1E3F8CC`
  `r7 = r11 + 680` при `r11 = 0x12A60` даёт `0x12D08`; там же лежит
  `[0..1]` handle, `[2..3]` ACL dlen, `[4..5]` L2CAP len, `[6..7]` CID,
  `[8]` `A1`, `[9]` report id, `[10..]` данные. Длина для трамплина =
  ACL dlen + 4 (для SInput 69+4=73).
- В long-gate (`472fc956…`) гейт читал `h[0xF4F5]` (нечётный адрес,
  полуслово) — это, вероятно, и давало 0; читать байты
  `b[0xF4F5] | b[0xF4F6]`. Форс `0x1E481AA` в любом случае не повторять:
  он ломал и USB vendor hidraw.
- Подготовлен оффлайн `c2fw/backups/stock-btid-ds4-bond3-short-gate.flash.bin`
  (sha256 `dc00f0756210473ff3fb5fdff70e11ee56553741999bdb0f7c059a570b24e383`)
  + `app-btid-ds4-bond3-short-gate.bin`; `mkufw verify` OK; **не прошит**.
  База `bond3`, хук `0x1E3F8F2` (`call tramp` → `call cave`), пещера
  `0x1E72B60` (96 Б), ASM `tools/sinput/bt29-short-gate.s`:
  - гейт по байтам `0xF4F5/0xF4F6`; при нуле — стоковый вызов трамплина
    с исходными `r0/r1`;
  - при открытом канале — SInput-кадр в `0x12D08`: `[2..3]=69`,
    `[4..5]=65`, payload `[8..] = A1 01 04 50` (нейтральный state),
    вызов трамплина `r0=0x12D08`, `r1=73`.
- Следующий шаг после проверки транспорта: features reply `02 02` на
  host-OUT `03 02` (хост уже шлёт `a2 03 02` в btmon), затем реальные
  поля состояния.

## 9. Проверка short-gate и второй кандидат (21.12)

- `stock-btid-ds4-bond3-short-gate` (`dc00f075…`, хук `0x1E3F8F2`,
  буфер `0x12D08`, гейт по байтам CID) прошит: BT подключается, HIDP
  создаётся, но по-прежнему идут стоковые кадры
  `a1 01 80 80 82 80 0f 00 00 00 00` — хук `0x1E3F8F2` не является
  отправкой живого state-кадра (он шлёт первый кадр ветки).
- Живой 9-байтовый state-кадр уходит через общий call-site **`0x1E3FDA0`**
  (`call tramp`, туда ведёт `0x1E3F91E goto 0x1E3FDA0` после записи
  `[12]=b[r5+1]`, `[13]=b[r5+0]`, `[9]=b[r5+8]`).
- Собран оффлайн `stock-btid-ds4-bond3-short-gate2.flash.bin`
  (sha256 `3d321fb5cd508ad4e6d2d311da49e39a4bde78d63c133c4c60d2254802d7d1a7`),
  ASM `tools/sinput/bt30-short-gate2.s`: хук `0x1E3FDA0`, cave
  `0x1E72B60` (102 Б), гейт по `b[0xF4F5]|b[0xF4F6]` **и** фильтр
  `b[buf+9] == 1`; при совпадении SInput `A1 01 04 50` в `0x12D08`,
  `r1=73`. `mkufw verify` OK; **не прошит** (пад в работе).

## 10. short-gate2 (`3d321fb5…`) — снова висит pairing (21.12)

- Хук `0x1E3FDA0` с гейтом `b[0xF4F5]|b[0xF4F6]` и фильтром `b[buf+9]==1`
  прошит; пад по BT не подключается: `br-connection-create-socket` /
  `control_connect_cb: Connection timed out (110)`, в btmon
  `Connection Timeout (0x08)`. Симптом как у bt14–bt22 (хук короткого пути
  до/во время установления HIDP).
- Вывод: либо `0xF4F5/0xF4F6` не являются надёжным «HIDP открыт» во время
  SDP (гейт открыт раньше), либо сам call-site `0x1E3FDA0` нельзя хукать
  XIP-пещерой (контекст/тайминги). Оба варианта надо проверять без
  прошивки/на отдельном диагностическом образе; пад вернуть на bond3.

## 11. Найден реальный live-путь и собран bt31-live (21.12)

- Ошибка старых выводов: `0x1E3F828` — это L2CAP-сигналинг (PSM 19/17/1,
  шаблоны `0x1E5A930…`, CID 1), а не отправка state-кадра. Хуки
  `0x1E3F8F2`/`0x1E3FDA0` били по сигналингу, поэтому short-gate2 ломал
  pairing.
- Живой 11-байтовый кадр `a1 01 80 80 82 80 0f 00 00 00 00` собирается в
  `0x1E48BAA` (большая BT-функция, `r7 = 0xEBA0`) в **long-буфере
  `0x12142`**: `[2..3]=15`, `[4..5]=11`, `[6..7]=CID` из
  `0xF4F5/0xF4F6`, `[8]=A1`, `[9]=01`, `[10..18]` — 9 байт из `0xFF72`
  (`r7+5074`), затем `call 0x1E032A0` с `r0=0x12142`, `r1=19`.
- `40 f0 56 09` в дизасме — **параллельная пара** (`#`): `r0 = 2390` и
  следующая инструкция исполняются одновременно, поэтому старый `r0`
  пишется в кадр, а новый уходит в индекс `b[r7+r0]`. Это не баг и не
  «непонятная инструкция».
- Собран `stock-btid-ds4-bond3-live.flash.bin` (`b4c81f42…`), ASM
  `tools/sinput/bt31-live.s`: хук `0x1E48C26`, пещера `0x1E72B60` (76 Б),
  `[2..3]=69`, `[4..5]=65`, `A1 01 04 50` + нули в `0x12142`, `r1=73`.
  `mkufw verify` OK; **прошит**, пад `3537:1053`.

## 12. Причина зависания: `rets` в пещере (21.12)

- `call` в pi32v2 сохраняет адрес возврата в `rets`, `rts` прыгает на
  `rets`. Схема `call cave` → `call tramp` → `rts` без сохранения `rets`
  после возврата из трамплина уходит в бесконечный цикл на `rts`.
  Этим объясняется и таймаут short-gate2, и пропажа кадров в live-хуке.
- Исправлено: `[--sp] = {rets}` в начале пещеры и `{rets} = [sp++]`
  перед `rts`.
- Собран `stock-btid-ds4-bond3-live2.flash.bin` (`a344aadb…`, пещера 80 Б);
  **не прошит** (пад по BT, нужен USB).

## 13. live2/live3: транспорт пошёл, исправлен старший байт длины (21.12)

- `live2` (`a344aadb…`, с сохранением `rets`) прошит: по BT пошли кадры
  `dlen 69`, SInput-пейлоад `a1 01 04 50 …` на месте, но btmon:
  `unexpected start frame` — в пещере `[5]` (старший байт L2CAP len)
  записывался `65` вместо `0` (L2CAP len = `0x4141`).
- Исправлено в `tools/sinput/bt31-live.s`, собран `live3`
  (`d8297bbe…`, пещера 82 Б), `mkufw verify` OK; **прошит**.

## 14. feat2: features reply работает (22.12)

- Хук `0x1E404C2` (ветка report id 3 в диспетчере `0x1E3F828`) сработал:
  на host-OUT `a2 03 02` пад ответил `a1 02 02 01 00 ff 02 03 20 b8
  0b 04 00 00 08 ff cf 0f 00 …` (len 65). Хост после этого прислал
  `a2 03 03 01` (player LED) и `a2 03 04 ff ff ff` (RGB).
- Вибрация, вероятно, от стоковой ветки report id 3, куда мы всё ещё
  проваливаемся после отправки features; можно skip на `0x1E404E0`.
- Дальше: реальные поля состояния (кнопки/стики/курки/лепестки) вместо
  нейтрального `A1 01 04 50`.

## 15. Итог 22.12: SInput по BT на стоке работает

- `stock-btid-ds4-bond3-state.flash.bin` (`5ec426b0…`) прошит и проверен:
  - BT HIDP `0005:2E8A:10C6`, кадры `Channel: 65 len 65` (ACL dlen 69);
  - state report id 1: реальные поля из DS4-отчёта `0xFCAC` — кнопки,
    d-pad, L3/R3, LB/RB, Start/Back/Guide/Capture, лепестки `0x10788/8A`,
    стики и триггеры int16 (нейтраль триггеров `-32768` = `00 80`);
  - features reply report id 2 на host-OUT `03 02` — `A1 02 02 01 00 ff…`;
  - stock-ветка report id 3 пропускается (вибрация на LED-командах убрана).
- Код: `tools/sinput/sinput_bt.c` (конвертер состояния, 256 Б в
  `0x1E72B22`) + `tools/sinput/bt33-state.s` (features 140 Б в
  `0x1E43F3A`), сборка `tools/sinput/patch-bt-state.py`. Калл DS4-BT
  энкодера `0x1E481B0` занулён.
- Ограничение по месту: исходная пещера `0x1E72B60` вмещает ~220 Б из-за
  лимита ufw; перенос на `0x1E72B22` (сразу над boot-RAM копией
  `..0x1E72B20`) даёт ~282 Б; остальное — в неиспользуемом DS4-BT
  энкодере.
- Не сделано (по желанию): IMU/гироскоп в state (нули), LED/рамбл
  SInput-команд `03 03`/`03 04`/`03 01` (сейчас игнорируются), host-OUT
  haptics.
