# Cyclone 2: сторонние проекты по прошивке и конфигу

Индекс того, что уже сделано другими. Наши собственные находки — в
[`.opencode/NOTES.md`](../.opencode/NOTES.md), сводка внешних данных —
[`cyclone2-findings.md`](cyclone2-findings.md).

## Прошивка целиком

| проект | что | состояние |
|---|---|---|
| [`muhchaudhary/c2-open-firmware`](https://github.com/muhchaudhary/c2-open-firmware) | замена стоковой прошивки пада и приёмника на JieLi SDK. Режимы: **SInput** `2E8A:10C6` («Cyclone 2 SI», драйвер в SDL 3.4), Xbox, DS4, Switch Pro; конфиг на борту (4 профиля, кривые, дед-зоны, hair trigger, ремап, турбо, калибровка); доки: `firmware-design`, `sinput`, `ds4`, `switch`, `dongle`, `latency`, `stock-features`, `reverse-engineering` | живой, прошивается на железо |
| [`dank0i/cyclone2`](https://github.com/dank0i/cyclone2) | RE образа BR23: снятие прошивки, восстановление ключа, декомпил, карта режимов и формат отчётов, таймеры, 6 патчей на железе; отдельно — мост на Raspberry Pi, представляющий пад Windows как Xbox 360 Wireless Receiver (нужен патч ядра `f_fs`) | живой, есть аппаратные прогоны |
| [`xsyetopz/gamesir-fw`](https://github.com/xsyetopz/gamesir-fw) | `gsfw` (Rust): декодирование `.ufw`/`.fw`, каталог прошивок с SHA-256, прошивка по JieLi GIP без Nexus, восстановление после неудачного обновления | живой, поднял G7 SE |

## Патчи поверх стока

| проект | что | модели |
|---|---|---|
| [`Jakey-Jakey/GyroFix`](https://github.com/Jakey-Jakey/GyroFix) | неофициальные патчи **гироскопа** (в репо README, образы в релизах; v3 от 2026-10-28, zip 49.5 МБ) | Tarantula Pro 8K V5.02 (tested), G7 Pro 8K V5.08 (tested), Cyclone 2 V3.52 (**experimental**) |

Вывод из существования GyroFix: поведение гироскопа у GameSir задаётся прошивкой,
а не «железом».

## Конфигурация под Linux

| проект | что |
|---|---|
| [`broroeror/gamesir-linux-tools`](https://github.com/broroeror/gamesir-linux-tools) | Qt/QML-приложение: чтение и запись профилей по hidraw с верификацией и бэкапом, LED и анимации, макросы, вибрация, дед-зоны, калибровка, прошивка; `docs/RESEARCH.md`, `docs/CONTROLLER_MAP.md` |
| [`s1moon/gamesir-cyclone2-linux`](https://github.com/s1moon/gamesir-cyclone2-linux) | `c2ctl` (CLI) и `c2gui`: ремап, подсветка, батарея |
| [`pendiego/OpenSir`](https://github.com/pendiego/OpenSir) | открытый конфигуратор GameSir-падов |
| [`seolcu/gamesir-connect-linux`](https://github.com/seolcu/gamesir-connect-linux) | запуск **официального** GameSir Connect под Linux (репак, без виртуалки) |

## Мелочи

- [`marisasales/Cyclone2Tray`](https://github.com/marisasales/Cyclone2Tray) — батарея в трее Windows через 2.4G-приёмник.
- [`Delici0u-s/gamesir-cyclone-2-button-combinations`](https://github.com/Delici0u-s/gamesir-cyclone-2-button-combinations) — сводка комбинаций кнопок (пейринг, режимы, калибровка, турбо).
- [`pedrosegato/gamesir-reverse-engineering`](https://github.com/pedrosegato/gamesir-reverse-engineering) — управление падом по HID из Node.js (свет, профили, макросы, батарея).
- [`Silenc3rz/gamesir-t3-lite-backbuttons-remap`](https://github.com/Silenc3rz/gamesir-t3-lite-backbuttons-remap) — соседняя модель: чтение L4/R4 из вендорской HID-коллекции (usage page `0xFFF0`, байт 14, маски `0x04`/`0x08`) на T3 Lite `3537:1093`. Полезно как пример доступа к «пустым» в XInput кнопкам.

## Чего нет

- Публичного реверса **T3 XS / 灵狐星闪** и его NearLink-приёмника нет вообще.
- Прошивки для Cyclone 2 с «правильной» Switch-раскладкой по умолчанию тоже нет:
  `c2-open-firmware` шлёт по позициям всегда, а «ABXY by label» у него в плане.
