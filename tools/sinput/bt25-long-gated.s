/* bt25: bt24 + gate on "the host has talked to us".
 *
 * bt24 (forced DS4-BT encoder + substitution) flooded the host *before* the
 * interrupt channel existed: journal `Dropping L2CAP data: receive buffer
 * overflow`, bluetoothd `error updating services: Connection timed out (110)`,
 * HIDP never opened.
 *
 * The host-OUT path (FUN_01e406a0) stores the parameters of an incoming SInput
 * command 0x03 into 0xEBFF/0xEC00; the host only sends 0x03 after HIDP is up.
 * So the cave sends nothing while 0xEBFF is zero (pairing / SDP phase) and
 * starts substituting as soon as the host has spoken to us.
 *
 * Everything else is bt24: branch 0x1E481AA forced to call the encoder, hook
 * 0x1E43FCC = `call cave`, cave builds A1 01 04 50 + zeros (65 B, len 69) in
 * 0x12142 and calls the trampoline; stack balanced (call/rts).
 */

.set tramp, 0x1E032A0
.set frame, 0x0012142
.set hostflag, 0x000EBFF

.section .bthook,"ax"
  call cave

.section .btcave,"ax"
cave:
  r3 = hostflag
  r0 = b[r3+0] (u)
  if (r0 == 0) goto skip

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
skip:
  rts
