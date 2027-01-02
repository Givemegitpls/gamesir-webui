# GameSir Connect — reverse-engineering notes

Goal: reimplement GameSir Connect (Windows Electron app) for Linux, possibly as a webapp.

## Artifacts in this directory (not a git repo yet)

- `GameSir Connect Setup 1.14.5.exe` — NSIS installer; 7z gives `app-32.7z` (Electron app) + uninstaller.
- `GameSir Connect/` — the installed app (Electron). Useful paths:
  - `resources/app.asar` — bundle. Extract with a small asar header parser (12-byte prefix, then
    uint32 LE json length at offset 12, data base = 16 + json_len). 7z cannot read asar.
    Key files: `dist/electron/main.js` (all HID/protocol code, ~840 KB minified), `dist/electron/renderer.js` (Vue UI, 5 MB).
  - `resources/dfu/` — **plain TypeScript sources**: `gs_pc3.h` (vendor command enum + structs),
    `fwDownloader.ts`, `uDiskDfuUtil.ts`, `udiskDllWarpper.ts`; plus Windows x86 DLLs.
- `cyclone2.pdf` — 2-page fold-out quick-start, **vector art, no text layer**
  (`gs -sDEVICE=txtwrite` produces 0 bytes). Render with ghostscript and read via vision, or crop regions.

## Stack

Electron + Vue 2 + Vuex + vue-router + vue-i18n. HID layer lives in the main process; UI talks over IPC.
12 models: C2, C3, G7ProCE, K2_8K, N2S, RedMagic, T3CE, T3Lite, T3Pro, T3XS, T4N2, T4NPro.

## Two transports — decisive for portability

1. **Pure JS over hidraw** (`node-hid`) — only `proxyC2` and `proxyT3Lite`. 64-byte reports, first byte `0x0F`:
   - `[15,1]` enter profile config, `[15,2,flag]` exit, `[15,3,page,offHi,offLo,len,...payload]` write profile chunk,
   - `[15,4,page,offHi,offLo,len]` read profile chunk, `[15,7,idx]` switch profile, `[15,9]` read FW version,
   - `[15,13,...]` RGB, `[15,32,102,85,l,r]` vibrate, `[15,252]` enter upgrade mode.
   Profile write = serialize (`$a.fromModel`), diff against cached bytes, write only the changed range.
2. **Vendor Windows x86 DLL via ffi-napi** — most newer models: `sapjoyuniapis_x86_v1.0.16.dll`,
   `sapjoyuniapis_t4n2_x86_v2606151.dll`, `mod_t3xs.dll`, `JL_upgradeUtility_x86.dll`, `XInputUtil_x86.dll`.
   JS only calls e.g. `T3XS_Execute(cmd, ...)`. Not portable; needs reimplementation from `gs_pc3.h` + USB captures.

## Cyclone 2 (C2) specifics

- Model entry: `Proxy:(e,t,r)=>new ys(e,t,r)` (proxyC2, JS transport), `UdiskProductName:"GS_C2_DEVICE"`,
  Wired mode `ConfigModeVid:13623 (0x3537)`, `ConfigModePid:4125 (0x101D)`, `UsagePage:65520 (0xFFF0)`.
- Deadzone fields in the profile object: `StickConfig.LeftStickCenterDeadzone / LeftStickEdgeDeadzone /
  RightStick... / LeftStickEnableRawDeadzon`, `TriggerConfig.LeftTriggerCenterDeadzone / LeftTriggerEdgeDeadzone /
  RightTrigger... / EnableQuickTrigger_Left|Right`.
- Mode switching hint from the app's own i18n: RU «Кнопка M + нажатие крестовины, чтобы переключить режим»,
  FR "Appuyer sur M+croix directionnelle pour changer de mode".
