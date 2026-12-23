cmake_minimum_required(VERSION 3.20.0)
project(example-system NONE)

list(APPEND CMAKE_MODULE_PATH
  ${CMAKE_CURRENT_SOURCE_DIR}/zephyr/modules/ufw/cmake/modules)

include(InitialiseToolchain)
include(SetupUFW)

ufw_toplevel(ROOT ${CMAKE_SOURCE_DIR}/zephyr/modules/ufw)
enable_language(C)
enable_language(ASM)

initialise_toolchain()
ufw_subtree_build()
