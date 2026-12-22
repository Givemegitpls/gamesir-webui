/* BT echo probe: put the real handler arguments on the air.
 *
 * Hook:  0x1E036A0 -> cave (same layout as bt-send.s).
 * Cave:  0x1E72B60, outside the V3.52 boot-RAM copy 0x1E67430..0x1E72B20.
 *
 * For any call with len <= 32, build a 9-byte payload at 0x12142:
 *   [0..2] buf (little endian), [3] len, [4] op, [5..8] zero
 * and forward it through the stock handler with the same op. btmon shows
 * "a1 01 <9 bytes>", so lo/hi/hi2/len/op can be read off directly.
 *
 * Only r0-r3 are used; the handler's prologue saves r8-r4.
 */

.set handler_body, 0x1E036A4
.set frame,        0x0012142

.section .bthook,"ax"
  goto cave

.section .btcave,"ax"
cave:
  r3 = 32
  if (r2 > r3) goto orig

  r3 = frame
  b[r3+9] = r0
  b[r3+0] = r1
  r0 = r1 >> 8
  b[r3+1] = r0
  r0 = r1 >> 16
  b[r3+2] = r0
  b[r3+3] = r2
  r0 = b[r3+9] (u)
  b[r3+4] = r0
  r0 = 0
  b[r3+5] = r0
  b[r3+6] = r0
  b[r3+7] = r0
  b[r3+8] = r0

  r0 = b[r3+9] (u)
  r1 = r3
  r2 = 9
  goto enter

orig:
enter:
  [--sp] = {rets, r8-r4}
  sp += -8
  goto handler_body
