# Раскладка ABXY в NS по Bluetooth: как починить стоковую V3.52

Практическая инструкция: что именно сломано в стоке, какими байтами лечится, как
собрать образ и как проверить. Всё проверено на паде (GameSir Cyclone 2, сток
V3.52, BR23/pi32v2, приложение по базе `0x1E00120`).

Дополняет [`stock-firmware-patching.md`](stock-firmware-patching.md) (там цепочка
кнопок и методика разбора) и `.opencode/NOTES.md` проекта.

## 1. Симптом и что он значит

В NS-режиме (Pro Controller) по проводу пад отдаёт позиции, а по Bluetooth —
буквы:

| подключение | низ | право | верх | лево |
|---|---|---|---|---|
| NS по USB | 304 B | 305 A | 307 X | 308 Y |
| NS по BT | 305 A | 304 B | 308 Y | 307 X |
| NS по BT после проводного NS | 304 | 305 | 307 | 308 |

То есть раскладка по BT зависит от того, какой режим пад видел последним по
проводу. Настройка `0x2D` (`switch_abxy_change`) в профиле по BT не читается.

## 2. Причина: два независимых байта режима

| глобал | что это | кто пишет |
|---|---|---|
| `DAT_0000EBE9` (`JoypadSwitchStatus`) | режим **проводного** канала | `FUN_01e3a806` (из EEPROM `0x1800` при старте), `FUN_01e3bd18` (при смене линка) |
| `DAT_0000A420` | режим **Bluetooth** из VM (`bt_device_mode`, ключ 0x2b) | `FUN_01e3afc4` при старте, `FUN_01e43822` |

При переходе на BT `0xEBE9` **не** берётся из BT-режима: он лишь «беспроводится»
в `FUN_01e3bd18` — `0→2`, `1→3`, `4→5`, `6→7`, `8→9`, `10→11`, `0xC→0xD`.
Значения `0xA420`: `1` — по умолчанию/GameSir, `2` — Xbox BT, `4` —
**Pro Controller (NS)**, `5` — DualShock, `6` — HORIPAD STEAM.

Identity (имя/EIR/SDP, `FUN_01e3db42`) выбирается по `0xA420`, а геттер
раскладки `FUN_01e4B094` читает `0xEBE9`. Отсюда весь эффект.

Маски режимов (одинаковые в `FUN_01e4D4B6` и в задаче `0x1E46B16`):

* `0x1553` — проводные: `0,1,4,6,8,10,12`
* `0x2AAC` — беспроводные: `2,3,5,7,9,11,13`

## 3. Патч

Правится вход геттера и добавляется «пещера» с проверкой; хвост геттера остаётся
**стоковым**.

| адрес (flash) | файл в `app.bin` | было | стало |
|---|---|---|---|
| `0x1E4B094` | `0x4AF74` | `c1 ff a0 eb 00 00` | `c1 ea c4 37 00 00` (`goto 0x1E72020`) + 2 байта `nop` |
| `0x1E72020` | `0x71F00` | 58 нулевых байт | пещера (ниже) |
| `0x1E4B0BE` | `0x4AF9E` | `c8 2d f7 99` | без изменений |

Пещера лежит в нулевом padding в конце блока, который стартап копирует в RAM
(`0x1E67430 + 0xB6F0`): в RAM там нули, код исполняется из flash (XIP).

```asm
        goto cave                       ; вместо пролога геттера

cave:
        r1 = 0xEBA0
        r1 = b[r1+73] (u)               ; JoypadSwitchStatus
        if (r1 > 13) goto old
        r2 = 0x2AAC
        r2 = r2 & (1 << r1)
        if (r2 != 0) goto wl            ; беспроводной статус
        r2 = 12
        if (r1 != r2) goto old          ; проводной: только NS (0x0C)
        goto pos
wl:
        r1 = 0xA420
        r1 = b[r1+0] (u)                ; режим Bluetooth
        if (r1 != 4) goto old           ; 4 = Pro Controller
pos:
        r0 = 1
        rts
old:
        r1 = 0xEBA0
        goto 0x1E4B09A                  ; штатный путь (+0x2C / +0x2D)
```

