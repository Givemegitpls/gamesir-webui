# Как получить модифицированную прошивку

Практическое руководство: из своего стока V3.52 собрать пропатченный образ
Cyclone 2 одной командой, прошить и при необходимости откатить. Технические
подробности патчей — в [`stock-bt-abxy-patch.md`](stock-bt-abxy-patch.md)
(NS-раскладка) и [`steam-input.md`](steam-input.md) (режим SInput).

## 0. Позиция по образам и правам

- Прошивка Cyclone 2 — вендорский бинарник. В этом репозитории **нет ни
  стоковых, ни пропатченных образов**: `*.flash.bin`, `c2fw/backups/`,
  вендорские `.fwpkg` перечислены в `.gitignore` и остаются локальными
  файлами разработчика (см. `c2fw/NOTICE.md`).
- Вместо образов публикуются **исходники патчей и скрипты**, которые
  применяются к стоку на твоей машине. Один и тот же скрипт даёт один и тот
  же образ побайтово (sha256 в таблице ниже), поэтому проверять и
  распространять можно сам скрипт и его хеш, а не образ.
- Сток берётся одним из двух способов: снять со своего пада
  (`jlflash.sh read`, §1) или взять обновление у GameSir. Второе — вне этого
  репозитория; обе инструкции исходят из того, что образ уже лежит у тебя на
  диске.
- Патчи привязаны к стоку **V3.52** (`9d0ca7a1…`). Скрипты сверяют sha256
  входа (и байты в точках правки) и отказываются патчить другой образ —
  вслепую ничего не пропишется.
- Тулинг `c2fw/` (Apache-2.0, из `mchaudhary/c2-open-firmware`) лежит в
  репозитории; JieLi-тулчейн и `jl-uboot-tool` скачиваются `c2fw/setup.sh`
  и в git не попадают.

## 1. Один раз: тулинг и свой сток

```
cd ~/Projects/own/gamesir-connect
c2fw/setup.sh
```

Качает JieLi-тулчейн (136 МБ, sha-pinned) и `jl-uboot-tool` (pinned commit),
создаёт `c2fw/fw-re/.jlpy`. Запускать от себя, не через `sudo`; повторный
запуск ничего не ломает. Если PyPI недоступен, `setup.sh` сам пробует
зеркало (можно задать `PIP_INDEX_URL`).

Снять текущий образ (root нужен только на `/dev/sg`; пад на кабеле в XInput,
светодиод HOME зелёный):

```
sudo c2fw/fw-re/jlflash.sh enter pad
sudo c2fw/fw-re/jlflash.sh read ~/c2-current.flash.bin
ls -l ~/c2-current.flash.bin                         # 487424 байта (0x77000)
sha256sum ~/c2-current.flash.bin
c2fw/fw-re/.jlpy/bin/python c2fw/fw-re/mkufw.py verify ~/c2-current.flash.bin
```

Этот файл — твой бэкап для отката. Если `read` не идёт, `jlflash.sh enter pad`
сам перебирает способы входа в бутлоадер; крайний случай — зажать
**Home + Options** и вставить кабель. `read` оставляет пад в бутлоадере:
вернуть его можно `sudo c2fw/fw-re/jlflash.sh reset` или передёрнув кабель.

Чистый сток V3.52 — `9d0ca7a113dab1eb8ba50503aab7129721994560f8ce7677c5ba102af86f623d`.
Если твой дамп даёт другой sha — это другая версия прошивки; патчи к ней не
подготовлены.

## 2. Что собрать и какой командой

Обе команды берут сток и пишут готовый образ; на каждом шаге проверяются
sha256 входа и `mkufw.py verify`, в конце сверяется sha результата с
проверенным на железе.

| что | команда | результат | sha256 образа |
|---|---|---|---|
| NS-раскладка ABXY (позиционная в Switch, и по проводу, и по BT) | `tools/build-bt-ns-v2.sh STOCK OUT.flash.bin` | `stock-bt-ns-v2.flash.bin` | `2a168f52f261b6f9f28359e7e6c6727a60727f7e748a7b42af78e5e357f66da9` |
| режим Steam Input (SInput `2E8A:10C6`, USB + BT + гироскоп; NS-фикс уже внутри) | `tools/build-sinput-bt.sh STOCK OUT.flash.bin` | `stock-sinput-bt.flash.bin` | `cc187400e4979dfa6065734a4bc48d47f2906e3a811fd21aaa28a786680bb11e` |

