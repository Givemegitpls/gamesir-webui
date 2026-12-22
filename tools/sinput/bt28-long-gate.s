/* bt28: long BT path + HIDP interrupt-channel gate.
 *
 * Base: btid-ds4-bond3 (SInput identity/SDP + bonding fix). HIDP comes up
 * (`0005:2E8A:10C6`), but stock sends only the short 9-byte state frame.
 *
 * Patch A (0x1E481AA): force the DS4-BT encoder 0x1E43F3A to run under
 *   SInput identity (stock `60 ff 01 00 fd 04` -> `r0 = 1` + nops).
 * Patch B (0x1E43FCC): `call tramp` -> `call cave` (stack balanced).
 * Cave (0x1E72B60): gate on the stock HIDP interrupt CID at 0xF4F5
 *   (saved by dispatcher 0x1E3F828, PSM 19 branch 0x1E3FC58). While the CID
 *   is zero (SDP/HIDP not open yet) drop the frame: just return, no send.
 *   When it is set, build the SInput state frame in 0x12142:
 *     [0..1] ACL handle (left from the encoder)
 *     [2..3] ACL data length = 4 + L2CAP len = 69
 *     [4..5] L2CAP length = HIDP payload = 65
 *     [6..7] L2CAP CID (left from the encoder, from 0xF4F5/0xF4F6)
 *     [8..]  A1 01 + 63 bytes (neutral state for stage 1)
 *   and call the trampoline with len = 73 (frame[2] + 4), as the encoder
 *   does. Only r0-r3 are touched; the encoder saves r8-r4.
 */

.set tramp, 0x1E032A0
.set frame, 0x0012142
.set cid,   0x00F4F5

.section .bthook,"ax"
  call cave

.section .btcave,"ax"
cave:
  r2 = cid
  r2 = h[r2+0] (u)
  if (r2 == 0) goto drop

  /* header: ACL len 69, L2CAP len 65, [5] 0; [0..1] and [6..7] kept */
  r3 = frame
  r0 = 69
  b[r3+2] = r0
  r0 = 0
  b[r3+3] = r0
  r0 = 65
  b[r3+4] = r0
  r0 = 0
  b[r3+5] = r0

  /* payload at frame+8: zero 65 bytes */
  r3 = frame
  r3 += 8
  r0 = 0
  r2 = 65
zero:
  b[r3++=1] = r0
  r2 += -1
  if (r2 != 0) goto zero

  /* neutral state: A1 01, plug 4, battery 80 % */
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

  r0 = frame
  r1 = 73
  call tramp
  rts

drop:
  rts