Байты пещеры (для прямой вставки):

```
c1 ff a0 eb 00 00  50 ee 19 14  01 fc 11 1a  42 e0 ac 2a  94 e1 22 21  82 44
42 2c 82 e8 09 10  04 86  c1 ff 20 a4 00 00  19 40  81 f8 02 08
40 21 80 00  c1 ff a0 eb 00 00  fe ea 20 c8
```

Байты получены штатным тулчейном JieLi, а не подбором; команды — в §5.

### Почему именно так

* Проводной XInput (`0xEBE9` = 0/1) и DS4/PS5 идут прежним путём
  (`profile+0x2C`) — раскладка не меняется.
* Проводной NS (`0x0C`) остаётся позиционным при любом `0x2D`.
* BT: позиции включаются только при `0xA420 == 4`, поэтому BT DS4 (`5`),
  BT XInput (`2`) и Android (`1`/`6`) получают штатное чтение профиля.
* Слоты `0x10768`, action-копия `0x12AA0`, ремапы `0x40` и `0xEBCC/0xEBCD`
  не затрагиваются.

## 4. Чего делать НЕ надо

* **Не патчить хвост геттера безусловно** (`0x1E4B0BE`: `c8 2d f7 99` →
  `40 21 80 00`). Такой вариант делает позиции в NS по проводу, но ломает
  BT DS4/Android: статус `0x0D` бывает у любой беспроводной сессии, когда
  проводной режим был NS, и в DS4-энкодер уезжает свитчевая пара
  (низ → Circle, право → Cross). Проверено на железе.
* Не искать «защёлку» в `0xEBCC/0xEBCD`: `0xEBCD` — индекс анимации подсветки
  (`FUN_01e39d46` кладёт туда `0x15352`, клэмп 4→0; `0x15352` — 0..4 по таблице
  `0x1E5AA40`), `0xEBCC` — счётчик кадров/фаза того же движка
  (`FUN_01e44796`, растёт до 99 и переключает анимацию). `FUN_01e44796`
  собирает 5 зон RGB в `0xF4C1/0xF4D0`, а не карту кнопок. Индекс активного
  профиля — `0xEC02`/`0xEC0C` (из EEPROM `0x1600`). Патчи писателей `0xEBCD`
  (`0x1E39E32`, `0x1E44CE2`) поэтому и не давали эффекта.
* Не «сначала кабель в NS»: это ровно та зависимость, которую патч убирает.

## 5. Сборка образа

Всё, что ниже, одной командой (сама проверит sha256 стока, соберёт пещеру,
пропатчит `app.bin`, прогонит `mkufw build/verify` и сверит оба хеша с
зашитым образом):

```sh
tools/build-bt-ns-v2.sh [STOCK.flash.bin] [OUT.flash.bin]
# по умолчанию: c2fw/backups/stock-flash-20261130.bin
#               и ./stock-bt-ns-v2.flash.bin
```

Нужны стоковый образ пада и тулчейн из `c2fw/` (`c2fw/setup.sh` скачивает
тулчейн и `jl-uboot-tool`, создаёт `.jlpy`; всё это в `.gitignore`).

