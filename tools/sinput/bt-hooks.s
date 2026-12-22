/* BT choke point: substitute the stock 10-byte "simple HID" report with a
 * 64-byte SInput report, at the queue handler every BT frame goes through.
 *
 * 0x1E032A0 calls  *(u32*)0x1E9B0  as  (r0=2, r1=buf, r2=len);
 * the installed handler is 0x1E036A0. We replace its entry with a jump to
 * the cave, keep the original for everything except the simple report, and
 * replicate its 4-byte prologue before jumping back into its body.
 */

.set handler_entry, 0x1E036A0
.set handler_body,  0x1E036A4
.set frame,         0x0012142
.set simple_buf,    0x00FD4C

.section .bthook,"ax"
  goto cave

.section .btcave,"ax"
cave:
  r3 = 2
  if (r0 != r3) goto orig
  r3 = simple_buf
  if (r1 != r3) goto orig
  r3 = 10
  if (r2 != r3) goto orig

  /* frame: stock long BT frame buffer in RAM. Zero 73 bytes, then
   * frame[8] = 0xA1 (HIDP DATA|Input), frame[9] = report 0x01,
   * frame[10] = plug 4 (battery), frame[11] = battery 80 %. */
  r3 = frame
  r4 = 0
  r5 = 73
zero:
  b[r3++=1] = r4
  r5 += -1
  if (r5 != 0) goto zero
  r3 = frame
  r4 = 0xa1
  b[r3+8] = r4
  r4 = 1
  b[r3+9] = r4
  r4 = 4
  b[r3+10] = r4
  r4 = 80
  b[r3+11] = r4
  r0 = 2
  r1 = r3
  /* 8-byte frame header + 65-byte HIDP payload */
  r2 = 73
  goto enter

orig:
enter:
  [--sp] = {rets, r8-r4}
  sp += -8
  goto handler_body
