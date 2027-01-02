# BT ACL TX в стоковой V3.52: разбор пути отправки (27.12.2026)

Справочник (отчёт сабагента, read-only разбор дизасма и SDK; репозиторий не
менялся). Короткий вывод — в [`bt-sinput.md`](bt-sinput.md), раздел «Частота
по BT»; индекс — [`README.md`](README.md).

# Stock V3.52 BT ACL TX / 8.6 ms block research

Scope: read-only disassembly/static analysis of the stock V3.52 app image and
SDK libraries. No repo files were modified. All claims below are tagged with
the source of evidence; items marked **inference** or **unverified** are not
hardware-proven.

Primary files used:

- `/tmp/opencode/re/pad.dis` — full stock V3.52 app disassembly.
- `/tmp/opencode/re/pad.elf` — ELF used for address/file-offset cross-checks.
- `/tmp/opencode/matches.tsv` — function/address name matches against SDK code.
- `/home/alex/Projects/own/fw-AC63_BT_SDK/apps/hid/modules/bt/app_comm_edr.c`
  and `include_lib/system/os/os_api.h` — SDK behavior for snprintf/sniff/OS.
- `/home/alex/Projects/own/c2-open-firmware/firmware/src/core/gp_bt.c`
  and `firmware/sdk/patch_sdk.py` — c2-open reference path and sniff config.
- `/tmp/opencode/aclwork/hci_vendor/hci_vendor.c.o.dis`,
  `/tmp/opencode/aclwork/lmp_rxtx/lmp_rxtx.c.o.dis` — SDK bitcode compiled for
  comparison with stock functions.

## 1. Bottom line

1. **The stock BR/EDR ACL TX path already exists and is multi-buffered.**
   For a classic ACL packet (`HCI type 2`), the stock trampoline
   `0x1E032A0` -> `0x1E03720` dispatches to:
   - `0x1E09186` / `0x1E07A1A` only when `ll_link_for_handle()` finds an
     `ll_hdl` link (the LE/LL table; handles `0x50..0x5F`), and
   - `0x1E0F29A` (`lmp_hci_send_packet_standard`) when `lmp_conn_for_handle()`
     finds the classic LMP connection.
   Evidence: disasm `0x1E03720..0x1E037AE` (`if r0==2`, `ll_link_for_handle`
   at `0x1E03776`, `lmp_conn_for_handle` at `0x1E0379E`, tail branches at
   `0x1E03780` and `0x1E037AA`); `0x1E06516` `ll_link_for_handle` iterates
   the `ll_hdl` table at `127972` (`b[+34]` link count, list at `+36`, handle
   field at link `+248`); `0x1E07DB2..0x1E07DE8` allocates those handles as
   `0x50..0x5F`; `0x1E0963E` `lmp_conn_for_handle` iterates the classic LMP
   table at `128808`, stride `232`, handle at `conn+176`.

2. **The classic path `0x1E0F29A` copies the packet into a TX bulk pool and
   queues it asynchronously.** It does not have the per-report
   `conn+260` / `os_time_dly(1)` wait loop that `0x1E07A1A` has.
   Evidence: disasm `0x1E0F29A..0x1E0F2EE`; exact matching instruction
   sequence to SDK `lmp_rxtx.c.o` `lmp_hci_send_packet_standard` at offset
   `0x26C` (`/tmp/opencode/aclwork/lmp_rxtx/lmp_rxtx.c.o.dis`); calls
   `bredr_tx_bulk_alloc` (`0x1E16E76`), copies `buf+4` of length `len-4` to
   `lbuf+28`, and calls `link_conn_tx_bulk_avaiable` (`0x1E1209E`) with
   `r0 = [lmp_conn+204]`.

