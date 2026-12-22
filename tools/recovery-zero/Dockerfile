FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive

ARG PICO_SDK_COMMIT=bddd20f928ce76142793bef434d4f75f4af6e433

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       cmake \
       build-essential \
       ninja-build \
       python3 \
       git \
       ca-certificates \
       gcc-arm-none-eabi \
       libnewlib-arm-none-eabi \
       libstdc++-arm-none-eabi-newlib \
    && rm -rf /var/lib/apt/lists/*

# Official Raspberry Pi SDK, pinned. The local BadWDSD SDK disables TinyUSB.
RUN git clone --depth 1 --branch 2.1.1 \
        --recurse-submodules --shallow-submodules \
        https://github.com/raspberrypi/pico-sdk.git /opt/pico-sdk \
    && test "$(git -C /opt/pico-sdk rev-parse HEAD)" = "${PICO_SDK_COMMIT}"

ENV PICO_SDK_PATH=/opt/pico-sdk
