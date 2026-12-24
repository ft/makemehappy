import contextlib
import json

from pathlib import Path

import makemehappy.utilities as mmh

def makeParam(name, value):
    if isinstance(value, list):
        exp = ",".join(value)
    else:
        exp = str(value)

    return [ '-D', f'{name}={exp}' ]

def makeParamsFromDict(d):
    rv = []
    for key in d:
        rv.append(makeParam(key, d[key]))
    return rv

def meson(lst):
    return mmh.commandWithArguments('meson', lst)

def configure(sourceDir, buildDir, profile = 'release', buildtool = 'ninja',
              nativeFiles = [], crossFiles = [], variables = {}, force = False):

    configureMark = Path(buildDir) / "meson-private" / "coredata.dat"

    args = [ "setup" ]

    if configureMark.exists():
        if force:
            args.append("--wipe")
        else:
            args.append("--reconfigure")

    args.extend([ "--buildtype", profile ])
    args.extend([ "--backend",   buildtool ])

    args.extend(list(map(lambda cf: [ "--cross-file",  cf ], crossFiles)))
    args.extend(list(map(lambda nf: [ "--native-file", nf ], nativeFiles)))

    for variable in variables.keys():
        args.extend(makeParam(variable, variables[variable]))

    args.extend([ buildDir, sourceDir ])

    return meson(args)

def compile(buildDir):
    return meson(["compile", "-C", buildDir])

def test(buildDir):
    return meson(["test", "-C", buildDir])

def clean(buildDir):
    return meson(["compile", "-C", buildDir, "--clean"])

def hasTests(log, buildDir):
    (stdout, stderr, rc) = mmh.stdoutProcess(
        meson(["introspect", "--tests", buildDir]))
    if rc != 0:
        log.error(f"Could not determine number of tests in {buildDir}")
        log.error(f"      rc: {rc}")
        log.error(f"  stdout: {stdout}")
        log.error(f"  stderr: {stderr}")
        return False
    data = json.loads(stdout)
    return len(data) > 0

def stepConfigure(cfg, log, env, stats,
                  sourceDir, buildDir, target = 'native',
                  profile = 'release', buildtool = 'ninja',
                  nativeFiles = [], crossFiles = [], variables = {},
                  force = False):
    cmd = configure(sourceDir, buildDir, profile, buildtool,
                    nativeFiles, crossFiles, variables, force)
    with contextlib.chdir(sourceDir):
        rc = mmh.loggedProcess(cfg, log, cmd, env)
    stats.logConfigure(rc)
    return (rc == 0)

def stepCompile(cfg, log, env, stats, sourceDir, buildDir):
    cmd = compile(buildDir)
    with contextlib.chdir(sourceDir):
        rc = mmh.loggedProcess(cfg, log, cmd, env)
    stats.logBuild(rc)
    return (rc == 0)

def stepTest(cfg, log, env, stats, sourceDir, buildDir):
    cmd = test(buildDir)
    with contextlib.chdir(sourceDir):
        rc = mmh.loggedProcess(cfg, log, cmd, env)
    stats.logTestsuite(rc)
    return (rc == 0)

def stepClean(cfg, log, env, stats, sourceDir, buildDir):
    cmd = clean(buildDir)
    with contextlib.chdir(sourceDir):
        rc = mmh.loggedProcess(cfg, log, cmd, env)
    return (rc == 0)
