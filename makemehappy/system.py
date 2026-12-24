import copy
import os
import json

import makemehappy.private as prv
import makemehappy.utilities as mmh
import makemehappy.cut as cut
import makemehappy.cargo as cargo
import makemehappy.cmake as cmake
import makemehappy.meson as meson
import makemehappy.combination as comb
import makemehappy.hooks as h
import makemehappy.manifest as m
import makemehappy.zephyr as z

from pathlib import Path

defaults = { 'build-configs'      : [ 'debug', 'release' ],
             'build-system'       : None,
             'build-tool'         : 'ninja',
             'environment'        : {},
             'install'            : True,
             'install-dir'        : 'artifacts',
             'ufw'                : '${system}/libraries/ufw',
             'dtc-overlays'       : [ ],
             'kconfig'            : [ ],
             'snippets'           : [ ],
             'variables'          : {},
             'zephyr-kernel'      : '${system}/zephyr/kernel',
             'zephyr-module-path' : [ '${system}/zephyr/modules' ],
             'zephyr-template'    : 'applications/${application}' }

class Instance:
    def __init__(self, name, spec):
        self.name = name
        self.spec = spec

    def __str__(self):
        return self.name

    def __lt__(self, other):
        return self.name < other.name

def makeCargoInstances(prj):
    instances = []
    name = prj['project']
    for cfg in prj['build-configs']:
        for tc in prj['targets']:
            instances.append(
                Instance(f'cargo/{name}/{tc}/{cfg}', prj))
    return instances

def makeMesonInstances(prj):
    instances = []
    name = prj['project']
    for cfg in prj['build-configs']:
        for tc in prj['targets']:
            instances.append(
                Instance(f'meson/{name}/{tc}/{cfg}', prj))
    return instances

def makeZephyrInstances(zephyr):
    instances = []
    name = zephyr['application']
    for cfg in zephyr['build-configs']:
        for build in zephyr['build']:
            for tc in build['toolchains']:
                tcname = ''
                if (isinstance(tc, str)):
                    tcname = tc
                else:
                    tcname = tc['name']
                for board in build['boards']:
                    instances.append(
                        Instance(f'zephyr/{board}/{name}/{tcname}/{cfg}',
                                 zephyr))
    return instances

def makeBoardInstances(board):
    instances = []
    for cfg in board['build-configs']:
        for tc in board['toolchains']:
            instances.append(
                Instance(f'boards/{board["name"]}/{tc}/{cfg}', board))
    return instances

def makeInstances(data):
    boards = []
    cargo = []
    meson = []
    zephyr = []
    if ('zephyr' in data):
        for z in data['zephyr']:
            zephyr += makeZephyrInstances(z)
    if ('boards' in data):
        for b in data['boards']:
            boards += makeBoardInstances(b)
    if ('cargo' in data):
        for c in data['cargo']:
            cargo += makeCargoInstances(c)
    if ('meson' in data):
        for c in data['meson']:
            meson += makeMesonInstances(c)
    rv = boards + cargo + meson + zephyr
    rv.sort()
    return rv

def maybeCopy(thing, common, key):
    # If something is a dict in "defaults", we merge upwards through defaults,
    # common and the final thing. This allows specifying general things for
    # everything with extending and overriding the way down. You cannot remove
    # things down the stack, of course.
    if (key in defaults and isinstance(defaults[key], dict)):
        if (not key in thing):
            thing[key] = {}

        if (key in common):
            thing[key] = { **common[key], **thing[key] }

        thing[key] = { **defaults[key], **thing[key] }
        return

    # Other values pick from common or defaults, in that order whichever one
    # has a value first.
    if (not key in thing):
        if (key in common):
            thing[key] = common[key]
        else:
            thing[key] = defaults[key]

def fill(thing, common):
    for key in defaults:
        maybeCopy(thing, common, key)

def fillData(data):
    if ('common' not in data):
        data['common'] = {}

    if ('zephyr' in data):
        for z in data['zephyr']:
            fill(z, data['common'])
    if ('cargo' in data):
        for c in data['cargo']:
            fill(c, data['common'])
            if 'targets' not in c:
                c['targets'] = [ 'native' ]
    if ('meson' in data):
        for c in data['meson']:
            fill(c, data['common'])
            if 'targets' not in c:
                c['targets'] = [ 'native' ]
    if ('boards' in data):
        for b in data['boards']:
            fill(b, data['common'])

def getSpec(data, key, name):
    for d in data:
        if (name == d[key]):
            return d
    return None

