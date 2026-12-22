cmake_minimum_required(VERSION 3.13)

if(NOT DEFINED ENV{PICO_SDK_PATH})
  message(FATAL_ERROR "PICO_SDK_PATH is not set; point it at a pico-sdk checkout")
endif()
set(PICO_BOARD waveshare_rp2040_zero CACHE STRING "Board type")
include($ENV{PICO_SDK_PATH}/external/pico_sdk_import.cmake)

project(recovery_zero C CXX ASM)
set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)

pico_sdk_init()

add_executable(recovery_zero main.c)
pico_generate_pio_header(recovery_zero ${CMAKE_CURRENT_LIST_DIR}/usb_key.pio)
target_include_directories(recovery_zero PRIVATE ${CMAKE_CURRENT_LIST_DIR})
target_link_libraries(recovery_zero pico_stdlib hardware_pio hardware_clocks)

pico_enable_stdio_usb(recovery_zero 1)
pico_enable_stdio_uart(recovery_zero 0)
pico_add_extra_outputs(recovery_zero)

add_executable(recovery_zero_diag diag_minimal.c)
target_link_libraries(recovery_zero_diag pico_stdlib)
pico_enable_stdio_usb(recovery_zero_diag 1)
pico_enable_stdio_uart(recovery_zero_diag 0)
pico_add_extra_outputs(recovery_zero_diag)
