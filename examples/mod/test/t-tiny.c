#include <stdbool.h>
#include <stdlib.h>

#include <ufw/compiler.h>
#include <ufw/test/tap.h>

#include "tiny.h"

int
main(UNUSED int argc, UNUSED char *argv[])
{
    plan(5);
    ok(true, "true is true");
    ok((1 + 2) == 3, "math works");
    ok(times2(0) == 0, "2 times 0 is 0");
    okx(times2(23) == 46);
    okx(times2(-42) == -84);
    return EXIT_SUCCESS;
}