3. **The ~8.6–8.8 ms block is consistent with TX-pool exhaustion blocking in
   `bredr_tx_bulk_alloc` (`0x1E16E76`), not with a fixed per-report delay.**
   When `lbuf_alloc` fails and the CPU is in a normal thread context with IRQs
   enabled, `bredr_tx_bulk_alloc` calls `os_sem_pend(0x10290, 0)` at
   `0x1E16EC6`, where timeout `0` means wait forever (`os_api.h:278` and
   comments: "0表示一直等待"). `bredr_tx_bulk_free` (`0x1E16FA0`) posts
   `0x10290` at `0x1E16FE0..0x1E16FE6` when a buffer is released
   (`b[lbuf+5] & 0x20 == 0`). Under a forced 500 Hz gate, the TX pool fills
   and every subsequent state send waits for one free buffer; at the observed
   ~113–116 Hz drain rate that is **~8.6–8.8 ms per send**. This is
   backpressure from the radio/controller TX pace, not a per-call fixed sleep.
   Evidence: disasm `0x1E16E76..0x1E16EE8` (alloc + wait loop),
   `0x1E16FA0..0x1E16FEA` (free + sem post), `0x1E171A0..0x1E17238` (pool
   initialization); measurements in `.opencode/NOTES.md:1590-1608` and
   `docs/bt-sinput.md:160-178`.

4. **The stock image does not have a strictly non-blocking ACL TX API at the
   `0x1E0F29A` level, but its lower-level primitives can make one safely.**
   `lbuf_alloc` (`0x1E17D02`) itself is non-blocking (returns NULL on failure;
   it only disables local IRQs while scanning the free list), and
   `link_conn_tx_bulk_avaiable` (`0x1E1209E`) is asynchronous (IRQ-guarded list
   insert + handler call, no wait). The blocking is only the retry/wait wrapper
   in `bredr_tx_bulk_alloc`. A small cave helper that calls `lbuf_alloc`
   directly, initializes the lbuf exactly like `0x1E16EDA..0x1E16EE6`, copies
   the ACL payload, and calls `link_conn_tx_bulk_avaiable` gives a true
   drop-on-full non-blocking state TX path.
   Evidence: disasm `0x1E17D02..0x1E17DF0` (`lbuf_alloc`, no wait),
   `0x1E1209E..0x1E12164` (`link_conn_tx_bulk_avaiable`), and
   `0x1E0F29A..0x1E0F2EE` for the exact field setup/enqueue contract.

5. **Secondary limiter: the 25 ms idle gaps are very likely device/link-layer
   sniff or equivalent power scheduling, not the sender loop itself.**
   `bt-small.txt`/`bt-slow.txt`/`bt-80c.txt` show 0–8 ms bursts followed by
   repeated 25 ms gaps. SDK `app_comm_edr.c` has device-initiated sniff
   (`SNIFF_ENABLE 1`), and c2-open explicitly disables it
   (`patch_sdk.py:354-363`) with the comment that it capped the link. The
   exact stock app sniff configuration/entry point has **not** been located
   in the stock app image yet; this is a secondary limiter to investigate after
   the non-blocking TX patch is in place.

## 2. Trampoline and dispatch: which path does a BR/EDR state frame take?

### 2.1 Trampoline `0x1E032A0`

- `0x1E032A0` loads the function pointer at `125360` (`0x1E9B0`, set to
  `0x1E03720` by `0x1E03692`), then tail-calls it with:
  - `r0 = 2` (HCI ACL transport type),
  - `r1 = buf`,
  - `r2 = len`.
  Evidence: disasm `0x1E032A0..0x1E032AE`; `0x1E03692` sets
  `[125360] = r0`; docs `docs/bt-sinput.md:170-171` confirm the trampoline
  arguments `(2, buf, len)`.
- The state buffer `0x0012142` contains:
  - `[0..1]` HCI ACL handle + PB flags (`from 0x10AF4/0x10AF5, +0x20`),
  - `[2..3]` ACL dlen,
  - `[4..5]` L2CAP len,
  - `[6..7]` CID,
  - `[8..]` HIDP payload.
  Evidence: stock builder `0x1E48BAA..0x1E48C26`; docs
  `docs/bt-sinput.md:50-68`.

### 2.2 Handler `0x1E03720`, ACL (`r0 == 2`) branch

At `0x1E03768..0x1E037AA`:

1. `r1=0, r0=buf`; `call 0x1E52A70` -> 16-bit read at `buf+0`.
2. `r0 = handle & 0xFFFF0FFF` -> `r6`.
3. `call 0x1E06516` (`ll_link_for_handle`).
   - If non-NULL: tail goto `0x1E09186` (the LL/LE path).
