/* BT SInput sender (stage 1, bt3): substitute the stock short HID report
 * with a 62-byte SInput payload at the queue handler every BT frame passes
 * through.
 *
 * Hook:  0x1E036A0 (first 4 bytes) -> cave
 * Cave:  0x1E72B60, appended after app.bin via mkufw --resize. The V3.52
 *        boot-RAM copy is 0x1E67430..0x1E72B20 (startup r1/r2 at 0x1E00188),
 *        so appended bytes are never copied to RAM and never run at boot.
 *        (Do not trust the same numbers from another firmware version:
 *        c2-open's v3.56 copies 0x1E67C78..0x1E73449.)
 *
 * 0x1E032A0 calls *(u32*)0x1E9B0 as (r0=2, r1=buf, r2=len); the installed
 * handler is 0x1E036A0. For op 2 it queues (len, buf); the BT sender then
 * prepends HIDP ``a1`` and the report id ``01`` and puts len bytes of buf on
 * the air.
 *
 * The stock short report arrives as (2, 0x12D28, 9): 0x12D28 is
 * 0x12A60+680, the header buffer 0x1E3EC52 fills; the length is the result
 * of 0x1E3E1B6 with (r0=5, r1=0) -> (5|0)+4 = 9. On air that is
 * ``a1 01`` + 9 bytes (btmon, 2026-12-11).
 *
 * We substitute 63 payload bytes: report id 1 minus the id the sender adds.
 * Payload layout is the USB skeleton's o[1..63]: plug, battery, buttons,
 * sticks, triggers. Stage 1 sends a neutral state.
 *
 * Only r0-r3 are touched: the handler's prologue saves r8-r4, so clobbering
 * r4/r5 here would restore the wrong values to our caller (the queue code).
 */

.set handler_body, 0x1E036A4
.set frame,        0x0012142
.set short_buf,    0x0012D28

.section .bthook,"ax"
  goto cave

.section .btcave,"ax"
cave:
  r3 = 2
  if (r0 != r3) goto orig
  r3 = 9
  if (r2 != r3) goto orig

  /* frame: stock long BT frame buffer in RAM (unused in DS4/SI mode). */
  r3 = frame
  r0 = 0
  r2 = 62
zero:
  b[r3++=1] = r0
  r2 += -1
  if (r2 != 0) goto zero

  /* Payload = USB report minus the report id: [0] plug 4, [1] battery 80 %. */
  r3 = frame
  r0 = 4
  b[r3+0] = r0
  r0 = 80
  b[r3+1] = r0

  r0 = 2
  r1 = r3
  r2 = 62
  goto enter

orig:
enter:
  [--sp] = {rets, r8-r4}
  sp += -8
  goto handler_body
