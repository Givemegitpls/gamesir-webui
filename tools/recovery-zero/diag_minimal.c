// Minimal RP2040-Zero USB liveness diagnostic. No GPIO or target access.
#include <stdio.h>

#include "pico/stdlib.h"

int main(void) {
    stdio_init_all();
    while (true) {
        printf("ZERO ALIVE\n");
        sleep_ms(1000);
    }
}
