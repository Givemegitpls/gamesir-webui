/* bt19: minimal passthrough cave on the short-path hook (0x1E3FFEC).
 *
 * Purpose: isolate WHY the short-path hook kills the pad (bt14/15/17/18).
 * The cave does nothing but recompute r0/r1 exactly as the replaced
 * `call 0x1E032A0` did and jump to the trampoline. If the pad still hangs
 * with this image, the problem is executing cave code at this call site
 * (IRQ/XIP); if it survives, the problem was the gate body (0x1213E/F).
 *
 * Base: stock-bt-ns-v2-sinput-btid-ds4.flash.bin (b43a1109...).
 */

.set tramp, 0x1E032A0
.set buf, 0x0012D28

.section .bthook,"ax"
  goto cave

.section .btcave,"ax"
cave:
  r3 = buf
  r0 = r3
  r1 = b[r3+2] (u)
  r1 += 4
  goto tramp
