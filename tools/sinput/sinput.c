/*
 * SInput USB skeleton for the stock Cyclone 2 firmware (V3.52).
 *
 * Runs in two hooked places of the stock USB stack:
 *
 *  - sinput_build(): replaces the DS4 case of the per-mode report builder
 *    (mode DAT_0000EBA3 == 0). Builds the 64-byte SInput report in the IN DMA
 *    buffer and returns it; the stock shared tail copies it into 0xE1A4 and
 *    the stock sender transmits it.
 *    State is derived from the DS4 report at 0xFCAC, paddles from the stock
 *    slots 0x10788/0x1078A, IMU is zero for the skeleton.
 *
 *  - sinput_out(): replaces the DS4 case of the host-OUT dispatcher. Report
 *    id 3 commands: 03 02 asks for the features reply (sent as the next IN
 *    report 0x02), 03 01 type-2 haptics map to the stock rumble variables.
 *
 * Addresses are pinned to the V3.52 stock image; the build script checks the
 * image sha before patching.
 */

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef signed short s16;

#define BASE 0xEBA0
#define OUTBUF_PTR (*(u8 **)(BASE + 692)) /* [0xEBA0+0x2B4] */
#define IN_DMA (*(u8 **)(BASE + 680))     /* [0xEBA0+0x2A8] */
#define DS4_REPORT ((volatile u8 *)0xFCAC)
/* Stock IMU sample buffer (same task, every mode): RAM 0xEBA0+436..446,
   six s16 in stock order AX, AZ, AY, GX, GZ, GY (raw QMI8658 frame:
   8192 LSB/g, 16 LSB/(deg/s)). */
#define IMU ((volatile s16 *)0xED54)
/* Stock system millisecond clock (RAM code, jiffies_msec). */
#define MS() (((u32 (*)(void))0x84B2)())

/* Saturating negation, as c2-open's gp_neg. */
static __attribute__((always_inline)) inline s16 neg(s16 v)
{
    return v == (s16)0x8000 ? (s16)0x7fff : (s16)-v;
}

/* The state buffer offsets 19..34 are odd: byte stores only (pi32v2 has no
   unaligned 16/32-bit stores here; BT's buffer is even and can use halfwords). */
static __attribute__((always_inline)) inline void put16(u8 *o, int k, s16 v)
{
    o[k] = (u8)v;
    o[k + 1] = (u8)((u16)v >> 8);
}

static __attribute__((always_inline)) inline void put32(u8 *o, int k, u32 v)
{
    o[k] = (u8)v;
    o[k + 1] = (u8)(v >> 8);
    o[k + 2] = (u8)(v >> 16);
    o[k + 3] = (u8)(v >> 24);
}

static __attribute__((always_inline)) inline void zero(u8 *p, int n)
{
    for (int i = 0; i < n; i++) p[i] = 0;
}