class InvalidArguments(Exception):
    pass

class InvalidBuildTree(Exception):
    pass

class InvalidPathExtension(Exception):
    pass

class InvalidSystemInstance(Exception):
    pass

class InvalidBuildSpec(Exception):
    pass

class SystemFailedSomeBuilds(Exception):
    pass

class SystemInstanceBoard:
    def __init__(self, sys, board, tc, cfg):
        self.skipConfigure = False
        self.sys = sys
        self.board = board
        self.tc = tc
        self.cfg = cfg
        self.spec = getSpec(self.sys.data['boards'], 'name', self.board)
        self.variables = mmh.expandFileDict(self.spec['variables'])
        self.envvars = {}
        self.systemdir = os.getcwd()
        if ('environment' in self.spec):
            self.envvars = mmh.expandFileDict(self.spec['environment'])
            self.env = mmh.makeEnvironment(self.sys.log,
                                           self.sys.args.environment_overrides,
                                           self.envvars)
        else:
            self.env = mmh.makeEnvironment(self.sys.log, True, {})

        if (sys.mode == 'system-single'):
            self.builddir = self.sys.args.directory
            self.installdir = os.path.join(self.systemdir,
                                           self.sys.args.directory,
                                           self.spec['install-dir'])
        else:
            self.builddir = os.path.join(self.sys.args.directory, 'boards',
                                         self.board, self.tc, self.cfg)
            self.installdir = os.path.join(self.systemdir,
                                           self.sys.args.directory,
                                           self.spec['install-dir'],
                                           self.board, self.tc, self.cfg)
        self.sys.stats.systemBoard(
            self.builddir, tc, board, cfg, self.spec['build-tool'])

    def configure(self):
        cargs = cmake.makeParamsFromDict(self.variables)
        if self.sys.args.cmake is not None:
            cargs += self.sys.args.cmake

        cmd = cmake.configureBoard(
            log         = self.sys.log,
            args        = cargs,
            ufw         = self.spec['ufw'],
            board       = self.board,
            buildconfig = self.cfg,
            toolchain   = self.tc,
            sourcedir   = '.',
            builddir    = self.builddir,
            installdir  = self.installdir,
            buildtool   = self.spec['build-tool'],
            buildsystem = self.spec['build-system'])

        prv.removeConfigureStamp(self.builddir)
        rc = mmh.loggedProcess(self.sys.cfg, self.sys.log, cmd, self.env)
        if (rc == 0):
            prv.touchConfigureStamp(self.builddir)
        self.sys.stats.logConfigure(rc)
        return (rc == 0)

    def compile(self):
        return cmake.stepBuild(self.sys.cfg, self.sys.log,
                               self.env, self.sys.stats,
                               self.builddir)

    def clean(self):
        return cmake.stepClean(self.sys.cfg, self.sys.log,
                               self.env, self.sys.stats,
                               self.builddir)

    def install(self):
        return cmake.stepInstall(
            self.sys.cfg, self.sys.log,
            self.env, self.sys.stats,
            self.builddir,
            mmh.get_install_components(self.sys.log,
                                       self.spec['install']))

    def testsEnabled(self):
        self.numberOfTests = cmake.countTests(self.builddir)
        return (self.numberOfTests > 0)

    def test(self):
        return cmake.stepTest(self.sys.cfg, self.sys.log,
                              self.env, self.sys.stats,
                              self.builddir, self.numberOfTests)

