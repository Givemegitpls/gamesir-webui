/* BT SInput stage 1 with a channel gate (bt11).
 *
 * Two hooks:
 *   0x1E43FCC  last call of the DS4 BT encoder (0x1E43F3A): normally
 *              call 0x1E032A0 (trampoline) with buf = 0x12142 and len from
 *              frame[2..3]. Here the frame is replaced by a 65-byte SInput
 *              report, but only after the host has spoken.
 *   0x1E3ED8A  inside the host-OUT parser for DS4 over BT (6-byte
 *              instruction loading r8). Reaching it proves the interrupt
 *              channel is up; set a flag and replay the instruction.
 *
 * Cave: 0x1E72B60, appended after app.bin via mkufw --resize; above the
 *       V3.52 boot-RAM copy 0x1E67430..0x1E72B20, never run at boot.
 *
 * Flag byte: 0x12140, just below the long frame buffer 0x12142.
 *
 * Frame layout at 0x12142 (from the encoder):
 *   [0..1] service word, [2..3] L2CAP length (4 + payload),
 *   [4] HIDP payload length, [5] 0, [6..7] counter, [8..] payload.
 * SInput payload: A1 01 + 63 -> L2CAP 69, payload 65.
 *
 * Only r0-r3 are used in the cave; the encoders save r12-r4 themselves.
 */

.set tramp, 0x1E032A0
.set out_body, 0x1E3ED90
.set frame, 0x0012142
.set flag, 0x0012140

.section .bthook,"ax"
  goto cave

.section .bthook2,"ax"
  goto cave2

.section .btcave,"ax"
cave:
  r2 = flag
  r3 = b[r2+0] (u)
  if (r3 == 0) goto stock

  r3 = frame
  r0 = 69
  b[r3+2] = r0
  r0 = 0
  b[r3+3] = r0
  r0 = 65
  b[r3+4] = r0
  r0 = 0
  b[r3+5] = r0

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

  r3 = frame
  r0 = r3
  r1 = b[r3+2] (u)
  r1 += 4
  goto tramp

stock:
  r3 = frame
  r0 = r3
  r1 = b[r3+2] (u)
  r1 += 4
  goto tramp

cave2:
  r2 = flag
  r3 = 1
  b[r2+0] = r3
  r8 = 31828804
  goto out_body
