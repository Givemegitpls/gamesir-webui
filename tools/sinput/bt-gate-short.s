/* BT SInput stage 1 on the stock short-HID path with a warm-up gate (bt18).
 *
 * Hook: 0x1E3FFEC, the `call 0x1E032A0` of the block that fills the short
 *       report in 0x12D28 (same site as bt14). Cave: 0x1E72B60, appended via
 *       mkufw --resize; above the V3.52 boot-RAM copy, never run at boot.
 *
 * Warm-up gate (idea from bt-delay.s, bt12): the first WARMUP calls are
 * passed through untouched, so everything before the HIDP interrupt channel
 * is open behaves exactly like btid-ds4 (stock 9-byte reports). Bisection
 * (13.12) showed the ungated hook floods the host with 65-byte frames before
 * HIDP is up; the pad stops answering L2CAP Configure and its controller
 * hangs (HCI timeout 0x08). After the warm-up the frame is replaced by a
 * 65-byte SInput report (A1 01 + 63, plug 4, battery 80).
 *
 * Scratch: 0x1213E counter, 0x1213F magic (0xA5) — below the long frame
 * buffer 0x12142; in SInput mode the DS4 long encoder is idle.
 *
 * 0x12D28 layout: [0..1] service word, [2..3] payload length, [4] length
 * copy, payload from +9. SInput payload is 65 bytes: A1 01 + 63.
 *
 * Only r0-r3 are touched; the caller's prologue saves r8-r4.
 */

.set tramp, 0x1E032A0
.set buf, 0x0012D28
.set ctr, 0x001213E
.set magic, 0x001213F
.set resume, 0x1E3FFF0

.section .bthook,"ax"
  goto cave

.section .btcave,"ax"
cave:
  r2 = ctr
  r3 = b[r2+1] (u)
  r0 = 0xa5
  if (r3 == r0) goto armed
  b[r2+1] = r0
  r0 = 400
  b[r2+0] = r0

armed:
  r0 = b[r2+0] (u)
  if (r0 == 0) goto substitute
  r0 += -1
  b[r2+0] = r0

stock:
  r3 = buf
  r0 = r3
  r1 = b[r3+2] (u)
  r1 += 4
  call tramp
  goto resume

substitute:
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
