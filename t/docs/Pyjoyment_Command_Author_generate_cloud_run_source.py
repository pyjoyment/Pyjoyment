import Pyjo.File
import Pyjo.Home
import Pyjoyment
import Pyjoyment.Command.Author.generate._bundle
import Pyjoyment.Command.Author.generate.cloud_run_source

from Pyjo.Test import *

import contextlib
import io
import os
import re
import sys
import tarfile


sys.path.insert(0, Pyjo.File.curfile().dirname().sibling('lib').to_str())
import FakeUV  # noqa: E402  # pyright: ignore[reportMissingImports]


cwd = Pyjo.File.path()
exe = os.environ.pop('PYJO_EXE', None)
python = f'{sys.version_info.major}.{sys.version_info.minor}'
log = Pyjo.File.tempfile()
os.environ['FAKE_UV_LOG'] = log.to_str()
Pyjoyment.Command.Author.generate._bundle.uv = FakeUV.command


def generate(dir, *args):
    log.spew('')
    output = io.StringIO()
    os.chdir(dir)
    try:
        with contextlib.redirect_stdout(output):
            cloud_run_source.run(*args)
    finally:
        os.chdir(cwd)
    return output.getvalue(), FakeUV.calls(log.to_str())


def names(dir):
    with tarfile.open(dir.child('dist', 'source.tar.gz').to_str()) as archive:
        return archive.getnames()


def project():
    tmp = Pyjo.File.tempdir()
    tmp.child('pyproject.toml').spew('[project]\nname = "my_app"\n')
    return tmp


with subtest('Synopsis'):
    application = Pyjoyment.new()
    cloud_run_source = Pyjoyment.Command.Author.generate.cloud_run_source.new(app=application)
    like_ok(
        cloud_run_source.usage,
        r'^Usage: APPLICATION generate cloud-run-source \[OPTIONS\]\n\n  \./myapp\.py generate cloud-run-source\n',
        'usage',
    )
    like_ok(cloud_run_source.usage, r'-p, --python <version>', 'option of Python')

    # python -m MyApp generate cloud-run-source
    tmp = project()
    output, calls = generate(tmp)
    like_ok(output, r'\[write\] .*dist.source\.tar\.gz', 'archive')
    base = f'python{python.replace(".", "")}'
    like_ok(output, rf'\[run\] python -m Pyjoyment prefork on {base}\n', 'command of a package and base image')

    # python -m MyApp generate cloud-run-source --python 3.14
    output, calls = generate(tmp, '--python', '3.14')
    like_ok(output, r' on python314\n', 'base image of the option')
    pip = next(call for call in calls if call[:2] == ['pip', 'install'])
    is_ok(pip[pip.index('--python') + 1], '3.14+gil', 'Python of the option')

    # python -m MyApp generate cloud-run-source --compress public
    # python -m MyApp generate cloud-run-source --compress public --compress-encoding br --compress-encoding gzip
    tmp.child('public').make_path().child('app.css').spew('body { color: #333 }\n' * 100)
    output, calls = generate(tmp, '--compress', 'public')
    like_ok(output, r'\[compress\] public \(.*gzip\)', 'encodings')
    ok('public/app.css.gz' in names(tmp), 'variants')
    generate(tmp, '--compress', 'public', '--compress-encoding', 'gzip')
    ok('public/app.css.gz' in names(tmp) and 'public/app.css.zst' not in names(tmp), 'encoding of the option')

    # ./myapp.py generate cloud-run-source
    tmp = project()
    tmp.child('myapp.py').spew('')
    application.home = Pyjo.Home.new(tmp.to_str())
    os.environ['PYJO_EXE'] = tmp.child('myapp.py').to_str()
    try:
        output, calls = generate(tmp)
    finally:
        os.environ.pop('PYJO_EXE', None)
    like_ok(output, r'\[run\] python myapp\.py prefork on ', 'command of a script')

with subtest('Description'):
    application = Pyjoyment.new()
    cloud_run_source = Pyjoyment.Command.Author.generate.cloud_run_source.new(app=application)
    tmp = project()
    tmp.child('.hidden').spew('')
    tmp.child('MyApp').make_path().child('__init__.py').spew('pass\n')
    tmp.child('run.sh').spew('#!/bin/sh\n')
    output, calls = generate(tmp)
    pip = next(call for call in calls if call[:2] == ['pip', 'install'])
    is_ok(pip[pip.index('--python-platform') + 1], 'x86_64-manylinux_2_34', 'wheels of x86-64')
    is_ok(pip[pip.index('-r') + 1], 'pyproject.toml', 'pyproject.toml')
    files = names(tmp)
    ok({'MyApp/__init__.py', 'foo/__init__.py', 'Pyjoyment/__init__.py'} <= set(files), 'application and dependencies')
    ok(files.index('MyApp') < files.index('MyApp/__init__.py'), 'directory before its files')
    ok(not any(name.split('/')[0] in ('.hidden', '.lock', 'bin', 'dist') for name in files), 'nothing else')
    with tarfile.open(tmp.child('dist', 'source.tar.gz').to_str()) as archive:
        bytecode = next(name for name in files if name.startswith('MyApp/__pycache__/__init__.'))
        data = archive.extractfile(bytecode).read()
        ok(b'/workspace/MyApp/__init__.py' in data, 'compiled for the directory of Cloud Run')
        # The flags of the header of the bytecode: based on a hash, without checking the source
        is_ok(int.from_bytes(data[4:8], 'little'), 0b01, 'unchecked-hash')
        is_ok(archive.getmember('MyApp/__init__.py').mode, 0o644, 'mode of a module')
        is_ok(archive.getmember('MyApp').mode, 0o755, 'mode of a directory')
        is_ok(archive.getmember('run.sh').mode, 0o755, 'mode of a script')
        is_ok({member.mtime for member in archive}, {315532800}, 'fixed times')
    source = tmp.child('dist', 'source.tar.gz').slurp()
    os.utime(tmp.child('MyApp', '__init__.py'), (0, 0))
    generate(tmp)
    ok(tmp.child('dist', 'source.tar.gz').slurp() == source, 'same archive')

    tmp.child('uv.lock').spew('')
    output, calls = generate(tmp)
    ok('--frozen' in next(call for call in calls if call[0] == 'export'), 'uv.lock')

    tmp = Pyjo.File.tempdir()
    throws_ok(
        lambda: generate(tmp),
        re.compile(r'^No dependencies of the application: .*"generate pyproject"'),
        'no dependencies',
    )
    tmp = project()
    throws_ok(
        lambda: generate(tmp, '-p', '3.15t'),
        re.compile(r'^Unknown version of Python: 3\.15t'),
        'no free-threaded base image',
    )
    throws_ok(
        lambda: generate(tmp, '-e', 'gzip'),
        re.compile(r'^Option --compress-encoding needs --compress'),
        'encoding alone',
    )
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        throws_ok(
            lambda: generate(tmp, '--unknown'),
            re.compile(r'Usage: APPLICATION generate cloud-run-source'),
            'unknown option',
        )
    like_ok(stderr.getvalue(), r'^Unknown option: unknown', 'warning')

with subtest('Attributes'):
    cloud_run_source = Pyjoyment.Command.Author.generate.cloud_run_source.new()
    is_ok(cloud_run_source.description, 'Generate source archive of Google Cloud Run', 'description')
    like_ok(cloud_run_source.usage, r'generate cloud-run-source', 'usage')

if exe is not None:
    os.environ['PYJO_EXE'] = exe

done_testing()
