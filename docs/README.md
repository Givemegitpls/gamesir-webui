# Документация GameSir Connect для Linux

Индекс файлов `docs/`. Основное описание вебапки — в [`../README.md`](../README.md);
здесь всё, что касается прошивки пада, железа и Reverse Engineering.

Правило: **актуальные факты и инструкции — в руководствах и справочниках;
хронология и планы — в «Истории»**. У каждой группы статус в шапке файла.
Если факт из истории противоречит руководству — верить руководству.

## Руководства

| файл | о чём |
|---|---|
| [`build-firmware.md`](build-firmware.md) | как получить модифицированную прошивку: правовая рамка (образы не распространяются, только патчи), одна команда на цель, прошивка, откат, восстановление |
| [`stock-bt-abxy-patch.md`](stock-bt-abxy-patch.md) | **фикс Nintendo-раскладки**: позиционная ABXY в режиме Switch, в том числе по Bluetooth (сток V3.52) |
| [`steam-input.md`](steam-input.md) | **режим Steam Input (SInput, `2E8A:10C6`)**: что даёт, как собрать/прошить, требования к хосту, проверка в Steam, ограничения |
| [`incident-20261210-bt-hook.md`](incident-20261210-bt-hook.md) | как был получен кирпич (пещера в boot-RAM блоке) и чем восстанавливали. **Читать до любых патчей кода** |
| [`../tools/recovery/README.md`](../tools/recovery/README.md) | восстановление пада, который не поднимает USB (USB_KEY на RP2040) |

## Справочники

| файл | о чём |
|---|---|
| [`bt-sinput.md`](bt-sinput.md) | внутренности SInput по Bluetooth: карта адресов, буферы, bonding, SDP/MTU, частота, грабли |
| [`bt-acl-tx-research.md`](bt-acl-tx-research.md) | разбор BT ACL TX в стоке: почему ~100 Гц и где предел |
| [`stock-firmware-patching.md`](stock-firmware-patching.md) | конвейер изучения и патча стока V3.52: разбор контейнера, дизасм, где что лежит |
| [`cyclone2-findings.md`](cyclone2-findings.md) | внешние данные по железу, раскладке Switch, задержке (чужие замеры) |
| [`cyclone2-re-projects.md`](cyclone2-re-projects.md) | индекс сторонних проектов по прошивке и конфигу |
| [`../.opencode/NOTES.md`](../.opencode/NOTES.md) | первичный журнал сессий: все замеры, адреса и отрицательные результаты |
| [`../tools/sinput/README.md`](../tools/sinput/README.md) | SInput: файлы в `tools/sinput/`, карта патчей и раскладка пещер |
| [`../re/README.md`](../re/README.md) | Ghidra-скрипты для разбора `app.bin` |
| [`../c2fw/NOTICE.md`](../c2fw/NOTICE.md) | что в `c2fw/` вендорское/чужое и что скачивается `setup.sh` |

## История (хронология и планы, не инструкции)

| файл | когда | о чём |
|---|---|---|
| [`firmware-study-roadmap.md`](firmware-study-roadmap.md) | 30.11 | план изучения прошивки |
| [`handoff-20261130.md`](handoff-20261130.md) | 30.11 | передача состояния |
| [`sinput-mode-plan.md`](sinput-mode-plan.md) | 10.12 | разбор и план SInput вместо DS4 (USB-скелет) |
| [`handoff-20261212-bt-sinput.md`](handoff-20261212-bt-sinput.md) | 12.12 | передача: SInput по BT |
| [`handoff-20261213-bt-sinput.md`](handoff-20261213-bt-sinput.md) | 13.12 | передача: продолжение BT SInput |
| [`handoff-20261221-bt-sinput.md`](handoff-20261221-bt-sinput.md) | 21.12 | передача: bonding и identity |
| [`bt-sinput-investigation.md`](bt-sinput-investigation.md) | 11.12 | сводка первых попыток BT SInput (тупики) |