class SystemInstanceMeson:
    def __expand_string_or_list(self, dct, key):
        data = dct[key]
        if isinstance(data, str):
            return [ mmh.expandFile(data) ]
        else:
            return list(map(mmh.expandFile, data))

    def __init__(self, sys, prj, tc, cfg):
        self.skipConfigure = False
        self.sys = sys
        self.prj = prj
        self.tc = tc
        self.cfg = cfg
        self.spec = getSpec(self.sys.data['meson'], 'project', self.prj)
        self.source = mmh.expandFile(self.spec['source'])
        self.variables = mmh.expandFileDict(self.spec['variables'])
        self.envvars = {}
        self.systemdir = os.getcwd()
        if ('environment' in self.spec):
            self.envvars = mmh.expandFileDict(self.spec['environment'])
            self.env = mmh.makeEnvironment(self.sys.log,
                                           self.sys.args.environment_overrides,
                                           self.envvars)
        else:
            self.env = mmh.makeEnvironment(self.sys.log, True, {})

        self.mesonTarget = {}
        if 'meson-targets' in self.sys.data:
            if self.tc in self.sys.data['meson-targets']:
                self.mesonTarget = self.sys.data['meson-targets'][self.tc]

        if "variables" in self.mesonTarget:
            data = self.mesonTarget['variables']
            self.variables = { **data, **self.variables }

        self.nativeFiles = []
        if "native-files" in self.mesonTarget:
            self.nativeFiles.extend(
                self.__expand_string_or_list(self.mesonTarget, 'native-files'))

        if "native-files" in self.spec:
            self.nativeFiles.extend(
                self.__expand_string_or_list(self.spec, 'native-files'))

        self.crossFiles = []
        if "cross-files" in self.mesonTarget:
            self.crossFiles.extend(
                self.__expand_string_or_list(self.mesonTarget, 'cross-files'))

        if "cross-files" in self.spec:
            self.crossFiles.extend(
                self.__expand_string_or_list(self.spec, 'cross-files'))

        if (sys.mode == 'system-single'):
            self.builddir = self.sys.args.directory
        else:
            self.builddir = os.path.join(self.sys.args.directory, 'meson',
                                         self.prj, self.tc, self.cfg)
            if not os.path.isabs(self.builddir):
                self.builddir = os.path.join(self.systemdir, self.builddir)

        self.sys.stats.meson(self.builddir, tc, prj, cfg,
                             self.spec['build-tool'])

    def configure(self):
        prv.removeConfigureStamp(self.builddir)
        rc = meson.stepConfigure(cfg         = self.sys.cfg,
                                 log         = self.sys.log,
                                 env         = self.env,
                                 stats       = self.sys.stats,
                                 sourceDir   = self.source,
                                 buildDir    = self.builddir,
                                 target      = self.tc,
                                 profile     = self.cfg,
                                 nativeFiles = self.nativeFiles,
                                 crossFiles  = self.crossFiles,
                                 variables   = self.variables,
                                 force       = self.sys.args.force_build)

        if rc:
            prv.touchConfigureStamp(self.builddir)

        return rc

    def compile(self):
        return meson.stepCompile(self.sys.cfg, self.sys.log,
                                 self.env, self.sys.stats,
                                 self.source, self.builddir)

    def clean(self):
        return meson.stepClean(self.sys.cfg, self.sys.log,
                               self.env, self.sys.stats,
                               self.source, self.builddir)

    def install(self):
        if self.sys.args.verbose:
            self.sys.log.info('Meson build type does not implement installation')
        return True

    def testsEnabled(self):
        return meson.hasTests(self.sys.log, self.builddir)

    def test(self):
        return meson.stepTest(self.sys.cfg, self.sys.log,
                              self.env, self.sys.stats,
                              self.source, self.builddir)

class SystemInstanceCargo:
    def __init__(self, sys, prj, tc, cfg):
        self.skipConfigure = True
        self.sys = sys
        self.prj = prj
        self.tc = tc
        self.cfg = cfg
        self.spec = getSpec(self.sys.data['cargo'], 'project', self.prj)
        self.source = mmh.expandFile(self.spec['source'])
        self.features = self.spec['features'] if 'features' in self.spec else []
        self.variables = mmh.expandFileDict(self.spec['variables'])
        self.envvars = {}
        self.systemdir = os.getcwd()
        if ('environment' in self.spec):
            self.envvars = mmh.expandFileDict(self.spec['environment'])
            self.env = mmh.makeEnvironment(self.sys.log,
                                           self.sys.args.environment_overrides,
                                           self.envvars)
        else:
            self.env = mmh.makeEnvironment(self.sys.log, True, {})

        if (sys.mode == 'system-single'):
            self.builddir = self.sys.args.directory
        else:
            self.builddir = os.path.join(self.sys.args.directory, 'cargo',
                                         self.prj, self.tc)

        if os.path.isabs(self.builddir) is False:
            self.builddir = os.path.join(os.getcwd(), self.builddir)

        self.sys.stats.cargo(os.path.join(self.builddir, self.cfg),
                             self.tc, self.prj, self.cfg)

    def compile(self):
        return cargo.stepBuild(self.sys.cfg, self.sys.log,
                               self.env, self.sys.stats,
                               self.source,
                               self.builddir,
                               self.tc, self.cfg,
                               self.features,
                               self.variables)

    def testsEnabled(self):
        if 'tests' in self.spec:
            return self.spec['tests']
        return True

    def test(self):
        return cargo.stepTest(self.sys.cfg, self.sys.log,
                              self.env, self.sys.stats,
                              self.source, self.builddir)

    def clean(self):
        return cargo.stepClean(self.sys.cfg, self.sys.log,
                               self.env, self.sys.stats,
                               self.source, self.builddir)

    def install(self):
        if self.sys.args.verbose:
            self.sys.log.info('Cargo build type does not implement installation')
        return True

