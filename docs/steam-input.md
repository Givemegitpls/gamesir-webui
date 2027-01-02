# Режим Steam Input (SInput) на стоковой прошивке

Патч стоковой V3.52, который заменяет DS4-режим пада на **SInput** —
нативный режим Steam: `2E8A:10C6` («Cyclone 2 SI»), для которого в SDL 3.4
есть hidapi-драйвер (`SDL_hidapi_sinput.c`). Steam и тесты видят гироскоп,
лепестки, аналоговые курки и вибрацию без эмуляции DualShock 4 и без
драйверов.

Работает и по USB, и по Bluetooth. Стоковый Cyclone 2 такого режима не имеет
(есть только DS4 `054C:09CC`, Switch `057E:2009` и XInput `3537:*`).

Сборка одной командой и правовая рамка — [`build-firmware.md`](build-firmware.md):
образ собирается из твоего стока V3.52, готовых бинарников в репозитории нет.
Внутренности (карта адресов, буферы, грабли) — [`bt-sinput.md`](bt-sinput.md),
[`../tools/sinput/README.md`](../tools/sinput/README.md).

## Что даёт образ

| интерфейс | что видит хост | состояние |
|---|---|---|
| USB | `2e8a:10c6`, дескриптор 158 Б, отчёт id 1: кнопки, крестовина, стики int16, курки int16, лепестки, timestamp + accel/gyro | работает (проверено 28.12) |
| USB, host-OUT | `03 02` — ответ features `02 02`; `03 01` — haptics уходят в стоковую вибрацию | работает (10.12) |
| Bluetooth | HIDP-устройство `0005:2E8A:10C6`, state id 1 (36 Б HIDP, ACL 40 Б), features id 2 по запросу и периодически | работает (26–29.12), ~80–116 Гц |
| IMU | гироскоп и акселерометр в кадре SInput; в Steam гироскоп виден | работает (28–29.12) |

Стоковый XInput-режим (`3537:1053` и донгл) не затрагивается: на кабеле пад
по-прежнему умеет XInput, а SInput занимает место проводного DS4-режима.
NS-режим тоже не тронут, но в этом образе уже есть
[фикс NS-раскладки](stock-bt-abxy-patch.md).

## Сборка

```
c2fw/setup.sh                                      # один раз
tools/build-sinput-bt.sh ~/c2-current.flash.bin ~/c2-sinput.flash.bin
```

Итог `cc187400…` — то же, что проверено на паде (6 шагов: NS ABXY v2 →
USB-скелет → BT-identity → bonding → state/IMU → SDP/EIR). Если sha не
сошёлся, скрипт остановится и покажет промежуточные образы.

## Прошивка и включение режима

```
pkexec c2fw/fw-re/jlflash.sh write ~/c2-sinput.flash.bin
```

Пад на кабеле в XInput, LED зелёный. Дальше режимы переключаются на паде:
**зажать View + Menu ~2 с** (режимы по кругу; LED HOME: зелёный = XInput,
синий = DS4/SInput, красный = NS). Для SInput нужен синий.

- После прошивки пад стартует в XInput (`3537:1053`); SInput появится после
  переключения на DS4-режим (`2e8a:10c6`).
- Выбор режима «защёлкивается»: после первого входа в DS4-режим пад
  энумерится как `2e8a:10c6` и после передёргивания кабеля, пока не
  переключишь на другой режим.
- Прошивка стирает сохранённый bond в паде — по BT после неё нужен новый
  pairing (ниже).

## Хост: Linux + Steam

Один раз:

```
sudo packaging/setup-udev.sh
```

Правило `packaging/70-gamesir.rules` уже матчит `2e8a:10c6`: иначе SDL/Steam
не откроют hidraw. Для USB-режима этим всё и ограничивается.

Для Bluetooth:

1. `bluetoothctl power on`, **`pairable on`** — без этого ядро сбрасывает
   `auth_req` в No Bonding, BlueZ отвергнет HIDP (`Rejected connection from
   !bonded device`). Патч bonding со стороны пада уже внутри образа.
2. Пад в pairing mode: **Home + Capture** ~2–3 с (окно ~60 с, само
   выключается; с подключённым кабелем не включается). Затем
   `bluetoothctl scan on`, взять MAC **из свежего скана**, `pair`, потом
   **`trust <MAC>`** (без trust автопереподключение режется `Access denied`),
   затем `connect`.