4. If NULL: `call 0x1E0963E` (`lmp_conn_for_handle`).
   - If non-NULL: tail goto `0x1E0F29A` with `r0=buf, r1=len`.
   - If NULL: call `0x1E0F2F0` and log failure.

Evidence: disasm `0x1E03720..0x1E037BE`.

### 2.3 Why the live classic gamepad goes through `0x1E0F29A`

- The gamepad connection is classic BR/EDR: `btmon` logs show
  `HCI Event: Connect Complete (0x03)` and `> BR-ACL: Handle 256 ...`; see
  `/tmp/opencode/bt-now.txt` around lines 144488, 888729-888734.
  **Evidence:** live capture.
- The `ll_hdl` table used by `ll_link_for_handle` (`0x1E06516`) is the LE/LL
  link table:
  - it is initialized/used by the LE code around `0x1E0831A`, which also
    references `le_hw_send_packet_high` / LE link callbacks,
  - entries are created only via `0x1E07DB2`, called from the LE link event
    handlers at `0x1E07EC2` and `0x1E08C18`,
  - it allocates handles `0x50..0x5F` (`r6 | 0x50`) from a 16-bit bitmask at
    `127972+32` and increments the count at `127972+34`.
  Evidence: disasm `0x1E06482` (init), `0x1E07DB2..0x1E07DE8` (handle
  allocation), `0x1E07EA2..0x1E07F1C` and `0x1E08BF4..0x1E08C44`
  (LE event handlers), `0x1E0831A..0x1E08546` (LE link setup/callbacks).
- The classic LMP table is separate: `lmp_conn_for_handle` (`0x1E0963E`)
  scans two 232-byte entries at `128808`, checks `h[conn+176]`. The classic
  HCI path at `0x1E0379E` explicitly calls it after the LL lookup returns NULL.
- Therefore a BR/EDR ACL state frame takes
  `0x1E032A0 -> 0x1E03720 -> 0x1E0F29A`. It does **not** enter
  `0x1E09186` / `0x1E07A1A`.
  **Inference from the branch conditions + table evidence; hardware
  instrumentation not available in this read-only task.**

### 2.4 Note on the earlier `0x1E09186` / `0x1E07A1A` hypothesis

- `0x1E09186..0x1E091A6` only reads `buf+0` and `buf+2` and tail-calls
  `0x1E07A1A`.
- `0x1E07A1A` immediately calls `ll_link_for_handle(handle)`; if that returns
  NULL it exits at `0x1E07A28`. Its wait loop at `0x1E07A60..0x1E07A6A` waits
  on the per-LL-link list at `conn+260` via `os_time_dly(1)`, and its TX path
  `0x1E0538C` uses `hw_dma_push` and `__set_le_prio` (LE/LL controller DMA).
- **Discrepancy with the old handoff note:** `.opencode/NOTES.md:1562-1564`
  says a direct `0x1E09186` call still produced frames. Given the above, a
  BR/EDR handle with no LE link cannot pass `ll_link_for_handle`, so that
  observation should be re-checked; possibly it observed frames from another
  branch (or an LE link existed). Do not build the 250 Hz patch on the old
  `0x1E07A1A` wait-loop assumption without re-measuring `ll_link_for_handle`
  and the actual branch taken.
- Evidence: disasm `0x1E09186..0x1E091A6`, `0x1E07A1A..0x1E07ACA`,
  `0x1E0538C..0x1E05404`; old note `.opencode/NOTES.md:1557-1564`.

## 3. Classic TX path `0x1E0F29A` and the blocking allocator

### 3.1 `0x1E0F29A` (`lmp_hci_send_packet_standard`)

Exact behavior (disasm `0x1E0F29A..0x1E0F2EE`; SDK source-order match
`lmp_rxtx.c.o.dis` offset `0x26C`):

1. `handle = read16(buf+0) & 0xFFFF0FFF`;
   `conn = lmp_conn_for_handle(handle)` (`0x1E0963E`).
   - If NULL: return 0 (no packet allocated/sent).
2. `acl_payload_len = len - 4` (`r7 = r6 - 4`, where `r6` is total ACL packet
   length passed as `r1`).
3. `lbuf = bredr_tx_bulk_alloc(acl_payload_len)` (`0x1E16E76`).
   - If NULL: return 0 silently (no status propagated to caller).
