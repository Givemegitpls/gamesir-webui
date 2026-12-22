/* BT SInput stage 1 on the stock short-HID path (bt14).
 *
 * Hook: 0x1E3FFEC, the `call 0x1E032A0` of the block that fills the short
 *       report in 0x12D28:
 *         0x1E3FFD6 b[buf+12] = ...
 *         0x1E3FFDA b[buf+9]  = ...
 *         call 0x1E3E1B6 (len = (buf[2]|buf[3]<<8)+4)
 *         call 0x1E032A0 with buf = 0x12D28
 * Cave: 0x1E72B60, appended via mkufw --resize; above the V3.52 boot-RAM
 *       copy 0x1E67430..0x1E72B20, never run at boot.
 *
 * The queue handler is reached through [0x1E9B0], NOT 0x1E036A0, which is
 * why hooks on the handler never fired. Hooking the call site works like
 * the proven bt9 hook on 0x1E43FCC.
 *
 * 0x12D28 layout: [0..1] service word, [2..3] payload length, [4] length
 * copy, payload from +9. SInput payload is 65 bytes: A1 01 + 63.
 *
 * Only r0-r3 are touched; the caller's prologue saves r8-r4.
 */

.set tramp, 0x1E032A0
.set buf, 0x0012D28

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
  goto tramp