class SystemInstanceZephyr:
    def __init__(self, sys, board, app, tc, cfg):
        self.skipConfigure = False
        self.sys = sys
        self.board = board
        self.zephyr_board = self.sys.matchZephyrAlias(board)
        self.app = app
        self.tc = tc
        self.cfg = cfg
        self.spec = getSpec(self.sys.data['zephyr'], 'application', self.app)
        self.variables = mmh.expandFileDict(self.spec['variables'])
        self.envvars = {}
        self.systemdir = os.getcwd()
        if ('environment' in self.spec):
            self.envvars = mmh.expandFileDict(self.spec['environment'])
            self.env = mmh.makeEnvironment(self.sys.log,
                                           self.sys.args.environment_overrides,
                                           self.envvars)
        else:
            self.env = mmh.makeEnvironment(self.sys.log, True, {})

        if (sys.mode == 'system-single'):
            self.builddir = self.sys.args.directory
            self.installdir = os.path.join(self.systemdir,
                                           self.sys.args.directory,
                                           self.spec['install-dir'])
        else:
            self.builddir = os.path.join(self.sys.args.directory, 'zephyr',
                                         self.board, self.app, self.tc,
                                         self.cfg)
            self.installdir = os.path.join(self.systemdir,
                                           self.sys.args.directory,
                                           self.spec['install-dir'],
                                           self.board, self.tc, self.app,
                                           self.cfg)
        self.sys.stats.systemZephyr(self.builddir,
                                    app, tc, self.zephyr_board, cfg,
                                    self.spec['build-tool'])

        self.build = z.findBuild(self.spec['build'], self.tc, self.board)

        tmp = copy.deepcopy(self.spec)
        tmp.pop('build', None)
        self.build = { **self.build, **tmp }
        if 'base-modules' in self.build:
            self.build['modules'].extend(build['base-modules'])
        if 'modules' not in self.build:
            self.build['modules'] = [ ]
        self.env['ZEPHYR_BASE'] = mmh.expandFile(self.build['zephyr-kernel'])

    def configure(self):
        cargs = cmake.makeParamsFromDict(self.variables)
        if self.sys.args.cmake is not None:
            cargs += self.sys.args.cmake

        appvariant = None
        if 'variant' in self.build:
            appvariant = self.build['variant']

        prv.removeConfigureStamp(self.builddir)

        try:
            cmd = cmake.configureZephyr(
                log         = self.sys.log,
                args        = cargs,
                ufw         = self.build['ufw'],
                zephyr_board= self.zephyr_board,
                buildconfig = self.cfg,
                toolchain   = z.findToolchain(self.build, self.tc),
                sourcedir   = '.',
                builddir    = self.builddir,
                installdir  = self.installdir,
                name        = self.build['application'],
                variant     = appvariant,
                buildtool   = self.build['build-tool'],
                buildsystem = self.build['build-system'],
                appsource   = self.build['source'],
                kernel      = self.build['zephyr-kernel'],
                dtc         = self.build['dtc-overlays'],
                kconfig     = self.build['kconfig'],
                modulepath  = self.build['zephyr-module-path'],
                modules     = self.build['modules'],
                snippets    = self.build['snippets'])
        except mmh.InvalidVariantSpecifier:
            self.sys.stats.logConfigure(1)
            return False

        rc = mmh.loggedProcess(self.sys.cfg, self.sys.log, cmd, self.env)
        if (rc == 0):
            prv.touchConfigureStamp(self.builddir)
        self.sys.stats.logConfigure(rc)
        return (rc == 0)

    def compile(self):
        return cmake.stepBuild(self.sys.cfg, self.sys.log,
                               self.env, self.sys.stats,
                               self.builddir)

    def clean(self):
        return cmake.stepClean(self.sys.cfg, self.sys.log,
                               self.env, self.sys.stats,
                               self.builddir)

    def install(self):
        return cmake.stepInstall(
            self.sys.cfg, self.sys.log,
            self.env, self.sys.stats,
            self.builddir,
            mmh.get_install_components(self.sys.log,
                                       self.spec['install']))

    def testsEnabled(self):
        self.numberOfTests = cmake.countTests(self.builddir)
        return (self.numberOfTests > 0)

    def test(self):
        return cmake.stepTest(self.sys.cfg, self.sys.log,
                              self.env, self.sys.stats,
                              self.builddir, self.numberOfTests)