4. `memcpy(lbuf + 28, buf + 4, acl_payload_len)` via helper `0x21127A8`.
5. Set lbuf header:
   - `h[lbuf + 12] = 0` (sent offset/remaining tracking),
   - `h[lbuf + 10] = acl_payload_len` (payload length),
   - `b[lbuf + 3] = 11` (type/flags value used by this stack),
   - `b[lbuf + 6] = 1` if `(b[buf+1] & 0xF0) == 0x10`, else `2`.
   For stock HID state frames `b[buf+1]` has PB flag `0x20`, so `b[lbuf+6]=2`.
6. `link_conn_tx_bulk_avaiable([conn + 204], lbuf)` (`0x1E1209E`).
   - Note: stock passes the pointer stored at `conn+204`, not `conn` itself.
     c2-open has offset `+220` because its build has a different struct layout;
     do not copy that offset to stock.
7. Returns 0.

Evidence: disasm `0x1E0F29A..0x1E0F2EE`; exact sequence comparison with
`/tmp/opencode/aclwork/lmp_rxtx/lmp_rxtx.c.o.dis` at `0x26C..0x2C2`.

### 3.2 `bredr_tx_bulk_alloc` (`0x1E16E76`)

- Pool handle: `[60320 + 463*4]` = `[0xEBA0 + 0x73C]` = `[0xF2DC]`.
- Calls `lbuf_alloc(pool, acl_len + 28)` (`0x1E17D02`); note
  `bredr_tx_bulk_alloc` adds 28 at `0x1E16E78` (`r5 = r0 + 28`), then
  `lbuf_alloc` itself adds its own 28-byte allocator header.
- On success: zeroes 28 bytes of the lbuf header, sets self-referential
  list pointers at `lbuf+16` and `lbuf+20`, returns `lbuf`.
- On failure (`r0 == 0`):
  ```
  if ((icfg & 0x300) != 0x300) goto fail_return_null;  // IRQs not enabled
  if ([0x10F1A8] == 6)        goto fail_return_null;  // inside local_irq_disable
  if ((icfg & 0xFF) != 0)     goto fail_return_null;  // in IRQ context
  call log/puts;
  os_sem_pend(0x10290, 0);    // timeout 0 = wait forever
  if (ret == 0) goto retry_allocation;
  return NULL;
  ```
- `0x10F1A8` is set to `6` by `local_irq_disable` (`0x1E6F64A..0x1E6F652`)
  and cleared to `0` by `local_irq_enable` (`0x1E6F666..0x1E6F67A`), so in
  the normal `joypadtask` thread context (IRQs enabled, not in IRQ, not in
  explicit local-IRQ critical section) the wait branch is active.
- Evidence: disasm `0x1E16E76..0x1E16EE8`, `0x1E6F64A..0x1E6F67A`;
  `os_api.h` documentation for `os_sem_pend`: timeout `0` waits forever.

### 3.3 Pool size / buffer count

`0x1E171A0` initializes two lbuf pools:

- `[0xEBA0 + 463*4]` (`[0xF2DC]`) = `0x1AD8C` (109964), total size
  `0x1B98C - 0x1AD8C = 0xC00` (3072 bytes). This is the TX bulk pool used by
  `bredr_tx_bulk_alloc` (index 463).
- `[0xEBA0 + 461*4]` (`[0xF2D4]`) = `0x1B98C` (113036), total size
  `0x1E98C - 0x1B98C = 0x3000` (12288 bytes). This is the RX bulk pool
  (index 461).
- Pool header occupies 44 bytes (`0x1E17DF2`: `r4 = r3 + 44`), so TX pool free
  bytes = `3072 - 44 = 3028`.
- `lbuf_alloc` block size for a request `r1` is
  `align4(r1 + 28)` (it adds a 28-byte allocation header and aligns to 4;
  `0x1E17D02..0x1E17D28`). `bredr_tx_bulk_alloc` requests `r1 = acl_len + 28`.
  Therefore total bytes per packet = `align4(acl_len + 56)`.
  - Old stock HIDP 65 bytes -> ACL dlen = L2CAP 4 + 65 = 69:
    `align4(69 + 56) = align4(125) = 128` bytes; `3028 / 128 = 23` buffers.
  - Compact SInput HIDP 20 bytes -> ACL dlen = 24:
    `align4(24 + 56) = 80` bytes; `3028 / 80 = 37` buffers.
