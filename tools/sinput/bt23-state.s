/* bt23: substitute the short BT state report at the *right* call site.
 *
 * Base: btid-ds4 (identity + SDP only), where HIDP comes up and the host gets
 * `0005:2E8A:10C6`; only the frame content is stock (9-byte simple HID).
 *
 * Site: 0x1E3F8F2 inside the BT report dispatcher 0x1E3F828. That branch
 * builds the HIDP payload in the shared short buffer 0x12D28 (+9..) and then
 * calls the trampoline 0x1E032A0 with (buf, len) where
 * len = (buf[2] | buf[3]<<8) + 4.
 *
 * Unlike bt14..bt22 this hook REPLACES A CALL WITH A CALL, so the return
 * address pushed by the original instruction stays balanced:
 *   hook: `call cave` (4 bytes, same size as `call tramp`)
 *   cave: builds a 65-byte HIDP payload (`A1 01 04 50` + zeros = SInput state,
 *         len 69 exactly as the bt9 long-path experiment), calls the tramp and
 *         returns with `rts` to the instruction after the hook.
 * No gate, no RAM scratch, no register state outside r0-r3.
 * Cave at 0x1E72B60: above the boot-RAM copy (0x1E67430..0x1E72B20) and
 * proven boot-safe by bt18/bt19/bt21.
 */

.set tramp, 0x1E032A0
.set buf, 0x0012D28

.section .bthook,"ax"
  call cave

.section .btcave,"ax"
cave:
  /* header: [2..3] = L2CAP length 69, [4] = HIDP payload 65 */
  r2 = buf
  r3 = 69
  b[r2+2] = r3
  r3 = 0
  b[r2+3] = r3
  r3 = 65
  b[r2+4] = r3

  /* payload at +9: zero 65 bytes, then A1 01 04 50 */
  r2 += 9
  r3 = 0
  r1 = 65
zero:
  b[r2++=1] = r3
  r1 += -1
  if (r1 != 0) goto zero

  r2 = buf
  r2 += 9
  r0 = 0xa1
  b[r2+0] = r0
  r0 = 1
  b[r2+1] = r0
  r0 = 4
  b[r2+2] = r0
  r0 = 0x50
  b[r2+3] = r0

  r0 = buf
  r1 = 69
  call tramp
  rts