3. Если после прошивки или смены BT-дескриптора пад виден как DS4 или HIDP
   не поднимается — `bluetoothctl remove <MAC>` и pairing заново: BlueZ
   держит старый кэш дескриптора.
4. `Connectable` у адаптера иногда сбрасывается (после power/discoverable):
   `busctl set-property org.bluez /org/bluez/hci0 org.bluez.Adapter1 Connectable b true`.
5. Первый connect сразу после pairing может отвалиться один раз — повторный
   держится. Пад в pairing держать только на время скана (15–20 с), иначе
   он успевает уснуть.

Проверка:

```
bluetoothctl info <MAC> | grep -E 'Connected|Bonded|Modalias|ServicesResolved'
for h in /sys/class/hidraw/hidraw*; do grep -h HID_ID "$h/device/uevent"; done | grep 2E8A
```

Ожидается `Bonded: yes`, `ServicesResolved: yes`, `Modalias:
usb:v2E8Ap10C6d0100` и hidraw с `HID_ID=0005:00002E8A:000010C6`.

## Проверка в Steam

- `~/.steam/steam/logs/controller.txt`: должна быть строка
  «Controller using HIDAPI driver», в маппинге `2e8a/10c6` есть `*,face:abxy`
  и `paddle1`/`paddle2`. Если SDL откатился в generic HID — нет гироскопа и
  лепестков: значит пад не ответил на features-запрос (`03 02` → `02 02`)
  в отведённые ~100 мс. В текущем образе есть периодический незапрошенный
  features-ответ (как в `c2-open-firmware`), с ним проверено 30/30 подключений.
- Живой ввод: hardwaretester.com/gamepad или Steam Input tester. По BT
  задержки нет: команда хост→пад→хост 8–70 мс.
- Если features ответа нет вообще — см. проверку через btmon и hidraw в
  [`bt-sinput.md`](bt-sinput.md), раздел «Проверка».

## Ограничения и не сделано

- **Батарея**: плаг/процент фиксированные (80 %), стоковый источник `0xEBDD`
  не подключён.
- **Подсветка/вибрация через SInput по BT**: ветка host-OUT report id 3
  пропускается, чтобы LED-команды не дёргали вибрацию; `03 03`/`03 04`/`03 01`
  по BT не обрабатываются. По USB haptics `03 01` → стоковая вибрация.
- **Частота по BT**: ~80–116 Гц, в простое ~45–70 Гц; период ~25 мс похож на
  sniff/энергосбережение линка, триггер в стоке не найден. 250+ Гц не сделано,
  принудительно открытый гейт вешает BT-стек пада — не повторять. Разбор:
  [`bt-sinput.md`](bt-sinput.md), [`bt-acl-tx-research.md`](bt-acl-tx-research.md).
- **Гироскоп**: bias не вычитается (сырые значения QMI8658), возможен дрейф
  в несколько °/с; калибровка из приложения в SInput не переносится.
- Проводной SInput — вместо DS4-режима; XInput/NS/Switch-режимы остаются
  стоковыми (NS раскладка — с фиксом из этого же образа).
- Другие модели (T3XS, Nova, Tarantula…) не поддержаны: патч привязан к
  V3.52 Cyclone 2.

## Грабли

- `call` в pi32v2 кладёт возврат в спец-регистр `rets`; в пещере вложенный
  `call` без сохранения `rets` вешает задачу (pairing timeout, пропажа кадров).
- Записи `u16`/`u32` по нечётным адресам в буфере состояния ломают USB-SI
  (нет энумерации) — в `sinput.c` для смещений 19..34 побайтовые `put16`/`put32`.
- Код нельзя класть в boot-RAM блок `0x1E67430..0x1E72B20`: это инициализация
  RAM, пад перестанет подниматься. Разбор: [`incident-20261210-bt-hook.md`](incident-20261210-bt-hook.md).
- После смены BT-дескриптора/прошивки: `bluetoothctl remove` + pairing.
- `pkexec btmon -w` не умирает по `timeout` (остаётся root-процесс с
  недописанным логом): запускать через `pkexec sh -c 'timeout -s INT 12 btmon -w FILE'`.

## Откат

```
pkexec c2fw/fw-re/jlflash.sh write <свой бэкап>
# или проверенный сток:
pkexec c2fw/fw-re/jlflash.sh write c2fw/backups/stock-flash-20261130.bin
```

После отката пад снова обычный сток; bond по BT нужно пересоздать.