- Evidence: disasm `0x1E171A0..0x1E17238`, `0x1E17D02..0x1E17DE8`,
  `0x1E17DF2..0x1E17E58`; current frame sizes in
  `tools/sinput/sinput_bt.c:20-24` and `docs/bt-sinput.md:180-198`.

### 3.4 Completion/free path

- `link_conn_tx_bulk_avaiable` (`0x1E1209E`) inserts the lbuf into per-link
  queue lists (at `link+204` / `link+212`) under `local_irq_disable`; if the
  link/queue is invalid it calls `bredr_tx_bulk_free` and drops the buffer.
- `connection_tx_handler` (`0x1E11C66`) drains/feeds controller TX and calls
  `bredr_tx_bulk_free` at `0x1E11DC6` (and from other error/cleanup paths,
  e.g. `0x1E12124`, `0x1E1213A`).
- `bredr_tx_bulk_free` (`0x1E16FA0`) calls `lbuf_free` (`0x1E17E7C`) and, if
  `b[lbuf+5] & 0x20 == 0`, posts semaphore `0x10290` via
  `os_sem_post` (`0x1E16FE0..0x1E16FE6`).
- Evidence: disasm `0x1E1209E..0x1E12164`,
  `0x1E11C66..0x1E11F3E`, `0x1E16FA0..0x1E16FEA`.

### 3.5 Why this produces the observed measurements

- **Gate forced open (500 attempts/s):** pool fills to its limit (23 buffers
  for old 65-byte HIDP; 37 for compact) and then each attempted send hits
  `os_sem_pend(0x10290, 0)`. Each free/PDU from the controller unblocks one
  send, so the app runs at the controller/link drain rate (~113–116 Hz in the
  old-frame measurement, ~8.6–8.8 ms per send). This matches
  `.opencode/NOTES.md:1594-1603` without needing a per-report fixed sleep.
- **Stock gate ~108 Hz with old 65-byte frames:** app attempts slightly faster
  than the ~102–105 Hz radio drain, so the 23-buffer pool stays near full and
  host command replies wait behind ~285 ms of queued state frames
  (`.opencode/NOTES.md:1650-1677`, `docs/bt-sinput.md:215-238`). The latency is
  the pooled ACL queue, not a single in-flight report.
- **Compact 24-byte frames:** pool capacity rises to 37 and the radio keeps up
  better, so the queue stops growing and latency drops. The measured
  ~100–123 Hz then reflects the stock gate and/or the 25 ms idle/sniff gaps,
  not a fixed 8.6 ms send primitive.
- **Inference:** the exact fraction of the 8.6–8.8 ms that is radio drain vs
  sniff/controller scheduling is not separated by the current measurements.
  A hardware test that instruments `lbuf_alloc` return/free counts or counts
  drops is needed to split them.

## 4. Secondary limiter: 25 ms gaps / sniff

Evidence:

- `bt-small.txt` (compact 24-byte ACL frames): 1446 state ACL frames over
  11.72 s = 123.4 Hz average; 90th-percentile gap 25.01 ms; first gaps show
  bursts of 0–5 ms then repeated 25 ms silences.
  `bt-slow.txt`: 858 frames/11.92 s = 72.0 Hz; 301 gaps rounded to 25 ms.
  `bt-80c.txt`: 1260 frames/11.97 s = 105.2 Hz; 113 gaps at 25 ms.
  `/tmp/opencode/bt-small.txt`, `/tmp/opencode/bt-slow.txt`,
  `/tmp/opencode/bt-80c.txt` (parsed with a script over `> ACL: Handle` lines).
- Host-side link policy observed in `/tmp/opencode/bt-now.txt` around
  `888729-888754` is `0x0005` = Enable Role Switch + Enable Sniff Mode, so
  sniff is permitted. Note this is the **host controller's** link policy, not
  proof that the pad's app initiated sniff.