Без аргументов: `STOCK` = `c2fw/backups/stock-flash-20261130.bin`,
`OUT` — рядом с текущим каталогом (`stock-bt-ns-v2.flash.bin` /
`stock-sinput-bt.flash.bin`).

```
tools/build-bt-ns-v2.sh ~/c2-current.flash.bin ~/c2-ns-abxy.flash.bin
tools/build-sinput-bt.sh ~/c2-current.flash.bin ~/c2-sinput.flash.bin
```

Оба скрипта пересобирают образ с нуля из твоего стока, поэтому повторяемы:
один сток и одни исходники дают тот же sha. У `build-sinput-bt.sh` цепочка
из шести шагов (ABXY v2 → USB-скелет → BT-identity → bonding → state/IMU →
SDP); при расхождении sha он останавливается, делает промежуточные образы
видимыми (`KEEP=1`) и печатает каталог.

`tools/build-sinput-skeleton.sh` отдельно — диагностический USB-скелет
SInput без BT; в качестве конечной прошивки не нужен.

## 3. Прошить

Пад на кабеле в **XInput** (светодиод HOME зелёный): в NS/DS4 сток не
шьётся. `write` сам входит в бутлоадер (вендорская HID-команда `0F 17 55 88`),
пишет образ, читает назад, сверяет (`WRITE VERIFIED`) и сбрасывает пад.

```
pkexec c2fw/fw-re/jlflash.sh write ~/c2-sinput.flash.bin
```

Если пад в бутлоадер не перешёл — `sudo c2fw/fw-re/jlflash.sh enter pad`
(или Home + Options при вставленном кабеле). После прошивки образ SInput
занимает место проводного DS4-режима: пад стартует в XInput, для SInput
переключи пад **View + Menu** (~2 с) до синего светодиода
(`2e8a:10c6`), см. [`steam-input.md`](steam-input.md).

## 4. Откат и восстановление

```
pkexec c2fw/fw-re/jlflash.sh write ~/c2-current.flash.bin          # свой бэкап
# или любой проверенный сток:
pkexec c2fw/fw-re/jlflash.sh write c2fw/backups/stock-flash-20261130.bin
```

- После прошивки модифицированной прошивки пад по Bluetooth стирает bond:
  перед подключением сделай `bluetoothctl remove <MAC>` + pairing (§
  [`steam-input.md`](steam-input.md), «Хост»).
- Пад не поднимает USB и не входит в бутлоадер — это кирпич из-за кода в
  boot-RAM блоке. Причина и разбор: [`incident-20261210-bt-hook.md`](incident-20261210-bt-hook.md);
  путь восстановления (ROM USB key на RP2040) —
  [`tools/recovery/README.md`](../tools/recovery/README.md). Патчи из этого
  репозитория в boot-RAM блок не пишут; правило — не писать код в
  `0x1E67430..0x1E72B20`.

## 5. Известные артефакты

Локальные файлы разработчика (`c2fw/backups/`, в git не идут):

| файл | sha256 | что |
|---|---|---|
| `stock-flash-20261130.bin` | `9d0ca7a1…` | чистый сток V3.52, снятый с пада |
| `stock-bt-ns-v2.flash.bin` | `2a168f52…` | NS ABXY v2 |
| `stock-btid-ds4-bond3-state-sdp-imu.flash.bin` | `cc187400…` | SInput USB+BT+IMU (то, что собирает `build-sinput-bt.sh`) |
| `stock-btid-ds4-bond3-state-sdp.flash.bin` | `af02e4c3…` | SInput BT без IMU (предыдущая рабочая) |
| `stock-btid-ds4-bond3.flash.bin` | `99027a0a…` | SInput BT identity + bonding, кадры ещё стоковые |
| `stock-btid-ds4-bond3-state.flash.bin` | `4e4be700…` | SInput BT state без IMU/SDP-фикса |
| `full-20261210.bin` | — | полный чип 1 МБ (страховка) |

Промежуточные образы из `c2fw/backups/` и назначение отдельных скриптов
описаны в [`../tools/sinput/README.md`](../tools/sinput/README.md).
