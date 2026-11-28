# xeqm_c: builds libxeqm_wallet2_api_c.so from our C wrapper + XEQM's libwallet_merged.a.
#   cmake -S xeqm_c -B <build> -DXEQM_CORE_SRC=<xeqm_core_src> -DXEQM_CORE_BUILD=<core build dir>
# Only XEQM_* symbols are exported (xeqm_wallet2_api_c.map). Everything XEQM links statically
# (Boost, OpenSSL, libsodium, ZeroMQ, ...) stays hidden, so it cannot clash with the copies
# inside Cake's Monero/Wownero libraries loaded in the same process.
cmake_minimum_required(VERSION 3.16)
project(xeqm_c CXX C)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

set(XEQM_CORE_SRC "" CACHE PATH "XEQM core source tree (scripts/xeqm_core_src)")
set(XEQM_CORE_BUILD "" CACHE PATH "XEQM core build dir containing src/wallet/api/libwallet_merged.a")
set(WALLET_MERGED "${XEQM_CORE_BUILD}/src/wallet/api/libwallet_merged.a")
if(NOT EXISTS "${WALLET_MERGED}")
  message(FATAL_ERROR "libwallet_merged.a not found at ${WALLET_MERGED} (run plan step A1 first)")
endif()

add_library(xeqm_wallet2_api_c SHARED src/xeqm_wallet2_api_c.cpp)
target_include_directories(xeqm_wallet2_api_c
  PUBLIC src
  PRIVATE "${XEQM_CORE_SRC}/src/wallet/api")
# Exports are controlled by the version script (XEQM_* only) plus --exclude-libs, not by
# compile-time visibility (a hidden preset would also hide the extern "C" API).
set_target_properties(xeqm_wallet2_api_c PROPERTIES
  LINK_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/src/xeqm_wallet2_api_c.map")
target_link_options(xeqm_wallet2_api_c PRIVATE
  "-Wl,--version-script=${CMAKE_CURRENT_SOURCE_DIR}/src/xeqm_wallet2_api_c.map"
  "-Wl,--exclude-libs,ALL"
  "-Wl,--no-undefined"
  "-Wl,-z,relro" "-Wl,-z,now" "-Wl,-z,noexecstack"
  "-static-libstdc++" "-static-libgcc")
# XEQM's wallet_merged omits hidapi/libusb (used by its Ledger code) on desktop Linux; link the
# copies its static-deps build produced. They are absent (and not needed) for Android.
set(XEQM_EXTRA_LIBS)
foreach(l libhidapi-libusb.a libusb-1.0.a)
  if(EXISTS "${XEQM_CORE_BUILD}/static-deps/lib/${l}")
    list(APPEND XEQM_EXTRA_LIBS "${XEQM_CORE_BUILD}/static-deps/lib/${l}")
  endif()
endforeach()

target_link_libraries(xeqm_wallet2_api_c PRIVATE
  -Wl,--start-group "${WALLET_MERGED}" ${XEQM_EXTRA_LIBS} -Wl,--end-group
  pthread dl rt)

# C test program (links the shared library like Dart's FFI will)
add_executable(a2_test test/a2_test.c)
target_link_libraries(a2_test PRIVATE xeqm_wallet2_api_c)
