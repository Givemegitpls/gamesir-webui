/* bt26: forced DS4-BT encoder + rate-limited SInput substitution.
 *
 * bt24 (substitute every tick): 65-byte frames flooded the host during SDP
 *   (`Dropping L2CAP data: receive buffer overflow`, SDP timeout).
 * bt25 (send only after host output): HIDP opened, but nothing was ever sent,
 *   so the host dropped the interrupt channel.
 *
 * bt26 keeps the channel alive with a trickle: while the host has not sent us
 * an SInput command (0xEBFF == 0) we emit one frame per 32 encoder ticks
 * (~8 Hz) instead of 250 Hz; as soon as the host speaks (SDL/Steam sends
 * `03 02`), we switch to one frame per tick.
 *
 * Tick counter lives in RAM at 0xA988 (flash 0x1E71DB8 inside the copied
 * block). Those bytes are inert padding - bt20a proved the pad boots with
 * code there and nothing reads them (there is no code, only RAM zeroes).
 * The cave itself is in flash at 0x1E72B60, above the copy 0x1E67430..0x1E72B20.
 */

.set tramp, 0x1E032A0
.set frame, 0x0012142
.set hostflag, 0x000EBFF
.set tick, 0x000A988

.section .bthook,"ax"
  call cave

.section .btcave,"ax"
cave:
  r3 = tick
  r0 = b[r3+0] (u)
  r0 += 1
  b[r3+0] = r0

  r3 = hostflag
  r1 = b[r3+0] (u)
  if (r1 != 0) goto send

  r3 = tick
  r0 = b[r3+0] (u)
  r0 = r0 & 0x1f
  if (r0 != 0) goto skip

send:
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