- **Stick centering on the Cyclone 2 (verified on the user's unit): hold View (`⧉`, two squares) + Menu (`☰`) +
  Home (GameSir logo) together.** The centre is sampled while the sticks/triggers are untouched, so nothing may be
  moved during that phase. The app's own calibration tip is drawn as "M + ☰" (`icons/keys/MPlusMenu.png`) and its
  dialog texts describe the procedure: `Centering` → «do not touch sticks and triggers», then «rotate both sticks a
  full circle three times and gently press both triggers fully down three times», then wait out the countdown
  («Калибровка, пожалуйста, подождите терпеливо…»). Hair-trigger calibration is separate: after switching
  long→short travel press the trigger three times, after short→long once.
- Button glyphs as the vendor software draws them (extracted from `resources/app.asar`,
  `dist/electron/static/common/keys/`): **Menu = hamburger `☰` (three bars)**, View = two overlapping squares,
  Start/Share = distinct icons, **M = a plus sign** — the app's calibration tip is literally named
  `icons/keys/MPlusMenu.png` and shows "+" plus "☰", i.e. "M + Menu". So when a GameSir instruction says
  "hold M + Menu" the plus is the M button, not the Menu button.
  Physical positions: View = left of HOME, Menu = right of HOME (Xbox Start), M = extra front button.
- **Mode cycling on the Cyclone 2 = hold View (share/select) + Menu (start) for ~2 s** (GameSir FAQ + SteamDeck
  reports). The HOME LED shows the active mode: green = XInput, blue = DS4, red = NS. This combo also changes the
  mode the pad boots into, so it persists. `M + A` rotates the ABXY layout; `M + LT/RT` toggles hair trigger.
  Verified in practice: holding the wrong combo dropped the pad into DS4 mode (`054c:09cc`), where the vendor
  config channel does not exist at all — recover by cycling back with View + Menu until the LED is green.
- **A GameSir pad in DS4/PS4 mode enumerates as `054c:09cc` with product "Wireless Controller"** —
  the GameSir identity is only visible in `manufacturer` ("Guangzhou Chicken Run Network Technology Co., Ltd.").
  Vendor protocol is inert in that mode; Xbox mode exposes `0x3537:0575` / `0x3537:100b` (per Deadband docs).

### Verified on hardware (Cyclone 2 via 2.4G dongle, ids `3537:100b` -> `3537:0575`)

- Config interface: second HID interface of the pad (subclass 0, `usbhid` driver) = one hidraw node.
  Report descriptor: usage page `0xFF00`, **OUT report id 0x0F (63 bytes)**, IN id `0x10` (config replies),
  IN id `0x12` (gamepad key state, ~1 kHz stream).
- Wire format: write 64 bytes `[0x0F, cmd, p1..p4, payload(58)]`; replies on `0x10` as
  `[0x10, state, ...]`. The state byte is NOT `cmd + 1`; the full mapping (from the app's `Xo`/`wo`):
  `1` EnterProfileConfig, `2` ExitProfileConfig, `3` WriteProfile, `4` ReadProfile, `5` ReadProfileAck,
  `6` Ack, `7` SwitchProfile, `8/9` WriteProfileToEEPRom, `9` ReadFirmwareVersion, `10` ReadFirmwareVersionAck,
  `11` ReadCurrentProfile, `12` ReadCurrentProfileAck, `13/14` ReadRGB/Ack, `15` ProfileChanged,
  `16/17` RefreshProfile/Ack, `18..21` EEPROM, `240/241` Download/Ack, `242` HeartBeat, `243/244` ReadKeyStatus/Ack,
  `252` RequestToUpgrade, plus `AckWithBusy`, `ReadProfileComplete`, `ReadAudioAck`, `CalibrationResponse`,
  `SetStickCenterAck` in the extended set. Practical consequence: **do not gate replies on a computed ack**,
  accept any `0x10` frame in the window and validate the payload.
  Note `0xF2` (heartbeat) is sent by the host but never answered by the Cyclone 2 — use `0x09` for a liveness probe.
- Read chunk reply layout (raw 64-byte frame): `[0]=0x10, [1]=state(0x05 ReadProfileAck), [2]=page,
  [3]=offHi, [4]=offLo, [5]=len, [6..]=payload`. In WebHID `event.data` the report id is stripped, so every
  index shifts by one.
- Commands: `0x01` enter config, `0x02` exit, `0x03` write chunk, `0x04` read chunk,
  `0x09` FW version, `0x0B` current profile index, `0xF2` heartbeat.
  Read chunk: `[0x0F, 4, page, offHi, offLo, len]`, reply echoes page/offset/len then payload.
- Profile page = 680 bytes (`Ya.Values.EveryPacketLength`); pages 1-4 = profiles, 5 = Shift, 32 = Light (635 B).
- Reads sometimes get no reply for one chunk -> retry (the official app also queues/retries).
- **The pad re-enumerates mid-session** (e.g. `100b` -> `0575`) and the hidraw node is recreated, which
  loses a `uaccess` ACL applied to the old node. Tools must match by vendor id and re-open the node.
- Firmware string on this unit: pad `0352`, dongle `0120` (UTF-16LE in the `0x09` reply).

### Verified C2 profile layout (680 bytes, from `$a.fromModel` + hardware dump)

| Offset | Size | Content |
|---|---|---|
| 0x000 | 32 | profile name (UTF-8) |
| 0x020 | 32 | Fun_Data: motors, audio, shift, dpad lock, ABXY, report rate |
| 0x040 | 112 | 16 x mapping, 7 bytes each (turbo_en, turbo_speed, map_en, map_value1..3, toggle_en) |
| 0x0B0 | 159 | FL1 macro |
| 0x14F | 159 | FR1 macro |
| 0x1EE | 28 | LT (L2): turbo_en, turbo_speed, dead_en, front_dead, back_dead, anti_front, anti_back, ... |
| 0x20A | 28 | RT (R2), same layout |
| 0x226 | 32 | left stick: stick_en, stick_square, dead_en, front_dead, back_dead, anti_front, anti_back, linear(13), map(12) |
| 0x246 | 32 | right stick, same layout |
| 0x266 | 33 | motion Aim |
| 0x287 | 33 | motion Tilt |

Deadzone byte offsets (1 byte each, percent): LT `dead_en 0x1F0`, `center 0x1F1`, `edge 0x1F2`,
`anti_front 0x1F3`, `anti_back 0x1F4`; RT `0x20C/0x20D/0x20E/0x20F/0x210`;
LS `0x228/0x229/0x22A/0x22B/0x22C`; RS `0x248/0x249/0x24A/0x24B/0x24C`.
Factory values on this unit: LT/RT `dead_en=1, 5/95, anti 0/100`; LS/RS `dead_en=1, 2/100, anti 0/100`.
Profile writes are diff-based: the official app serializes, diffs against the cached bytes and sends only the
changed range, chunked as `[0x0F, 3, page, offHi, offLo, len, payload]`.

**Write path verified on hardware**: writing `[0x0F, 3, 1, 0x02, 0x29, 0x01, 50]` changed exactly one byte
(read back, whole-page diff = `['0x229']`), the left stick went dead in the centre while the right stick
(offset `0x249`, value 2) stayed responsive, and writing 2 back restored page 1 byte-for-byte identical to the
backup. So `0x229` = left stick inner/centre deadzone, `0x249` = right stick inner deadzone.
Deadzone value 50 blocked noticeably *less* than half of travel — the value-to-travel mapping is not 1:1
(to be measured; the UI should expose the range the pad actually applies).

**The pad pushes nothing on its own.** A passive 60 s watch of the config channel (XInput mode, pad awake)
produced zero frames — replies only come in response to host commands. The vendor app therefore writes a
heartbeat (`[0x0F, 0xF2, 0]`) right after opening the device, and only then does the `0x12` key-state stream
(≈1 kHz) start flowing. Any capture script must send something first; JSON-style "listen only" sees nothing.
Consequence for calibration: there is no spontaneous `CalibrationResponse` to catch. The host asks with
`0xFE`; `0xFD` is not handled by this firmware at all (dispatch: `0x1E32E3A`, report id `0x0F`, jump table
for commands 1..32, then `0x1E32ECA: if (cmd == 0xFE) -> calibration`, `0x1E32ED0: cmd 0xF2 -> heartbeat`,
everything else is ignored). The vendor row `0F FD m` is for the DLL models, not the Cyclone 2.

**The pad sleeps aggressively** and then produces no report traffic at all; on wake the USB identity and hidraw
node can change (`0575` <-> `100b`), which drops a `uaccess` ACL applied to the old node. Keep the udev rule in
place while working.

Access rules live in the repo: `packaging/70-gamesir.rules` (+ `packaging/setup-udev.sh`, idempotent installer).
Symptom without them: hidraw node is `root:root 0600`, and Chromium's WebHID answers **"Failed to open the
device."** while the Gamepad API keeps working (it needs no permissions). The rule only matches `idVendor=="3537"`.
Prefer `70-` as the filename prefix — `uaccess` ACLs are applied by `73-seat-late.rules`.

**Why other cool tools need no rules:** their device class is already covered by the distribution.
DualShock 4 (`054c:09cc`) is covered on Arch by the `steam-devices` package
(`/usr/lib/udev/rules.d/60-steam-input.rules`: `KERNEL=="hidraw*", ATTRS{idVendor}=="054c",
ATTRS{idProduct}=="09cc", MODE="0660", TAG+="uaccess"`). The GameSir pad matches that rule **only in DS4 mode** —
which is exactly why the hidraw node had an ACL back when the pad presented as `054c:09cc`. In XInput it is
`3537:xxxx`, and that vendor appears in no stock rule: `70-uaccess.rules` grants joystick access for
`SUBSYSTEM=="input"` (`event*`/`js*`) only, never hidraw, and the vendor HID interface is not classified as an
input device. So the vendor channel needs exactly one rule — and in DS4/Switch modes it is useless anyway because
the channel does not exist.

Tooling used (Python, no deps, raw hidraw I/O): `tools/c2.py` (`dump` / `read` / `verify` / `set`),
`tools/restore.py` (restore pages from a backup dir or the web UI JSON, `--dry-run` supported),
`tools/watch.py`, `tools/stick2.py`. Бэкапы в `/tmp/opencode/` не переживают перезагрузку (уже потеряны);
постоянная копия первого полного дампа лежит в `dumps/session-start/` (в git не попадает), а рабочие байты,
на которых гоняются тесты, — в `tools/fixtures/` (`page-02/04/32.bin`, см. README там же).

**Observed profile shuffling:** during a session the pad can renumber its slots (profile 1 lost its content,
profile 2 ended up holding what slot 4 had) and change the active profile on its own; the calibration data is not
part of these 680-byte pages, so restoring a page never touches the stick calibration. Keep a fresh dump before
any experiment: `tools/c2.py dump DIR`, and compare with `tools/c2.py verify PAGE FILE`.

### Web UI details

- живой вид стиков на странице читает оси **сырыми** (без мёртвой зоны прошивки), поэтому сбитый центр виден
  сразу. Баннер «пора калибровать» и `drift.js` удалены (08.11): калибровка стиков доступна кнопкой в группе,
  отдельное уведомление только мешало.

### Кнопки, макросы и раскладка (батч 2)

Запись кнопки: 7 байт начиная с `0x040` (`0x040 + 7*i`, порядок из вендорского `ja`):
`[turbo_en, turbo_speed, map_en, map_value1, map_value2, map_value3, toggle_en]`. Вендорский UI допускает
до трёх целей на кнопку (`maxMappingButtonCount = 3`, режим «map to multiple buttons»), а `map_en`
подразумевается при любой непустой цели.

Макрос: 159 байт, `0x0b0` (FL1/L4) и `0x14f` (FR1/R4) — сразу после блока из 15 записей по 7 байт (16..18-й
индексы формально «за пределами» списка `ja`, поэтому отдельные константы):
`[те же 7 байт записи][биты marco_en|key_open|cycle][cycle hi][cycle lo][step_num]`
`[30 × (step_data, hold hi, hold lo, [delay hi, delay lo])]`, где задержка есть только у первых 29 шагов
(29*5 + 3 + 11 = 159, совпадает с `FunctionKeyPacketLength`). Время — миллисекунды, 16 бит big endian.
Свой UI для этой модели ограничивает редактор 12 шагами, в профиле доступно 30.

**Раскладка A/B и X/Y — два независимых маркера, оба внутри профиля.**

* флаг `xinput_abxy_change` (0x2c): установлен — ABXY переставлены в XInput-режиме. Именно его ставит
  комбинация **M + A** на корпусе: наблюдали слоты 1–3, где ремапов нет вообще, но при `0x2c=1` пад ведёт себя
  как switch. `0x2d` (`switch_abxy_change`) — парный флаг для Switch-режима, сам по себе ничего не решает
  (встречались состояния `1/0` и `1/1` при одном и том же поведении);
* четыре ремапа `A(9)→10, B(10)→9, X(11)→12, Y(12)→11` в области `0x40`: дают switch и **без** флага —
  это видно на первом дампе сессии (профиль 4: флаги `0/0`, ремапы переставлены, поведение switch).

Поэтому признак switch в коде — «флаг ИЛИ ремапы», а кнопки раскладки пишут и снимают оба маркера вместе
(`readLayout` / `writeLayout` в `protocol.js`). Тесты: `tools/test-protocol.mjs` (флаг отдельно, ремапы
отдельно, запись/снятие пары, сверка с дампом).

**Скрытых областей нет:** страницы кроме 1–5 и 32 (0, 6–9, 16, 20, 24, 28, 31, 33, 34, 40, 48, 56, 64, 128,
255) читаются, но всегда возвращают нули — состояние раскладки лежит только в страницах профилей.

### Подсветка (батч 6, страница 32, 635 байт)

`[0]` индекс активной анимации (вендорский код ограничивает 3, хотя анимаций пять),
`[1..620]` пять анимаций по 124 байта, `[621..634]` хвост: бит audio-reactive, индекс эффекта, RGB цвета
профиля, бит «пробуждение при подъёме», таймаут сна, 7 зарезервированных байт (1 + 5·124 + 14 = 635).

Анимация: `[кадров, эффектов, скорость, яркость]` + 8 кадров по 15 байт (5 зон × RGB).
Зоны — Home и четыре подсветки под ABXY (в вендорской модели `Home, LowerLeft, LowerRight, UpperLeft,
UpperRight`). **Скорость хранится инвертированной**: `байт = 20 − скорость`, обе стороны (чтение и запись)
инвертируют её, диапазон 0..20.

Проверка модели — на живой странице пада: `node tools/check-roundtrip.mjs /tmp/opencode/live-page-32.bin`
пересобирает подсветку из прочитанного и требует байтового совпадения. Профильные проверки (маппинги,
макросы) на 635-байтной странице пропускаются — там те же смещения заняты кадрами.

**Тест кнопок подтверждает ремап напрямую:** полоса в живом блоке показывает то, что пад отдаёт хосту, поэтому
на слоте switch физическое нажатие A подсвечивает бейдж B.

**Словарь действий**: 144 записи, выгружены из `renderer.js`/`main.js` (`tools/extract-actions.py` →
`web/js/actions.json`). Коды: кнопки геймпада с 1, клавиатура с 64 (их собственная нумерация, не USB HID
usage), мышь и функции — своими блоками. Проверка на живых дампах: `node tools/check-roundtrip.mjs PAGE.bin`
пересобирает маппинги и макросы из прочитанного и требует байтового совпадения (на всех наших бэкапах сходится).

### Поля Fun_Data (батч 1, проверено по дампу)

`0x20..0x23` моторы, `0x24..0x28` аудио, `0x29` shift_en, `0x2a` shift_value, `0x2b` dpad_diagonal_lock_en,
`0x2c` xinput_abxy_change, `0x2d` switch_abxy_change, `0x2e` report_rates_gears, `0x2f..0x3f` резерв.

**Частота опроса** (`0x2e`): вендорский UI этой серии даёт список `{0: 250 Гц, 1: 500 Гц, 2: 1000 Гц}`
(у старших моделей другой список: `0/2/4/5` = 250/1000/4000/8000 Гц). На нашем паде значение `2` = 1000 Гц,
что совпадает с заявленной 1 кГц.

**Имя профиля** — 32 байта UTF‑8 в начале страницы; вендорский код занимает не больше 31 байта
(`slice(0, length - 1)`), последний байт остаётся нулём. Round-trip этого поля проверяется тестом на фикстуре.

**Копирование профиля** и **переключение активного на паде** — отдельные действия, идущие мимо общего диффа:
копирование пишет дифф в целевую страницу, переключение — команда `0x07` без ответа.

**Раскладка ABXY** — в профиле есть два служебных байта, `xinput_abxy_change` (0x2c) и `switch_abxy_change`
(0x2d), НО **вендорский рендерер их не упоминает вообще** (в `renderer.js` нет `xinputAbxyChange`/
`switchAbxyChange`), то есть официальное приложение для этой модели их не редактирует. Раскладка переключается
**на самом паде**: подсказка из их локализации — «Удерживайте кнопки M+A, чтобы сменить раскладку»
(`Layout_Tips`). Проверено на практике: запись этих байтов даёт непредсказуемый результат (при обоих флагах = 1
на паде включилась Xbox-раскладка), поэтому страница их только показывает и советует комбинацию M + A.

**Баг, найденный на этом же шаге:** `applyChanges` брал номер страницы из селектора, а буфер мог принадлежать
другой странице — теперь запоминается `loadedPage` (страница, из которой прочитан буфер), и запись отклоняется,
если селектор переключили без повторного чтения. Селектор профиля дополнительно читает выбранный профиль
автоматически, так что рассинхрон теперь возможен только вручную.

**Кнопка «Применить»** подсвечивается акцентным цветом и показывает число изменённых байт, пока в буфере есть
несохранённые правки; после записи возвращается в обычный вид.

**Снимок сессии**: при подключении страница читает все страницы (1–4, Shift, Light) и держит их в памяти,
кнопка «Откатить к снимку сессии» возвращает их диффами. Это замена авто-бэкапу «перед первой записью»:
файлы и разрешения не нужны, состояние всегда есть в памяти вкладки.

## Prior art on Linux (reuse, don't redo)

- `broroeror/gamesir-linux-tools` ("Deadband", Qt/QML) — Cyclone 2 + G7 Pro + Logitech G502 X, verified register
  map, `RESEARCH.md`, `CONTROLLER_MAP.md`, udev rule with `TAG+="uaccess"` (prefix `70-`: uaccess is applied in
  `73-seat-late.rules`).
- `HttpKiwi/GameGent` — Flask + React web UI + Python hidapi for Tarantula Pro (same shape as the target webapp).
- `questionablesyntax/g7ctl` — G7 Pro protocol.

## Environment notes

- Chromium WebHID on Linux opens `/dev/hidraw*` directly, so a udev `uaccess`/group rule is required on the host
  even when nothing is passed into a container. Docker only needs `--device` if the backend does I/O.
- No GameSir pad present by default; user's pad is a Cyclone 2.

## Публикация (GitHub Pages)

- Репозиторий: `git@github.com:Givemegitpls/gamesir-webui.git` (public, ветка `main`). Коммит/пуш делает
  пользователь — у агента на это прав нет.
- Сайт: `https://givemegitpls.github.io/gamesir-webui/`; `.github/workflows/pages.yml` публикует каталог
  `web/` как есть (без сборки) через `upload-pages-artifact` + `deploy-pages`. Pages включаются вручную:
  Settings → Pages → Source = «GitHub Actions».
- Все пути в `web/` относительные (`style.css`, `js/main.js`, `js/actions.json`), поэтому подкаталог Pages
  работает без base-href. HTTPS даёт secure context для WebHID, но udev-правило на хосте всё равно нужно.
- В git НЕ попадают: `GameSir Connect/`, `*.exe`, `cyclone2.pdf`, `dumps/`, `__pycache__/` (см. `.gitignore`).

## Live-вид и режим XInput (диагностика 26.10)

- **PID зависит от способа подключения**: провод даёт `3537:1053`, 2.4G-донгл — `3537:100b`; оба варианта
  «Xbox 360 Controller for Windows» с рабочим XInput и живым `xpad`. Не хардкодить PID: режим и конфигурируемость
  определяются по `vendorId` (0x3537), продукт — только для отображения.
  Два интерфейса: `1.0` — vendor class `0xFF/0x5D/0x01` (настоящий XInput, его забирает `xpad`), `1.1` — HID
  (вендорский канал конфигурации + keyboard/mouse коллекции). После обновления ядра до 7.2.11 `xpad` привязался
  сам, появились `js0` и `event*` с именем «Generic X-Box pad», и Gamepad API начал отдавать пад в Chromium.
- Первое наблюдение замирания live-вида ("~10 секунд") было сделано на **проводе**; после перехода на донгл
  воспроизвести не удалось. Если баг вернётся на кабеле — смотреть, не отваливается ли USB-устройство
  (journalctl -k: `usb 1-x: USB disconnect`) и что пишет `#padinfo`.
- На ядре 7.2.9 (до перезагрузки) `xpad` не был загружен и `/lib/modules` вообще не содержало модулей для
  запущенного ядра — тогда live-вид не мог работать в принципе: в `/proc/bus/input/devices` не было ни одного
  устройства с `ID_INPUT_JOYSTICK=1`, `navigator.getGamepads()` пустой.
- Плавающее замирание live-вида (стики, кнопки, шкалы стоят, лечится только reload) — это смерть rAF-цикла:
  `requestAnimationFrame(frame)` стоял последним оператором кадра, поэтому любое исключение обрывало цепочку
  навсегда. Теперь `live.js` планирует следующий кадр в `finally`, ловит исключение, пишет его в `#padinfo`
  (⚠ …) и возвращает нормальный статус после успешного кадра; плюс watchdog `setInterval` (2 с без кадров →
  перезапуск) и перезапуск по `visibilitychange`. Тест: `node tools/test-live.mjs` (фейковый DOM + rAF-очередь).
- Chromium держит пад в списке и после долгого простоя (проверено пробником: rAF 60 Гц, значения осей приходят
  после 28 с покоя), так что «протухание» Gamepad API и сон пада к этому багу отношения не имели.
- Для проверки страницы в живом Chromium удобен свой CDP-клиент на stdlib (WS handshake + `Runtime.evaluate`):
  он же ловит `window.onerror` и умеет перезагружать страницу. Лежит в `/tmp/opencode/probe/cdp.py` (не в git).

## Локализация (правило проекта)

- Страница двуязычная: `ru` (fallback) и `en`. Все строки — только в `web/js/locales/{ru,en}.js`,
  код обращается к `t()` из `web/js/i18n.js`; статическая разметка — атрибуты `data-i18n`,
  `data-i18n-html`, `data-i18n-title`, `data-i18n-aria`, `data-i18n-placeholder`
  (в HTML остаётся русский fallback — страница читаема до запуска модулей).
- **Каждая новая фича описывается на всех поддерживаемых языках — это часть готовности, а не
  отдельная задача.** Новый текст = новый ключ сразу в обоих словарях; `protocol.js`/`actions.js`
  держат `labelKey`, а не готовые подписи.
- Проверка: `node tools/test-i18n.mjs` (паритет ключей, совпадение `{placeholder}`, все ключи из
  html/js на месте, отсутствие кириллицы в модулях кроме автонима «Русский»). `tools/test-page.mjs`
  ищет текст калибровки в `locales/ru.js`, `tools/test-gamepad.mjs` и `tools/test-protocol.mjs`
  фиксируют язык через `setLang('ru')`, чтобы результат не зависел от окружения.
- Язык: `?lang=` → `localStorage['gamesir.lang']` → `navigator.language` → `ru`; переключатель
  `#lang` в шапке. Смена языка перерисовывает редактор из буфера `desired` (правки не теряются),
  udev-команды, статусы и видимый дрейф-баннер; live-бейджи перерисовываются следующим кадром.
- Технические логи (`#log`, `console`, `writePageDiff`) намеренно английские — проще прикладывать
  к issue. Новый язык: файл в `web/js/locales/`, запись в `DICTIONARIES` и `LANGS` в `i18n.js`.

### Калибровка гироскопа (motion) — команда 0xFE

Вендорский `reqToCalibrate` в JS-транспорте (C2/T3Lite) пишет `[0x0F, 0xFE, calType, partBits]`:
`calType` 0 = начать, 1 = сохранить/подтвердить, 2 = выйти/отменить; `partBits` — биты частей:
0/1 стики, 2/3 курки, **4 = motion (гироскоп)**. Поток в приложении для C2 — «подсказки», не
`device_result`: прогресс-бар, на 30 % уходит `calType 0`, на 100 % — `calType 1`.
Инструкция в диалоге — `Calibration_PlaceFlat`: «Положите контроллер на ровную поверхность.
Не перемещайте контроллер.» (пад должен лежать неподвижно всё время калибровки).
`Features.CalibrationOptions` для C2/C3 не задан, поэтому список берётся по умолчанию —
`["triggers","sticks","motion"]`, т.е. отдельный пункт «Калибровка движения» в приложении есть.
В нашем веб-UI этой команды пока нет (реализованы только центрирование стиков и мёртвые зоны).

Дополнение по калибровкам (из main.js + renderer.js):
- `0xE2` = ручной сдвиг центра стика: `[0x0F, 0xE2, side, dir, offHi, offLo]`, side 0=левый/1=правый,
  dir 0..3 = left/right/up/down, офсет в отсчётах (C2-страница шлёт 32, дефолт в хелпере 16); ack `0xE3`,
  `[2]==0` — успех. Это НЕ калибровка, а точечная поправка центра.
- Калибровочные команды (0xFE) не читаются обратно: команды чтения калибровки в приложении нет, в 680-байтных
  страницах её тоже нет — бэкап перед экспериментами невозможен, откат только повторной калибровкой.
- **`partBits` обязателен и в finish-кадре.** Прошивка (`0x1E33134` -> `0x1E33334`) на `calType=1`
  применяет и сохраняет только части с выставленным битом; с `[0xFE, 1, 0]` значения остаются в RAM
  и теряются при отключении. 30.11 исправлено в `web/js/calibration.js` (`calibrationFinishArgs(part)`).
- Состояние калибровки у C2 приходит не отдельным кадром, а в потоке key-state `0x12` (Mode + passed bits
  LS/RS/LT/RT/Sensor); смещения байтов в вендорском парсере — 25/26 от начала кадра, но у разных прокси они
  отличаются, на C2 надо перепроверять.
- Калибровки в UI приложения: триггеры (биты 2,3), стики (0,1), motion (4), вместе (0..3, у N2S/T3XS).
  Для C2 `Features.CalibrationOptions` не задан, поэтому список по умолчанию — отдельные «стики», «курки», «motion».
- Быстрый ход курка (hair trigger) калибруется только на паде (M + LT/RT, затем 3 нажатия long→short / 1 обратно).
- `GyroParamGet/Set/Reset` — только DLL-модели (T4N2, T3XS), к C2 не относятся.

### Калибровка: проверено на железе (07.11, провод `3537:1053`)

- `0xFE` **не отвечает вообще**: ни кадра `0x10`, ни эха. Судить о прогрессе можно только по
  потоку `0x12`.
- Стики: `[0x0F,0xFE,0x00,0b0011]` → пауза → `[0x0F,0xFE,0x01,0x00]` реально меняет сохранённый
  центр. До калибровки сырые оси стояли `LS x ∈ {127,128}`, `RS x = 124`; после — ровно `128`
  по обоим. То есть калибровка применяется по `calType 1`, а не в момент старта.
- Гироскоп: при `partBits=0x10` ровно на старте в потоке `0x12` появляется импульс — байт с
  индексом **32 (сырой кадр, включая id `0x12`)** уходит в `0` примерно на 0.5 с и возвращается
  в `0x10`. При `partBits=0` импульса нет. Для стиков и курков импульса нет совсем, хотя стики
  калибруются: у C2 нет отдельного состояния частей, поэтому в UI идём таймером/покрытием осей,
  как и вендорское приложение.
- Поток `0x12` живёт только пока хост говорит: после `0xFE` без heartbeat он замолкает в течение
  пары секунд. В скриптах и в UI на время калибровки нужно пульсировать `0xF2`.
- `0xE2` (сдвиг центра) **на этой прошивке не работает** (проверено 08.11): кадр совпадает с вендорским
  (`0F E2 side dir 00 20`, side 0=LS/1=RS, dir 0..3 = left/right/up/down, counts big-endian),
  но пад не отвечает `0xE3` и сырые оси в `0x12` не меняются — ни без config-режима, ни после `0x01`.
  Кнопки сдвига из UI убраны.
- **Осторожно со стиками:** калибровка без прокрутки по краю фиксирует центр, но диапазон хода
  остаётся неподтверждённым. Поэтому в UI сохранение включается только после покрытия всех четырёх
  направлений обоими стиками (порог 0.8 по осям Gamepad API).
- Код: `web/js/calibration.js` (кадры + трекер покрытия), `tools/probe-calib.py` (поиск состояния),
  `tools/test-calibration.mjs`. Панель — секция `#calibration` в `web/index.html`.

### Подсветка: запись проверена на железе (07.11)

- Страница 32 пишется тем же путём `[0x0F,0x03,page,off,hi,len,...]`, что и профили; отдельная
  команда «apply» не нужна. Смена байта 0 (активная анимация) с 0 на 1 сразу переключила подсветку
  на паде, чтение назад побайтово совпало. Вендорский `[0x0F,0x17,0x55,0x88]` (`reqQuickUpdate`)
  для этого не требуется.
- Байт 0 = индекс активной анимации; вендорский код ограничивает его 0..3, хотя анимаций пять
  (5-я редактируется, но активной не становится). Яркость 0 у активной анимации = подсветка выключена:
  на нашем паде заводское состояние было `configIndex=0, brightness=0`, поэтому LED не горел.
- Редактор вынесен в `web/js/light-ui.js` (чистая функция разметки), проверка — `tools/test-light-ui.mjs`
  на `tools/fixtures/page-32.bin`. Таблицы кадров подписывают зоны, у каждой вкладки полоска-превью,
  скорость/яркость — слайдеры с выводом значения.
- Бэкап страницы 32 перед экспериментом: `/tmp/opencode/c2-backup-light/page-32.bin` (не переживёт
  перезагрузку). Восстановление: `python3 tools/restore.py --dir /tmp/opencode/c2-backup-light 32`.
- Мелочь исправлена: `tools/c2.py dump --out DIR` раньше создавал каталог с именем `--out`
  (аргумент не отбрасывался).

### Подсветка: отдельная карточка (07.11)

Редактор страницы 32 больше не прячется за селектором профиля: он рендерится в карточку `#lighting`
(`#light-editor`), у неё свои «Применить / Отменить изменения» и статус числа несохранённых байт.
Кнопка «Открыть редактор» ставит селектор на 32 и читает страницу; в карточке профиля остаётся
подсказка, что подсветка редактируется выше. Причина переделки: до чтения страницы слова «Подсветка»
в DOM не было вообще, поэтому поиск по странице ничего не находил.

### Подсветка: физическое соответствие слотов (проверено пользователем 07.11)

Вендорский порядок слотов кадра в модели (`Home, LowerLeft, LowerRight, UpperLeft, UpperRight`)
не соответствует тому, что реально светится:

| слот | что загорается |
|---|---|
| 0 | левая нижняя подсветка (рукоятка) |
| 1 | правая нижняя подсветка (рукоятка) |
| 2 | ничего не меняет — резерв |
| 3 | кольцо вокруг кнопки Home |
| 4 | светодиод раскладки в центре корпуса (под кольцом Home) |

То есть «Home» из вендорской модели — это слот 3, а не 0; слот 0 управляет левой рукояткой.
Подписи в `ZONE_KEYS` (`web/js/protocol.js`) исправлены под эту таблицу; при правке локалей не
возвращать вендорские имена зон.

UI подсветки: пятый (мёртвый) слот скрыт из редактора (`EDITABLE_ZONE_INDEXES` в `protocol.js`,
запись по-прежнему покрывает все пять), у каждого цвета есть текстовое hex-поле: значение
применяется только когда набрано 6 hex-цифр (с `#` или без), иначе поле подсвечивается красным.

Подсветка разведена с профилями: страница 32 больше не входит в селектор профиля, у неё свой буфер
(`lightOriginal`/`lightDesired`), свои «Прочитать подсветку / Применить / Отменить изменения» и свой
статус. Снимок сессии и «Откатить к снимку сессии» касаются только страниц 1–4 и Shift, так что
правки подсветки и профилей друг друга не сбрасывают. Бэкап всех страниц по-прежнему включает 32.

Компоновка подсветки: выбран вариант «гибрид» (не вендорские две колонки — они перегружены).
Вёрстка: pill-вкладки анимаций, строка слайдеров с output-боксами, таблица кадров с круглыми
свотчами 30px + hex, палитра 20 пресетов, превью кадра. Палитра красит выбранную ячейку
(`lightCell`, по умолчанию кадр 0 / первый слот), выбранная ячейка обведена акцентом.
Правки применяются к той анимации, которая открыта во вкладке (`lightTab`), а не к активной на паде.
Макеты для сравнения остались в /tmp/opencode/mocks/{mock-a,mock-b}.html.

### Вендорский UI можно рендерить в Chromium (для сверки вёрстки)

- asar без зависимостей: заголовок = 4 x uint32, данные начинаются с `8 + header_size`
  (а не `16 + header_string_size` — при втором варианте файлы съезжают на 2 байта и JS падает).
- `dist/electron/index.html` тянет `renderer.js` (webpack commonjs2), поэтому в браузере нужен шим:
  `module/exports/process` (`umask`, `nextTick`, `versions`, `version`), `__filename`, `__dirname`,
  `global`, `__static` и `require`, возвращающий прокси-заглушку на любой модуль (в т.ч. `electron`).
  С ним приложение стартует и рисует экран выбора пада; внутрь настроек не пускает — нужен живой IPC.
- CSS вендора извлекается из DOM (`<style>` блоков ~495), страница подсветки — компонент
  `data-v-6ef08713`: сетка `minmax(350px,1fr) 3fr`, свотчи 30px, палитра 22px, pill 28px, выбранная
  анимация `#513c42`; токены: фон `#100617`, акцент `#29abe2`, вторичный текст `#7d8591`, Poppins.
- Ассеты: `static/devices/C2/White/Cover.svg`, `static/common/controller-cover/C2-White.png` (884x584).

### Ремаппинг переделан (07.11)

Старый вариант: 16 блоков × 3 нативных селекта × ~144 option = ~6900 узлов на отрисовку, без обзора
и поиска. Новый — `web/js/mapping-ui.js`: сетка 16 чипов (кнопка + сводка «→ B +1», ⚡ при turbo,
красная рамка при конфликте) и одна панель на выбранную кнопку. Цели выбираются через поиск
(`searchActions` в `actions.js`, ищет по подписи/имени/константе/группе/коду, 60 совпадений), клик по
цели ставит код, «×» снимает, «Сбросить кнопку» чистит цели и флаги. Turbo-скорость — слайдер,
появляется вместе с turbo. Тест: `tools/test-mapping-ui.mjs` (обзор, панель, конфликты, три цели).
Панель перерисовывается только сама (`renderMapping`), весь редактор не трогается.

Раскладка обзора ремаппинга — как на корпусе: левая колонка `Up, Left, Right, Down, LB, L3`,
середина `Home, View, Menu, Capture`, правая `Y, X, B, A, RB, R3` (`OVERVIEW_COLUMNS` в mapping-ui.js).
На ширине < 720px колонки складываются в одну.

Секция «Кнопки» занимает всю ширину редактора (`.editor .mapping-wrap { grid-column: 1 / -1 }`)
и делится на две части: слева сетка чипов в три колонки по сторонам корпуса, справа панель
выбранной кнопки (`.mapping-layout`, 1.5fr / 1fr, ниже 980px — одна колонка).

### Раскладка ABXY по режимам (проверено на железе 07.11)

Цель пользователя: в NS-режиме не переключать слот профиля, а иметь свитчевую раскладку «по умолчанию».
Гипотеза: `xinput_abxy_change` (0x2c) действует в XInput, `switch_abxy_change` (0x2d) — в Switch-режиме;
ремапы (0x40) при этом глобальные и перекрывают оба флага.

**Гипотеза подтверждена контролем.**
- запись `0x2d=1` в слот 1 (0x2c=0, ремапов нет) не изменила XInput: низ→BTN_A, право→BTN_B, верх→BTN_Y, лево→BTN_X;
- пад в NS-режиме (`057e:2009`, `hid_nintendo`, node `event25`) отдал: физическая низ→`BTN_SOUTH`(304),
  право→`BTN_EAST`(305), верх→`BTN_NORTH`(307), лево→`BTN_WEST`(308). Драйвер мапит позиции
  A→EAST, B→SOUTH, X→NORTH, Y→WEST, то есть низ ушёл как Nintendo **B** — это и есть свитчевая раскладка.
- Контроль `0x2d=0` в NS-режиме дал обратную картину: низ→`BTN_EAST`(305, Nintendo A),
  право→`BTN_SOUTH`(304, Nintendo B), верх→`BTN_WEST`(308, Nintendo Y), лево→`BTN_NORTH`(307, Nintendo X),
  то есть пад шлёт **ту же букву, что на кнопке**. С `0x2d=1` — позиционная раскладка (низ = Nintendo B).
  Вывод: 0x2c/0x2d — независимые флаги раскладки для XInput и NS; ремапы глобальные и перекрывают оба.
  Один профиль с `0x2c=0, 0x2d=1` даёт xbox на PC и switch на Switch без переключения слотов.

Как снимать коды в NS-режиме: `/tmp/opencode/ns-watch.py` (ищет event-узел по `PRODUCT=3/57e/2009`,
слушает EV_KEY; файл вне git). В XInput — `/tmp/opencode/keycap.py`.
Бэкап всех страниц до эксперимента: `/tmp/opencode/c2-backup-layout2` (не переживёт перезагрузку).
Текущее состояние пада на момент паузы: слот 1 с `0x2d=1`, сам пад в NS-режиме.

**Реализация UI (07.11):** `web/js/protocol.js` — `ABXY_MODES`, `writeLayoutMode(page, mode, on)`
(одиночный флаг 0x2c/0x2d), `setLayoutRemaps(page, swapped)` (глобальные ремапы),
`readLayout` возвращает `{xinputSwitch, switchSwitch, remapsSwapped, switchLayout}`;
`writeLayout` остался как legacy-хелпер «переключить везде». В `main.js` вместо пары кнопок
Xbox/Switch — два независимых чекбокса плюс предупреждение о ремапах с кнопкой «Снять ремапы».
Тесты `tools/test-protocol.mjs` (в т.ч. «0x2d alone does not affect xinput», отказ неизвестного режима)
и `tools/test-page.mjs` обновлены. Рабочая конфигурация пользователя: слот 1, `0x2c=0`, `0x2d=1`,
ремапов нет — xbox на PC, позиционная раскладка на Switch из одного слота.

Осторожно: комбинация M+A на корпусе пишет глобальные ремапы (0x40), а не режимный флаг, поэтому после
неё UI покажет предупреждение и предложит снять ремапы. Слот 4 в бэкапе устроен именно так.

**BT-сессия держит свою копию раскладки (наблюдение 07.11).** После правок раскладки по проводу
(BT к Switch при этом не подключён) пользователь увидел в BT-сессии к Switch дефолтную раскладку, хотя
слот 1 (активный) содержал `0x2c=0, 0x2d=1`; по проводу в NS-режиме пад в тот же момент отдавал
позиционную раскладку (низ = `BTN_SOUTH`/Nintendo B). После переподключения к Switch по BT раскладка снова
правильная. Вывод: прошивка читает режимный флаг при входе в BT-сессию; правки, сделанные в другой сессии,
могут не примениться, пока пад не переподключится (или не пройдёт цикл режимов View+Menu).
UI стоит подсказывать это после записи раскладки.

### Итог по раскладке ABXY: редактор убран из UI (07.11)

Установленное поведение прошивки (наблюдения пользователя + замеры по evdev):

- по проводу режимы берут флаг своего режима: NS → 0x2d, XInput → 0x2c, DS4 → 0x2c (проверено:
  при 0x2c=0/0x2d=1 проводной DS4 отдаёт низ→BTN_SOUTH, то есть обычный DualShock);
- Bluetooth-сессия профиль не перечитывает: получает раскладку, выставленную последним входом в режим
  по проводу. После проводного NS любая BT-сессия (NS или DS4) — свитчевая, после проводного XInput —
  xbox. Перезапуск пада этого не меняет (Home 10 с проверено);
- M + A на корпусе пишет глобальные ремапы A↔B, X↔Y (0x40), а не режимный флаг;
- **слот 4 — ложная тревога (уточнение пользователя).** В странице профиля 4 значения A/B и X/Y
  стоят перевёрнутыми (A→10, B→9, X→12, Y→11), но это инверсия нумерации на стороне прошивки,
  а не пользовательский ремап: на паде кнопки на своих местах, веб-морда учитывает эту инверсию.
  Отсюда важное следствие: `readLayout().remapsSwapped` даёт ложное срабатывание на слоте 4 —
  именно поэтому старое предупреждение «глобальные ремапы» было вредным и убрано вместе с UI.
  Утверждение из более ранней заметки («ремапы сами по себе дают switch») этим не подтверждается:
  оно выросло из такого же неверного чтения слота 4 и считать его проверенным нельзя.

Поэтому UI-переключатели раскладки отключены: блок `layoutBlock`, обработчики чекбоксов и кнопки
«Снять ремапы», а также импорты в `web/js/main.js` закомментированы с пояснением. Функции
`readLayout` / `writeLayoutMode` / `setLayoutRemaps` остаются в `web/js/protocol.js`, их проверяет
`tools/test-protocol.mjs`; ключи локалей `layout.*` оставлены на будущее. `tools/test-page.mjs` теперь
проверяет, что блок не рендерится, и что маркер-пояснение на месте.

Наблюдение при откате: перед `restore.py` байт `0x2d` в слоте 1 уже был `0` — пад переписал его сам
(между чтением с `1` и откатом были переподключения по BT и выключения). То есть прошивка может
менять режимный флаг в профиле по ходу смены подключений; не считать профиль неизменным между сессиями.

### Раскладка по BT: защёлка одна на все режимы (проверено на железе 07.11)

> **Механизм найден и вылечен 01.12.** «Защёлка» — это не отдельный байт, а
> `JoypadSwitchStatus` (`0xEBE9`), который по BT лишь «беспроводится» из
> проводного режима; BT-режим лежит отдельно в `DAT_0000A420` (VM-ключ
> `bt_device_mode`) и используется только для identity. Патч и инструкция —
> [`docs/stock-bt-abxy-patch.md`](../docs/stock-bt-abxy-patch.md), проверено на
> железе: BT NS позиционен без «сначала кабель», XInput и BT DS4 не тронуты.

Рецепт зашитого v2 — `tools/build-bt-ns-v2.sh` (проверен 01.12: из
`c2fw/backups/stock-flash-20261130.bin` воспроизводит оба файла байт-в-байт,
`2a168f52…` / `9fcb6ebd…`). Сами образы лежат в `c2fw/backups/` (`.gitignore`),
тулинг — в `c2fw/` (`c2fw/setup.sh` докачивает toolchain/uboot и создаёт `.jlpy`).

Вендорского канала по BT нет: на `[0x0F,0x09]` в hidraw-узел `0005:057E:2009` приходят только
потоковые отчёты `0x30`, кадров `0x10` нет. Конфигурировать пад по BT нельзя в принципе.

Замеры (сырые отчёты `0x30`, байт 3: `0x01` Y, `0x02` X, `0x04` B, `0x08` A; нажатия — физические
позиции низ→право→верх→лево):

| что делали перед BT | низ/право/верх/лево по BT | вывод |
|---|---|---|
| провод XInput, профиль `0x2c=0,0x2d=0` | `08/04/01/02` (A/B/Y/X) | буквы |
| провод XInput, профиль `0x2c=0,0x2d=1` | `08/04/01/02` | флаг по BT не читается |
| провод NS (`0x2d=1`), холодный старт BT | `04/08/02/01` (B/A/X/Y) | позиции |
| провод NS → DS4 → XInput → BT | `08/04/01/02` | защёлка перезаписана XInput |
| провод NS → **снова кабель в NS** (без смены режима) → BT | `04/08/02/01` | сам кабель защёлку не портит |

Итог: BT-сессия использует **одну глобальную защёлку** — раскладку, разрешённую последним
проводным подключением по его режиму (NS → `0x2d`, XInput/DS4 → `0x2c`). Профиль по BT не читается
вообще, поэтому автоматическое переключение раскладки по BT через байты профиля невозможно.
Практическое следствие: проводной XInput на PC (или смена режима на проводе) сбрасывает BT-раскладку
в буквы; чтобы вернуть позиции — войти по проводу в NS, потом отключить кабель.

Использованный инструмент (вне git): `/tmp/opencode/bt-watch.py` — ищет узел `0005:0000057E:00002009`,
печатает изменения байтов 3..5 отчёта `0x30`.

Оценка патча прошивки (только по файлам, не проверял на устройстве): `*.ufw` обфусцирован —
энтропия 7.89 бит/Б, 16-байтовый заголовок (`9f ee 76 f8 f6 c1 a7 67 ce bf 5b 97 4e 5d 0a 41`)
одинаков у разных моделей, различия версий V346↔V352 — одиночные/парные байты (219904-байтовый
идентичный участок), текстовых строк нет. Похоже на потоковый шифр с фиксированным ключом; ключ
в загрузчике пада, обновление — копирование файла на U-disk (`GS_C2_ADC_DEVICE`). Патч без ключа
нереален.

### Формат .ufw вскрыт (07.11, по публичным реализациям)

Оценка выше была неверной: это штатный контейнер JieLi, без секретной криптографии.
`ENC` = XOR с keystream из CRC16-LFSR (полином 0x1021), ключ `0xFFFF`.

- Заголовок 0x40: u16 CRC16(header[2:]), u16 CRC16(таблицы), u32 размер файла, u16 число записей,
  строка чипа с `0x10`. Таблица — записи по 0x50: type, u16 CRC16 payload, u32 offset, u32 size,
  имя с `0x40`. Payload в открытом виде.
- Наш `GS_C2_ADC_DEVICE_V352_Key.ufw` парсится: chrom `AC695X`, 6 записей —
  `flash.bin` 483328, `ota.bin` 219898, `isd_config.ini` 4243, `blimit.bin` 144, `tail.bin` 64,
  `info.log` пустой. CRC заголовка/таблицы/payload flash.bin и ota.bin сходятся.
- Внутри `flash.bin` — JLFS: запись 0x20 байт, ENC 0xFFFF, имена `uboot.boot` (0xc0), `isd_config.ini`
  (133 Б), `app_dir_head` (0x3020, 12288), `app_dir_head2` (0x7c020, 507904), `key_mac` (4 КБ).
  Прикладная область шифруется как `enc(block, chip_key ^ (offset >> 2))` — то есть нужен
  16-битный chip_key. Публичный флешер (`hlyflash`) на таком «staged app_dir_head2» отказывается
  писать и требует vendor-препроцессинг.
- Архитектура чипа `pi32v2` (семейство br23/AC695N), SDK и тулчейн у JieLi открыты
  (`gitlab.zh-jieli.com`), ANONYMOUS clone.

Публичные реализации (для повторного разбора, не в git):
- `osteotek/hlyflash` — `hlyflash/ufw.py`, `enc.py`, `flashimage.py` (парсер, CRC, ENC, JLFS);
- `ElectronicCats/jieli-ble-badge-research` — `scripts/repack-jieli-ufw.sh`,
  `scripts/inject_chipkey.py`, `docs/dump-firmware.md` (chipkey = per-model 16-бит значение,
  лежит во вложенном `isd_config.ini` как chipkey-bin 32 Б + CRC);
- `kagaimiq/jl-uboot-tool` — `data/chips.yaml` (архитектуры/SRAM/maskrom), flash через
  UBOOT/UDISK/DEVICE.

Что осталось для патча: добыть chip_key для AC695X, расшифровать прикладную область,
найти ветку выбора раскладки в pi32v2-коде, пересобрать UFW (CRC пересчитываются) и прошить
через U-disk. Риск кирпича снимается откатом на vendor V346 тем же путём.

### Движение в потоке 0x12 найдено (проба 07.11, XInput `3537:1053`, hidraw5)

Кадр `0x12` (64 байта, индексы с id): `[1..4]` оси LS/RS (x,y), `[5]` LT, `[6]` RT,
`[10..11]` 16-битный счётчик времени, `[13..18]` **гироскоп X/Y/Z**, `[19..24]`
**акселерометр X/Y/Z**. Все 16-битные значения little-endian (младший байт по меньшему смещению).

Измерено на трёх фазах (покой → вращение в руках → покой):

- покой: гироскоп `(0.1, -0.2, -0.3)` ±1 отсчёт; акселерометр `(-116, 8238, -381)`, `|a| ≈ 8248`;
- вращение: гироскоп уходит до ±32767, `|a|` остаётся ≈1 g (`8371 ± 1318`);
- шкала акселерометра ≈ `8192` отсчёта на 1 g (как у DS4), значит `|a|` из покоя 8248 ≈ 1.007 g.

Без heartbeat `0xF2` поток 0x12 замирает, поэтому для чтения движения нужен открытый WebHID и
пульс `0xF2`. Оси/знаки ещё не подписаны (нужны помеченные движения yaw/roll/pitch);
масштаб гироскопа в °/с не подтверждён (предположение 16.4 отсчёта на °/с по аналогии с DS4).

Пробник: `tools/probe-motion.py --phases "still:10,yaw:6,rest:3,roll:6,rest:3,pitch:6,rest:4"`;
сырые кадры пишет в `/tmp/opencode/motion-capture/NN-name.bin` (не переживёт перезагрузку).

**Оси подписаны (проба 07.11, помеченные движения):**

| движение | ось гироскопа | знак | акселерометр после позы |
|---|---|---|---|
| рыскание: пад плашмя, поворот на 90° влево (против часовой сверху) | `Y` | + | почти не меняется (вращение вокруг g) |
| крен: левый край вниз до вертикали | `Z` | + | g уходит в `+X` |
| тангаж: дальний край вниз до вертикали | `X` | − | g уходит в `+Z` |

То есть при плоском паде `+Y` смотрит вверх (g = +1 по Y), `+X` — влево, `+Z` — от пользователя.
Углы из акселерометра: `roll = atan2(gx, gy)`, `pitch = atan2(gz, gy)`, `|g| ≈ 8192/1 g`.
Скорости: `yaw = +gyroY/K`, `roll = +gyroZ/K`, `pitch = −gyroX/K`.

**Масштаб гироскопа**: интеграл по фазе против угла из акселерометра даёт 15.4 отсчёта/(°/с) для крена
(73.8° по акселерометру) и 13.7 для тангажа (92.9°), рыскание по акселерометру не измеряется
(1665 отсчётов·с на ~90° = 18.5). В пределах точности поз это совпадает с 16.4 отсчёта/(°/с) как у DS4;
в UI использовать `K = 16.4` и помечать как оценку. Шум покоя ≈ 1–6 отсчётов на кадр (0.06–0.35 °/с).

Читать движение можно только при открытом WebHID и heartbeat каждые ~0.3 с; в WebHID `event.data`
не содержит report id, поэтому сырые смещения `13..24` сдвигаются на −1.

### Калибровка: текст-подсказка у курков зависит от сессии (08.11)

- Раньше `cal.triggersHint` («Полный ход — три нажатия…») висел под курками постоянно и читался как
  «калибровка уже идёт». Теперь `<p id="cal-hint">` показывает два текста: `cal.triggersIdle`
  («Курки показывают сырой ход LT и RT. Калибровка запоминает крайние точки нажатия.») в покое и
  `cal.triggersHint` только при `calSession.part === 'triggers'`.
- Переключение — `renderCalHint(part)` в `main.js`, вызывается из `renderCalPanel()` (its start, before
  the panel guard) — то есть при старте, сохранении, отмене и смене языка. В разметке оставлен
  `data-i18n="cal.triggersIdle"`, поэтому до первого рендера и после `applyStatic` текст правильный.
- Проверка: `tools/test-editor.mjs` кликает «Калибровать» у курков и «Отмена», сверяя текст с
  `cal.triggersIdle` / `cal.triggersHint` из словарей ru/en.

### Калибровка: лейаут группы уступает место панели (08.11)

- Пока идёт калибровка, группа активной части получает класс `.group.calibrating`; CSS
  `.group.calibrating > :not(.group-head):not(.cal-panel) { display: none }` прячет её штатный лейаут
  (шкалы LT/RT, чипы LB/RB, стики, `.zone-bar`, подсказки) — панель `#cal-panel` рисуется вместо него,
  заголовок с кнопками остаётся. `.group.calibrating > .cal-panel { margin: 0; flex: 1 }`.
- Класс ставит `renderCalPanel()` по `session.part === group.dataset.calGroup`, поэтому снимается сам
  при сохранении/отмене/ошибке. Размер группы при этом не скачет: `applyCalLayout()` запоминает
  `getBoundingClientRect().height` до переключения и пинит `min-height` на группе (снимает при выходе);
  четыре пикселя запаса — панель может быть чуть выше старого лейаута, меньше — нельзя.
- e2e `tools/test-editor.mjs` проверяет: группа в режиме `calibrating`, панель внутри группы и видима,
  `.triggers` скрыт (`offsetParent === null`), после «Отмена» — прежний лейаут.
- Скриншот состояния удобно снимать скриптом на CDP с фейковым WebHID (в git не входит), а не руками.

### Панель калибровки: стабильная высота и раскладка (08.11)

- Убраны дубли: заголовок панели (`#cal-title`) повторял заголовок группы, строка `#cal-status`
  («выполните шаги выше» / «можно сохранять») то появлялась, то исчезала и меняла высоту. Готовность
  видна по зелёным бейджам и активной кнопке «Сохранить».
- Счётчики короткие и однострочные: `cal.checkStick` = `{side}: {covered} из {total}`,
  `cal.checkTrigger` = `{side}: {passes} из {total}` (без «полных нажатий» — это уже сказано в шаге),
  `cal.checkMotion` = `осталось {seconds} с`, `cal.centering` = `центрирование…` (было длинное
  «идёт центрирование: не трогайте стики» — вылезало из узкой карточки курков). Плюс `white-space: nowrap`
  у `.check` и защита `max-width: 100%; overflow: hidden; text-overflow: ellipsis`, чтобы бейджи не
  переносились и не выходили за карточку; e2e сверяет `scrollWidth <= clientWidth`.
- Гироскоп сохраняется сам, поэтому кнопка «Сохранить» для него скрыта (`calSaveBtn.hidden`), а
  `#cal-checks` и кнопка «Отмена» стоят в одной строке: `.cal-panel.is-motion .cal-run { flex-direction: row }`.
  Отсчёт — `CAL_MOTION_MS = 7000` (было 3000).
- Разметка: `<div class="cal-run">` объединяет `#cal-checks` и `.cal-actions` (Сохранить + Отмена);
  `#cal-save`/`#cal-cancel` сохранены (их ждёт `tools/test-page.mjs`).

### Панель калибровки: низ блока и кольца стиков (08.11)

- `.cal-panel` — flex-колонка. Внутри калибрующейся группы панель теряет собственный фрейм
  (`.group.calibrating > .cal-panel { border: 0; padding: 0; background: transparent }`), чтобы не было
  двойной рамки: рамку рисует группа. Для **курков** `.cal-run` — `display: contents`, поэтому кнопки
  `.cal-actions` (колонка `column-reverse`, `margin-top: auto`) прилипают к низу блока: «Отмена» сверху,
  «Сохранить» ниже. Только курки так и просили — не переносить это на стики.
- **Стики**: `.cal-panel.is-sticks .cal-run` — одна строка внизу (`justify-content: space-between`):
  бейджи LS/RS слева, кнопки справа в ряд («Сохранить», затем «Отмена»). В узкой колонке ряд влезает
  только с уменьшенными бейджами и кнопками (`.cal-panel.is-sticks .cal-checks .check { font-size: 12px;
  padding: 2px 8px }`, `.cal-panel.is-sticks .cal-actions button { font-size: 12px; padding: 6px 10px }`).
  Шаги прижаты к этой строке: `.cal-panel.is-sticks > ol { margin-top: auto }`, у `.cal-run` в этом
  режиме `margin-top: 0` — свободная высота остаётся между кольцами и текстом.
- Гироскоп: `.cal-panel.is-motion .cal-run` — одна строка с `justify-content: space-between` и
  `margin-top: auto`: счётчик слева, «Отмена» у правой границы, «Сохранить» скрыт.
- Стики: вместо отдельной миниатюры в панели показываются **настоящие** кольца группы
  (`.group.calibrating[data-cal-group="sticks"] > .sticks { display: flex }` — исключение из общего
  скрытия), поэтому их размер совпадает с превью; у фигур скрыты `.coords`/`.badge`, `LS`/`RS` остаются.
  Точки двигает `live.js` как обычно, отдельного `#cal-visual`/`renderCalVisual` больше нет.
- Кольца не «катаются» по вертикали при переходе в калибровку: `applyCalLayout()` запоминает
  viewport-`top` кольца до переключения (`calRingsTop`) и задаёт `.sticks` inline
  `flex: 0 0 auto; align-items: flex-start; padding-top: <offset>`. `pinCalRings()` вызывается в конце
  `renderCalPanel()` и добивает расхождение после отрисовки шагов/бейджей (шаг 0.5px). e2e проверяет
  две вещи: расхождение до/после ≤ 3px и отсутствие дрейфа (±0) через 250 мс.
- e2e проверяет: настоящие кольца видны (2 фигуры, 2 точки), ширина кольца ≥ 170px, подписи координат
  скрыты, кольца выше списка шагов.

### Живой блок и метрики движения в UI (07.11)

Карточка «Живое состояние» теперь одна: три группы (`data-cal-group="sticks|triggers|motion"`) и общий
`#cal-panel`, который `startCalibration` переносит `appendChild` в группу активной калибровки. Правая
колонка — стопка «Гироскоп» + «Тест кнопок»; ширина колонок `1.5fr / 0.6fr / 1.15fr`, шкалы курков 285 px,
чипы кнопок круглые 3.2em в сетке 30 px. Порог центра — в шапке карточки. Кнопок сдвига центра и баннера
дрейфа в UI больше нет: `0xE2` на этой прошивке не работает, а калибровка стиков делается кнопкой группы.

Метрики: `web/js/motion.js` разбирает кадр (`readMotion`), считает углы/скорости/шум и держит
module-level состояние (`setMotionAvailable`, `pushMotionReport`, `motionState`). `hid.js` при открытии
шлёт heartbeat `0xF2` каждые 300 мс (очередь записей, чтобы не конфликтовать с командами) и отдаёт кадры
через `subscribeKeyFrames`; `main.js` подписывает на них `pushMotionReport`. Уровень показывает
`-accel.x` (горизонталь инвертирована по просьбе пользователя), вертикаль — `-accel.z`. Без WebHID
значения «—», при пропаже потока — «поток пропал».

Фикстуры кадров движения: `tools/fixtures/motion/{still,roll}.bin` (по 8 кадров). Тесты:
`tools/test-motion.mjs`, `tools/test-hid.mjs`, дополнен `tools/test-live.mjs`.

### Регрессия редактора: `//` внутри template literal (08.11)

- В 672148e пояснение про отключённую раскладку ABXY попало **внутрь** template literal
  `generalBlock()`: строка `// ${layoutBlock()}` — не комментарий, а выражение. `renderEditor()`
  падал с `layoutBlock is not defined`, редактор не отрисовывался вообще (в статусе красная ошибка),
  поэтому «исчезли» все секции, включая мёртвые зоны стиков. Исправление: пояснение — обычный
  JS-комментарий перед `generalBlock()`, из строки удалено.
- Стражи: `tools/test-page.mjs` → «no template expressions hidden in comments» (ищет `// … ${`
  в main.js) и новый e2e `tools/test-editor.mjs` — headless Chromium + фейковый WebHID, страница 1
  собирается из `tools/fixtures/page1-frames.json`, проверяет отрисовку редактора без window.onerror
  и наличие полей внутренней/внешней зоны у LS/RS/LT/RT. Нужен `chromium` в PATH, иначе skip.
- Приём для любого UI-теста без пада: стуб `navigator.hid` через
  `Page.addScriptToEvaluateOnNewDocument`; фейковый device на `sendReport` эмитит `inputreport`
  с reportId 0x10 и кадром `[0x05, page, hi, lo, len, ...payload]`, на `0x01` — `[0x06, 1]`,
  на `0x0B` — `[0x0C, idx]`, на `0x09` — `[0x0A, …]`.

### Мёртвые зоны: внутренняя/внешняя явно (08.11)

- Подписи: `field.center` = «внутренняя, %» (`beginDeadzone` / `front_dead`), `field.edge` =
  «внешняя, %» (`endDeadzone` / `back_dead`), `field.antiBegin/antiEnd` = «анти: начало/конец».
  Вендорский UI показывает ровно те же две пары слайдеров (Deadzone и AntiDeadzone).
- `DEADZONE_GAP = 10` в `protocol.js` соответствует `minGap = 100` вендорского
  `resolveDeadzoneRange` на его шкале 0…1000. `deadzoneLimits(buffer, block, key)` даёт min/max
  поля с учётом партнёра, `normalizeDeadzone(buffer, block, moved)` подтягивает партнёра после
  `change` (не во время набора, чтобы не съедать вводимые цифры); покрыто `tools/test-protocol.mjs`.
- Влияние байта внешней зоны (0x22a) на железе **не проверено**: 08.11 пад не отвечал на `0x01/0x04`
  (`c2.py read 1` висит — пад спал). Для проверки: записать 0x22a=50 и сравнить насыщение оси
  в `0x12` при полном отклонении стика.

### Мёртвые зоны стиков: слайдеры в живой карточке (08.11)

- Живая карточка больше не «порог центра»: два слайдера `#zone-inner` (0…90) и `#zone-outer` (10…100)
  задают пару для LS и RS и рисуют два кольца на схеме стика (`.tolerance` — внутреннее, `.edge` —
  внешнее). Бейдж: «центр» → «дошёл до внешней зоны» (`live.atOuter`, критерий `hypot(x, y) >= outer`)
  → «сбит: {value}». Зазор 10% держит `clampZonePair()` (`protocol.js`), при правке одного слайдера
  второй подтягивается.

  **Обновлено 08.11: слайдеры заменены на `input[type=number]`** в стиле полей профиля (подпись над
  блоком, `.tol` — колонка). Функционал тот же (глобальная пара, зазор 10%, запись в профили 1–4).
  Ввод не перезаписывается во время набора: `input` только двигает кольца (значения прогоняются через
  `clampZonePair`), нормализация полей — на `change`, как `normalizeDeadzone` в редакторе профиля.
  `<output>` с `%` убраны, пустое поле даёт fallback (`inputNumber()` в `live.js`). Блок `.zone-bar`
  перенесён из шапки карточки под схемы LS/RS внутрь `[data-cal-group="sticks"]`; `.zone-bar` —
  `align-items: flex-end`, `margin-top: 12px`, кнопка прижата вправо (`margin-left: auto`).
  Подсказка про WebHID — статическая строка `.zone-hint` (`data-i18n="live.zoneNeedsDevice"`) под
  полями, видна всегда; `#zone-status` (`flex: 1 1 100%`, `:empty` скрыт) остался только под
  результаты записи. Из `updateButtons()` убрано подставление/сброс `live.zoneNeedsDevice`.
- Кнопка `#zone-write` пишет пару в страницы 1–4 одним проходом: `writeStickZones(hid, page, ...)`
  шлёт по пять байт на стик (`0x228 dead_en=1, 0x229 inner, 0x22a outer, 0x22b antiBegin,
  0x22c antiEnd`; RS — `0x248…0x24c`), затем `readStickZones()` проверяет чтением назад.
  `dead_en` ставится намеренно: с нулём значения
  в профиле не действуют (вендор делает так же). Результат — в `#zone-status` и в лог; при открытой
  в редакторе странице 1–4 те же байты патчатся в `original`/`desired`, чтобы не терять чужие правки
  и не показывать фантомный дифф.
- Подписи слайдеров переиспользуют `field.center` / `field.edge` («внутренняя, %» / «внешняя, %»);
  ключ `live.tolerance` удалён. E2E `tools/test-editor.mjs` кликает кнопку на фейковом WebHID и
  проверяет, что ушли 8 кадров (`p1..p4` × `0x228`/`0x248`, payload `1, inner, outer`).
- **Обновлено 10.12: anti-пара в живой карточке.** К `#zone-inner`/`#zone-outer` добавлены
  `#zone-anti-begin` (0…90, по умолчанию 0) и `#zone-anti-end` (10…100, по умолчанию 100) —
  заводская пара anti. Обе пары держат зазор 10%: `clampZoneValues()` в `protocol.js` поверх
  общего `clampPair()` (старый `clampZonePair()` остался обёрткой). Кольца рисует только пара
  inner/outer: геометрия anti на железе не проверена, поэтому второе кольцо сознательно не
  рисуется, значения просто хранятся и пишутся. `main.js` (`loadCurrent`/`patchZoneBytes`/
  `writeZonesToProfiles`) синхронизирует и сверяет все четыре значения. E2E `tools/test-editor.mjs`:
  8 кадров, payload `1, inner, outer, antiBegin, antiEnd`, `len = 5`.

## Стоковая прошивка: конвейер патча (30.11)

- Клон апстрима и SDK: `~/Projects/own/c2-open-firmware` (тег `v0.3.1`) и
  `~/Projects/own/fw-AC63_BT_SDK` (коммит `fdc018de8162…`). Тулчейн JieLi 20260730.1 —
  `c2-open-firmware/fw-re/jl-toolchain`, дизасм pi32v2 работает (`mkelf.py` + `objdump -d
  --triple=pi32v2`, база приложения `0x1E00120`).
- Стоковый образ пада дважды прочитан и совпал: `c2-open-firmware/backups/stock-flash-20261130.bin`
  (sha256 `9d0ca7a1…`), проходит `mkufw.py verify`; полный чип 1 МБ (`94bbe4cb…`) и страницы
  профилей в том же `backups/`.
- `mkufw.py build STOCK_FLASH CUSTOM_APP OUT [--resize]` собирает образ с патченным `app.bin`
  (пересчёт CRC, повторное SFC-шифрование chipkey `0xFFFF`); `roundtrip` даёт байт-в-байт исходник.
  Флешер `fw-re/jlflash.sh` (рут только на `/dev/sg`) сам проверяет имя устройства, пишет,
  читает назад и верифицирует.
- Подробная методика и результаты — `docs/stock-firmware-patching.md`.
- Открытая прошивка 0.3.1: на Linux работает (Steam `2e8a:10c6`, Switch `057e:2009`), раскладка
  в NS позиционная ВСЕГДА (низ → Nintendo B), проверено по USB через hid-nintendo и по BT через
  SDL 3.4. По BT `hid-nintendo` не завершает инициализацию (`joycon_enforce_subcmd_rate_strict:
  exceeded max attempts`) — evdev-узла нет, SDL/Steam работают.
- Консоль Switch 1 открытую прошивку НЕ принимает: в Change Grip/Order не появляется ни по BT,
  ни проводом (с включённым `Pro Controller Wired Communication` тоже).
- EIR стока в NS-pairing — 240 нулевых байт; имя BlueZ получает LMP-запросом. Гипотеза «консоль
  фильтрует по EIR/ManufacturerData (0x0553)» снята. У открытой прошивки BlueZ видел мусорную
  ManufacturerData `0x7262`, но это, судя по всему, BLE-реклама, а не EIR.
- BlueZ на этом хосте периодически даёт `Paired: yes`, `Bonded: no` и `hidp_add_connection:
  Rejected connection from !bonded device`; повторный pairing в режиме мигания помогает не всегда.
- Стоковые комбинации: View+Menu 2 с — режим (LED зелёный/синий/красный), Home+Capture 2–3 с —
  pairing; pairing живёт ~60 с и сам выключается. При кабеле pairing не включается.
- Итог сессии 30.11 (передача): цепочка кнопок стока прослежена до отчёта 0x30; сборщик —
  `0x1E3E9AA` (буфер 0xF964), поля берутся из `0xFF72..0xFF7A` (копия HID-отчёта `0xFCAC`,
  копирует `0x1E4DF58`), а тот собирается в `0x1E4D550` из слотов `0x10768+n*2`, которые пишет
  `0x1E4A89A` по таблице id→слот `0x1E4A8B0`. Единственный A/B-обмен в образе — декодер
  скан-кодов `0x1E4A2A8` (`code0→id1`, `code1→id0`); статической карты 16 ключей нет, профиль
  доступен только по указателю `ctx+0x84+n*4` (`FUN_01e13c52`). Дальше — ветка `case 0x400019`
  задачи `0x1E46B16` и читатели `0x107E8+code*5`. Всё в `docs/stock-firmware-patching.md`.
- **Вендорский протокол (30.11, проверено на паде):** запись `[0F 03 page offHi offLo len data…]` —
  `len` идёт ЧЕТВЁРТЫМ байтом, данные с пятого; `[.., off, 0, 1]` = `len=0`, пад молча игнорирует.
  Пад **пишет EEPROM сразу**: одиночный байт (`0x3e`, страница 1) сохранился, хотя конфиг покинут
  через ~0.1 с, а кабель выдернут в пределах ~1 с после кадра, без паузы (01.12, проверено
  переподключением).
  Прежняя «задержка ~3 с» не воспроизвелась — вероятно, та потеря была из-за `len`; ждать перед
  `exit` не нужно (большие многопакетные правки отдельно не мерили). Чтение `[0F 04 page offHi offLo len]`.
- **Контроль раскладки на железе (hid-nintendo, NS по USB):** `0x2d=1` → низ 304 (Nintendo B,
  позиции), `0x2d=0` → 305 (A, буквы). Вендорская нода плавает: искать hidraw среди `0003:00003537`
  с `85 0f` в `report_descriptor`.
- Патчи защёлок `0x1E39E32` и `0x1E44CE2` (запись `0xEBCD = 1`) на поведение NS **не влияют**;
  пад после тестов возвращён на чистый сток (`9d0ca7a1…`). Исправно работающий путь флага `0x2d`
  есть, но место его чтения при входе в NS не найдено.

### SInput vs DS4 (10.12, статический разбор V3.52)

- SInput в стоке **отсутствует**: нет дескриптора (префикс `05 01 09 05 a1 01 85 01 06 00 ff 09 20`
  и маркер `05 85 09 44` не встречаются) и нет `2E8A:10C6` (единственное `8a 2e`, файл `0x392DB`, —
  код). BT-«steam» стока = `HORIPAD STEAM`, в таблицу `SDL_IsJoystickSInputController` не входит.
- DS4-данные в `app.bin`: device descriptor `0x1E5AC8C` (файл `0x5AB6C`), report descriptor
  `0x1E583F1` (файл `0x582D1`, 467 B), config-голова `0x1E58675` (файл `0x58555`, 9 B,
  `wTotalLength=0xE1`, 4 интерфейса), «Wireless Controller» UTF‑16 `0x1E5B1A4`.
- Device-дескрипторы режимов: `0x1E5AC32` (3537:1052), `0x1E5AC56…` (2563:4577/2576/0576),
  `0x1E5AC8C` (054C:09CC), `0x1E5AC9E` (3537:0157), `0x1E5ACB0` (5437), `0x1E5ACC2` (0163),
  `0x1E5ACD4` (0178), `0x1E5ACE6` (01AB), `0x1E5ACF8` (20D6:A711), `0x1E5AD0A` (057E:2009),
  `0x1E5AD1C` (0141), `0x1E5AD40` (1053), `0x1E5AD64` (015A). Абсолютных xref на них нет
  (кроме строки `[Info]: [USB]%s` по `0x1E5AC44` — это НЕ descriptor).
- `0x1E358DC` — `uac_mic_stream_open`, не identity. BT-identity — `FUN_01E3DB42` по `0xA420`.
- Пещеры: `0x1E72020` (58 B, ABXY), нулевые прогоны `0x1E71DB8` (1032 B), `0x1E7254B` (933 B),
  `0x1E71A35` (893 B). `--resize` растит `app.bin` до служебных областей.
- План и оценка: `docs/sinput-mode-plan.md`. Вывод: новый режим, не байт-патч; неизвестны
  выбор USB-дескриптора, sender DS4-отчёта, диспетчер host-OUT.

### SInput/DS4: таблицы дескрипторов и режимы (10.12, Ghidra)

- Ghidra-проект: образ `app.bin` (V3.52) импортирован как `pi32v2:LE:32:default`,
  база `0x1E00120`, модуль `quarkslab/ghidra-jieli` PR #1. Готовый проект —
  `/tmp/opencode/ghidra-proj/c2` (не переживёт перезагрузку).
- USB-режим — байт `0xEBA3` (0..15, `>15` = без HID). `FUN_01E42888`
  («usb change mode»): ps4→0, xinput→2, switch_ps3→6, dinput→10, android→11,
  switch_enc→12, `0x54` = без HID. `FUN_01E3BD18`: проводной PS4 (`0xEBE9`
  0/1) → `0xEBA3 = 0`, т.е. **DS4 = индекс 0**.
- Таблицы на индекс 0..7 (второй набор +0x20 — другой канал):
  интерфейс `0x1E59CA0`, report-дескриптор `0x1E59CE0`, длина `0x1E59D20`,
  config-голова `0x1E59D60`. `FUN_01E345DA` (`usb_get_config_desc`) берёт
  голову `PTR_DAT_01E59D60[idx]` при `idx<0x10` и `(0xDFEF>>idx)&1`, длину и
  `bNumInterfaces` считает по колбэкам. HID-интерфейс — `0x1E33D44`.
- `FUN_01E33FB0`: эндпоинты по `0xEBA3`: 3=Switch, 2=XInput, иначе HID;
  IN `0x82`, OUT `0x02`, maxp `0x40` (48-байтовые SInput-команды пройдут).
- DS4-энкодер — район `0x1E47A00..0x1E48C00`: пишет `0xA1`
  (`(&DAT_000013DA)[state] = 0xa1`), кнопки из `state+0x13D2..0x13D9`,
  стики/курки/IMU. Точка отправки — см. ниже (раздел обновлён).
- План обновлён: `docs/sinput-mode-plan.md` (§2.5, §2.6, §4–§5).
- Точка отправки USB-отчёта: `usb_g_ep_write` стока = `0x1E356FE` (сверено с
  SDK `cpu.a:usb.c.o` через `sdklib.sh` + reloc), алиас `usb_g_intr_write` =
  `0x1E469FE`. Диспетчер `0x1E4E1B6` делает `tbh` по `0xEBA3`; кейсы 0/1 (DS4)
  копируют 64 B из RAM `0xE1A4` в DMA `[0xEBA0+680]` (`0xEE48`) и зовут
  `usb_g_intr_write(0, 2, buf, 64)`. То есть USB-отчёт DS4 = 64 B, размер
  совпадает с SInput — можно конвертировать в DMA-буфере перед отправкой.
  Второй путь — `0x1E4F3FE` (ep 4, 64 B); BT отдельно.
- Сборщик USB-отчёта DS4 — `FUN_01E4D550`, буфер `0xFCAC` (64 B): `[0]=1`,
  `[1..4]` sticks (`0x10791.. -0x80`; Y = `(raw>>8)^0x7f`), `[5]` hat+лиц. кнопки,
  `[6]` биты+L3/R3, `[7]` `(EBBE<<2)|0/1`, `[8]` LT, `[9]` RT, `[10..11]` таймстамп.
  IMU в 12..23 не пишет; для SInput брать из `0xEDF0`.
- Диспетчер отправки `0x1E4EC3A`: `tbh` по `0xEBA3` (таблица `0x1E4EC5E`,
  target = base + 2*entry); кейс 0 (`0x1E4EC7C`) копирует 64 B `0xFCAC`→DMA
  `0xEE48` и зовёт `usb_g_intr_write`.
- Host-OUT: диспетчер `0x1E3363E` (таблица `0x1E3366A`); кейс 0 → `0x1E3368A`
  → `FUN_01E3288E`: id 5, bit0 румбл (`buf[4]/[5]`→`base+95/96`), bit1 RGB
  (`buf[6..8]`→`base+166`), затем магия `05 0C 41 50 50`.
- Длина report-дескриптора по режиму — таблица `0x1E59D20` (функция `0x1E33ADA`);
  подтверждает descriptor-таблицы из §2.5.
- **USB-скелет SInput собран (10.12)**: `tools/build-sinput-skeleton.sh` →
  `c2fw/backups/stock-sinput-skel.flash.bin` (sha `c8cb3602…`, `mkufw verify` OK).
  Патчи V3.52: device descriptor `0x1E5AC8C` → `2E8A:10C6`; report-desc pointer
  `0x1E59CE0[0]` → `0x1E71A38` (158 B), длина `0x1E59D20[0]` = 158; builder case 0
  `0x1E4EC7C` → `call stub` (стоковый `goto` на копию в `0xE1A4` не тронут);
  host-OUT case 0 `0x1E3368A` → `call out`, `0x1E3368E` → `goto return`.
  Код: `0x1E71AD8` stub, `0x1E71AE0` конвертер, `0x1E7205C` OUT-обработчик.
  Скелет: state 0x01 (кнопки/лепестки; стики 0, IMU 0) + features 0x02 на `03 02`
  + румбл `03 01`. На паде не проверялся.

### SInput USB: рабочий скелет (10.12)

- Образ `c2fw/backups/stock-bt-ns-v2-sinput.flash.bin` (sha `d78156d0…`,
  app `7eab62d7…`) **работает на паде**: `2e8a:10c6`, report descriptor 158 B,
  стабильно без Steam; стики и курки проверены захватом hidraw (int16,
  ±32767 / −32768…32767), кнопки — следующим тестом.
- Две причины прошлых лупов: (1) stub делал вложенный `call` без сохранения
  `rets` — `rts` уходил в цикл, watchdog сбрасывал пад через ~4 с;
  (2) оси/курки в скелете были намеренно нулевые. Фиксы: `[--sp] = rets` /
  `{rets} = [sp++]` в stub; маппинг `(byte-128)*257` для стиков и
  `byte*257-32768` для курков.
- Диагностика по слоям: descriptor-only (без кода) стабилен; conv (stub+
  конвертер) с fix стабилен; полный образ стабилен. Это позволило отделить
  дескрипторы от кода.
- udev: в `packaging/70-gamesir.rules` добавлено правило для
  `2e8a:10c6` (SInput); после установки `/dev/hidraw5` получает ACL
  `user:alex:rw-`.
- Ещё не сделано: IMU (нулевой; features его рекламирует), батарея (80 %),
  BT-идентичность/SDP, run/BT. Откат: `stock-bt-ns-v2.flash.bin` или
  `full-20261210.bin`.
- **SInput USB, финальное состояние 10.12:** после `d78156d0…` (оси) найден
  int16-wrap: `(byte-128)*257` при полном влево даёт `-128*257=-32896`, что
  заворачивается в `+32640` и читается как «вправо»; при малых отклонениях
  не видно. Фикс — масштаб `*256`. Текущий образ
  `stock-bt-ns-v2-sinput.flash.bin` sha `801a5925…` (app `adf55a33…`):
  записан и верифицирован, в игре не проверялся (пользователь остановился).
  Проверенный до фикса `d78156d0…`: стики/курки работают, правое ок.
- **Восстановление после ресет-лупа:** пад на батарее, поэтому «выдернуть
  кабель» не выключает; вход в `4c4a:2342` получился через штатное комбо
  (Home + Menu при включении). Откат — `stock-bt-ns-v2.flash.bin`
  (`2a168f52…`) или полный `full-20261210.bin` (sha `4bc0b21e…`).
- udev: `packaging/70-gamesir.rules` теперь содержит строку для
  `2e8a:10c6`; после `setup-udev.sh` hidraw5 получает ACL `user:alex:rw-`.

### Live-card deadzones / SInput paddles (10.12)

- Live-card пишет 5 байт на стик: `dead_en, inner, outer, antiBegin, antiEnd`
  (`0x228…0x22C`, `0x248…0x24C`), одним пакетом; `readStickZones` читает
  `frame[5..9]`. Подписи: `внутренняя`, `внешняя`, `анти: начало`,
  `анти: конец` (без `, %`), кнопка `Записать`, inputs `80px`, gap `8px`.
  `field.center/edge` общие с редактором профиля; SVG-кольца anti нет.
- SInput-лепестки: первый бит (byte4 bit6) идёт в токен `paddle2`, второй
  (bit7) в `paddle1`. Токены наследуют SDL2-нумерацию, поэтому 0x40 и есть
  левый лепесток (LEFT_PADDLE1); наши биты: left→0x40, right→0x80.
- Features-reply проверен: `02 02 01 00 FF 02 03 20 B8 0B 04 00 00 08 FF CF 0F 00`.
- SInput-лепестки, окончательно (10.12): физический захват left→b4.6,
  right→b4.7. SDL mapping `paddle2:b8,paddle1:b9`, но токены mapping-строки
  хранят нумерацию SDL2: `paddle1`=`RIGHT_PADDLE1`, `paddle2`=`LEFT_PADDLE1`
  (`SDL_oldnames.h`). Значит естественные биты (left→`0x40`, right→`0x80`)
  дают left=LEFT_PADDLE1, right=RIGHT_PADDLE1 — проверено программой на
  SDL3 (`SDL_GetGamepadButton`). Swap битов делал инверсию и откачен.
  Образ `stock-bt-ns-v2-sinput.flash.bin` sha `801a5925…`, app `adf55a33…`.

### BT SInput: что важно до патча (10.12, по докам)

- `0x12A60` — рабочая копия активного профиля (`FUN_01e397b6`: 0x2A8 профиля,
  ремапы → 0x12AA0, курки → 0x12C4E, макросы → 0x12B10), а не «BT-контекст»:
  в дизасме 41 ссылка из разных подсистем. Не использовать как якорь BT.
- По BT сток шлёт **другие отчёты**: DS4 — `0x11`, 78 Б (`C0 00` + 32 общих +
  тач + CRC-32), Switch — `0x30`, 48 Б, Xbox — свой энкодер. USB-сборщик
  `FUN_01E4D550` (`0xFCAC`) и наши хуки к BT не относятся.
- Отправка BT — прямой ACL через трамплин `FUN_01e032a0` (см. стоковый
  сборщик 0x30 `FUN_01e3e9aa`), а не `usb_g_intr_write`.
- SDL 3.4 бросает SInput без ответа `02 02` за ~100 мс; в открытой прошивке
  ответ шлётся и без запроса (5 тиков первые 10 с, затем каждые 40 мс,
  `c2-open-firmware/docs/sinput.md` §2.7).
- BlueZ кэширует SDP и дескриптор: после смены identity — `bluetoothctl remove`
  и спаривание заново.
- Эталон BT-энкодера: `c2-open-firmware/firmware/src/core/gp_sinput_desc.c`
  + `gp_bt.c` (ACL напрямую, буфер `2+77`, один пакет за тик).

### BT SInput: эксперимент 10.12 (identity-only, режим 4)

- Образ `stock-bt-ns-v2-sinput-btid.flash.bin` sha `584a6bfc…`: SDP-записи NS
  (mode 4) переписаны на SInput: имя `Cyclone 2 SInput`, VID/PID `2E8A:10C6`,
  дескриптор 158 B + 12 B `a4 b4` в 170-байтовом слоте; PnP-запись тоже.
  Скрипт — `tools/sinput/patch-bt-identity.py` (data-only, `mkufw verify` OK).
- Идентичность работает: BlueZ `Modalias: usb:v2E8Ap10C6d0100`, SDP отдаёт
  дескриптор 170 B, ядро создало `BLUETOOTH HID v1.00 Gamepad` + js0/event24.
- **Отчёты остаются стоковыми.** `btmon` (root) показывает поток
  `a1 3f 00 00 0f 00 80 00 80 00 83 00 80` каждые ~4 мс: HIDP `0xA1`,
  report id `0x3F`, 11 байт (NS plain HID). В SInput-дескрипторе `0x3F` нет,
  поэтому hidraw/hid-generic молчит, а SDL падает на generic-маппинг.
- Вывод: BT-энкодер у стока отдельный, USB-конвертер (`0xFCAC`→`0xE1A4`)
  на BT не влияет. Нужен конвертер в BT-пути.
- BT-обёртка: `0x1E3EC52(src, len)` пишет HIDP-заголовок в `0x12A60+680`,
  добивает mode-хвост по `0xA420` и уходит на трамплин `0x1E032A0`
  (callers 0x1E403F0…0x1E40CD6, длины 12/13/35/38/198…). CRC-32 (zlib-таблица
  `0x1E59860`) добавляет `0x1E3ED1E` (буфер `0x12A60+682`). Host-OUT по BT
  разбирает `0x1E3ED72` (ждёт `11 C0 00`, режим 5).

### BT SInput: DS4-identity эксперимент (10.12, вечер)

- Образ `stock-bt-ns-v2-sinput-btid-ds4.flash.bin` sha `b43a1109…` (app
  `7c7e19f1…`): SDP-записи DS4 (442/442/356) переписаны на SInput, имя
  `Cyclone 2 SInput BT`, PnP `2E8A:10C6`/bcd `0x0100`. Скрипт —
  `tools/sinput/patch-bt-identity.py --ds4`. `mkufw verify` OK.
- Прошит, спарен: BlueZ `Modalias: usb:v2E8Ap10C6d0100`. HIDP поднимается
  не всегда с первого connect — помогает `disconnect`+`connect`.
- **По эфиру в DS4-режиме (синий LED) идёт не `0x11`, а**
  `a1 01 80 80 82 80 0f 00 00 00 00` — report id `0x01`, 9 байт, ~100 Гц.
  То есть без запросов hid-playstation (GET_REPORT 0x12/калибровка/0xA3)
  сток уходит в «simple HID» путь (`0x1E4DAD8`, буфер `0xFD4C` = `0xEBA0+4428`),
  а не в DS4 `0x11` (`0x1E43F3A`, буфер `0xFF6E`).
- Следствие: для SInput по BT нужен свой энкодер в активном пути; DS4-ветку
  `0x1E43F3A` в этом сценарии хост не «будит». Отчёт с разбором обоих путей —
  `/tmp/opencode/bt-ds4-encoder.md` (вне git).

### ОШИБКА 10.12: пещера в boot-RAM блоке закирпичила пад

- Хук BT-очереди + пещера на `0x1E7266C` — внутри boot-RAM блока
  `0x1E67430..0x1E73449`, который стартап копирует в RAM 0. Доки это прямо
  запрещают (`docs/firmware-study-roadmap.md` §5.1,
  `docs/stock-firmware-patching.md`). Байты стали инициализацией RAM, пад
  не доживает до USB: нет LED, нет `4c4a`, комбо и `0F 17 55 88` не работают.
- Свободное место под код брать ТОЛЬКО вне boot-RAM блока (например
  `0x1E71DB8..0x1E72020`, `0x1E71A35`, `0x1E7254B` — проверить, что адрес
  меньше `0x1E67430`).
- Выход из такого состояния по докам один: ROM USB key
  (`c2-open-firmware/tools/usbkey-mega2560`), затем `jlflash.sh write`.

### 10.12: разбор кирпича и BT — см. docs/incident-20261210-bt-hook.md

- Причина кирпича: пещера на `0x1E7266C` внутри boot-RAM блока
  (`0x1E67430..0x1E73449`) → мусор в инициализации RAM, пад падает до USB.
- Восстановление — только ROM USB key (`0x16EF`); порт под RP2040:
  `tools/recovery/usbkey_rp2040.py`; затем `jlflash.sh write` рабочего образа.
- Режимы (уточнено): Menu+X донгл, Menu+Y Switch, Menu+B DS4/SI,
  Menu+A Android; провод — `+/-`. Старые «Home + …» неверны.
- BT-факты и адреса энкодера — в документе инцидента; код больше не класть
  в boot-RAM блок.

### BT SInput, стадия 1 (собрано, НЕ прошито) 10.12

- `tools/sinput/bt-send.s` + `tools/sinput/patch-bt-encoder.py`:
  хук `0x1E036A0` → пещера `0x1E72B60`, **дописана через `mkufw --resize`**
  после конца app (`0x1E72B21` — конец boot-RAM копии, дальше в RAM не
  попадает). Это ответ на кирпич от 0x1E7266C.
- Пещера: если handler зовут с `(op=2, buf=0xFD4C, len=10)`, строит нейтральный
  SInput-кадр в RAM `0x12142` (`A1 01` + 61 нулевой байт, plug 4, battery 80)
  и отдаёт его штатному обработчику (`len=73`); иначе — штатный путь.
- Образ `stock-bt-ns-v2-sinput-btid-ds4-bt2.flash.bin` sha `a3c405bd…`,
  app `c3c79088…` (469644 B, `--resize`), `mkufw verify OK`. НЕ прошит.
- Проверять после восстановления пада: на воздухе должен появиться отчёт
  `01` длиной 64 B; если нет — фильтр по `0xFD4C/10` не совпал, смотреть
  фактического отправителя.
- Схема ROM-ключа (RP2040): `tools/recovery/README.md` — линии сквозные,
  220 Ω в ответвлениях на GP26/GP27, подтяжки 1 кΩ на GP0/GP1 (обязательны:
  у чипа и ПК по 15 кΩ вниз), D+ = clock, D− = data, ACK 1–2 мс.
  Не применимо к T3XS (Cortex-M + BS21).

### RP2040-Zero recovery: независимая реализация (11.12)

- Плата пользователя — **Waveshare RP2040-Zero** (именно RP2040, не RP2350/Pico 2; E9 не относится).
  Новая независимая реализация лежит в `tools/recovery-zero/`; старый `tools/recovery/`
  прежнего агента не используется. Схема: GP0/GP1 через 220 Ω на D+/D−, GP2/GP3 через 1 кΩ
  как независимые отключаемые подтяжки, GP4 остаётся свободным (кнопки у пользователя нет,
  restart — переподключением Zero), VBUS не подключён.
- Прошивка C/PIO: open-drain, `0x16EF`, D+ = clock, ACK только после high-evidence и low 0.5–5 мс,
  затем SOF 4 мкс/1 мс и Hi-Z. Геймпад подключается к ПК обычным кабелем только после `DONE`.
  Команд чтения/записи flash в прошивке нет. Связка RP2040 + BR23 на железе пока не проверена.
- Собранный UF2: `tools/recovery-zero/build/recovery_zero.uf2`,
  sha256 `62fe013fc6874dc5d5d686b55558eaab91061a1a5b4052bb327d8520ded258ba` (официальный SDK).
  Диагностика: `build/recovery_zero_diag.uf2`, sha256 `41bd4e7c44f26fbea320d785543bbc236f2eb70d0cecc9c8fb34d4a2c7739236`.
  Оба записаны на Zero и определяются как `2e8a:000a`; диагностика выводит `ZERO ALIVE`.
- Пересборка: `bash tools/recovery-zero/build.sh`. Docker-образ сам клонирует официальный
  pico-sdk 2.1.1 (`bddd20f928ce76142793bef434d4f75f4af6e433`) с submodules. **Не использовать
  локальный SDK `../ps3/BadWDSD/BadWDSD/pico_sdk`:** в нём `src/rp2_common/tinyusb/CMakeLists.txt`
  заменён на `if (0)`, поэтому TinyUSB не линкуется и плата не поднимает USB вообще.
- Сборочные требования: `build-essential`, `python3`, `git`, `ca-certificates`, ARM GCC/newlib;
  `-G "Unix Makefiles"` — у picotool Ninja-генератор падает с RPATH-ошибкой.
- Host-проверки: 9 тестов OK, `ruff`/`basedpyright` чисто. Для серийного лога нужен
  `stty -F /dev/ttyACM0 115200 raw -echo`; 1200-bps touch на этой прошивке уводит не в
  приложение, а в ROM BOOT, поэтому для обычного перезапуска безопаснее переподключение.

### Пад оживлён (11.12, вечер)

- Из бутлоадера `4c4a:2342` записан `stock-bt-ns-v2.flash.bin` (`2a168f52…`):
  `WRITE VERIFIED -> resetting`, пад поднялся как `3537:1053` (XInput, провод).
  `pkexec` сбрасывает cwd — jlflash.sh и образ передавать абсолютными путями.
- `tools/c2.py` по умолчанию открывает `/dev/hidraw6`; после ре-энумерации номер
  другой. Искать ноду по дескриптору (`0F 00 FF`/OUT `0x0F`) и запускать
  `HIDRAW=/dev/hidrawN python3 tools/c2.py ...`. Чтение страницы 1 прошло.

### bt2 прошит (11.12, ночь): не кирпичит, SInput по BT не работает

- `stock-bt-ns-v2-sinput-btid-ds4-bt2.flash.bin` (`a3c405bd…`) записан
  (`WRITE VERIFIED`), пад живёт: USB XInput `3537:1053`, после Menu+B
  спаривается по BT как `2E8A:10C6`, `Modalias usb:v2E8Ap10C6d0100`.
- На воздухе не наш кадр: `a1 01` + 9 байт (`80 80 81 80 0f 00 00 00 00`),
  ~200-300 Гц. Хост парсит стоковый отчёт по SInput-дескриптору → «случайные
  нажатия». Это симптом фильтра, а не нового кода.
- Причина: в `tools/sinput/bt-send.s` константа буфера `0xFD4C` неверна.
  Сборщик короткого отчёта `0x1E4DAD8` берёт `r0 = r5 + 4428`, `r5 = 0xEBA0`,
  т.е. **`0xFCEC`** (64748); `0xFD4C` = 64844. Ошибка перевода dec→hex.
- Хуже: до обработчика `0x1E036A0` доходит не `0xFCEC`, а общий буфер
  `0x12D28` (`0x12A60 + 680`): trampoline `0x1E032A0` зовёт
  `handler(2, buf, len)`, где `buf`/`len` — аргументы обёртки `0x1E3EC52`
  (она пишет HIDP-заголовок в `0x12D28` и считает длину вызовом перед
  трамплином). Точное значение `len` статически не снято.
- Вывод: фильтр в bt2 не мог совпасть. Следующий шаг — хук не по паре
  (buf,len) на общей очереди, а по конкретному месту сборки короткого
  отчёта, либо снять реальные аргументы диагностическим образом.

### bt3/bt4: фильтр мимо, эхо ломает pairing (11.12, ночь)

- bt3 (`fff47ab0…`, фильтр `(2, 0x12D28, 9)`, payload 63) прошит: на воздухе
  по-прежнему сток `a1 01` + 9 байт. Значит пара не та: либо op=4
  (вторая ветка обработчика), либо другой buf/len.
- bt4-echo (`08e128be…`) — проба, подменяющая *любой* кадр с `len <= 32`
  на `buf_lo, buf_hi, buf>>16, len, op`. Результат: пад перестал париться
  и с ПК, и с телефона. Вывод: точка `0x1E036A0` несёт и служебные кадры
  BT-стека; широкий перехват ломает pairing. Эхом тут аргументы не снять.
- Откат на `801a5925…` прошёл (`WRITE VERIFIED`), USB XInput `3537:1053`
  снова живой.
- Проверка образов: `mkufw verify OK` у bt3 и bt4; в bt4 от базы
  `btid-ds4` отличаются только 4 байта хука и пещера `0x1E72B60..0x1E72B97`.
- Правило: фильтр по `(buf,len)` на общей очереди не гадать — либо
  инструментировать узкую точку (сборщик конкретного отчёта), либо снимать
  аргументы без подмены (запись в EEPROM/флеш, чтение после сброса).

### bt6/bt7: лимит буфера 64 и L2CAP overflow (12.12)

- Из `../c2-open-firmware` (`gp_bt.c`): буфер interrupt-канала BT-библиотеки
  по умолчанию 64 Б; `hid_diy_data_try_send` отбрасывает всё длиннее.
  Отчёт SInput = `[A1][ID][63]` = 65 Б, т.е. молча теряется. Они поднимают
  размер через `hid_diy_set_sendbuf_size(2+77)` до подключения хоста.
- В стоке `hid_diy_set_sendbuf_size` есть в `btstack.a` (strings), но
  `sdkmatch` по `sdk.elf` не дал ни одного HID-имени в стоке — адрес так не
  найден.
- Идентичность: хост в режиме DS4 читает PnP-запись по `0x1E61B2E`
  (LE `054c 05c4 0100`), а не ту, что правит `--ds4` (`0x1E61000`).
  bt6/bt7 правят `0x1E61B2E` → `8a 2e c6 10 00 01`; BlueZ тогда отдаёт
  `Modalias 2E8A:10C6`.
- bt7: payload 62 (полный кадр ровно 64) + PnP `2E8A`. Прошит.
  Спарился, BlueZ `Connected: yes`, но **hid-устройство не создаётся**,
  а в dmesg поток `Bluetooth: Dropping L2CAP data: receive buffer overflow`.
  То есть пад шлёт данные, но HIDP не поднимается: похоже, наши кадры идут
  до/вне установленного interrupt-канала и забивают приёмный буфер.
- Вывод: следующий фильтр должен учитывать не только `len`, но и состояние
  HIDP-канала (отправлять только после подключения interrupt-канала),
  иначе хост не завершает инициализацию.

### Контроль: c2-open 0.3.1, SInput по BT работает (12.12)

- Прошит `../c2-open-firmware/firmware/images/C2_pad.flash.bin`
  (0.3.1, sha `750b12f8…`). Ядро: `0005:2E8A:10C6` «Cyclone 2 SI»,
  дескриптор 158 Б, `hidraw4`; отчёты 64 Б `01 04 61 00 …` (id 1, plug 4,
  батарея 97 %) — идут непрерывно. То есть железо и хост способны.
- Комбинации c2-open: `Home+A` Steam/SInput, `Home+X` Xbox, `Home+B` DS4,
  `Home+Y` Switch, `Home+Capture` 3 с pairing, `Home+M` линк BT↔ресивер,
  `Home` 5 с выключение. Кабель без тапа `Home+Capture` даёт только debug
  log `3537:01ab`.
- Вывод: блокер — наш стоковый патч (буфер BT-библиотеки 64 Б; они
  поднимают его `hid_diy_set_sendbuf_size(2+77)` до подключения).
- Пад остаётся на c2-open; откат: `stock-bt-ns-v2.flash.bin` (`2a168f52…`).

### bt9: SInput-кадр по BT ушёл (12.12)

- Формат long-буфера `0x12142` разобран: `[0..1]` служебное, `[2..3]`
  L2CAP-длина целиком (`4 + payload`; DS4 = 0x53 = 4+79), `[4]` длина
  HIDP-payload (79), `[5]` 0, `[6..7]` счётчик, `[8..]` payload (`a1 11 …`).
  Затирание заголовка = кадр молча выбрасывается (провал bt7/bt8).
- Хук `0x1E43FCC` (последний `call 0x1E032A0` в DS4-BT энкодере `0x1E43F3A`)
  + пещера `0x1E72B60`: ставит `[2..3] = 69`, `[4] = 65`, в `[8]` пишет
  `A1 01 04 50` и нули до 65 байт, зовёт трамплин с `len = frame[2]+4`.
- Результат на железе: **877 кадров `a1 01 04 50 …`, len 65** на воздухе.
  Хост при этом ещё видит стоковую DS4-идентичность (`Modalias 054C:05C4`).
- Образ `stock-bt-ns-v2-bt9-ds4.flash.bin`. Откат: `stock-bt-ns-v2.flash.bin`.

### bt10: SDP сломан, откат (12.12)

- bt10 (`cf0c95a0…`) = btid-ds4 + хук DS4-отправки + PnP `0x1E61B2E`.
  Хост: `Paired/Connected: yes`, `Modalias 2E8A:10C6`, но HIDP не поднимается
  (`hidp`-устройства нет), в dmesg `Dropping L2CAP data: receive buffer
  overflow`, в journal `error updating services: I/O error`.
- Причина: SDP HID-дескриптор вписан как 158 байт SInput + `a4 b4` до старой
  длины 442, а поля длины записи не пересчитаны. Хост читает 442 байта с
  мусором после `End Collection` и отвергает сервис.
- Пад откачен на `801a5925…` (`WRITE VERIFIED`), USB `3537:1053` живой,
  bond снят.
- Урок: identity-патч обязан пересчитывать SDP-длины, а не добивать слот.
  Проверять дескриптор парсером до прошивки.

### Правило: адрес пада — только из свежего скана (12.12)

BlueZ создаёт объект устройства лишь после `scan on`: без скана `info <MAC>`
пуст, и `pair`/`connect` падают (`Host is down`, `br-connection-*`).
Адрес меняется при смене прошивки (c2-open отдавался под другим BD_ADDR),
поэтому всегда: скан → адрес из `bluetoothctl devices` по имени/классу →
проверка непустого `info` → pair/connect → btmon. Не хардкодить MAC.

### 12.12: передача контекста BT-SInput

- Полный handoff: `docs/handoff-20261212-bt-sinput.md` — что сделано, все
  адреса/образы/sha, чего нельзя делать, следующие шаги.
- Кратко: рабочий хук только на месте вызова (`0x1E43FCC` для DS4-пути,
  `0x1E3FFEC` для короткого), обработчик `0x1E036A0` в стоке не установлен.
- Сейчас на паде: `stock-bt-ns-v2-bt14-short.flash.bin` (`9214cfb5…`),
  на железе не проверен. Откат: `stock-bt-ns-v2-sinput.flash.bin` (`801a5925…`).

### 12.12 (поздно): SDP wire-формат и статус bt15/bt16

- Ответ SDP от пада **стандартный**: params = `[u16 AttrListByteCount][attributeLists][contState]`
  (BlueZ `sdp_process` читает count и пропускает 2 байта). «Префикс» `03 15` — это и есть
  ByteCount (789), не баг. bt16 (со сдвигом шаблона, убирающим count) **не шить** — он бы
  сломал BlueZ. bt15 (`d270aedc…`): SDP парсится BlueZ'ом чисто (проверено libbluetooth на
  снятых wire-байтах), оба рекорда валидны.
- Эталон c2-open 0.3.1 по BT снят (`/tmp/opencode/c2sdp-cid64-07.bin`, 295 Б): один HID-рекорд
  397 Б, PnP 79 Б; `0x0206` = `36 00 a5 | 36 00 a2 | 08 22 | 25 9e` + дескриптор 158 Б — длины
  пересчитаны, паддинга нет. Kernel создаёт `0005:2E8A:10C6`.
- bt15 на паде: pair проходит, SDP-ответ уходит, но `ServicesResolved` не поднимается, hidp нет;
  журнал: `control_connect_cb: Permission denied (13)` (после прошивки), раньше `error updating
  services: EIO`. Пад сам рвёт линк через ~15 с (host-initiated Disconnect от policy BlueZ).
  Не подтверждено, что хост вообще открывает PSM 0x11 — нужен btmon-захват bt15-коннекта.

### 12.12 ночь: bt17 и что известно к этому моменту

- bt17 (`f9aa82f3…`, `stock-bt-ns-v2-bt17-sdplite.flash.bin`) — SDP-рекорд DS4 пересобран
  как у c2-open (дескриптор ровно 158 Б, длины 165/162/158, рекорд 416 Б, PnP `2e8a/10c6`),
  всё data-only внутри блока 0x1E63F45..0x1E6425D, размеры PDU/ByteCount не менялись
  (ByteCount обязан остаться 789: `sdp_process` проверяет `n-5 == 2+ByteCount+cstate+1`).
  Проверено: пад реально отдаёт пересобранный рекорд (`bt17sdp-cid64-07.bin`).
- Симптом не изменился: pair проходит, SDP-ответ уходит, `ServicesResolved false`, hidp нет,
  кэш-файл пада содержит только `[General] Name`, без `[ServiceRecords]`; каталог устройства
  в /var/lib/bluetooth не создаётся → после disconnect BlueZ удаляет устройство (temporary).
- Вывод: `update_bredr_services` получает пустой recs → тихий путь в `search_completed_cb`
  (`sdp_extract_seqtype` fail → cb(NULL, err=0), без ошибок в журнал). Причина не установлена;
  нужен debug-прогон bluetoothd (-d) на одном коннекте bt17.
- bt16 не шить (сдвиг шаблона ломает формат). bt15 (`d270aedc…`) — корректный, но тоже не работает.

### 12.12 ночь (2): debug-прогон bluetoothd — главное

- bt17 подтверждён по проводку: пад отдаёт пересобранный SDP-рекорд (список 413 Б,
  дескриптор ровно 158 Б), PnP при этом всё ещё `054c/05c4` — патч PnP для bt17
  забыт (база была bt14, а не bt15). В следующий образ вернуть PnP-правку.
- Полный `pair` (30 с, без отмены) сохраняет сервисы: `info` = Services 1124;1200,
  DeviceID 2E8A:10C6, input-hid регистрируется. Прошивка тут корректна.
- СТОКОВЫЙ СТЕК ПАДА ОТВЕЧАЕТ **No Bonding** (`New Link Key ... Store hint: No`,
  auth req "No Bonding"): ключ линка не хранится, `Paired` живёт только пока ACL,
  после разрыва BlueZ удаляет устройство. Поэтому вся прежняя хаотичность.
- Хронология сбоев: pair OK → пад сам рвёт ACL через ~5-8 с (HIDP не открыт) →
  `connect` → "Resolving services" → SDP-сокет умирает вместе с ACL →
  `search_cb: error updating services: Host is down (112)` → hidp не открывается.
- Ручная проба PSM 0x11 (SEC_LOW): пад принимает L2CAP-коннект, но не отвечает
  на Configure Request; через ~24 с контроллер пада виснет (HCI timeout 0x08).
  У c2-open та же последовательность проходит мгновенно.
- Эталон сохранён: docs/dumps/sdp-ref-c2open-0.3.1-browse.bin (295 Б),
  sdp-ref-c2open-0.3.1-pnp.bin, btmon-ref-c2open-0.3.1.log.gz, btmon-bt15-session.log.gz.
- Образы: bt15 `d270aedc…` (корректный), bt17 `f9aa82f3…` (SDP-lite, на паде),
  bt16 НЕ шить. Откат: 801a5925… / 2a168f52….
- Следующие гипотезы: (а) PnP-правка в bt18; (б) сравнить поведение стока 2a168f52
  при том же BlueZ (правомерно: c2-open и сток ведут себя по-разному на одном хосте);
  (в) разбор пути "sdp large attribute send" в стоковом коде (0x1E3E214/0x1E3E332) —
  почему пад рвёт ACL после раздачи большого ответа.

### 13.12 ночь: бисекция — виноват хук, SDP не при чём

- 801a5925 (сток BT): pair+connect сразу, `0005:054C:05C4` ✅
- btid-ds4 (identity БЕЗ хука, `b43a1109…`): pair+connect сразу, **`0005:2E8A:10C6` создан** ✅ —
  SInput-дескриптор по BT работает, HIDP поднимается. SDP-патчи (442-слот с паддингом) валидны.
- bt14/bt15/bt17 (identity + хук 0x1E3FFEC) ❌ — хук до открытия interrupt-канала превращает
  короткие отчёты 200-300 Гц в 65-байтовые: флуд до HIDP, пад не отвечает на Configure,
  контроллер виснет (HCI timeout 0x08).
- "No Bonding"/`Paired: yes, Bonded: no` — известный шум хоста (30.11, stock-firmware-patching.md §5),
  лечится повторным pairing при мигающем паде; к нашим патчам отношения не имеет.
- План bt18: btid-ds4 + хук с гейтом по счётчику кадров (первые N кадров пропускаются нетронутыми,
  счётчик в RAM возле 0x12142; длинный энкодер в SI-режиме не активен). bt16/bt17 не шить.

### 13.12 ночь (3): bt18 собран и прошит, тест не завершён

- bt18 = btid-ds4 + хук 0x1E3FFEC с warm-up гейтом (первые 400 кадров — стоковые,
  счётчик 0x1213E/магия 0x1213F=0xA5; ASM `tools/sinput/bt-gate-short.s`).
  Образ `stock-bt-ns-v2-bt18-gate.flash.bin` (`a0f94c82…`), `mkufw verify` OK, прошит.
- Первый прогон: pair успешен, но пад успел сбросить ACL до connect (`Connected: no`),
  второй pair — `br-connection-create-socket`. Тест не завершён.
- Рабочая процедура (проверена на 801a5925 и btid-ds4): remove → скан → pair
  (timeout 30-40!) → connect немедленно (линк жив ~5-8 с после pair).
- Если bt18 повторит зависание bt14 — гейт по счётчику не спасает, нужен сигнал
  «HIDP открыт» (host-OUT 0x1E3ED72, ручное кодирование дальнего goto, см. bt-gate.s).

### 13.12 ночь (4): финал сессии — handoff 20261213

- Пад остался на bt12 (BT не работает, подозрение на scratch 0x1213E/0x1213F).
  Рабочая точка — btid-ds4 (`b43a1109…`), вернуть первой прошивкой.
- Полный handoff: `docs/handoff-20261213-bt-sinput.md` — бисекция (SDP не виноват,
  виноват хук 0x1E3FFEC), факты зависания, правильная BT-процедура теста,
  список образов и следующие шаги (RAM-пещера внутри boot-RAM блока / bt10).
- Ключевой запрет: не хукать короткий путь 0x1E3FFEC вообще; bt16 не шить.

### 12.12 (вечер): bt19–bt22 — что дало, чего нет в доках

- bt19 (`…-bt19-min`, минимальный passthrough XIP) — пад виден, pair проходит, линк
  падает так же, как bt14/15/17/18. Значит ломает не «контент кадра», а само
  исполнение пещеры на этом call-site.
- bt20a (`…-bt20a-caveonly`, пещера на `0x1E71DB8` БЕЗ хука) — пад грузится и
  энумерируется `3537:1053`. Место boot-safe; байты ничем не читаются, пока нет хука.
- bt20b (`…-bt20-ramcave`, хук `goto` на flash-адрес `0x1E71DB8`) — пад в pairing
  вообще не рекламируется (за 27 с сканирования). Отличие от bt18 — только байты
  хука и содержимое пещеры.
- bt21 (`…-bt21-callfix`): в пещере `goto tramp` заменён на `call tramp`
  (+`goto 0x1E3FFF0`). Линк живёт 10+ с (раньше рвался за 5–8 с), `Modalias 2E8A`,
  но HIDP не поднимается: `control_connect_cb: Connection refused (111)` на PSM 0x11.
- bt22 (`…-bt22-gatefix`): тот же `call`-фикс + гейт 400 кадров. Pair OK,
  `Connected: yes` 12+ с, SDP отдан, но пад **отказывает** в host-initiated PSM 0x11
  (`Connection refused (111)`), интерrupt-канал не открывается.
- Кодирование pi32v2 (проверено дизасмом): `goto r3` = 2 Б (`d3 00`), `rts` = 2 Б.
  Относительный `goto`/`call` из flash до RAM не достаёт (25-бит ±16.7 МБ,
  flash `0x1E3FFEC` → RAM `0xA988` ≈ −507 МБ). Обратный `call tramp` из RAM
  (≈ −454 тыс.) кодируется нормально.
- Замена в точке хука — только целыми инструкциями: `0x1E3FFEC` `call`(4) +
  `r0=892`(4) + `r0=b[r12+r0]`(4), resume = `0x1E3FFF8` (`if (r0==0) goto -602`).
- Состояние на конец сессии: на паде **bt22**; рабочая точка — `b43a1109…`
  (btid-ds4, HIDP поднимается, кадры стоковые).

### 12.12: установки для дальнейшей работы по BT-SInput (принято пользователем)

- **Bluetooth-стек хоста исправен**, «проблемы BlueZ» больше не считать причиной.
- **Железо пада способно на SI по BT:** c2-open 0.3.1 на этом же хосте даёт
  `0005:2E8A:10C6` и поток кадров 64 Б. Ограничение — в стоковом патче.
- Значит цель формулируется как «довести стоковый путь до состояния btid-ds4 +
  подмена кадра», а не «чинить хост/плату».

### 12.12: жёсткие запреты (сводка всех доков; нарушать нельзя)

1. Код и буферы — только вне boot-RAM блока. V3.52: `0x1E67430 + 0xB6F1` =
   `0x1E67430..0x1E72B20`; длину брать из копирующего цикла конкретного образа
   (у c2-open v3.56 — `0x1E67C78..0x1E73449`). Внутри блока — пад не доживает до
   USB; лечение только ROM USB key `0x16EF` (`tools/recovery-zero/`).
2. Не патчить `0x1E036A0` (в стоке не установлен) и не хукать трамплин `0x1E032A0`.
3. Не ставить XIP-пещеру на короткий путь `0x1E3FFEC`: bt14/15/17/18/19 виснут,
   bt22 получает отказ PSM 0x11. Исполнение пещеры оттуда из RAM не проверено
   (bt20b не рекламировался).
4. Не занулять заголовок long-буфера `0x12142` (`[0..1]`, `[2..3]` = `4+payload`,
   `[4]` = payload, `[5]` = 0, `[6..7]` = счётчик) — кадр молча выбрасывается.
5. Не писать scratch в `0x1213E/0x1213F` (bt12 рвёт линк сразу после pair).
6. Не «добивать» SDP-дескриптор до старой длины и не менять ByteCount без
   пересчёта PDU/списка (bt10); bt16 не шить никогда.
7. Не подменять кадры в общей очереди по широкому признаку (`len <= N`, `op==2`
   без длины) — ломается pairing (bt4-echo).
8. MAC пада — только из свежего скана (`scan on` → `bluetoothctl devices` →
   непустой `info` → `pair`); pair не короче 30 с, `connect` сразу после pair.
9. Перед каждой прошивкой: `mkufw.py verify` + проверка адресного плана скриптом
   (пещера выше границы блока), откат под рукой (`b43a1109…`, `801a5925…`,
   `2a168f52…`).
10. Открытая прошивка (`c2-open`) — только референс/контрольный эксперимент,
    не кандидат на постоянную прошивку.

### 12.12 (позже): bt23/bt24 — короткий путь ≠ состояние, поворот на длинный

- Статика: `0x1E3FFEC` (все bt14–bt22) — ветка диспетчера `0x1E3F828`, не отправка
  состояния. Живой 9-байтовый кадр собирается в `0x1E3F8F2` в буфер `0x12D28` (+9),
  len = `(buf[2]|buf[3]<<8)+4`.
- bt23 (`088a6ec4…`) = btid-ds4 + `call cave` вместо `call tramp` на `0x1E3F8F2`,
  пещера `0x1E72B60` (A1 01 04 50, 65 Б, len 69). Pair: `Failed to pair`,
  HCI `Connection Timeout (0x08)`. Вывод: эта ветка обслуживает и служебные
  ответы (SDP/HIDP), подмена в ней ломает pairing.
- ISA (проверено тулчейном): `rN = imm32` 6 Б, `goto rN` 2 Б, **`call rN` 2 Б**,
  `rts` 2 Б. Значит пещеру можно исполнять из RAM (обход XIP).
- bt24 (`…-bt24-long`, app `e5bef284…`) = btid-ds4 + правка `0x1E481AA`
  (`60ff0100fd04` → `402100000000`, форсирует вызов DS4-BT энкодера `0x1E43F3A`)
  + хук `0x1E43FCC` (`call tramp` → `call cave`, стек сбалансирован, `rts` в конце).
  Ожидание: `a1 01 04 50 …`, 65 Б, len 69. Не прошит.
- bt24 прошит: SDP ещё идёт, но хост ловит `Dropping L2CAP data: receive buffer
  overflow`, `error updating services: Connection timed out (110)`, PSM 0x11 не
  открылся (`Remote User Terminated 0x13`). Значит 65-байтовые кадры до HIDP рвут
  SDP; форс энкодера в этом виде негоден.
- bt25 (`…-bt25-gated`) = bt24 + гейт `b[0xEBFF] != 0` (эту ячейку пишет
  host-OUT обработчик на команду `0x03`). Результат: HIDP поднялся
  (`0005:2E8A:10C6.0034`), но кадров нет вообще — хост ничего не присылает, кроме
  HIDP-контроля, поэтому гейт не открылся; через несколько секунд ядро убрало
  hidraw (нет данных).
- bt26 (`…-bt26-trickle`) = bt24 + «тонкий» режим 1 кадр на 32 вызова энкодера.
  Кадров нет: под SInput-identity энкодер вызывается не каждый тик, 1/32 не
  попадает никогда.
- bt27 (`…-bt27-id1`) = btid-ds4 + хук `0x1E3F8F2`, но подмена только если
  `b[buf+9] == 1` (report id состояния), остальное — сток. Результат: pairing OK,
  SDP снова таймаут (110), connect `br-connection-create-socket`. Вывод: либо
  фильтр совпадает и на служебных кадрах, либо любая отправка 65 Б во время SDP
  ломает разбор; гейт «HIDP открыт» обязателен.
- **Открытый вопрос:** где сток хранит состояние «interrupt-канал HIDP открыт».
  Нужен признак без записи в RAM и без гейта по host-OUT (хост молчит).
- Итог сессии: пад возвращён на рабочий сток с DS4 и ABXY v2 — `stock-bt-ns-v2.flash.bin`
  (`2a168f52…`, verify OK, `WRITE VERIFIED`), энумерируется как `3537:1053` (XInput).
  Все bt23–bt27 остаются экспериментами (в `c2fw/backups/`), bond снят, btmon убит.

### Чеклист BT-итерации (правило пользователя, выполнять каждый раз)

1. Перед pairing — `bluetoothctl remove <MAC>` (снять bond).
2. Убедиться, к чему подключаемся: MAC/имя из **свежего** скана, непустой `info`.
3. На поиск устройства — 15–20 с, остальное время — на подключение: иначе пад
   успевает уснуть и тест даёт ложный «отказ».
4. Пад в pairing держать только на время скана; `connect` — сразу после `pair`.

### Прошивка SInput и переключение режима (21.12)

- После записи `stock-bt-ns-v2-sinput.flash.bin` (`801a5925…`) пад сбрасывается в XInput (`3537:1053`), а SInput живёт вместо проводного DS4-режима: нужно вручную переключить пад View+Menu (~2 с) до синего LED, тогда `2e8a:10c6`.
- Процедура прошивки рабочая: `enter_bootloader.py --target pad --yes` из XInput → `4c4a:2342` → `pkexec c2fw/fw-re/jlflash.sh write <abs path>`; вывод `WRITE VERIFIED -> resetting`.

### 21.12: BT SInput — bonding починен, HIDP с SInput-идентичностью поднимается

- Причина `Bonded: no` на хосте: адаптер был `Pairable: no`; ядро в
  `hci_io_capability_request_evt` при `!HCI_BONDABLE` сбрасывает `auth_req`
  в No Bonding, а BlueZ отвергает HIDP (`!bonded device`). Лечится
  `bluetoothctl pairable on` (не кеш и не стек). В `btmon` видно по
  `Authentication` в `IO Capability Request Reply` хоста.
- Стоковый пад в `01e3f828` (IO Capability Request, событие 0x31) отвечает
  шаблоном `0x042b` (`0x1E59FD8`, формат `0x1E5734F` `"B111"`):
  `r12=4` (General Bonding), `r13=0`; ветка `if (r0 != 4) goto 0x1E416D6`
  по `b[0xA420]` (BT-режим): mode 4 (NS) → `[sp]=r12`, остальные (DS4/Steam)
  → `[sp]=r13` (No Bonding). Патч `0x1E416DE`: `d4 e9 01 d0` →
  `d4 e9 01 c0` (`[sp]=r12`) даёт General Bonding во всех BT-режимах.
- Гипотеза про данные `0x1E723BC/0x1E723C0` (похоже на `stack_configs_app`)
  неверна: патчи `bond`/`bond2` на pairing не влияли.
- Образ `stock-btid-ds4-bond3.flash.bin` (`99027a0a…`) на паде: с
  `pairable on` pairing OK, `Bonded: yes`, `0005:2E8A:10C6`/`hidraw4`,
  report_descriptor 442 Б (158 SInput + паддинг `a4 b4`). Кадры стоковые
  10 Б (`01 80 80 80 80 0f 00 00 00 00`) → кнопки в SDL/Steam мусор.
- Дальше: SInput-кадры в BT short-пути (`0x1E3F8F2`, фильтр строже bt27),
  features reply и host-OUT (`0x1E3ED72`). Пад пользователя занят — не
  прошивать без просьбы. Полный handoff: `docs/handoff-20261221-bt-sinput.md`.

### 21.12: BT SInput — гейт HIDP и уточнение long-буфера (сабагент)

- Гейт открытого interrupt-канала HIDP в стоке: диспетчер `0x1E3F828`,
  событие PSM `19` (`0x13`) ветка `0x1E3F8A2` → `0x1E3FC58`: CID в
  `0xF4F5/0xF4F6`, state `b[0xEBA0+2398] = 0xF4FE = 19`; control PSM
  `0x11` (`17`) → `0xF4F3/0xF4F4`, state 17. `0x10AF4` (ACL handle) —
  не гейт (есть и во время SDP). Проверять `h[0xF4F5] != 0`.
- Long-буфер `0x12142`: `[0..1]` ACL handle (из `0x10AF4`, PB=2),
  `[2..3]` ACL len = `4+L2CAP` (SInput 69), `[4..5]` L2CAP len = HIDP
  payload (SInput 65), `[6..7]` CID из `0xF4F5/0xF4F6` (НЕ счётчик),
  `[8..]` `A1 01` + 63 Б.
- `[0x1E9B0]` → `0x1E03720` (через таблицу `0x1E03034+16` → `0x1E03692`),
  не `0x1E036A0`.
- План: long path `0x1E481AA` force + хук `0x1E43FCC`, пещера `0x1E72B60`,
  gate `h[0xF4F5]`; пад пользователя не прошивать.

### 21.12: long-gate не сработал, откат на bond3

- `stock-btid-ds4-bond3-long-gate` (`472fc956…`): по BT hidraw создаётся, но
  SInput-кадров нет, хост шлёт `a2 03 02` без ответа → HIDP GET_REPORT timeout
  → disconnect loop; в USB XInput пропал vendor hidraw (бутлоадер только через
  Home+Menu). Форс `0x1E481AA` + гейт `h[0xF4F5]` в таком виде не годится.
- Откачено на `stock-btid-ds4-bond3` (`99027a0a…`), пад снова `3537:1053`;
  для проводного SInput — переключить в DS4 (синий LED, `2e8a:10c6`).

- После отката на bond3 свежий pairing (remove + scan + pair) дал `2E8A:10C6`,
  `Bonded/Trusted/Connected: yes`. До этого виделся `054C:05C4` — старый
  SDP-кеш/связка BlueZ; лечится `bluetoothctl remove` и повторным pairing.

### 21.12: найдена ошибка адреса short-буфера (0x12D08, не 0x12D28)

- `0x12A60 + 680` = **`0x12D08`** (680 = 0x2A8), старый `0x12D28` — опечатка,
  разошедшаяся по докам и ASM bt23/bt27. В дизасме `0x1E3F8CC`:
  `r7 = r11 + 680` при `r11 = 0x12A60` → `0x12D08`.
- Гейт читать байтами `b[0xF4F5] | b[0xF4F6]`, не `h[0xF4F5]` (нечётный адрес).
- Собран оффлайн `stock-btid-ds4-bond3-short-gate` (`dc00f075…`):
  хук `0x1E3F8F2`, пещера `0x1E72B60`, gate по CID; при открытом канале
  SInput `A1 01 04 50` в `0x12D08`, len 73; **не прошит**.

### 21.12: short-gate не тот call-site; живой state — 0x1E3FDA0

- `short-gate` (`dc00f075…`, хук 0x1E3F8F2) на железе не изменил кадры:
  идут стоковые `a1 01 80 80 82 80 0f 00 00 00 00`. 0x1E3F8F2 — первый
  кадр ветки, живой state уходит через общий `call tramp` на `0x1E3FDA0`
  (goto 0x1E3F91E → 0x1E3FDA0).
- Оффлайн `short-gate2` (`3d321fb5…`): хук `0x1E3FDA0`, gate
  `b[0xF4F5]|b[0xF4F6]` + фильтр `b[buf+9]==1`, SInput в `0x12D08`, len 73.

### 21.12: short-gate2 (`3d321fb5…`) виснет на pairing

- Хук `0x1E3FDA0` + gate по `0xF4F5/F4F6` + фильтр `b[buf+9]==1`:
  `Connection Timeout (0x08)`, HIDP не поднимается — как bt14–bt22.
  Либо CID-байты не являются гейтом на этапе SDP, либо этот call-site
  нельзя хукать XIP-пещерой. Вернуть пад на bond3.

### 21.12: live BT state — 0x1E48BAA/0x1E48C26 (long buffer 0x12142)

- `0x1E3F828` — L2CAP-сигналинг (PSM 19/17/1); хуки 0x1E3F8F2/0x1E3FDA0
  ломали pairing, потому что били по signaling-кадрам.
- Живой 11-байтовый state-кадр собирается в `0x1E48BAA` в long-буфер
  `0x12142`; отправка — `0x1E48C26 call 0x1E032A0`. Payload `[8]=A1`,
  `[9]=01`, `[10..18]` = 9 байт состояния из `0xFF72`.
- В дизасме pi32v2 `#` = параллельная пара инструкций (40 f0 = `r0=imm`
  выполняется одновременно со следующей). `40 f0 56 09` + `b[r4+1]=r0`
  — это не ошибка.
- `bt31-live` (`b4c81f42…`, хук `0x1E48C26`, cave `0x1E72B60`) прошит:
  SInput `A1 01 04 50` + нули в `0x12142`, `len=73`.

### 21.12: `call`/`rets` в пещерах — обязательно сохранять rets

- В pi32v2 `call` кладёт адрес возврата в спец-регистр `rets` (не в стек);
  `rts` прыгает на `rets`.
- Поэтому хук `call cave` + `call tramp` + `rts` без сохранения `rets`
  вешает задачу: после возврата из tramp `rts` прыгает сам на себя
  (так ломался short-gate2 и live-хук). Правильно:
  `[--sp] = {rets}` ... `call tramp` ... `{rets} = [sp++]` ... `rts`.
- Либо (как bt9) хук `goto cave` и хвостовой `goto tramp`, но тогда
  `rets` должен быть выставлен вызывающим — для call-site это не то.

### 21.12: live2/live3 — SInput-кадры пошли, баг [5]=65

- `live2` (`a344aadb…`): `dlen 69`, payload `a1 01 04 50`, но
  `unexpected start frame` из-за `[5]=65` вместо `0` (L2CAP len 0x4141).
- `live3` (`d8297bbe…`): `[5]=0`, прошит.

### 22.12: BT host-OUT report 3 идёт не через 0x1E3ED72

- `0x1E3ED72` — только DS4 output path (report id 0x11). SInput report id 3
  разбирается в диспетчере `0x1E3F828` в ветке `0x1E404C2`
  (`b[r4+8]=0xA2`, `b[r4+9]=3`, параллельная пара `r0=284`/`r2=b[r4+14]`).
- Хук `0x1E404C2` (far goto) проверяет `b[r4+10]==2`, отправляет features
  `A1 02 02 01 00 ff 02 03 20 b8 0b 04 00 00 08 ff cf 0f 00` через
  трамплин в `0x12142` (handle из `0x10AF4/5`, CID из `0xF4F5/F4F6`),
  затем повторяет параллельную пару и возвращается в `0x1E404C8`.
- `bt32-features.s` (206 Б), образ `feat2` (`f5d2d6f5…`), не прошит.

### 22.12: feat2 проверен на железе

- `feat2` (`f5d2d6f5…`) прошит; на `a2 03 02` ответ
  `a1 02 02 01 00 ff 02 03 20 b8 0b 04 00 00 08 ff cf 0f 00` (len 65) —
  features работает. Хост шлёт `03 03 01` (player LED) и `03 04 ff ff ff`
  (RGB); пад завибрировал (стоковая ветка report id 3).
- Пещера `0x1E72B60` 206 Б; лимит ufw даёт максимум ~220 Б (или ~282 Б
  при переносе пещеры на `0x1E72B22`). Для реальных полей понадобится ещё
  место: кандидат — неиспользуемый в SInput BT энкодер DS4-BT
  `0x1E43F3A..0x1E44029` (240 Б, единственный вызов `0x1E481B0` под
  guard `0x1E481AA`, который в SInput identity пропускается).

### 22.12: итог — SInput по BT работает (state)

- `stock-btid-ds4-bond3-state.flash.bin` (`5ec426b0…`): состояние из
  `0xFCAC` (кнопки/стики/триггеры/лепестки), features на `03 02`,
  report id 3 не проваливается в сток. Сборка:
  `tools/sinput/patch-bt-state.py` + `sinput_bt.c` + `bt33-state.s`.
- Лимит места: max ~220 Б в `0x1E72B60`, ~282 Б в `0x1E72B22` (над
  boot-RAM копией), DS4-BT энкодер `0x1E43F3A..` свободен (его вызов
  `0x1E481B0` занулён).

### 22.12: попытки поднять BT rate (state2x, direct)

- Базовая частота SInput BT ~80–110 Гц (кадры пачками 3–5 каждые 25–30 мс).
- `state2x` (2 вызова `tramp` на wakeup): частота упала до ~35–40 Гц —
  очередь/один отчёт в полёте, так делать нельзя.
- `direct` (вместо `tramp` вызов `0x1E09186`, который читает handle/dlen
  из буфера и зовёт `0x1E07A1A`): кадры идут, частота та же ~90 Гц.
  Значит `0x1E09186` — тот же HID/L2CAP send path, не обход.
- Чтобы реально поднять до ~250–300 Гц, нужно найти/подменить
  периодический триггер (тик) и звать контроллерный ACL send напрямую
  (как `hci_get_outgoing_acl_packet_buffer` + `bredr_hci_send_acl_packet`
  в c2-open); в стоке эти функции не совпали по байтам (другой SDK/LTO).

### 22.12: итог по rate

- Рабочий образ восстановлен: `state` (`5ec426b0…`), стабильно ~100 Гц.
- `direct` (`0x1E09186`) нестабилен (переподключения) и не быстрее —
  не использовать.

### 22.12: BT rate — joypadtask

- `0x1E46B16` — entry задачи `joypadtask` (строка `0x1E5A36D`),
  регистрируется в `0x1E3BC0A`; внутри цикл сообщений `0x1E48C2E`
  (`os_taskq_pend`-подобный вызов ROM `0x20095CA`), state-ветка
  `0x1E48BAA` в этой же задаче.
- В joypadtask шлют сообщения через ROM `0x20095CA` c r0="joypadtask",
  r1=`0x400001+n`: сайты `0x1E3282C`, `0x1E37A4E`, `0x1E3A256`,
  `0x1E3BC16`, `0x1E3BD06`, `0x1E3DF2C`, `0x1E3E01A/064/076/1DE/1F0`,
  `0x1E42590`, `0x1E42C88`, `0x1E43984`, `0x1E69268`.
- Дальше: декодировать switch в `0x1E48C2E` (какое сообщение ведёт в
  `0x1E48182`/`0x1E48BAA`) и найти таймер/источник, который его шлёт с
  периодом ~10 мс; подменить период на 2–4 мс (или слать самим).

### 22.12 вечер: где лимит BT rate (500 Гц -> 108 Гц)

- Стоковый joypadtask обрабатывает msg `0x40000C` ~500 Гц (тик 2 мс).
- Гейт в `0x1E48182`: `b[r7+28] > 1` -> skip `0x1E487FE` (проходит ~22%,
  ~108 Гц). После state-ветки `b[r7+28]++` (`0x1E481B4`), сброс в
  `0x1E47B24` по `h[r7+500] >= 251`.
- Форс гейта (hook5 возвращает 0) = 500 попыток/с, но handler падает до
  ~226/с (113 отправок/с): трамплин `0x1E032A0` блокирует ~8.8 мс.
  Трамплин 1/25 тиков -> handler держит 500 Гц (тормозит send, не сборка).
- `0x1E032A0` -> `[0x1E9B0]=0x1E03720` -> `0x1E09186` -> `0x1E07A1A` ->
  `0x1E0538C`. Прямой `0x1E09186(b)` на каждом тике вешает BT-стек пада
  (ACL up, Remote Name/SDP timeout).
- `0x20084F2` не clock (вызов из bt_state ломает connect) — не использовать.
- `0x1E036A0` (vtable `0x1E03034+24`) — RX HCI dispatcher: type2 постит
  msg `0x400002` в `btstack` (`0x1E412F2`); tbb-таблица `0x1E41332`
  (байтовые смещения): `0x400002` -> `0x1E413AE` -> `0x1E3F828` +
  `0x1E095F8` (free). Не TX.
- Экспериментальные исходники убраны в `/tmp/opencode/bt-experiments/`;
  `patch-bt-state.py` чистый, сборка = `5ec426b0…`.

### 23.12: почему пад не подключался после remove (SDP MTU)

- Симптом: ACL/шифрование есть, HIDP не поднимается, `error updating
  services: Host is down (112)`. Мышь/LE не виноваты: фрагменты SDP
  344+335+122 идут подряд, payload идентичен успешным попыткам.
- Причина: SDP-ответ пада 797 Б; хост в L2CAP CfgReq для SDP-канала то
  объявляет MTU 1013 (`01 02 f5 03`), то без опции (дефолт ядра 672).
  При 672 ядро режет SDU > imtu, SDP таймаутит ~22 с.
- BlueZ 5.88 `src/device.c:get_sdp_flags()` даёт `SDP_LARGE_MTU` (1013)
  только если `vid=0x054c && pid=0x05c4` (DS4); fallback по имени
  `Wireless Controller` + class `0x2508` — только при выключенном SSP.
  После `bluetoothctl remove` в info нет `[DeviceID]`, PnP (2e8a:10c6) по
  SDP не получить -> MTU 672 -> цикл.
- Фикс: дописать `[DeviceID] Source=1 Vendor=1356 Product=1476 Version=256`
  в `/var/lib/bluetooth/<adapter>/D0:56:80:5C:04:D4/info` + restart
  bluetooth. Потом BlueZ перезапишет DeviceID на 2e8a:10c6, но сохранит
  `Services=` и `cache` (HIDP дальше поднимается из кэша). После нового
  `remove` — повторить.

### 26.12: SDP в дефолтный MTU + EIR Device ID (подключение без хаков)

- Симптом: в SI по BT хост видит `Paired: yes`, но `Connected: no`;
  журнал: `error updating services: Input/output error (5)` /
  `Host is down (112)`, L2CAP Configure Request без опции MTU (672).
- Причина: SDP-ответ 797 Б (шаблон `0x1E63F40`: `07 00 01 | 03 18 |
  03 15 | 36 03 12 …`, рекорды `0x10001` HID + `0x10002` PnP), а
  BlueZ даёт `SDP_LARGE_MTU` (1013) только для `vid=0x054c &&
  pid=0x05c4` (`src/device.c:get_sdp_flags`); у SInput 2e8a:10c6 —
  дефолт 672, ядро режет SDU > 672. Слот дескриптора 442 Б = 158 Б
  SInput + 284 Б `a4 b4`.
- В режиме 5 две копии: шаблон кадра `0x1E63F38` (805 Б, ответ на поиск
  0x0100; длины в самом шаблоне, код копирует 805 Б, шлёт по ACL dlen) и
  блоб `0x1E6399A` (704 Б, ответ на 0x1124 и attr-запрос; длины —
  константы `r3` в `sdp_rec_cb`: `0x1E3E5A2`=704, `0x1E3E500`=701).
- Вторая половина: EIR Device ID `0x1E61B2E` (`4c05c4050001`) остался
  стоковым 054c:05c4 → после скана хост определял пад как DS4 (ядро
  `hid-playstation`), а `get_sdp_flags` давал большой MTU. Патч:
  `4c05c4050001` → `8a2ec6100001`.
- Фикс: `tools/sinput/patch-bt-sdp.py` (база `…-state.flash.bin`
  `5ec426b0…`) → `stock-btid-ds4-bond3-state-sdp.flash.bin`
  (`9d3cd67e…`), app `0cd7c6c6…`; шаблон 517 Б / PDU 509 Б, блоб B 417 Б,
  PnP шаблона → 2e8a:10c6. `mkufw verify OK`, прошито, проверено: после
  `remove`+скан+pair `ServicesResolved: yes`, `hid-generic 0005:2E8A:10C6`,
  hidraw `HID_ID=0005:00002E8A:000010C6`, ~80–100 Гц. Хак `[DeviceID]` в
  `/var/lib/bluetooth/.../info` больше не нужен.
- Обрыв сразу после первого pairing возможен (пад), повторный connect
  держится.

### 27.12: инпут-лаг по BT = переполненная очередь TX пада

- Симптом: SI по BT лагает на доли секунды (Steam Input и hardwaretester),
  USB без лага. btmon: команда хост→пад доходит за ~21 мс, ответ пада —
  через ~284 мс; state-кадры ~105 Гц пачками 3–5 каждые 25–28 мс.
- Причина: стоковый state-отправитель ~108 Гц (гейт `0x1E48182`
  `b[r7+28] > 1`; сброс по `h[r7+500] >= 251` в `0x1E47B2E`), а радио
  отдаёт 69-байтные ACL-кадры ~102–105 Гц. Очередь TX пада полна
  (~30 кадров ≈ 285 мс) — ждут и state-кадры, и ответы на команды.
  Стоковый DS4 по BT шлёт 11-байтные кадры, радио их разгружает быстрее.
- Фикс в `tools/sinput/patch-bt-sdp.py`: гейт `0x1E48186` `> 1` → `> 0`,
  окно `0x1E47B2E` `< 251` → `< 480` (≈80 Гц). Байты: `08ff00003903`,
  `b0f913c0` (`if (r0 < 480) goto 38`; ассемблировать через clang pi32v2,
  смещение ветки в 3-м байте = offset/2).
- Проверено: 80 Гц ровно, roundtrip 8–55 мс (было 190–250), лаг пропал.
  Финальный образ `stock-btid-ds4-bond3-state-sdp.flash.bin` `07b9d167…`,
  app `13ffd836…`.
- Попутно: `btmgmt info` — `connectable` может быть сброшен BlueZ (после
  discoverable/power); лечится `busctl set-property org.bluez /org/bluez/hci0
  org.bluez.Adapter1 Connectable b true` (без root). Без него пад не может
  сам переподключиться (в btmon ни одного page).
- `pkexec btmon -w` не умирает по `timeout` (pkexec убивают, btmon остаётся
  root-процессом и пишет недописанный лог); запускать
  `pkexec sh -c 'timeout -s INT 12 /usr/bin/btmon -w file'`, иначе старые
  btmon копятся.

### 27.12: частота BT — мелкий репорт, потолок ~116 Гц

- 69-байтный кадр: радио отдаёт ~102–105 Гц, стоковый гейт ~108 Гц →
  очередь копится → лаг ~300 мс; кап 80 Гц (`--rate-cap` в
  `patch-bt-sdp.py`: gate 0x1E48186 `>1`→`>0`, окно 0x1E47B2E `<251`→`<480`)
  лечит лаг.
- Мелкий BT-репорт: `sinput_bt.c` собирает 20 Б HIDP (ACL 24 Б):
  `A1 01` + plug/charge (2 Б) + 4 Б кнопок + 6 осей int16 = report id 1 +
  18 Б данных — ровно то, что читает SDL SInput (buttons 3..6, axes 7..18).
  BT-дескриптор в SDP — `BT_DESC` (126 Б): report 1 = 18 Б, report 2/3/4
  без изменений (features 63 Б input, command 47 Б output, battery 63 Б).
  USB не тронут.
- С мелким кадром очередь не копится и со стоковым гейтом (roundtrip
  8–70 мс). Частота плавает: активность ~100–116 Гц, простой ~45–70 Гц;
  в обоих режимах виден период ~25 мс — либо 1 кадр/25 мс, либо пачка
  5–7 кадров/25 мс. Похоже на sniff/энергосбережение линка (в SDK sniff
  есть, c2-open отключает `SNIFF_ENABLE 0`; в стоке триггер не найден).
- Открытый гейт (500 попыток/с) частоту НЕ поднимает и вешает BT-стек
  пада: пад перестаёт коннектиться (`br-connection-create-socket`) —
  не повторять.
- Финальный образ `stock-btid-ds4-bond3-state-sdp.flash.bin` `af02e4c3…`,
  app `cc5d7f90…`; `patch-bt-sdp.py` по умолчанию без капа (`--rate-cap`
  опционально). База-стейт `stock-btid-ds4-bond3-state.flash.bin`
  `4e4be700…` (собран из `bond3` `99027a0a…` новым `sinput_bt.c`).
- Разбор BT-стека (сабагент, 27.12): `docs/bt-acl-tx-research.md`.
  Главное: классический ACL-путь УЖЕ асинхронный/многобуферный —
  `0x1E032A0` → `0x1E03720` → `0x1E0F29A` (`lmp_hci_send_packet_standard`)
  → `bredr_tx_bulk_alloc` (`0x1E16E76`, пул `[0xEBA0+463*4]`=`0x1AD8C`,
  3072 Б ≈ 37 компактных / 23 старых кадра; при полном пуле ждёт семафор
  `0x10290`, освобождает `bredr_tx_bulk_free` `0x1E16FA0`) →
  `link_conn_tx_bulk_avaiable` (`0x1E1209E`, async, `conn+204`).
  `0x1E09186`/`0x1E07A1A` — LE/LL-ветка (`ll_hdl`-таблица `127972`,
  хендлы 0x50..0x5F), классика идёт через `lmp_conn_for_handle` `0x1E0963E`
  (таблица `128808`, stride 232). Старая заметка «прямой вызов 0x1E09186
  слал кадры» — неверная трактовка ветки.
  Неблокирующие примитивы для drop-on-full: `lbuf_alloc` `0x1E17D02`
  (NULL при нехватке), `lbuf_avaliable` `0x1E17EC2`; план cave-хелпера в
  §5.3 отчёта (сейчас не нужен: пул не является лимитом).
- Хост-грабли (27.12): после pairing обязательно `bluetoothctl trust <dev>`
  — иначе автопереподключение пада режется BlueZ (`Authentication attempt
  without agent`, `input/server.c: auth_callback() Access denied`), а
  `bluetoothctl connect` падает `br-connection-create-socket`. `Pairable`
  у BlueZ гаснет само — включать прямо перед `pair`. `Connectable` может
  сброситься (после power/discoverable) — `busctl set-property org.bluez
  /org/bluez/hci0 org.bluez.Adapter1 Connectable b true` (без root).
  Первый коннект после pairing может отвалиться один раз — повторный
  держится. Флеш стирает bond в паде → после каждой прошивки re-pair.
- HCI-эксперименты с хоста: raw HCI-сокет (root) — `SOL_HCI=0` (не 274!),
  фильтр `setsockopt(0, 2, pack('<QQQH', type_mask, evmask_lo, evmask_hi,
  opcode)+pad)`; биты `type_mask` = `1 << pkt_type` (ACL=4 → 0x04),
  события на этом сокете не приходили; `btmgmt --timeout 2 hci-cmd <op>
  <params hex>` под root работает (Read Link Policy 0x080c вернул 0x0005),
  но Write Link Policy (0x080f) и Exit Sniff (0x0804) контроллер отверг
  (0x0d/0x0e) — проверить sniff с хоста так не вышло.
- Открыто: (1) триггер sniff/low-power в стоке; (2) почему в простое
  1 кадр/окно (гейт `b[r7+28]`, `h[r7+500]` — кто инкрементит `h[r7+500]`
  не найдено, в коде только записи 0); (3) 250+ Гц — cave-хелпер на
  `lbuf_alloc`+`link_conn_tx_bulk_avaiable` + снятие sniff.

### 28.12: IMU для SInput (гироскоп) — оффлайн, не прошито

- В SInput IMU никогда не писали (ни USB `sinput.c`, ни BT `sinput_bt.c`),
  это не регрессия. Эталон — `../c2-open-firmware`: `docs/sinput.md`,
  `core/gp_sinput_desc.c`, `boards/c2/gamepad_c2.c` (кадр SInput:
  accel = (−AY, −AX, +AZ), gyro = (−GY, −GX, +GZ); сырые единицы QMI8658
  уже = features 4 g/2048 dps; SDL мапит SInput в (−X, Z, −Y)).
- Стоковый буфер сэмплов: RAM `0xEBA0+436..446` (байты `0xED54..0xED5E`) =
  `AX, AZ, AY, GX, GZ, GY` (s16). Пишет IMU-задача `0x1E4316A` (I2C `0xD4`
  reg `0x35`, статус `0x2D`), вызывается из joypadtask `0x1E46D3E` и из
  BT-таблицы `0x1E48D24`.
- Стоковый ms-клок: `jiffies_msec` живёт в RAM-коде по `0x84B2`
  (flash `0x1E6F8E2`; блок `0x1E67430` копируется в RAM 0). Вызов:
  `((u32(*)(void))0x84B2)()`. DS4-таймстамп `0x1E422B8` — 5.33 µs units.
- Свободное место под код: стоковая нулевая щель `0x1E71A38..0x1E72092`;
  после `0x1E71DB2..0x1E71DEB` лежат 57 байт стоковых данных (не заходить).
  Лимит `.btstate` на `0x1E72B22` = 272 Б (ufw resize до `0x75FF0`).
- Первая сборка (`59f22907…` / база `085d79e8…`) дала рабочий BT, но
  USB-SI умер из-за невыровненных записей; исправлено, итог — ниже.
  Откат: старый `-state-sdp` (`af02e4c3…`).

### 28.12: им-грабли (проверено на железе)

- Невыровненные записи `*(volatile u16*)`/`u32` по нечётным адресам на
  pi32v2: USB-SI перестаёт энумериться (буфер состояния USB — o[19..34]
  нечётные). Писать побайтово; в BT long-буфере (0x1214A) адреса чётные.
- Проверено: BT-гироскоп в Steam работает, образ `59f22907…`.
- Промежуточная сборка USB+BT (`e78e7ebc…`, база `2ada7933…`): USB
  `2e8a:10c6` отдаёт IMU (ts шаг 1 мс, accel ~1 g, gyro ~0). Финал — ниже.
- Сборка USB-SI в режиме DS4 на паде остаётся после перезагрузки (mode
  latch) — пад сразу энумерится как 2e8a:10c6 на кабеле.

### 29.12: BT IMU в Steam: почему пропадали гиро и лепестки

- Симптом в Steam: маппинг `2e8a/10c6` без `*,face:abxy` и без
  `paddle1/2`, в `~/.steam/steam/logs/controller.txt` нет строки
  «Controller using HIDAPI driver» = SDL отвалился в generic HID.
  Причина: SDL `RetrieveSDLFeatures` (`03 02` -> ждёт `02 02` ~100 мс);
  с 40-байтными state-кадрами ответ приходит 10–75 мс и иногда теряется.
- Лечение (как в c2-open): незапрошенный features-ответ каждые ~40–50 мс,
  заменяет state-кадр: условие `((jiffies_msec() >> 2) & 3) == 0`.
  ВНИМАНИЕ: остаток `ms & 3` у клока почти не бывает 0 (только 1..3) —
  условие `(ms & 3) == 0` почти не срабатывает.
- Финал: образ `stock-btid-ds4-bond3-state-sdp-imu.flash.bin` (`cc187400…`),
  база `…-state-imu.flash.bin` (`eda4a4ec…`). `.btstate` 232 Б (кнопки +
  вызовы), `.btimu` `0x1E71DF0` 170 Б (стики/курки/ts/IMU),
  `.btfeat2` `0x1E71EB0` 134 Б (features reply); стоковые данные
  `0x1E71DB2..0x1E71DEB` не трогать. Замер: 25 features/с, state ~66 Гц.
- После смены `BT_DESC`/прошивки: bond в паде стирается; на хосте
  `bluetoothctl remove <mac>`, пад в pairing mode, `pair` + `trust` +
  `connect`. Проверено: Steam подхватывает HIDAPI-маппинг с лепестками.

## 02.01: документация и сборка SInput одной командой

- Документация переорганизована вокруг `docs/README.md`; руководства:
  `docs/build-firmware.md` (как собрать/прошить, правовая рамка: образы не
  распространяются), `docs/stock-bt-abxy-patch.md` (NS-раскладка),
  `docs/steam-input.md` (SInput). `docs/bt-sinput.md` — справочник по
  внутренностям; `handoff-*`, `*-investigation.md`, `sinput-mode-plan.md`,
  `firmware-study-roadmap.md` помечены как исторические.
- Новый конвейер `tools/build-sinput-bt.sh` (сток V3.52 -> ABXY v2 -> USB
  скелет -> BT identity `--ds4` -> bonding -> state/IMU -> SDP/EIR):
  воспроизводит итоговый `cc187400…` побайтово. Скрипта для bonding-байта
  раньше не было — добавлен `tools/sinput/patch-bt-bonding.py`.
- `patch-bt-identity.py` и `patch-bt-state.py` проверяют базу структурно
  (SInput-дескриптор/device descriptor, bonding-байты, байты хуков), а не
  фиксированным sha: USB-скелет пересобирается из `sinput.c`, и его sha
  меняется вместе с исходником (исторический 801a5925… был до IMU в
  `sinput.c`). Выход `patch-bt-state.py` при этом стабилен (`eda4a4ec…`),
  `patch-bt-sdp.py` не менялся и ждёт именно его.