- SDK default `apps/hid/modules/bt/app_comm_edr.c` has `SNIFF_ENABLE 1` and a
  timer calling `user_send_cmd_prepare(USER_CTRL_SNIFF_IN, ...)`; c2-open's
  `patch_sdk.py:354-363` explicitly disables device-initiated sniff with the
  comment that the anchor profile capped the link. Stock V3.52 does not have
  the `app_comm_edr` log strings, so the stock app's exact sniff config/entry
  point was not located in the app image.
  **Unverified / open:** whether stock uses a custom sniff interval (e.g.
  40 slots = 25 ms), whether the 25 ms gaps are device-initiated sniff, host
  controller sniff, or another power scheduler. `lmp_sniff_*`/`lc_sniff_ctrl`
  code is present in stock (`matches.tsv` entries around `0x1E09686..0x1E0A280`
  and `0x1E121B0`), but the app-level trigger is not isolated.

Implication: even after removing sender-side blocking, the 25 ms gaps can cap
average throughput below 250 Hz unless the link is kept active or sniff is
disabled/retuned. Do not assume the non-blocking TX patch alone reaches
250 Hz; measure after patch.

## 5. Stock non-blocking TX options

### 5.1 Existing SDK wrappers not present as linked stock functions

- c2-open uses `hci_get_outgoing_acl_packet_buffer` +
  `bredr_hci_send_acl_packet` (`gp_bt.c:425-441`). In the SDK object files
  these are small wrappers over `lmp_private_get_tx_packet_buffer` /
  `lmp_hci_send_packet` (`hci_vendor.c.o` relocations at `0x151E`/`0x1526`),
  but those wrapper functions were not found as references in stock `pad.dis`
  (grep for `hci_get_outgoing_acl_packet_buffer`/`bredr_hci_send_acl_packet`
  in `pad.dis` returns none); likely LTO/GC removed unused wrappers.
  **Evidence:** `pad.dis` absence; c2-open disasm `0x1E0F4F6`/`0x1E0F51A`;
  `hci_vendor.c.o.dis`/`.relocs`.

### 5.2 Strictly non-blocking primitive sequence available in stock

All pieces exist in the stock image and are already used by `0x1E0F29A`:

| Step | Stock function / address | Blocking? | Evidence |
|---|---|---|---|
| lookup classic conn | `lmp_conn_for_handle` `0x1E0963E` | no (fixed array scan) | disasm `0x1E0963E..0x1E09662` |
| alloc tx block | `lbuf_alloc` `0x1E17D02` with pool `[0xEBA0+463*4]` | no, returns NULL | disasm `0x1E17D02..0x1E17DF0` |
| free-count check (optional) | `lbuf_avaliable` `0x1E17EC2` | no | disasm `0x1E17EC2..0x1E17F14`; returns number of blocks of given request size that fit in free lists |
| init tx header | code from `0x1E16EDA..0x1E16EE6` | no | zero 28 bytes; `[lbuf+16]=lbuf+16`, `[lbuf+20]=lbuf+16` |
| fill packet | copy `buf+4`, len `acl_len`, to `lbuf+28`; set `h[lbuf+10]=acl_len`, `h[lbuf+12]=0`, `b[lbuf+3]=11`, `b[lbuf+6]=2` | no | disasm `0x1E0F2C0..0x1E0F2E6` |
| enqueue | `link_conn_tx_bulk_avaiable([conn+204], lbuf)` `0x1E1209E` | no (IRQ-guarded list + `connection_tx_handler`) | disasm `0x1E1209E..0x1E12164` |

Note: `lbuf_avaliable(pool, request_size)` expects the same request size as
`lbuf_alloc` (`acl_len + 28`?) — verify in a small unit test before relying on
its exact return units; do not use it as a pre-check race unless IRQs are held
around check+alloc, or simply rely on `lbuf_alloc` returning NULL. The direct
`lbuf_alloc` path is race-free because the allocator itself disables IRQs.

### 5.3 Candidate patch design

Minimal, contained to state report 1; leave features/control replies on the
existing blocking trampoline:

