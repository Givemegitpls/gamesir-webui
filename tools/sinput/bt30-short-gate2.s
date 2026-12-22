/* bt30: SInput on the stock short HID path, hooking the real send site.
 *
 * bt29 hooked 0x1E3F8F2, but that call sends the first (control/service)
 * frame of the branch; the live 9-byte state frame is sent at 0x1E3FDA0,
 * the shared send site many branches jump to (0x1E3F91E goto 0x1E3FDA0).
 *
 * Short buffer is 0x12D08 = 0x12A60 + 680 (680 = 0x2A8; old 0x12D28 typo):
 *   [0..1] HCI handle + PB
 *   [2..3] ACL data length = 4 + L2CAP len
 *   [4..5] L2CAP length = HIDP payload len
 *   [6..7] L2CAP CID (interrupt channel)
 *   [8]    A1 (HIDP header)
 *   [9]    report id (1 for the state frame)
 *   [10..] state bytes
 *
 * Gate + filter:
 *   - interrupt CID bytes at 0xF4F5/0xF4F6 must be nonzero (byte reads,
 *     not the odd-address halfword h[0xF4F5]);
 *   - b[buf+9] must be report id 1 (state); other short replies stay stock.
 * When closed or not state: call the trampoline with original r0/r1.
 * When open: write SInput state in 0x12D08, call trampoline with len 73.
 *
 * Hook: 0x1E3FDA0 `call tramp` -> `call cave`; cave at 0x1E72B60.
 * Only r0-r3 touched.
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

  r3 = buf
  r2 = b[r3+9] (u)
  r2 += -1
  if (r2 != 0) goto pass

  /* header: ACL len 69, L2CAP len 65; handle [0..1] and CID [6..7] kept */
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
