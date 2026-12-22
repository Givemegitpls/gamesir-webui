/* bt29: SInput on the stock short HID path, gated by the HIDP interrupt CID.
 *
 * Base: btid-ds4-bond3 (SInput identity/SDP + bonding). HIDP comes up; stock
 * sends the short 9-byte state frame.
 *
 * IMPORTANT: the short frame buffer is 0x12D08 = 0x12A60 + 680 (680 = 0x2A8),
 * NOT 0x12D28 (old notes typo). Layout (from 0x1E3EC52 / 0x1E3F828):
 *   [0..1] HCI handle + PB (set when the channel opens)
 *   [2..3] ACL data length = 4 + L2CAP len
 *   [4..5] L2CAP length = HIDP payload len
 *   [6..7] L2CAP CID (interrupt channel)
 *   [8..]  HIDP payload: A1 01 + 63 bytes (SInput) / A1 01 + 9 bytes (stock)
 *   len passed to the trampoline = ACL len + 4 = total buffer bytes.
 *
 * Gate: interrupt CID bytes at 0xF4F5/0xF4F6 (set by dispatcher 0x1E3F828,
 * PSM 19 branch 0x1E3FC58). Read them as BYTES, not h[0xF4F5] (odd address!).
 * While zero: call the trampoline with the original stock args unchanged.
 * When nonzero: substitute the SInput frame and call with len 73.
 *
 * Hook: 0x1E3F8F2 `call tramp` -> `call cave` (same size, stack balanced).
 * Cave: 0x1E72B60 (above the V3.52 boot-RAM copy 0x1E67430..0x1E72B20).
 * Only r0-r3 are touched; the caller saves r8-r4.
 */

.set tramp, 0x1E032A0
.set buf,   0x0012D08
.set cid,   0x00F4F5

.section .bthook,"ax"
  call cave

.section .btcave,"ax"
cave:
  r2 = cid
  r3 = b[r2+0] (u)
  r2 = b[r2+1] (u)
  r2 |= r3
  if (r2 == 0) goto pass

  /* header: ACL len 69, L2CAP len 65; handle [0..1] and CID [6..7] kept */
  r3 = buf
  r0 = 69
  b[r3+2] = r0
  r0 = 0
  b[r3+3] = r0
  r0 = 65
  b[r3+4] = r0
  b[r3+5] = r0

  /* payload at buf+8: zero 65 bytes */
  r3 = buf
  r3 += 8
  r0 = 0
  r2 = 65
zero:
  b[r3++=1] = r0
  r2 += -1
  if (r2 != 0) goto zero

  /* neutral SInput state: A1 01, plug 4, battery 80 % */
  r3 = buf
  r3 += 8
  r0 = 0xa1
  b[r3+0] = r0
  r0 = 1
  b[r3+1] = r0
  r0 = 4
  b[r3+2] = r0
  r0 = 80
  b[r3+3] = r0

  r0 = buf
  r1 = 73
  call tramp
  rts

pass:
  call tramp
  rts