1. In the `bt_state` cave (currently at `0x1E72B22`; 256–282 byte cave limit,
   check linker section size), add `bt_raw_send_nonblocking(buf, total_len)`
   modeled on `0x1E0F29A` but replacing `bredr_tx_bulk_alloc`:
   ```
   handle = read16(buf+0) & 0xFFFF0FFF
   conn = lmp_conn_for_handle(handle)
   if (!conn) return -1
   acl_len = total_len - 4
   lbuf = lbuf_alloc(*(u32*)(0xEBA0 + 463*4), acl_len + 28)
   if (!lbuf) return 1                  // pool full -> drop state report
   zero 28 bytes at lbuf
   *(u32*)(lbuf+16) = lbuf+16
   *(u32*)(lbuf+20) = lbuf+16
   memcpy(lbuf+28, buf+4, acl_len)       // use same 0x21127A8 helper or byte loop
   *(u16*)(lbuf+10) = acl_len
   *(u16*)(lbuf+12) = 0
   *(u8*)(lbuf+3) = 11
   *(u8*)(lbuf+6) = ((buf[1] & 0xF0) == 0x10) ? 1 : 2
   link_conn_tx_bulk_avaiable(*(u32*)(conn+204), lbuf)
   return 0
   ```
2. In `bt_state` (hooked at `0x1E48C26`), call helper with the same buffer
   `0x0012142` and `len=28` (compact frame; or `4 + ACL dlen`). If helper
   returns `1` (pool full), just skip this frame and let the 2 ms tick produce
   the next state report. No wait, no retry needed for state reports.
3. Keep features reply (`0x1E43F3A` / `0x1E404C2`) on the stock trampoline
   (`0x1E032A0`), because it is infrequent and must not be dropped; do not
   change `bredr_tx_bulk_alloc` globally.
4. Optional follow-up: return status to caller so a dropped state report can
   increment a diagnostic drop counter, but do not change report sequence/ID
   semantics.
5. For diagnostics, before flashing, verify the cave has room for the helper
   (or place helper in a free region such as the unused DS4-BT encoder tail if
   not conflicting with features reply; confirm sizes from linker script).

Why not simply call `0x1E0F29A` from the state hook? It is already reached via
the trampoline for classic ACL, and it still calls `bredr_tx_bulk_alloc`,
which blocks when the pool is empty. Calling it directly would only skip the
`0x1E03720` dispatch overhead and not remove backpressure.

Why not patch `bredr_tx_bulk_alloc` wait globally? It would change behavior
for all classic ACL users (L2CAP signaling, SDP, HID control, etc.) and could
drop or destabilize pairing/control traffic that expects the retry wait. Keep
the non-blocking/drop policy scoped to state reports.

## 6. Risks and open questions

- **Risk: assumptions about the live handle/table path.** Before flashing a
  non-blocking helper, re-confirm on hardware (or by temporary read-only
  instrumentation) that live state frames take `0x1E037AA -> 0x1E0F29A` and
  that `0x1E09186` really no-ops for the classic handle. The old `direct`
  observation conflicts with this and should be resolved with a fresh test.
- **Risk: `lbuf` header contract.** The helper must reproduce the exact fields
  from `0x1E0F29A` and `0x1E16EDA`: 28-byte zeroed header, self-linked list at
  `+16/+20`, payload length at `+10`, offset 0 at `+12`, flags at `+3`/`+6`,
  and enqueue with `[conn+204]` (not `conn`). A wrong list pointer or length
  could corrupt the controller TX queue or leak pool blocks.
- **Risk: `memcpy` helper.** Stock uses `0x21127A8`; either use that exact
  helper (verify it is a plain memcpy with the same ABI) or implement a byte
  loop in the cave. Do not rely on compiler-generated library calls with
  unknown calling convention in a hand-assembled cave.
- **Risk: fragmentation/drop behavior.** `lbuf_alloc` can fail when the pool is
  fragmented even if `lbuf_avaliable` reports enough total bytes. A NULL
  result is safe (drop this state frame), but repeated fragmentation under
  continuous 250+ Hz load should be measured; coalescing happens in
  `lbuf_free`.
- **Risk: features/control packets.** Keep them on the stock path; if the
  global TX pool is full because state traffic is now non-blocking and queued
  aggressively, features/control sends may still block on `bredr_tx_bulk_alloc`
  until the controller frees buffers. That is preferable to dropping them, but
  latency should be tested. If state traffic is dropped when full, the pool
  should not stay exhausted constantly.
