# RP2040-Zero JieLi USB_KEY recovery

Независимая прошивка и схема для попытки вывести GameSir Cyclone 2 (JieLi BR23)
в mask-ROM `4c4a:2342` после повреждения приложения.

**Статус:** на 2026-12-11 обе UF2 собраны официальным pico-sdk 2.1.1, записаны на
RP2040-Zero и определяются по USB как `2e8a:000a`; диагностика выводит `ZERO ALIVE`.
Связка RP2040-Zero + Cyclone 2 ещё требует аппаратной проверки. Прошивка не содержит
команд чтения/записи flash геймпада. Старый `tools/recovery/` не используется;
происхождение кода — в `UPSTREAM.md`.

## Детали

- Waveshare RP2040-Zero.
- 2 × 220 Ω.
- 2 × 1 кΩ.
- USB-A → USB-C кабель с D+/D−, который можно разрезать.
- Отдельный исправный USB-кабель для подключения геймпада к ПК после `READY`.
- Мультиметр.
- Заряженная батарея геймпада.

## Схема

![Схема RP2040-Zero — Cyclone 2 USB_KEY](schematic.svg)

Исходник и PNG: `schematic.svg`, `schematic.png`.

| RP2040-Zero | Резистор | Цепь |
|---|---|---|
| GP0 | 220 Ω | D+ |
| GP1 | 220 Ω | D− |
| GP2 | 1 кΩ | подтяжка D+ |
| GP3 | 1 кΩ | подтяжка D− |
| GND | — | GND |
| GP4 | — | не используется |

GP2/GP3 нужны только как **отключаемые** подтяжки. Их нельзя заменять постоянным
соединением с 3V3: после ACK прошивка переводит их в Hi-Z. Пины отдельные, чтобы
D+ и D− не оказались соединены через резисторы. Кнопки нет: для повторного запуска
переподключить Zero к ПК.

Не используйте цвет проводов как доказательство. Найдите D+ и D− мультиметром по
распиновке USB-разъёма. VBUS на RP2040-Zero не заводить: на этой плате он связан с VUSB.

## Проверка перед подключением геймпада

Кабель отключён от ПК и геймпада, питание Zero отключено:

- D+ → GP0: около 220 Ω; D− → GP1: около 220 Ω.
- D+ → GP2: около 1 кΩ; D− → GP3: около 1 кΩ.
- D+ и D− не замкнуты между собой.
- VBUS не звонится ни на один GPIO.
- GND кабеля соединён с GND Zero.
- Все стыки изолированы, провода короткие.

Подайте питание на Zero **без геймпада** и откройте серийный порт 115200. Должно быть
`SELFTEST ok`, затем начнётся отправка ключа. Если `SELFTEST FAULT`, геймпад не подключать.

## Сборка UF2

Нужен Docker. Образ сам клонирует официальный pico-sdk **2.1.1** с закреплённым
коммитом `bddd20f9…` и инициализирует его submodules. Локальный SDK из BadWDSD
не используется: в нём отключён TinyUSB. При необходимости можно задать другой
checkout:

```sh
PICO_SDK_PATH=/path/to/pico-sdk bash tools/recovery-zero/build.sh
```

Стандартная сборка:

```sh
bash tools/recovery-zero/build.sh
```

Результат:

```text
tools/recovery-zero/build/recovery_zero.uf2
```

Скрипт собирает зависимости в Docker-образе, не требует рута на хосте и пишет файлы
от текущего пользователя. Повторная сборка использует Docker cache.

## Запись на Zero

1. Зажать `BOOT`, подключить Zero к ПК, отпустить `BOOT` после появления диска `RPI-RP2`.
2. Скопировать `recovery_zero.uf2` на этот диск. Плата перезапустится.
3. Открыть серийный порт 115200, например:

   ```sh
   stty -F /dev/ttyACM0 115200 raw -echo && cat /dev/ttyACM0
   ```

   Если номер другой, сначала посмотреть `ls /dev/serial/by-id/`.

Запись UF2 заменяет прежнюю прошивку на Zero.

## Запуск с геймпадом

1. Зарядить геймпад. Подключить самодельный кабель к нему и Zero. VBUS остаётся изолированным.
2. Открыть серийный порт и дождаться `KEY start: A(D+clk,D-data)`.
3. Нажать **Reset на задней стороне геймпада** один раз. Ключ уже должен передаваться.
4. Ожидаемая последовательность:

   ```text
   ACK polarity=A(D+clk,D-data) ...
   SOF: D+ high, generating 4 us pulses every 1000 us
   SOF: D+ released ... calibration done
   state=READY: disconnect the fixture from the controller, then connect the controller to the PC
   ```

5. На `READY` сразу отсоединить самодельный кабель от геймпада и подключить геймпад
   к ПК отдельным кабелем. RP2040 намеренно продолжает SOF, чтобы C2 не вышел из
   UBOOT до появления USB-хоста; после физического отсоединения эти импульсы уже
   никуда не идут.
6. Ожидается `4c4a:2342` / `BR23UBOOT1.00`. Не монтировать и не форматировать
   появившееся устройство.

Если `SOF: no ROM pull-up`, `SOF: timeout` или `FAILED`, сохранить лог и остановиться.
Не делать серию случайных Reset. При `no prior high evidence` проверить питание пада,
D+/D− и подтяжки. Fallback D− = clock в этой сборке не используется:
для C2 подтверждённым первым вариантом является D+ = clock.

После появления `4c4a` следующий этап — чтение свежего backup и проверка образа.
Запись стока выполняется отдельно, после подтверждения владельца.

## Host-проверки

Из этого каталога:

```sh
python3 -m unittest discover -s tests -v
ruff check tests
ruff format --check tests
basedpyright tests
```

Проверяются декодирование `0x16EF`, ACK-фильтр, четыре SOF-периода и отсутствие
push-pull HIGH в PIO. Это модельные проверки, не доказательство совместимости с BR23.

CLI-примеры проверены по `docker build --help`, `docker run --help` и `stty --help`
на этой машине 2026-12-11.

## Источники

- [JieLi USB_KEY protocol and ACK pull-ups](https://kagaimiq.github.io/jielie/isp/usb/usb-key.html).
- [Official JieLi forced-upgrade modes](https://doc.zh-jieli.com/Tools/zh-cn/dev_tools/forced_upgrade/toggle_switch.html).
- [Official JieLi battery-powered recovery notes](https://doc.zh-jieli.com/Tools/zh-cn/mass_prod_tools/burner_1tuo8/pcba_battery.html).
- [C2 recovery report with rear Reset](https://github.com/muhchaudhary/c2-open-firmware/blob/main/tools/usbkey-mega2560/README.md).
- [Independent open-drain PIO design](https://github.com/ip2k/lunar-modulator/blob/main/docs/10-usb-key-dongle.md).
- [RP2040-Zero board support in pico-sdk](https://github.com/raspberrypi/pico-sdk/blob/2.2.0/src/boards/include/boards/waveshare_rp2040_zero.h).
