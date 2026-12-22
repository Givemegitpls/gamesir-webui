/* bt33: SInput BT state from DS4 report + features reply.
 *
 * Hook 1: 0x1E48C26 (live state send) -> far call bt_state (.btstate in C,
 *         placed at 0x1E72B22, 256 B).
 * Hook 2: 0x1E404C2 (BT RX report-id 3 branch) -> goto feat (.btfeat placed
 *         in the SInput-BT-unused DS4 BT encoder at 0x1E43F3A).
 * The DS4-BT encoder call at 0x1E481B0 is nop'ed, so that region is safe.
 */

.set skip_addr, 0x1E404E0
.set tramp, 0x1E032A0

.section .bthook,"ax"
  call bt_state

.section .bthook2,"ax"
  goto feat

.section .btfeat,"ax"
feat:
  r0 = b[r4+10] (u)
  r0 += -2
  if (r0 != 0) goto skip_addr

  /* header: handle from 0x10AF4/5, CID from 0xF4F5/F4F6 */
  r3 = 0x0012142
  r2 = 0x10AF4
  r0 = b[r2+0] (u)
  b[r3+0] = r0
  r0 = b[r2+1] (u)
  r0 += 32
  b[r3+1] = r0
  r0 = 69
  b[r3+2] = r0
  r0 = 65
  b[r3+4] = r0
  r0 = 0
  b[r3+3] = r0
  b[r3+5] = r0
  r2 = 0xF4F5
  r0 = b[r2+1] (u)
  b[r3+6] = r0
  r0 = b[r2+0] (u)
  b[r3+7] = r0

  /* zero 65-byte HIDP payload */
  r3 += 8
  r0 = 0
  r2 = 65
zero_feat:
  b[r3++=1] = r0
  r2 += -1
  if (r2 != 0) goto zero_feat
  r3 += -65

  /* features: A1 02 | 02 01 | 00 ff | 02 03 | 20 b8 | 0b 04 |
     00 00 | 08 ff | cf 0f | 00 */
  r0 = 0x02a1
  h[r3+0] = r0
  r0 = 0x0102
  h[r3+2] = r0
  r0 = 0xff00
  h[r3+4] = r0
  r0 = 0x0302
  h[r3+6] = r0
  r0 = 0xb820
  h[r3+8] = r0
  r0 = 0x040b
  h[r3+10] = r0
  r0 = 0xff08
  h[r3+14] = r0
  r0 = 0x0fcf
  h[r3+16] = r0

  r0 = r3
  r0 += -8
  r1 = 73
  call tramp

goto skip_addr
