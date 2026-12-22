cmake_minimum_required (VERSION 3.20.0)

include(UFWTest)
ufw_test_init()

ufw_test_program(t-tiny t-tiny.c)
target_link_libraries(t-tiny PRIVATE tiny ufw ufw-tap)
MakeStrictCompilerC(t-tiny)

ufw_add_test_runner(NAME  tinylib-tests
                    TESTS $<TARGET_FILE:t-tiny>)
