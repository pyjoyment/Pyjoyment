"""
Pyjoyment.Command.Author.generate.cloud_run_source - Cloud Run source generator command
=======================================================================================
::

    Usage: APPLICATION generate cloud-run-source [OPTIONS]

      ./myapp.py generate cloud-run-source
      python -m MyApp generate cloud-run-source
      python -m MyApp generate cloud-run-source --python 3.14
      python -m MyApp generate cloud-run-source --compress public
      python -m MyApp generate cloud-run-source --compress public --compress-encoding br --compress-encoding gzip

    Options:
      -c, --compress <path>            Write the variants of gzip, and of brotli
                                       and zstd if the machine has them, of the
                                       static files of a directory in the
                                       archive, can be repeated
      -C, --compress-pattern <glob>    Name of the files that --compress
                                       compresses, can be repeated, defaults to
                                       the formats of text
      -e, --compress-encoding <name>   Encoding of the variants that --compress
                                       writes, "br", "zstd" or "gzip", can be
                                       repeated, defaults to the ones that the
                                       machine has
      -h, --help                       Show this summary of available options
      -p, --python <version>           Version of Python of the base image, as
                                       "3.14", defaults to the version that runs
                                       the generator

:mod:`Pyjoyment.Command.Author.generate.cloud_run_source` generates
``dist/source.tar.gz``, the archive of an application that Google Cloud Run
runs on its own base image of Python, as ``python314``, without a build: no
``Dockerfile``, no Docker and no registry of images. Cloud Run takes the
archive from a bucket of Cloud Storage, which `the deployment of prebuilt
source
<https://docs.cloud.google.com/run/docs/deploying-source-code#deploy_from_source_without_build>`_
describes.

The archive has the application, its dependencies next to it, where Python
finds them without a path of their own, and the bytecode of both. The base
image has neither uv nor a step that installs anything, so the generator tells
the command and the base image that the service is to have, as
``python myapp.py prefork`` on ``python314``.

The dependencies are the ones of ``pyproject.toml``, which
:mod:`Pyjoyment.Command.Author.generate.pyproject` generates, locked with
``uv.lock`` if there is one, or the ones of the inline metadata of PEP 723 of
a :mod:`Pyjoyment.Lite` script that has it and no ``pyproject.toml``, locked
with its ``.lock`` file if there is one, with the wheels for x86-64, the only
architecture of Cloud Run, and for the glibc of the base images,
``manylinux_2_34``. Without either, the generator fails with the commands that
add them. uv, which has to be on ``PATH``, installs them, also on another
system than Linux. The application is the files of the current directory,
without hidden ones, ``__pycache__`` and ``dist``.

The bytecode is compiled with the Python of the same version that uv installs
for the machine that the generator runs on, with the invalidation mode
``unchecked-hash``, which Python uses without checking the source, as the base
image sets ``PYTHONDONTWRITEBYTECODE`` and each new instance would compile the
modules again. The archive of the same input is the same, as its times are
fixed, so that a deployment that compares its hash, as the one of OpenTofu,
changes only what has changed. It is written anew each time.

With ``--compress``, the archive has the precompressed variants of the static
files of a directory of the application, as ``public``, which
:mod:`Pyjoyment.Static` serves to the clients that take them, as
:mod:`Pyjoyment.Command.Author.generate.lambda_zip` writes them, with the
options ``--compress-pattern`` and ``--compress-encoding``.

This is a core command, that means it is always enabled and its code a good
example for learning to build new commands, you're welcome to fork it.

See :mod:`Pyjoyment.Commands` for a list of commands that are available by
default.

See also
--------

:mod:`Pyjoyment`, https://mojolicious.org.

It has no counterpart in Mojolicious.

Classes
-------
"""

import Pyjo.Exception
import Pyjo.File
import Pyjoyment.Command

from Pyjo.Util import extract_usage, getopt
from Pyjoyment.Command.Author.generate import _bundle

import gzip
import os
import re
import shlex
import sys
import tarfile


# The directory of the base images where Cloud Run puts the source, the working directory of the command
_WORKSPACE = '/workspace'

# The time of the files, the same as the one of the ZIP files of generate lambda-zip, 1980-01-01
_MTIME = 315532800


class Pyjoyment_Command_Author_generate_cloud_run_source(Pyjoyment.Command.object):
    """
    :mod:`Pyjoyment.Command.Author.generate.cloud_run_source` inherits all
    attributes and methods from :mod:`Pyjoyment.Command` and implements the
    following new ones.
    """

    description = 'Generate source archive of Google Cloud Run'
    """::

        description = cloud_run_source.description
        cloud_run_source.description = 'Foo'

    Short description of this command, used for the command list.
    """

    usage = extract_usage()
    """::

        usage = cloud_run_source.usage
        cloud_run_source.usage = 'Foo'

    Usage information for this command, used for the help screen.
    """

    def run(self, *args: str) -> None:
        """::

            cloud_run_source.run(*sys.argv[1:])

        Run this command.
        """
        arguments = list(args)
        opts = getopt(arguments, {'p|python=s': None, **_bundle.COMPRESS_OPTIONS})
        if not opts:
            raise Pyjo.Exception.new(self.usage)

        version: str = opts.python or f'{sys.version_info.major}.{sys.version_info.minor}'
        if not re.fullmatch(r'3\.\d+', version):
            raise Pyjo.Exception.new(f'Unknown version of Python: {version}')
        compress = _bundle.compression(self, opts)
        cmd = _bundle.application(self)[0]

        with Pyjo.File.tempdir() as tmp:
            # The dependencies, with the wheels of Ubuntu 22.04 and newer, the systems of the base images
            source = tmp.child('source').make_path()
            deps = _bundle.install_dependencies(self, tmp, version, 'x86_64-manylinux_2_34')
            _bundle.copy_dependencies(deps, source)

            executables = _bundle.copy_application(source)
            if message := compress(source):
                self._loud(message)
            _bundle.compile_bytecode(version, source, _WORKSPACE)

            dist = self.rel_file('dist')
            self.create_dir(dist)
            _tar(source, dist.child('source.tar.gz'), executables)
            self._loud(f'  [write] {dist.child("source.tar.gz")}')
            self._loud(f'  [run] {shlex.join(["python", *cmd, "prefork"])} on python{version.replace(".", "")}')


# An archive of the directory, the same for the same files, with the modes that the files of Windows do not have, and
# without the owner of the files and the name and the time of gzip
def _tar(dir: Pyjo.File.object, path: Pyjo.File.object, executables: set[str]) -> None:
    with (
        open(path, 'wb') as output,
        gzip.GzipFile('', 'wb', 9, output, mtime=0) as compressed,
        tarfile.open(fileobj=compressed, mode='w', format=tarfile.GNU_FORMAT) as archive,
    ):
        # The directories too, before their files, for whatever extracts the archive
        for file in dir.list_tree(dir=True, hidden=True).each():
            name = file.to_rel(dir).to_str().replace(os.sep, '/')
            info = tarfile.TarInfo(name)
            info.mtime = _MTIME
            if file.is_dir:
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                archive.addfile(info)
                continue
            info.size = os.path.getsize(file)
            info.mode = 0o755 if name in executables else 0o644
            with open(file, 'rb') as data:
                archive.addfile(info, data)


new = Pyjoyment_Command_Author_generate_cloud_run_source.new
object = Pyjoyment_Command_Author_generate_cloud_run_source
