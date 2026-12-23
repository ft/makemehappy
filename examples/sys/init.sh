#!/bin/sh

set --                                                     \
    'kernel      v4.2.0'                                   \
    'cmsis_6     06d952b6713a2ca41c9224a62075e4059402a151' \
    'hal-stm32   1e753266ddfb4b07a8a0b1ec566e9637ea45d5ef' \
    'picolibc    560946f26db075c296beea5b39d99e6de43c9010' \
    'ufw         v7.1.0'

###############################################################################

url () {
    case "$1" in
    kernel)    REPLY='https://github.com/zephyrproject-rtos/zephyr.git'    ;;
    cmsis_6)   REPLY='https://github.com/zephyrproject-rtos/CMSIS_6.git'   ;;
    hal-stm32) REPLY='https://github.com/zephyrproject-rtos/hal_stm32.git' ;;
    picolibc)  REPLY='https://github.com/zephyrproject-rtos/picolibc.git'  ;;
    ufw)       REPLY='https://github.com/ft/ufw.git'                       ;;
    *) printf 'Unknown package: %s\n' "$1"
       exit 1 ;;
    esac
}

destination () {
    case "$1" in
    kernel) REPLY='zephyr/kernel'     ;;
    *)      REPLY="zephyr/modules/$1" ;;
    esac
}

clone () {
    _url="$1"
    _dst="$2"
    _rev="$3"
    mkdir -p "${_dst%/*}"                                        || exit 1
    git clone "$_url" "$_dst"                                    || exit 1
    git -C "$_dst" -c advice.detachedHead=false checkout "$_rev" || exit 1
}

###############################################################################

for data in "$@"; do
    pkg="${data%% *}"
    rev="${data##* }"

    url "$pkg"
    url="$REPLY"

    destination "$pkg"
    destination="$REPLY"

    [ -d "$destination" ] && continue

    clone "$url" "$destination" "$rev" || exit 1
done
