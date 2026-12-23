"""
The parts that the generators of archives of an application share, as "generate lambda-zip" and "generate
cloud-run-source": the dependencies that uv installs for another platform, the files of the application, the
precompressed variants of its static files and the bytecode. It is not a command, and has no API of its own.
"""

import Pyjo.Exception
import Pyjo.File
import Pyjo.GetOpt
import Pyjoyment.Command
import Pyjoyment.Command.Author.generate.dockerfile

import fnmatch
import gzip
import importlib
import importlib.util
import os
import re
import shlex
import shutil
import subprocess

from collections.abc import Callable
from typing import Any


# The requirements that uv exports, for uv pip install
_FORMAT = ('--format', 'requirements.txt', '-o')

# The bytecode of the modules of a directory, with their paths where they run, which compileall would join with the
# separator of the machine, a backslash on Windows. Python, as 3.13, 3.15 and the free-threaded build, marshals a
# module otherwise after some modules that its process has compiled before, so the modules are compiled in chunks of
# the same files in the same order, each by a new interpreter, and not by a pool of processes, which gives a process
# the chunks in the order that it is free, so that the same files give the same bytecode on every machine. The
# free-threaded build marshals a module otherwise at random after a collection of the garbage too, which an
# interpreter of the chunks does not make
COMPILE = r"""
import concurrent.futures, os, subprocess, sys
root, prefix = sys.argv[1:]
files = [os.path.join(d, f) for d, _, names in sorted(os.walk(root)) for f in sorted(names) if f.endswith('.py')]
lines = [f + '\t' + f'{prefix}/' + os.path.relpath(f, root).replace(os.sep, '/') for f in files]
chunks = [lines[i : i + 64] for i in range(0, len(lines), 64)]
code = '''
import gc, py_compile, sys
gc.disable()
mode = py_compile.PycInvalidationMode.UNCHECKED_HASH
pairs = [line.split('\\t') for line in sys.stdin.read().splitlines()]
sys.exit(not all([py_compile.compile(f, None, d, False, -1, mode, 1) for f, d in pairs]))
'''
def compile(chunk):
    return subprocess.run([sys.executable, '-c', code], input='\n'.join(chunk), text=True).returncode == 0
with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
    sys.exit(not all(pool.map(compile, chunks)))
"""


# The options of getopt for the variants of the static files, of compression()
COMPRESS_OPTIONS = {
    'c|compress=s@': None,
    'C|compress-pattern=s@': None,
    'e|compress-encoding=s@': None,
}


# What an archive has of the application: the arguments of Python that run it, its script of Pyjoyment.Lite, if it is
# not a package, and whether its dependencies are those of pyproject.toml, or of the inline metadata of PEP 723 of a
# script without it, as generate dockerfile has them
def application(command: Pyjoyment.Command.object) -> tuple[list[str], str | None, bool]:
    exe = os.environ.get('PYJO_EXE')
    script = Pyjo.File.path(exe).to_rel(command.app.home).to_str() if exe else None
    project = command.rel_file('pyproject.toml').is_file
    if not project and not (exe and _metadata(Pyjo.File.path(exe))):
        raise Pyjo.Exception.new(_no_dependencies(script))
    return ([script] if script else ['-m', type(command.app).__module__]), script, project


# The version of Python for uv, of the machine that compiles the bytecode and gives the tags of the wheels, with the
# GIL unless the version is the free-threaded one, which uv does not take otherwise
def interpreter(version: str) -> str:
    return version if version.endswith('t') else f'{version}+gil'


