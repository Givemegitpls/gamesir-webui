/* BT SInput stage 1 with a warm-up delay (bt12).
 *
 * Hook: 0x1E43FCC, last call of the DS4 BT encoder (0x1E43F3A): normally
 *       call 0x1E032A0 (trampoline) with buf = 0x12142, len = frame[2]+4.
 * Cave: 0x1E72B60, appended via mkufw --resize; above the V3.52 boot-RAM
 *       copy 0x1E67430..0x1E72B20, never run at boot.
 *
 * The first WARMUP calls are passed through untouched (stock DS4 frame):
 * SDP and the HIDP channel need time after connect, and flooding them with
 * our reports made the host drop L2CAP data ("receive buffer overflow",
 * bt10). After that the frame is replaced by a 65-byte SInput report.
 *
 * Scratch: 0x1213E counter, 0x1213F magic (0xA5) marking it initialised.
 * Once the counter reaches 0 it stays 0, so only the warm-up is affected.
 *
 * Frame layout at 0x12142: [0..1] service word, [2..3] L2CAP length
 * (4 + payload), [4] HIDP payload length, [5] 0, [6..7] counter, [8..] data.
 *
 * Only r0-r3 are touched; the encoder saves r12-r4 itself.
 */

.set tramp, 0x1E032A0
.set frame, 0x0012142
.set ctr, 0x001213E
.set magic, 0x001213F

.section .bthook,"ax"
  goto cave

.section .btcave,"ax"
cave:
  r2 = ctr
  r3 = b[r2+1] (u)
  r0 = 0xa5
  if (r3 == r0) goto armed
  b[r2+1] = r0
  r0 = 200
  b[r2+0] = r0

armed:
  r0 = b[r2+0] (u)
  if (r0 == 0) goto substitute
  r0 += -1
  b[r2+0] = r0
  goto stock

substitute:
  r3 = frame
  r0 = 69
  b[r3+2] = r0
  r0 = 0
  b[r3+3] = r0
  r0 = 65
  b[r3+4] = r0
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
