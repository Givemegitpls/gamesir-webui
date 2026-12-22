/* bt27: substitute the short BT state report only for report id 0x01.
 *
 * bt23 hooked this very site (0x1E3F8F2) unconditionally and killed pairing:
 * the 0x12D28 buffer is shared with HIDP/SDP replies. The long (DS4) encoder
 * cannot be forced safely either (bt24 flooded, bt25/bt26 sent nothing) - it
 * is not called once per tick under SInput identity.
 *
 * So: stay on the live short path, but only rewrite frames whose payload
 * report id is 0x01 (SInput state). Everything else goes to the trampoline
 * untouched, exactly as stock.
 *
 * Hook: 0x1E3F8F2, `call tramp` -> `call cave` (same size, stack balanced).
 * On entry r0 = buffer (0x12D28) and r1 = length computed by stock. The cave
 * uses only r2/r3 before the decision, so the pass path keeps stock args.
 */

.set tramp, 0x1E032A0
.set buf, 0x0012D28

.section .bthook,"ax"
  call cave

.section .btcave,"ax"
cave:
  r3 = buf
  r3 += 9
  r2 = b[r3+0] (u)
  if (r2 != 1) goto pass

  /* header */
  r3 = buf
  r2 = 69
  b[r3+2] = r2
  r2 = 0
  b[r3+3] = r2
  r2 = 65
  b[r3+4] = r2

  /* payload: 65 zero bytes */
  r3 = buf
  r3 += 9
  r2 = 65
  r0 = 0
zero:
  b[r3+0] = r0
  r3 += 1
  r2 += -1
  if (r2 != 0) goto zero

  r3 = buf
  r3 += 9
  r2 = 0xa1
  b[r3+0] = r2
  r2 = 1
  b[r3+1] = r2
  r2 = 4
  b[r3+2] = r2
  r2 = 80
  b[r3+3] = r2

  r0 = buf
  r1 = 69
pass:
  call tramp
  rts