# The dependencies of the application in a directory, for the platform of uv, with their scripts, which run the Python
# of the machine, and the lock of uv, which copy_dependencies() leaves out
def install_dependencies(
    command: Pyjoyment.Command.object, tmp: Pyjo.File.object, version: str, platform: str
) -> Pyjo.File.object:
    _, script, project = application(command)
    requirements = 'pyproject.toml'
    if project and command.rel_file('uv.lock').is_file:
        requirements = tmp.child('requirements.txt').to_str()
        run_uv('export', '--frozen', '--no-dev', '--no-emit-project', '--no-hashes', *_FORMAT, requirements)
    elif not project:
        frozen = ['--frozen'] if command.rel_file(f'{script}.lock').is_file else []
        requirements = tmp.child('requirements.txt').to_str()
        run_uv('export', '--script', script or '', *frozen, '--no-hashes', *_FORMAT, requirements)
    deps = tmp.child('deps')
    # The Python of the machine, which uv pip install does not download, as uv run does, and which uv prefers to one of
    # the system, so the bytecode is the same on every machine
    run_uv('python', 'install', '--no-bin', version)
    target = ('--target', deps, '--python', interpreter(version), '--python-platform', platform)
    run_uv('pip', 'install', *target, '-r', requirements)
    return deps


# The dependencies next to the application, where Python finds them without a path of their own
def copy_dependencies(deps: Pyjo.File.object, root: Pyjo.File.object) -> None:
    if deps.is_dir:
        top = os.fspath(deps)
        shutil.copytree(deps, root, dirs_exist_ok=True, ignore=lambda dir, _: ['.lock', 'bin'] if dir == top else [])


# The files of the current directory, without hidden ones, __pycache__ and dist, and the names of its scripts, which are
# executable, as the files of Windows have no mode of it
def copy_application(root: Pyjo.File.object) -> set[str]:
    executables: set[str] = set()
    for file in Pyjo.File.path().list_tree().each():
        name = file.to_rel(Pyjo.File.path()).to_str().replace(os.sep, '/')
        if name.split('/')[0] != 'dist' and '__pycache__' not in name.split('/'):
            destination = root.child(*name.split('/'))
            destination.dirname().make_path()
            shutil.copyfile(file.to_str(), destination.to_str())
            with open(file, 'rb') as source:
                if source.read(2) == b'#!':
                    executables.add(name)
    return executables


# The bytecode of a directory, for where it runs, as the application cannot write it there. The one of a set of strings,
# as in "x in {'a', 'b'}", has the order of their hashes, which a fixed seed keeps
def compile_bytecode(version: str, dir: Pyjo.File.object, prefix: str) -> None:
    env = {**os.environ, 'PYTHONHASHSEED': '0'}
    python = ('--python', interpreter(version), '--', 'python', '-c', COMPILE)
    run_uv('run', '--no-project', *python, dir, prefix, env=env)


def run_uv(*args: str | Pyjo.File.object, env: dict[str, str] | None = None) -> None:
    command = [*uv(), '--quiet', *map(str, args)]
    if (code := subprocess.run(command, env=env).returncode) != 0:
        raise Pyjo.Exception.new(f'Command "uv {" ".join(map(str, args[:2]))}" failed with exit status {code}')


# The command of uv
def uv() -> list[str]:
    if (uv := shutil.which('uv')) is None:
        raise Pyjo.Exception.new('Command "uv" not found')
    return [uv]


# The encoding, the extension of its variants and the function that writes the variant of a file
type _Compressor = tuple[str, str, Callable[[str], Any]]

# The compressors of the encodings, for the message of one that the machine does not have
_TOOLS = {
    'br': 'command "brotli"',
    'zstd': 'module compression.zstd of Python 3.14 or command "zstd"',
    'gzip': 'module gzip',
}


# The function that writes the variants of the static files into a copy of the application, and tells what it wrote, for
# the options of COMPRESS_OPTIONS, which fail before the build, as a machine without the compressor of an encoding does
def compression(
    command: Pyjoyment.Command.object, opts: Pyjo.GetOpt.Pyjo_GetOpt_Result
) -> Callable[[Pyjo.File.object], str | None]:
    paths: list[str] = opts.compress or []
    patterns: list[str] = opts.compress_pattern or list(
        Pyjoyment.Command.Author.generate.dockerfile.object.compress_patterns
    )
    if opts.compress_pattern and not paths:
        raise Pyjo.Exception.new('Option --compress-pattern needs --compress')
    encodings: list[str] = opts.compress_encoding or []
    if encodings and not paths:
        raise Pyjo.Exception.new('Option --compress-encoding needs --compress')
    if unknown := [e for e in encodings if e not in _TOOLS]:
        raise Pyjo.Exception.new(f'Unknown encoding: {unknown[0]}')
    # The compressors of the encodings of the option, or all that the machine has
    compressors = _compressors() if paths else []
    if missing := [e for e in encodings if e not in [c[0] for c in compressors]]:
        raise Pyjo.Exception.new(f'No compressor of the encoding {missing[0]}: {_TOOLS[missing[0]]} not found')
    if encodings:
        compressors = [c for c in compressors if c[0] in encodings]

    def compress(root: Pyjo.File.object) -> str | None:
        if not paths:
            return None
        sizes = (command.app.renderer.min_compress_size, command.app.static.max_etag_size)
        _compress(root, paths, patterns, sizes, compressors)
        return f'  [compress] {", ".join(paths)} ({", ".join(c[0] for c in compressors)})'

    return compress


