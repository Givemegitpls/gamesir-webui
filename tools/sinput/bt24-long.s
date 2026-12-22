/* bt24: SInput over BT on the *long* (DS4) path, forced on for SInput identity.
 *
 * Rationale: the short path (0x12D28) is shared with handshake replies, and
 * substituting there kills pairing (bt23: HCI Connection Timeout 0x08).
 * The long DS4-BT encoder 0x1E43F3A already produced 65-byte frames on air
 * in bt9 and pairing with identity-only (btid-ds4) is stable, so we force the
 * encoder to run and substitute its frame.
 *
 * Patch A (data/branch, 0x1E481AA): stock
 *     60 ff 01 00 fd 04   if ((r0 & 1) == 0) goto +2554
 *   where r0 = b[0xEF24] | b[0xEF3C] ("host asked for DS4 report 0x11").
 *   With SInput identity the host never asks, so the encoder is skipped.
 *   Replace with r0 = 1 + two nops: fall through to `call 0x1E43F3A`.
 *   r0 is reloaded right after the call, so clobbering it is safe.
 *
 * Patch B (hook, 0x1E43FCC): `call tramp` -> `call cave`. Same size, so the
 *   return address pushed by the original call is kept and consumed by the
 *   cave's final `rts` - stack stays balanced (bt14..bt22 lesson).
 *
 * Cave (0x1E72B60, above the V3.52 boot-RAM copy 0x1E67430..0x1E72B20):
 *   builds the SInput state frame in the stock long buffer 0x12142:
 *   [2..3] = 69, [4] = 65, [5] = 0, [8..] = A1 01 04 50 + zeros (65 bytes),
 *   then calls the trampoline with len = 69 and returns.
 */

.set tramp, 0x1E032A0
.set frame, 0x0012142

.section .bthook,"ax"
  call cave

.section .btcave,"ax"
cave:
  r3 = frame
  r0 = 69
  b[r3+2] = r0
  r0 = 0
  b[r3+3] = r0
  r0 = 65
  b[r3+4] = r0
  r0 = 0
  b[r3+5] = r0

  r3 = frame
  r3 += 8
  r0 = 0
  r2 = 65
zero:
  b[r3++=1] = r0
  r2 += -1
  if (r2 != 0) goto zero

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
  r1 = 69
  call tramp
  rts