def splitInstanceString(s, names):
    n = len(names)
    tokens = s.split('/')
    m = len(tokens)

    if n != m:
        return None

    data = {}
    for (key, value) in zip(names, tokens):
        data[key] = value

    return data

def parseSystemInstanceString(s):
    if (s.startswith("zephyr/")):
        data = splitInstanceString(s, ["kind", "board", "application",
                                       "toolchain", "build-config"])
    elif (s.startswith("boards/")):
        data = splitInstanceString(s, ["kind", "board",
                                       "toolchain", "build-config"])
    elif (s.startswith("cargo/")):
        data = splitInstanceString(s, ["kind", "application",
                                       "toolchain", "build-config"])
    elif (s.startswith("meson/")):
        data = splitInstanceString(s, ["kind", "application",
                                       "toolchain", "build-config"])
    else:
        raise InvalidSystemInstance(s)

    if data is None:
        raise InvalidSystemInstance(s)
    return data

class SystemInstance:
    def __init__(self, sys, description):
        self.sys = sys
        self.desc = description
        self.success = False
        tok = parseSystemInstanceString(description)
        if (tok["kind"] == "zephyr"):
            (self.kind, self.board, self.app, self.tc, self.cfg) = \
                (tok["kind"], tok["board"], tok["application"],
                 tok["toolchain"], tok["build-config"])
            self.instance = SystemInstanceZephyr(
                self.sys, self.board, self.app, self.tc, self.cfg)
        elif (tok["kind"] == "boards"):
            self.app = None
            (self.kind, self.board, self.tc, self.cfg) = \
                (tok["kind"], tok["board"],
                 tok["toolchain"], tok["build-config"])
            self.instance = SystemInstanceBoard(
                self.sys, self.board, self.tc, self.cfg)
        elif (tok["kind"] == "cargo"):
            self.board = None
            (self.kind, self.app, self.tc, self.cfg) = \
                (tok["kind"], tok["application"],
                 tok["toolchain"], tok["build-config"])
            self.instance = SystemInstanceCargo(
                self.sys, self.app, self.tc, self.cfg)
        elif (tok["kind"] == "meson"):
            self.board = None
            (self.kind, self.app, self.tc, self.cfg) = \
                (tok["kind"], tok["application"],
                 tok["toolchain"], tok["build-config"])
            self.instance = SystemInstanceMeson(
                self.sys, self.app, self.tc, self.cfg)
        else:
            raise InvalidSystemInstance(description)

    def kind(self):
        return self.kind

    def configure(self):
        if self.instance.skipConfigure:
            return True
        self.sys.log.info('Configuring system instance: {}'.format(self.desc))
        h.phase_hook('pre/configure', log = self.sys.log, args = self.sys.args,
                     cfg = self.sys.cfg, data = self.sys.data)
        success = mmh.maybeShowPhase(self.sys.log, 'configure', self.desc,
                                     self.sys.args, self.instance.configure)
        h.phase_hook('post/configure', log = self.sys.log,
                     args = self.sys.args, cfg = self.sys.cfg,
                     data = self.sys.data, success = success)
        return success

    def compile(self):
        self.sys.log.info('Compiling system instance: {}'.format(self.desc))
        h.phase_hook('pre/compile', log = self.sys.log, args = self.sys.args,
                     cfg = self.sys.cfg, data = self.sys.data)
        success = mmh.maybeShowPhase(self.sys.log, 'compile', self.desc,
                                     self.sys.args, self.instance.compile)
        h.phase_hook('post/compile', log = self.sys.log, args = self.sys.args,
                     cfg = self.sys.cfg, data = self.sys.data,
                     success = success)
        return success

    def test(self):
        if (self.instance.testsEnabled()):
            self.sys.log.info('Testing system instance: {}'.format(self.desc))
            h.phase_hook('pre/test', log = self.sys.log,
                         args = self.sys.args, cfg = self.sys.cfg,
                         data = self.sys.data)
            success = mmh.maybeShowPhase(self.sys.log, 'test', self.desc,
                                         self.sys.args, self.instance.test)
            h.phase_hook('post/test', log = self.sys.log,
                         args = self.sys.args, cfg = self.sys.cfg,
                         data = self.sys.data, success = success)
            return success
        return True

    def install(self):
        self.sys.log.info('Installing system instance: {}'.format(self.desc))
        if self.instance.spec['install'] == False:
            self.sys.log.info('System installation disabled')
            return True
        h.phase_hook('pre/install', log = self.sys.log, args = self.sys.args,
                     cfg = self.sys.cfg, data = self.sys.data)
        success = mmh.maybeShowPhase(self.sys.log, 'install', self.desc,
                                     self.sys.args, self.instance.install)
        h.phase_hook('post/install', log = self.sys.log, args = self.sys.args,
                     cfg = self.sys.cfg, data = self.sys.data)
        return success

    def clean(self):
        self.sys.log.info('Cleaning system instance: {}'.format(self.desc))
        h.phase_hook('pre/clean', log = self.sys.log, args = self.sys.args,
                     cfg = self.sys.cfg, data = self.sys.data)
        success = mmh.maybeShowPhase(self.sys.log, 'clean', self.desc,
                                     self.sys.args, self.instance.clean)
        h.phase_hook('post/clean', log = self.sys.log, args = self.sys.args,
                     cfg = self.sys.cfg, data = self.sys.data)
        return success

    def build(self):
        if (not self.sys.args.force_build and
           prv.gotConfigureStamp(self.instance.builddir)):
            return self.rebuild()
        self.success = (self.configure() and
                        self.compile()   and
                        self.test()      and
                        self.install())
        return self.success

    def rebuild(self):
        self.success = (self.compile()   and
                        self.test()      and
                        self.install())
        return self.success

    def succeeded(self):
        return self.success