- **Open: actual 250+ Hz capability.** The TX pool has 37 buffers for the
  compact frame, and the classic controller path itself is asynchronous, but
  the 25 ms idle/sniff cadence may limit average air rate. Need measure after
  patch with `btmon` gap histogram, and investigate disabling/retuning
  device-initiated sniff via the stock SDK/LMP path (c2-open does this via
  `SNIFF_ENABLE 0` in `app_comm_edr.c`; stock app config entry not yet located).
- **Open: context/locking.** The stock `0x1E0F29A` is called from the same
  `joypadtask` context via the trampoline, so the helper can run there.
  `link_conn_tx_bulk_avaiable` and `lbuf_alloc` disable IRQs internally;
  `lmp_conn_for_handle` itself does not lock. Stock `0x1E0F29A` has the same
  property, so no new race is introduced as long as we do not call the helper
  from an interrupt/other task.
- **Open: SNIFF / 25 ms.** Not yet proven to be the secondary limiter or to
  originate in the pad rather than the host controller. Test by capturing HCI
  LMP/flow on host, checking whether `Exit Sniff Mode`/sniff activity appears
  when traffic is continuous, and by testing with c2-open-style sniff disabled
  if an app-entry point is located.

## 7. Address quick reference

| Address | Name / role | Evidence |
|---|---|---|
| `0x1E032A0` | stock HCI transport trampoline; tail-calls `[0x1E9B0]` with `(2, buf, len)` | disasm `0x1E032A0..0x1E032AE` |
| `0x1E03720` | transport handler; ACL (`r0==2`) dispatch | disasm `0x1E03720..0x1E037BE` |
| `0x1E09186` | reads ACL handle/dlen, jumps `0x1E07A1A` (LL/LE path) | disasm `0x1E09186..0x1E091A6` |
| `0x1E07A1A` | LL/LE ACL TX, per-link `conn+260` wait with `os_time_dly(1)` | disasm `0x1E07A1A..0x1E07ACA` |
| `0x1E06516` | `ll_link_for_handle`; `ll_hdl` table at `127972` | disasm `0x1E06516..0x1E06540` |
| `0x1E07DB2` | LL link handle allocation (`0x50..0x5F`) | disasm `0x1E07DB2..0x1E07DE8` |
| `0x1E0963E` | `lmp_conn_for_handle`; classic LMP table at `128808` | disasm `0x1E0963E..0x1E09662` |
| `0x1E0F29A` | `lmp_hci_send_packet_standard`; classic ACL TX into bulk pool | disasm `0x1E0F29A..0x1E0F2EE`; SDK match `lmp_rxtx.c.o` `0x26C` |
| `0x1E16E76` | `bredr_tx_bulk_alloc`; calls `lbuf_alloc`, blocks on `0x10290` when full | disasm `0x1E16E76..0x1E16EE8` |
| `0x1E16FA0` | `bredr_tx_bulk_free`; posts semaphore `0x10290` | disasm `0x1E16FA0..0x1E16FEA` |
| `0x1E17D02` | `lbuf_alloc`; non-blocking pool allocator | disasm `0x1E17D02..0x1E17DF0` |
| `0x1E17EC2` | `lbuf_avaliable`; free-block count query | disasm `0x1E17EC2..0x1E17F14` |
| `0x1E1209E` | `link_conn_tx_bulk_avaiable`; async enqueue + handler trigger | disasm `0x1E1209E..0x1E12164` |
| `0x1E11C66` | `connection_tx_handler`; controller TX drain / free | disasm `0x1E11C66..0x1E11F3E` |
| `0x1E171A0` | TX/RX bulk pool initialization (`0x1AD8C` 3072 B, `0x1B98C` 12288 B) | disasm `0x1E171A0..0x1E17238` |
| `0x1E48182` | stock rate gate (documented dead end if forced) | `.opencode/NOTES.md:1590-1598` |

## 8. What not to repeat

- Do not force `0x1E48182` open (wedges BT stack; prior notes).
- Do not call `0x1E09186` directly every tick (LE path / wrong branch; old
  experiment unstable).
- Do not use `0x20084F2` as a clock (breaks connect; prior notes).
- Do not hook the short-path XIP or use wide frame interception (prior dead
  ends).
- Do not patch `bredr_tx_bulk_alloc` globally to drop; scope the non-blocking
  behavior to state reports in `bt_state` and leave control/features replies on
  the stock blocking path.
