/* bt31: SInput live state frame on the real BT state path.
 *
 * Found by tracing the stock 11-byte frame `a1 01 80 80 82 80 0f 00 00 00 00`:
 * it is built at 0x1E48BAA inside the big BT context function (r7 = 0xEBA0):
 *   r5 = 0x12142 (long buffer)
 *   [2..3] = 15 (ACL dlen), [4..5] = 11 (L2CAP len), [6..7] = CID from
 *   0xF4F5/0xF4F6, [8] = A1, [9] = 01, [10..18] = 9 state bytes from
 *   0xFF72 (r7+5074), then call tramp with r0=0x12142, r1=19.
 *
 * Hook: 0x1E48C26 `call 0x1E032A0` -> `call cave` (same size, stack balanced).
 * Cave (0x1E72B60): keep [0..1] handle and [6..7] CID already written by
 * stock; set [2..3] = 69, [4..5] = 65; fill [8..72] with SInput report
 * (A1 01 + 63 state bytes; plug 4, battery 80 %, rest zero); call tramp with
 * r0 = 0x12142, r1 = 73. Only r0-r3 touched.
 */

.set tramp, 0x1E032A0
.set buf,   0x0012142

.section .bthook,"ax"
  call cave

.section .btcave,"ax"
cave:
  /* call sets rets: save the hook's return address across `call tramp`. */
  [--sp] = {rets}

  r3 = buf
  r0 = 69
  b[r3+2] = r0
  r0 = 0
  b[r3+3] = r0
  r0 = 65
  b[r3+4] = r0
  r0 = 0
  b[r3+5] = r0

  /* zero 65-byte HIDP payload at buf+8 */
  r3 = buf
  r3 += 8
  r0 = 0
  r2 = 65
zero:
  b[r3++=1] = r0
  r2 += -1
  if (r2 != 0) goto zero

  /* A1 01, plug 4, battery 80 % */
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
  {rets} = [sp++]
  rts