__attribute__((section(".conv"))) u8 *sinput_build(void)
{
    u8 *outbuf = OUTBUF_PTR;
    u8 *o = IN_DMA;
    if (!o) o = (u8 *)0xE1A4; /* before USB init: the stock report buffer */

    /* Features reply is due: send it as this tick's IN report. */
    if (outbuf && outbuf[63] == 0xA5) {
        zero(o, 64);
        o[0] = 0x02;                      /* report id: input cmd/data */
        o[1] = 0x02;                      /* command: features */
        o[2] = 0x01; o[3] = 0x00;         /* protocol version 1 */
        o[4] = 0xFF;                      /* rumble, LEDs, accel, gyro, sticks, triggers */
        o[5] = 0x02;                      /* joystick RGB */
        o[6] = 0x03;                      /* SDL_GAMEPAD_TYPE_XBOXONE */
        o[7] = 0x20;                      /* face style ABXY, sub-product 0 */
        o[8] = 0xB8; o[9] = 0x0B;         /* polling interval 3000 us */
        o[10] = 0x04; o[11] = 0x00;       /* accel range 4 g */
        o[12] = 0x00; o[13] = 0x08;       /* gyro range 2048 deg/s */
        o[14] = 0xFF; o[15] = 0xCF;       /* button masks: ABXY + d-pad, ... */
        o[16] = 0x0F; o[17] = 0x00;
        outbuf[63] = 0;
        return o;
    }

    zero(o, 64);
    o[0] = 0x01;                          /* report id: state */
    o[1] = 4;                             /* plug: on battery */
    o[2] = 80;                            /* battery % */

    u8 d5 = DS4_REPORT[5], d6 = DS4_REPORT[6], d7 = DS4_REPORT[7];
    u8 b3 = 0, b4 = 0, b5 = 0;

    /* DS4 byte 5: bit4 X, bit5 A, bit6 B, bit7 Y. */
    if (d5 & 0x20) b3 |= 0x01;            /* A */
    if (d5 & 0x40) b3 |= 0x02;            /* B */
    if (d5 & 0x10) b3 |= 0x04;            /* X */
    if (d5 & 0x80) b3 |= 0x08;            /* Y */
    u8 hat = d5 & 0x0F;
    if (hat < 8) {
        if (hat == 0 || hat == 1 || hat == 7) b3 |= 0x10; /* up */
        if (hat >= 3 && hat <= 5) b3 |= 0x20;             /* down */
        if (hat >= 5) b3 |= 0x40;                         /* left */
        if (hat >= 1 && hat <= 3) b3 |= 0x80;             /* right */
    }
    o[3] = b3;

    /* DS4 byte 6: bit0 L1, bit1 R1, bit2 L2, bit3 R2,
       bit4 Share, bit5 Options, bit6 L3, bit7 R3. */
    if (d6 & 0x40) b4 |= 0x01;            /* L3 */
    if (d6 & 0x80) b4 |= 0x02;            /* R3 */
    if (d6 & 0x01) b4 |= 0x04;            /* LB */
    if (d6 & 0x02) b4 |= 0x08;            /* RB */
    /* Bit order matters: SDL's mapping tokens keep the SDL2 numbering, where
       `paddle1` is RIGHT_PADDLE1 and `paddle2` is LEFT_PADDLE1
       (SDL_oldnames.h). The descriptor's first bit (0x40) is token paddle2,
       so physical left -> 0x40 -> LEFT_PADDLE1, right -> 0x80 -> RIGHT_PADDLE1. */
    if (*(volatile u16 *)0x10788) b4 |= 0x40; /* left paddle -> LEFT_PADDLE1 */
    if (*(volatile u16 *)0x1078A) b4 |= 0x80; /* right paddle -> RIGHT_PADDLE1 */
    o[4] = b4;

    if (d6 & 0x20) b5 |= 0x01;            /* Start (Options) */
    if (d6 & 0x10) b5 |= 0x02;            /* Back (Share) */
    if (d7 & 0x01) b5 |= 0x04;            /* Guide */
    if (d7 & 0x02) b5 |= 0x08;            /* Capture */
    o[5] = b5;

    /* Sticks: DS4 bytes 1..4 are 0..255 with 128 at the centre; SInput wants
       int16 -32767..32767. Y keeps the DS4 sign for now (flip if inverted). */
    /* 256, not 257: -128*257 = -32896 wraps int16 to +32640 (reads as right). */
    int lx = ((int)DS4_REPORT[1] - 128) * 256;
    int ly = ((int)DS4_REPORT[2] - 128) * 256;
    int rx = ((int)DS4_REPORT[3] - 128) * 256;
    int ry = ((int)DS4_REPORT[4] - 128) * 256;
    o[7] = (u8)lx; o[8] = (u8)(lx >> 8);
    o[9] = (u8)ly; o[10] = (u8)(ly >> 8);
    o[11] = (u8)rx; o[12] = (u8)(rx >> 8);
    o[13] = (u8)ry; o[14] = (u8)(ry >> 8);

    /* Triggers: DS4 bytes 8/9 are 0..255; SInput wants -32768..32767. */
    int lt = (int)DS4_REPORT[8] * 257 - 32768;
    int rt = (int)DS4_REPORT[9] * 257 - 32768;
    o[15] = (u8)lt; o[16] = (u8)(lt >> 8);
    o[17] = (u8)rt; o[18] = (u8)(rt >> 8);

    /* IMU block (state offsets 19..34): u32 timestamp (us), then accel
       X Y Z and gyro X Y Z. c2-open's frame: SInput = (-sensor Y,
       -sensor X, sensor Z) for both; SDL maps it to its own (-X, Z, -Y). */
    put32(o, 19, MS() * 1000u);
    s16 ax = IMU[0], az = IMU[1], ay = IMU[2];
    s16 gx = IMU[3], gz = IMU[4], gy = IMU[5];
    put16(o, 23, neg(ay));
    put16(o, 25, neg(ax));
    put16(o, 27, az);
    put16(o, 29, neg(gy));
    put16(o, 31, neg(gx));
    put16(o, 33, gz);
    return o;
}

