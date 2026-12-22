/* bt21: short-path SInput hook with CORRECT call semantics.
 *
 * Hook: 0x1E3FFEC, the `call 0x1E032A0` of the short-report builder
 * (buffer 0x12D28, payload from +9). Base: btid-ds4 (identity, no hook).
 * Cave: 0x1E72B60 (appended, XIP — boot-safe, proven by bt18/bt19 boots).
 *
 * THE FIX (found by disassembly 13.12): the stock site is
 *     1e3ffe4: call ...        (pushes ret 1e3ffe8)
 *     1e3ffec: call 0x1E032A0  (pushes ret 1e3fff0)
 *     1e3fff0: ... loop back to -602
 * A cave that does `goto tramp` loses the pushed return address: the
 * handler's ret pops the stale 1e3ffe8 and the BT task spins resending
 * forever, starving the radio (HCI Connection Timeout 0x08). All of
 * bt14/15/17/18/19/20b hung because of this.
 *
 * Fix: the cave ends with `call tramp` (proper push) and then an explicit
 * `goto 0x1E3FFF0` to resume the replaced instruction stream.
 *
 * No warm-up gate: the flood theory is unproven; bt14's hang is fully
 * explained by the ret bug. Substitute every short report.
 *
 * Only r0-r3 are touched; the caller's prologue saves r8-r4.
 */

.set tramp, 0x1E032A0
.set buf, 0x0012D28
.set resume, 0x1E3FFF0

.section .bthook,"ax"
  goto cave

.section .btcave,"ax"
cave:
  r3 = buf
  r0 = 65
  b[r3+2] = r0
  r0 = 0
  b[r3+3] = r0
  r0 = 65
  b[r3+4] = r0

  r3 = buf
  r3 += 9
  r0 = 0
  r2 = 65
zero:
  b[r3++=1] = r0
  r2 += -1
  if (r2 != 0) goto zero

  r3 = buf
  r3 += 9
  r0 = 0xa1
  b[r3+0] = r0
  r0 = 1
  b[r3+1] = r0
  r0 = 4
  b[r3+2] = r0
  r0 = 80
  b[r3+3] = r0

  r3 = buf
  r0 = r3
  r1 = b[r3+2] (u)
  r1 += 4
  call tramp
  goto resume
