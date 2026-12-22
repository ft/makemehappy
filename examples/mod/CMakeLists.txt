cmake_minimum_required (VERSION 3.20.0)

include(InitialiseToolchain)

add_library(tiny STATIC src/tiny.c)
target_link_libraries(tiny PUBLIC ufw)
target_include_directories(tiny PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
MakeStrictCompilerC(tiny)

add_subdirectory(test)
