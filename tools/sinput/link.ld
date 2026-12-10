SECTIONS {
  . = 0x1E71A38; .desc : { *(.desc) }   /* 158 B report descriptor */
  . = 0x1E71AD8; .stub : { *(.stub) }   /* call build, move r0 -> r1, rts */
  . = 0x1E71AE8; .conv : { *(.conv) }   /* sinput_build */
  . = 0x1E7205C; .out  : { *(.out)  }   /* sinput_out (after the ABXY cave) */
  . = 0x1E4EC7C; .h1   : { *(.h1)   }   /* report-builder case 0 hook */
  . = 0x1E3368A; .h2   : { *(.h2)   }   /* host-OUT case 0 hook */
  . = 0x1E3368E; .h2b  : { *(.h2b)  }   /* skip the original DS4 call */
}