class System:
    def __init__(self, log, version, cfg, args, combinations):
        self.stats = cut.ExecutionStatistics(cfg, log)
        self.stats.checkpoint('system-initialisation')
        self.active_combinations = []
        self.version = version
        self.log = log
        self.cfg = cfg
        self.args = args
        self.spec = args.system_spec
        self.combinations = combinations
        self.singleInstance = None
        if args.single_instance is None:
            self.mode = None
        elif (args.single_instance):
            n = len(args.instances)
            if (n == 1):
                self.singleInstance = args.instances[0]
            elif ((n > 1) or (n == 0 and not os.path.exists(args.directory))):
                log.error(
                    'system: --single-instance requires exactly one instance. {} specified.'
                    .format(n))
                raise InvalidBuildTree()
            self.mode = 'system-single'
        else:
            self.mode = 'system-multi'

        def combinationEntry(c):
            log.info(f'Combination: {c}')
            mmh.nextInstance()
            if (args.log_to_file and args.show_phases):
                string = mmh.extendPhasesNote(f'combination/{c}')
                print(string, flush = True)

        def combinationFinish(c, result):
            if result is not None:
                log.info(f'Combination: {c} {result}')
            if (args.log_to_file and args.show_phases and result is not None):
                string = mmh.extendPhasesNote(f'combination/{c} ...{result}')
                print(string, flush = True)

        self.combinations.setCallbacks(combinationEntry, combinationFinish)
        self.combinations.setStats(self.stats)
        self.combinations.setBuildRoot(self.args.directory)

    def buildRoot(self):
        return self.args.directory

    def setupDirectory(self):
        d = self.args.directory
        if (os.path.exists(d)):
            self.log.info('Build directory {} exists: Examining...'.format(d))
        else:
            os.makedirs(d, mode=0o755, exist_ok=True)

    def load(self):
        self.log.info("Loading system specification: {}".format(self.spec))
        self.data = mmh.load(self.spec)
        fillData(self.data)
        self.instance_data = makeInstances(self.data)
        self.instances = list(map(lambda inst: inst.name, self.instance_data))
        self.zephyr_aliases = z.generateZephyrAliases(self.data)
        if ('evaluate' in self.data):
            mmh.loadPython(self.log, self.data['evaluate'],
                           localenv = { 'system_instances': self.instances,
                                        'build_prefix':     self.buildRoot(),
                                        'logging':          self.log},
                           force = self.args.load_insecure_files)

        ics = mmh.patternsToList(self.instances +
                                 self.combinations.listNames(),
                                 self.args.instances)
        error = False
        lst = []
        prefix = 'combination/'
        offset = len(prefix)
        self.active_combinations = list(
            filter(lambda x: x.startswith('combination/'), ics))
        self.args.instances = list(
            filter(lambda x: x.startswith('combination/') == False, ics))

        for combination in self.active_combinations:
            name = combination[offset:]
            if name not in self.combinations.combinations:
                self.log.error("Unknown combination: {}", instance)
                error = True
            else:
                for p in self.combinations.combinations[name].parents:
                    if p not in lst:
                        lst.append(p)

        lst.extend(self.args.instances)
        for instance in lst:
            if (instance not in self.instances):
                self.log.error("Unknown instance: {}", instance)
                error = True

        if (error):
            raise InvalidSystemSpec()

        self.args.instances = list(set(lst))
        self.args.instances.sort()

        if ('evaluate' in self.data):
            h.startup_hook(cfg = self.cfg, data = self.data)

    def newInstance(self, desc):
        return SystemInstance(self, desc)

    def showStats(self):
        self.stats.checkpoint('finish')
        self.stats.renderStatistics()
        if self.stats.wasSuccessful():
            self.log.info('All {} builds succeeded.'.format(
                self.stats.countBuilds()))
        else:
            self.log.info('{} build(s) out of {} failed.'
                          .format(self.stats.countFailed(),
                                  self.stats.countBuilds()))
            raise SystemFailedSomeBuilds()

    def matchZephyrAlias(self, name):
        return self.zephyr_aliases.get(name, name)

    def _builder(self, fnc, instances):
        for i in instances:
            self.log.info("    {}".format(i))
        cn = 0
        an = len(self.active_combinations)
        instn = len(instances)
        if an > 0:
            # When combinations were named on the command line, set all
            # combinations not named to be assumed already done.
            #
            # We are marking things as "done" before calling countPossible, so
            # that combinations without dependencies do not offset the count
            # for expected combinations builds.
            self.combinations.only(self.active_combinations)
        if not self.args.no_combinations:
            cn = self.combinations.countPossible(instances)
        mmh.expectedInstances(instn + cn)
        if not self.args.no_combinations:
            # Run all combinations without dependencies first.
            self.combinations.execute()
        for instance in instances:
            mmh.nextInstance()
            sys = self.newInstance(instance)
            f = getattr(sys, fnc)
            f()
            if not self.args.no_combinations:
                self.combinations.addParent(instance, self.buildRoot(), sys)
                self.combinations.execute()
        return True

    def rebuildInstances(self, instances):
        self._builder('rebuild', instances)

    def buildInstances(self, instances):
        self._builder('build', instances)

    def cleanInstances(self, instances):
        for v in instances:
            self.log.info("    {}".format(v))
        for instance in instances:
            sys = self.newInstance(instance)
            sys.clean()
        return True

    def withoutInstancesOrCombinations(self):
        if len(self.args.instances) != 0:
            return False
        if len(self.active_combinations) != 0:
            return False
        return True

    def build(self):
        self.setupDirectory()
        if self.singleInstance is not None:
            self.log.info("Building single system instance:")
            self.buildInstances([ self.singleInstance ])
        elif self.withoutInstancesOrCombinations():
            self.log.info("Building full system:")
            self.buildInstances(self.instances)
        else:
            self.log.info("Building selected instance(s):")
            self.buildInstances(self.args.instances)
        self.showStats()

    def rebuild(self):
        self.setupDirectory()
        if self.singleInstance is not None:
            self.log.info("Re-Building single system instance:")
            self.rebuildInstances([ self.singleInstance ])
        elif self.withoutInstancesOrCombinations():
            self.log.info("Re-Building full system:")
            self.rebuildInstances(self.instances)
        else:
            self.log.info("Re-Building selected instance(s):")
            self.rebuildInstances(self.args.instances)
        self.showStats()

    def clean(self):
        self.setupDirectory()
        if self.singleInstance is not None:
            self.log.info("Cleaning single system instance:")
            self.cleanInstances([ self.singleInstance ])
        elif len(self.args.instances) == 0:
            self.log.info("Cleaning up full system:")
            self.cleanInstances(self.instances)
        else:
            self.log.info("Cleaning selected instance(s):")
            self.cleanInstances(self.args.instances)

    def cmdCombinations(self):
        return comb.combinationTool(self.buildRoot(), self.log, self.args)

    def deploy(self):
        m.manifest.prefix(self.args.destination)

        if ('manifest' in self.data):
            mmh.loadPython(self.log, self.data['manifest'],
                           localenv = { 'system_instances': self.instances,
                                        'build_prefix':     self.buildRoot(),
                                        'logging':          self.log},
                           force = self.args.load_insecure_files)
        else:
            if self.args.json:
                print("false")
            else:
                print('deploy: No manifest specified!')
                self.log.error('deploy: No manifest specified!')
            return False

        m.manifest.withSpecification(self.data['manifest'])
        m.manifest.validate()
        final = m.manifest.final()

        if (self.args.show):
            spec = m.manifest.listSpec()
            if spec is None:
                print('Manifest yielded empty spec.')
                return True
            for line in spec:
                print(line)
            print(f'Deployment into: {final}')
            return True

        self.setupDirectory()
        m.manifest.collect(self.log)

        if (self.args.json):
            m.manifest.dumpJSON()
            return True

        if (self.args.listCollection):
            col = m.manifest.listCollection()
            if col is None:
                print('Manifest yielded empty file collection.')
                return True
            for line in col:
                print(line)
            print(f'Deployment into: {final}')
            return True

        uniquenessviolations = m.manifest.uniquenessViolations()
        if len(uniquenessviolations) > 0:
            self.log.error(f'{len(uniquenessviolations)} uniqueness ' +
                           'violation(s) in manifest!')
            for uv in uniquenessviolations:
                self.log.error(str(uv) + ':')
                for s in uv.strlist():
                    self.log.error(' - ' + s)
            return False

        issues = m.manifest.issues()
        if len(issues) > 0:
            printi = self.log.error if self.args.strict else self.log.warn
            printi(f'Found {len(issues)} issue(s) in manifest.')
            for issue in issues:
                printi('  - ' + str(issue))
            if self.args.strict:
                printi('All issues considered errors with --strict.')
                return False

        title = f'Deploying into {final}'

        try:
            finalExists = m.manifest.destinationExists()
        except FileExistsError:
            print('Destination exists, but is not a directory!')
            print(f'Pathname: {final}')
            return False

        self.log.info(title)
        print(title)

        if finalExists and not self.args.keep:
            print(f'Removing existing destination directory!')
            m.manifest.removeDestination()

        errors = m.manifest.deploy(self.args.verbose,
                                   self.args.raise_exceptions)
        errorsn = len(errors)
        if errorsn == 0:
            h.checkpoint_hook('post/deploy',
                              log    = self.log,
                              cfg    = self.cfg,
                              data   = self.data,
                              final  = m.manifest.final(),
                              prefix = m.manifest._prefix,
                              subdir = m.manifest._subdir,
                              strict = self.args.strict)
            return True

        print(f'{errorsn} errors while deploying. Please check:')
        for error in errors:
            if isinstance(error, str):
                print('  ' + error)
                continue
            msg = error.msg()
            if isinstance(msg, list):
                for line in msg:
                    print(' ', line)
            else:
                print(' ', msg)

        return False

    def __maybe_add(self, src, dst, key):
        if key in src and src[key] is not None:
            dst[key] = mmh.expandFile(src[key])

    def listInstances(self):
        if self.args.show_json:
            lst = []

            for inst in self.instance_data:
                meta = parseSystemInstanceString(inst.name)
                meta["type"] = meta["kind"]
                del meta["kind"]
                bd = os.path.join(self.args.directory, inst.name)
                data = {
                    "name":             inst.name,
                    "build-directory":  self.args.directory,
                    "directory":        bd,
                    "build-tool":       inst.spec["build-tool"],
                    "result":           prv.loadBuildResult(Path(bd))
                }
                data.update(meta)
                self.__maybe_add(inst.spec, data, "build-system")
                self.__maybe_add(inst.spec, data, "source")

                if meta["type"] == "zephyr":
                    data["zephyr-kernel"] = \
                        mmh.expandFile(inst.spec["zephyr-kernel"])

                data["with-directory"] = prv.with_directory(data)
                data["with-build-system"] = prv.with_build_system(data)

                lst.append(data)

            print(json.dumps(lst, sort_keys = True))
            return True

        self.log.info("Generating list of all system build instances:")
        for v in self.instances:
            print(v)
        for c in self.combinations.listCombinations():
            print(f'combination/{c}')

    def makeDBLink(self):
        d = self.args.directory
        if (os.path.exists(d)):
            self.setupDirectory()

        n = len(self.args.instances)
        if n != 1 and not (n == 0 and self.singleInstance is not None):
            self.log.error('The db sub-command requires exactly one argument')
            raise InvalidArguments()

        name = 'compile_commands.json'

        if self.singleInstance is not None:
            instance = self.singleInstance
            target = os.path.join(d, name)
        else:
            instance = self.args.instances[0]
            target = os.path.join(d, instance, name)

        loc = self.args.location
        self.log.info('Creating symbolic link to {} for {} (location: {})',
                      name, instance, loc)
        link = os.path.join(self.args.location, name)
        target = os.path.relpath(target, loc)

        if (os.path.exists(link) or os.path.islink(link)):
            os.remove(link)

        os.symlink(target, link)
