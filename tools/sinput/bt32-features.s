/* bt32: SInput live state + features reply on BT.
 *
 * Hook 1: 0x1E48C26 (live state send, long buffer 0x12142) -> call cave_state.
 * Hook 2: 0x1E404C2 (BT HIDP RX report-id 3 branch, in 0x1E3F828's
 *         dispatcher: b[r4+8]=0xA2, b[r4+9]=3) -> far goto cave_out.
 * Cave: 0x1E72B60 (above the boot-RAM copy 0x1E67430..0x1E72B20).
 *
 * cave_out checks b[r4+10] == 2 (SInput host output command "get
 * features"): builds report id 2 (`A1 02 02 01 00 ...`) in 0x12142 and
 * sends it with the trampoline, then redoes the overwritten parallel
 * pair (r0 = 284, r2 = b[r4+14]) and jumps back to 0x1E404C8.
 *
 * Both callers must preserve `rets` around nested calls: in pi32v2 `call`
 * writes `rets` and `rts` jumps to it.
 */

.set tramp, 0x1E032A0
.set buf,   0x0012142
.set back,  0x1E404C8

.section .bthook,"ax"
  call cave_state

.section .bthook2,"ax"
  goto cave_out

.section .btcave,"ax"
cave_state:
  [--sp] = {rets}

  r3 = buf
  r0 = 69
  b[r3+2] = r0
  r0 = 65
  b[r3+4] = r0
  r0 = 0
  b[r3+3] = r0
  b[r3+5] = r0
  r3 += 8
  r2 = 65
zero_state:
  b[r3++=1] = r0
  r2 += -1
  if (r2 != 0) goto zero_state
  r3 += -65

  r0 = 0xa1
  b[r3+0] = r0
  r0 = 1
  b[r3+1] = r0
  r0 = 4
  b[r3+2] = r0
  r0 = 80
  b[r3+3] = r0

  r0 = r3
  r0 += -8
  r1 = 73
  call tramp
  {rets} = [sp++]
  rts

cave_out:
  r0 = b[r4+10] (u)
  r0 += -2
  if (r0 != 0) goto out_orig

  /* header: handle from 0x10AF4/5, CID from 0xF4F5/F4F6 */
  r3 = buf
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

out_orig:
  r0 = 284
  r2 = b[r4+14] (u)
  goto back
