import json
import os
from pathlib import Path

def gotConfigureStamp(d):
    f = Path(d) / '.mmh-configure-stamp'
    return f.exists()

def removeConfigureStamp(d):
    root = Path(d)
    if root.is_dir() == False:
        return
    f = root / '.mmh-configure-stamp'
    if f.exists():
        f.unlink()

def touchConfigureStamp(d):
    f = Path(d) / '.mmh-configure-stamp'
    f.touch(mode = 0o666, exist_ok = True)

def with_directory(data):
    return os.path.exists(data["directory"])

def with_build_system(data):
    if not data["with-directory"]:
        return False
    if gotConfigureStamp(data["directory"]):
        return True
    bd = Path(data["directory"])
    if data["build-tool"] == "make":
        f = bd / "Makefile"
        return f.exists()
    elif data["build-tool"] == "ninja":
        f = bd / "build.ninja"
        return f.exists()
    return False

BUILD_RESULT_VERSION = 0

def dumpBuildResult(data):
    d = 'directory'
    if d not in data:
        return None

    directory = Path(data[d])
    result = { 'type':    data['type'],
               'phases':  {},
               'version': BUILD_RESULT_VERSION }
    overall = None

    for key in data.keys():
        info = data[key]
        if key.endswith('-result'):
            o = len(key) - len('-result')
            name = key[0:o]
            overall = info if overall is None else overall and info
            result['phases'][name] = info

    result['skipped'] = True if overall is None else False
    result['success'] = False if overall is None else overall

    if data['type'] == 'system-combination':
        prefix = Path(data['prefix'])
        result['parents'] = []
        for parent in data['parents']:
            bd = prefix / parent
            pdata = loadBuildResult(bd)
            success = False
            if 'success' in pdata:
                success = pdata['success']
            new = { 'name':    parent,
                    'success': success }
            result['parents'].append(new)

    if not directory.exists():
        directory.mkdir(parents = True)

    with open(directory / '.mmh-result.json', "w") as fh:
        json.dump(result, fh, sort_keys = True)

def loadBuildResult(directory):
    if directory.exists() is False:
        return {}

    resfile = directory / '.mmh-result.json'
    if resfile.exists() is False:
        return {}

    with open(resfile, "r") as fh:
        resdata = json.load(fh)

    if 'version' in resdata:
        del resdata['version']

    return resdata
