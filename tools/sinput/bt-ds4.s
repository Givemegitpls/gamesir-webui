/* BT SInput stage 1 on the stock DS4-over-BT encoder (bt9).
 *
 * Hook:  0x1E43FCC, the last call of the DS4 BT encoder (0x1E43F3A):
 *           call 0x1E032A0 (trampoline) with buf = 0x12142, len computed
 *           as (frame[2] | frame[3]<<8) + 4.
 * Cave:  0x1E72B60, appended after app.bin via mkufw --resize; above the
 *        V3.52 boot-RAM copy 0x1E67430..0x1E72B20, never executed at boot.
 *
 * Frame layout at 0x12142 (from the encoder itself):
 *   [0..1]  stack/handler word written by the encoder's first call
 *   [2..3]  L2CAP length: 4 + HIDP payload; DS4 uses 0x53 = 4 + 79
 *   [4]     HIDP payload length (79 for DS4)
 *   [5]     0
 *   [6..7]  counter
 *   [8..]   HIDP payload: A1 | report id | data
 *
 * For SInput the payload is 65 bytes: A1 01 + 63. So [2..3] = 69 (0x45),
 * [4] = 65, and [8] = A1, [9] = 01, [10] = plug 4, [11] = battery 80 %,
 * the rest zero. The trampoline is called with len = frame[2] + 4, as the
 * stock encoder does.
 *
 * Only r0-r3 are touched; the encoder's r4-r7 are saved by its prologue.
 */

.set tramp, 0x1E032A0
.set frame, 0x0012142

.section .bthook,"ax"
  goto cave

.section .btcave,"ax"
cave:
  /* header: L2CAP length 69, HIDP payload 65 */
  r3 = frame
  r0 = 69
  b[r3+2] = r0
  r0 = 0
  b[r3+3] = r0
  r0 = 65
  b[r3+4] = r0
  r0 = 0
  b[r3+5] = r0

  /* payload at frame+8: zero 65 bytes, then A1 01 plug battery */
  r3 = frame
  r3 += 8
  r0 = 0
  r2 = 65
zero:
  b[r3++=1] = r0
  r2 += -1
  if (r2 != 0) goto zero

  r3 = frame
  r3 += 8
  r0 = 0xa1
  b[r3+0] = r0
  r0 = 1
  b[r3+1] = r0
  r0 = 4
  b[r3+2] = r0
  r0 = 80
  b[r3+3] = r0

  /* same length expression as the stock encoder: frame[2] + 4 */
  r3 = frame
  r0 = r3
  r1 = b[r3+2] (u)
  r1 += 4
  goto tramp