```sh
# 1. пещера: собрать и слинковать по адресам
mkdir -p /tmp/c2-patch && cd /tmp/c2-patch
cat > piece.s <<'EOF'
.section .entry,"ax"
  goto cave
.section .cave,"ax"
cave:
  r1 = 60320
  r1 = b[r1+73] (u)
  if (r1 > 13) goto old
  r2 = 10924
  r2 = r2 & (1 << r1)
  if (r2 != 0) goto wl
  r2 = 12
  if (r1 != r2) goto old
  goto pos
wl:
  r1 = 42016
  r1 = b[r1+0] (u)
  if (r1 != 4) goto old
pos:
  r0 = 1
  rts
old:
  r1 = 60320
  goto back
.set back, 0x1E4B09A
EOF
cat > link.ld <<'EOF'
SECTIONS {
  . = 0x1E4B094;  .entry : { *(.entry) }
  . = 0x1E72020;  .cave  : { *(.cave)  }
}
EOF
B=~/Projects/own/gamesir-connect/c2fw/fw-re/jl-toolchain
$B/common/bin/clang --target=pi32v2 -c piece.s -o piece.o
$B/pi32v2/bin/ld -T link.ld piece.o -o piece.elf
$B/pi32v2/bin/objdump -d --triple=pi32v2 piece.elf    # сверить байты

# 2. вставить в app.bin (смещения: flash - 0x1E00120)
#    0x1E4B094 -> 0x4AF74 (6 байт), 0x1E72020 -> 0x71F00 (len cave)

# 3. собрать контейнер и проверить
cd ~/Projects/own/gamesir-connect
c2fw/fw-re/.jlpy/bin/python c2fw/fw-re/mkufw.py build \
  c2fw/backups/stock-flash-20261130.bin CUSTOM_app.bin OUT.flash.bin
c2fw/fw-re/.jlpy/bin/python c2fw/fw-re/mkufw.py verify OUT.flash.bin CUSTOM_app.bin
```

`mkufw.py` пересчитывает CRC контейнера и региона и перешифровывает область
(chipkey `0xFFFF`); `verify` обязан сказать `app.bin == expected app: True`.

## 6. Прошивка и откат

Рут нужен только на `/dev/sg` (бутлоадер JieLi — SCSI-generic).

```sh
# пад на кабеле, в XInput (в NS-режиме сток не шьётся)
pkexec c2fw/fw-re/jlflash.sh write OUT.flash.bin  # сам входит в бутлоадер,
                                                  # пишет, читает назад и сверяет
pkexec c2fw/fw-re/jlflash.sh write c2fw/backups/stock-flash-20261130.bin  # откат
```

## 7. Приёмка

Замер по evdev (`tools/ns-watch.py`), по одному нажатию:
низ, право, верх, лево.

| сценарий | ожидание |
|---|---|
| проводной XInput | 304 (A), 305 (B), 308 (Y), 307 (X) — как в стоке |
| проводной NS | 304, 305, 307, 308 |
| BT NS (в том числе сразу после загрузки в проводном XInput) | 304, 305, 307, 308 |
| BT DS4 после проводного NS | 304 (Cross), 305 (Circle), 307 (Triangle), 308 (Square) |

Ключевой тест — третий: до патча он даёт 305/304/308/307.

## 8. Проверенные артефакты

```
stock-bt-ns-v2.flash.bin   sha256 2a168f52f261b6f9f28359e7e6c6727a60727f7e748a7b42af78e5e357f66da9
app-bt-ns-v2.bin           sha256 9fcb6ebd8c9efddacb33494497c4daecac8cb6b81ff7f52ceffa1e949b2e6577
stock-ns-positional.flash.bin  c2ce764e…  (только проводной NS, хвост геттера безусловный)
stock-flash-20261130.bin   9d0ca7a113dab1eb8ba50503aab7129721994560f8ce7677c5ba102af86f623d
```

Проверено 01.12: `tools/build-bt-ns-v2.sh` из этого стока воспроизводит оба
v2-файла байт-в-байт (4.9 с, `mkufw.py verify` OK). Оба v2-файла скопированы в
`c2fw/backups/` (в `.gitignore`, переживают ребут);
`app-bt-ns-v2.bin` — то, что подаётся в `mkufw.py build`, `.flash.bin` — готовый
контейнер для `jlflash.sh write`.

Образ v2: `mkufw.py verify` OK, app dcrc `0x584C`, записан и проверен
(`WRITE VERIFIED`), на железе пройдены все четыре строки таблицы §7.
