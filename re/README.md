# re/ — вспомогательные скрипты для разбора прошивки

`ghidra-scripts/` — Java-скрипты для headless Ghidra (Python в headless не
работает без PyGhidra). Кладутся в `-scriptPath` и вызываются через
`-postScript`:

- `DumpC.java <addr...>` — декомпилировать функции, содержащие адреса.
- `MakeDump.java <addr...>` — то же, но при отсутствии функции делает
  `DisassembleCommand` + `CreateFunctionCmd` (нужно для pi32v2: границы
  функций часто не создаются автоматически).
- `DumpRefs.java <addr...>` — все ссылки на адрес и декомпиляция функций,
  откуда они идут.

Пример (пути — из `docs/stock-firmware-patching.md`, §7):

```sh
docker run --rm \
  -v "$PWD/../c2-open-firmware/..":/x:ro \
  -v /tmp/opencode/ghidra-work:/work \
  -v /tmp/opencode/ghidra-jieli/ghidra-jieli-refs-pull-1-head:/opt/ghidra/Ghidra/Processors/JieLi:ro \
  --entrypoint bash tempotec-ghidra -lc \
  '/opt/ghidra/support/analyzeHeadless /work p2 -process app.bin -noanalysis \
     -scriptPath /work -postScript MakeDump.java 0x1E6A386'
```

Скрипты зависят только от стандартного API Ghidra (`DecompInterface`,
`FunctionManager`).
