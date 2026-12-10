/* Patch sites and the small stub between the stock call site and the C code. */
.set stub_target, 0x1E71AD8
.set out_target, 0x1E7205C
.set out_epilogue, 0x1E33692
.set build_target, 0x1E71AE8

/* stock DS4 report-builder case 0: r1 = r5 + 4364 -> call stub.
 * The following 2-byte `goto 0x1E4F23E` is left intact: it copies the buffer
 * returned in r1 to 0xE1A4 and runs the stock epilogue. */
.section .h1,"ax"
  call stub_target

/* stock DS4 host-OUT case 0: replaced by a call to our handler. */
.section .h2,"ax"
  call out_target

/* skip the original DS4 handler call and go to the dispatcher's return. */
.section .h2b,"ax"
  goto out_epilogue

/* sinput_build returns the destination pointer in r0; the stock tail wants
 * it in r1. */
.section .stub,"ax"
  [--sp] = rets
  call build_target
  r1 = r0
  {rets} = [sp++]
  rts
