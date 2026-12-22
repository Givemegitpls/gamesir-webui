/* Short-path marker probe (bt13).
 *
 * Hook:  0x1E036A0 (queue handler called via 0x1E032A0 with (2, buf, len)).
 * Cave:  0x1E72B60 (above the V3.52 boot-RAM copy 0x1E67430..0x1E72B20).
 *
 * For (op == 2, buf == 0x12D28, len <= 16) write 0xAA into buf+8..buf+12 and
 * forward the call unchanged. On the air the stock 11-byte report then shows
 * where 0xAA lands, which reveals the payload offset in 0x12D28 without
 * changing lengths or formats.
 */

.set handler_body, 0x1E036A4
.set short_buf, 0x0012D28

.section .bthook,"ax"
  goto cave

.section .btcave,"ax"
cave:
  r3 = 2
  if (r0 != r3) goto orig
  r3 = short_buf
  if (r1 != r3) goto orig
  r3 = 16
  if (r2 > r3) goto orig

  r0 = 0xaa
  b[r1+8] = r0
  b[r1+9] = r0
  b[r1+10] = r0
  b[r1+11] = r0
  b[r1+12] = r0
  r0 = 2
  goto enter

orig:
enter:
  [--sp] = {rets, r8-r4}
  sp += -8
  goto handler_body
