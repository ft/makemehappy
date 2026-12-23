from makemehappy.combination import combination

def maker(name):
    # This is just a silly example, concatenating two text files into a
    # combined output. The order of the inputs depend on the name of the
    # output, that is being generated.
    def _maker(output, parents):
        from pathlib import Path
        from makemehappy.combination import CombinationOutput
        import makemehappy.utilities as mmh

        inputs = [ Path("system.yaml"),
                   Path("system.py")]

        if name != "foobar":
            inputs.reverse()

        return CombinationOutput(mmh.cat, f"{name}.txt", inputs)

    return _maker

def cmake_stuff(name):
    # Speaking of silly examples, this thing just concatenates a number of
    # static library archives build with the posix board and the ufw package.
    def generate(output, parents):
        from pathlib import Path
        from makemehappy.combination import CombinationOutput
        import makemehappy.utilities as mmh
        # We know, that this generator is called with exactly one parent.
        parent = parents[0]
        # The board build is a cmake build, so mmh provides access to the full
        # CMake cache with the "cmake" method. Here we're using it to extract a
        # datum to use later on.
        board = parent.cmake("TARGET_BOARD")
        # This is grants access to the build directory of the parent:
        bd = parent.buildDirectory()
        # And this is the subdirectory, that the files we're interested in are
        # located:
        src = bd / "zephyr" / "modules" / "ufw"

        # Finally, just spit out a CombinationOutput. These generators are
        # allowed to return single outputs or lists of outputs, if they want to
        # generate multiple files.
        return CombinationOutput(mmh.cat, f"{name}-{board}.dat",
                                 [ src / "libufw.a",
                                   src / "libufw-sx.a",
                                   src / "libufw-tap.a" ])
    return generate

# These are orphan combinations, since they do not depend on any parent build.
combination('trivial/foobar', [], maker('foobar'))
combination('trivial/barbaz', [], maker('barbaz'))

combination('single/some-cmake-stuff',
            ['boards/posix/gnu/release'],
            cmake_stuff('silly-output'))
