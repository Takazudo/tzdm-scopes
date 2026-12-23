#!/usr/bin/env bash
# Fetches the compiler, the Pico SDK and picotool at fixed versions into a folder outside the repository.
#   source firmware/tools/toolchain.sh [folder]     default: ~/.cache/tzdm-firmware
# Afterwards PICO_SDK_PATH, PICO_TOOLCHAIN_PATH and picotool_DIR are set. Needs curl, git, cmake, ninja, g++, xz.
fetch_firmware_tools() (
  set -euo pipefail
  mkdir -p "$1"
  cd "$1"
  local arm=arm-gnu-toolchain-14.2.rel1-x86_64-arm-none-eabi
  if [[ ! -e arm/.complete ]]; then
    [[ $(uname -sm) == 'Linux x86_64' ]] || { echo 'NOT RUN: only the compiler for Linux x86_64 is pinned' >&2; return 4; }
    rm -rf ./arm
    curl --retry 3 -fsSL "https://developer.arm.com/-/media/Files/downloads/gnu/14.2.rel1/binrel/$arm.tar.xz" -o arm.tar.xz
    echo '62a63b981fe391a9cbad7ef51b17e49aeaa3e7b0d029b36ca1e9c3b2a9b78823  arm.tar.xz' | sha256sum -c - >&2
    mkdir arm
    tar xJf arm.tar.xz -C arm --strip-components=1
    rm arm.tar.xz
    touch arm/.complete
  fi
  checkout() { # folder, address, commit
    [[ -d $1/.git ]] || git init -q "$1"
    [[ $(git -C "$1" rev-parse -q --verify HEAD || true) == "$3" ]] && return
    git -C "$1" fetch -q --depth 1 "$2" "$3"
    git -C "$1" -c advice.detachedHead=false checkout -q FETCH_HEAD
  }
  checkout pico-sdk https://github.com/raspberrypi/pico-sdk 079c6f39023649b154152db30f1d781e884879bc # 2.3.1
  git -C pico-sdk submodule update -q --init --depth 1 lib/tinyusb                                  # pinned by the SDK
  checkout picotool https://github.com/raspberrypi/picotool 2041936441b48a3cc53ae3da9e805229fe8f4e18 # 2.3.1
  if [[ ! -e picotool-installed/picotool/picotoolConfig.cmake ]]; then
    cmake -S picotool -B picotool-build -G Ninja -DPICO_SDK_PATH="$PWD/pico-sdk" -DPICOTOOL_NO_LIBUSB=1 \
      -DPICOTOOL_FLAT_INSTALL=1 -DCMAKE_INSTALL_PREFIX="$PWD/picotool-installed" >&2
    ninja -C picotool-build install >&2
  fi
)
_firmware_tools=${1:-$HOME/.cache/tzdm-firmware}
# In a process of its own: bash ignores "set -e" in everything that a condition calls, also after a wrong checksum.
if bash -c "$(declare -f fetch_firmware_tools); fetch_firmware_tools \"\$1\"" _ "$_firmware_tools"; then
  export PICO_SDK_PATH=$_firmware_tools/pico-sdk PICO_TOOLCHAIN_PATH=$_firmware_tools/arm
  export picotool_DIR=$_firmware_tools/picotool-installed/picotool
else
  echo 'FAIL firmware tools are not complete' >&2
  false
fi