__attribute__((section(".out"))) void sinput_out(void)
{
    u8 *buf = OUTBUF_PTR;
    if (!buf) return;
    if (buf[0] != 3) return;              /* SInput output report */
    if (buf[1] == 2) {                    /* 03 02: features request */
        buf[63] = 0xA5;
        return;
    }
    if (buf[1] == 1 && buf[2] == 2) {     /* 03 01 02: haptics type 2 */
        *(volatile u8 *)(BASE + 95) = buf[3]; /* left amplitude -> big motor */
        *(volatile u8 *)(BASE + 96) = buf[5]; /* right amplitude -> small motor */
    }
}

__attribute__((section(".desc"))) const u8 sinput_desc[] = {
    0x05, 0x01, 0x09, 0x05, 0xa1, 0x01, 0x85, 0x01, 0x06, 0x00, 0xff, 0x09,
    0x20, 0x15, 0x00, 0x25, 0x64, 0x75, 0x08, 0x95, 0x01, 0x81, 0x02, 0x05,
    0x06, 0x09, 0x20, 0x81, 0x03, 0x05, 0x09, 0x19, 0x01, 0x29, 0x18, 0x25,
    0x01, 0x75, 0x01, 0x95, 0x18, 0x81, 0x02, 0x05, 0x85, 0x09, 0x44, 0x95,
    0x01, 0x81, 0x03, 0x95, 0x07, 0x81, 0x03, 0x05, 0x01, 0x09, 0x30, 0x09,
    0x31, 0x09, 0x33, 0x09, 0x34, 0x09, 0x32, 0x09, 0x35, 0x16, 0x00, 0x80,
    0x26, 0xff, 0x7f, 0x75, 0x10, 0x95, 0x06, 0x81, 0x02, 0x95, 0x02, 0x81,
    0x03, 0x09, 0x40, 0x09, 0x41, 0x09, 0x42, 0x09, 0x43, 0x09, 0x44, 0x09,
    0x45, 0x95, 0x06, 0x81, 0x02, 0x75, 0x08, 0x95, 0x1d, 0x81, 0x03, 0x85,
    0x02, 0x95, 0x3f, 0x81, 0x03, 0x85, 0x03, 0x95, 0x2f, 0x91, 0x03, 0x85,
    0x04, 0x05, 0x06, 0x09, 0x20, 0x15, 0x00, 0x25, 0x64, 0x75, 0x08, 0x95,
    0x01, 0x81, 0x02, 0x05, 0x85, 0x09, 0x44, 0x25, 0x01, 0x75, 0x01, 0x95,
    0x01, 0x81, 0x02, 0x95, 0x07, 0x81, 0x03, 0x75, 0x08, 0x95, 0x3d, 0x81,
    0x03, 0xc0
};
