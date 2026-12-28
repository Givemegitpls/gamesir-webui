/* BT SInput state converter: called from the 0x1E48C26 hook. */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef signed short s16;

#define BUF 0x0012142
#define DS4 ((volatile u8 *)0xFCAC)
/* Stock IMU sample buffer, read from the QMI8658 (same task, every mode):
   RAM 0xEBA0+436..446, six s16 in stock order:
   AX, AZ, AY, GX, GZ, GY (raw sensor frame: 8192 LSB/g, 16 LSB/(deg/s)). */
#define IMU ((volatile s16 *)0xED54)
/* Stock system millisecond clock (RAM code, jiffies_msec). */
#define MS() (((u32 (*)(void))0x84B2)())

static __attribute__((always_inline)) inline void zero(u8 *p, int n)
{
    for (int i = 0; i < n; i++) p[i] = 0;
}

/* Saturating negation, as c2-open's gp_neg. */
static __attribute__((always_inline)) inline s16 neg(s16 v)
{
    return v == (s16)0x8000 ? (s16)0x7fff : (s16)-v;
}

void bt_imu(void);

__attribute__((section(".btstate"))) void bt_state(void)
{
    volatile u8 *b = (volatile u8 *)BUF;
    volatile u8 *p = b + 8;

    /* 36-byte HIDP payload: report id 1 + 34 bytes (buttons, sticks,
       triggers, IMU timestamp, accel/gyro); the host descriptor declares
       exactly this layout. */
    *(volatile u16 *)(b + 2) = 40;
    *(volatile u16 *)(b + 4) = 36;

    zero((u8 *)p, 36);
    *(volatile u16 *)(p + 0) = 0x01A1;
    *(volatile u16 *)(p + 2) = 0x5004;

    u8 d5 = DS4[5], d6 = DS4[6], d7 = DS4[7];
    u8 b3 = 0;
    if (d5 & 0x20) b3 |= 0x01; /* A */
    if (d5 & 0x40) b3 |= 0x02; /* B */
    if (d5 & 0x10) b3 |= 0x04; /* X */
    if (d5 & 0x80) b3 |= 0x08; /* Y */
    u8 hat = d5 & 0x0F;
    if (hat < 8)
        b3 |= (u8)(((0x5462A891u >> (hat * 4)) & 0x0F) << 4);
    p[4] = b3;

    u8 b4 = 0;
    if (d6 & 0x40) b4 |= 0x01;
    if (d6 & 0x80) b4 |= 0x02;
    if (d6 & 0x01) b4 |= 0x04;
    if (d6 & 0x02) b4 |= 0x08;
    if (*(volatile u16 *)0x10788) b4 |= 0x40;
    if (*(volatile u16 *)0x1078A) b4 |= 0x80;
    p[5] = b4;

    u8 b5 = 0;
    if (d6 & 0x20) b5 |= 0x01;
    if (d6 & 0x10) b5 |= 0x02;
    if (d7 & 0x01) b5 |= 0x04;
    if (d7 & 0x02) b5 |= 0x08;
    p[6] = b5;

    int lx = ((int)DS4[1] - 128) << 8;
    int ly = ((int)DS4[2] - 128) << 8;
    int rx = ((int)DS4[3] - 128) << 8;
    int ry = ((int)DS4[4] - 128) << 8;
    *(volatile u16 *)(p + 8) = (u16)lx;
    *(volatile u16 *)(p + 10) = (u16)ly;
    *(volatile u16 *)(p + 12) = (u16)rx;
    *(volatile u16 *)(p + 14) = (u16)ry;

    int lt = (int)DS4[8] * 257 - 32768;
    int rt = (int)DS4[9] * 257 - 32768;
    *(volatile u16 *)(p + 16) = (u16)lt;
    *(volatile u16 *)(p + 18) = (u16)rt;

    bt_imu();

    ((void (*)(u8 *, unsigned))0x1E032A0)((u8 *)b, 44);
}

/* SInput IMU block (state offsets 19..34): u32 timestamp (us), then accel
   X Y Z and gyro X Y Z. c2-open's frame: SInput = (-sensor Y, -sensor X,
   sensor Z) for both; SDL maps it to its own (-X, Z, -Y). Lives in a
   separate cave because .btstate is capped by the ufw limit. */
__attribute__((section(".btimu"))) void bt_imu(void)
{
    volatile u8 *p = (volatile u8 *)0x1214A;   /* BUF + 8 */
    *(volatile u32 *)(p + 20) = MS() * 1000u;
    s16 ax = IMU[0], az = IMU[1], ay = IMU[2];
    s16 gx = IMU[3], gz = IMU[4], gy = IMU[5];
    *(volatile s16 *)(p + 24) = neg(ay);
    *(volatile s16 *)(p + 26) = neg(ax);
    *(volatile s16 *)(p + 28) = az;
    *(volatile s16 *)(p + 30) = neg(gy);
    *(volatile s16 *)(p + 32) = neg(gx);
    *(volatile s16 *)(p + 34) = gz;
}