# The variants of the static files of the directories of the application, of the formats of the patterns and between
# the sizes, with the compressors, without a variant that is not smaller than its file
def _compress(
    root: Pyjo.File.object,
    paths: list[str],
    patterns: list[str],
    sizes: tuple[int, int],
    compressors: list[_Compressor],
) -> None:
    for path in paths:
        parts = [p for p in re.split(r'[\\/]', path) if p not in ('', '.')]
        if os.path.isabs(path) or '..' in parts or not root.child(*parts).is_dir:
            raise Pyjo.Exception.new(f'Directory not found in the application: {path}')
        for file in root.child(*parts).list_tree().each():
            name = file.to_str()
            if not sizes[0] <= os.path.getsize(name) <= sizes[1] or not any(
                fnmatch.fnmatchcase(file.basename(), p) for p in patterns
            ):
                continue
            for _, ext, compressor in compressors:
                compressor(name)
                if os.path.getsize(name + ext) >= os.path.getsize(name):
                    os.remove(name + ext)


# The compressors of the encodings of Pyjoyment.Static, in its order: brotli of its command, zstd of the standard
# library of Python 3.14 or of its command, and gzip of the standard library, without the time of the file, as gzip -n,
# so that the same files give the same ZIP
def _compressors() -> list[_Compressor]:
    compressors: list[_Compressor] = []
    if brotli := shutil.which('brotli'):
        compressors.append(('br', '.br', lambda f: subprocess.run([brotli, '-k', '-f', '-q', '11', f], check=True)))
    # The module of Python 3.14, which pyright of Python 3.12 does not know, and which a build without libzstd lacks
    zstd: Any = None
    if importlib.util.find_spec('compression'):
        try:
            zstd = importlib.import_module('compression.zstd')
        except ImportError:
            pass
    if zstd is not None:
        compressors.append(
            (
                'zstd',
                '.zst',
                lambda f: Pyjo.File.path(f + '.zst').spew(zstd.compress(Pyjo.File.path(f).slurp(), level=19)),
            )
        )
    elif command := shutil.which('zstd'):
        compressors.append(
            ('zstd', '.zst', lambda f: subprocess.run([command, '-q', '-k', '-f', '-19', f], check=True))
        )
    compressors.append(
        ('gzip', '.gz', lambda f: Pyjo.File.path(f + '.gz').spew(gzip.compress(Pyjo.File.path(f).slurp(), 9, mtime=0)))
    )
    return compressors


# The error of an application without pyproject.toml, or of a script without it and without the inline
# metadata of PEP 723, with the commands that add them, instead of a build that fails without its dependencies
def _no_dependencies(script: str | None) -> str:
    if script is None:
        return 'No dependencies of the application: add a pyproject.toml with "generate pyproject"'
    add = f'uv add --script {shlex.quote(script)} Pyjoyment'
    return (
        f'No dependencies of the script {script}: add its inline metadata with "{add}", '
        'or a pyproject.toml with "generate pyproject"'
    )


# Whether the script has the inline metadata of PEP 723
def _metadata(path: Pyjo.File.object) -> bool:
    try:
        return re.search(r'(?m)^# /// script\r?$', str(path.slurp('UTF-8') or '')) is not None
    except OSError:
        return False
