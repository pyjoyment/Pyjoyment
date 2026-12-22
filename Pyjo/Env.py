"""
Pyjo.Env - Configuration from environment variables
===================================================
::

    from Pyjo.Env import load

    # MYAPP_DB__HOST=db.local MYAPP_DB__PORT=5433 MYAPP_SECRETS=s3cret,0ld MYAPP_DEBUG=off
    config = load('MYAPP_', 'db.port=i', 'secrets=s@', 'debug!')

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Env

    config = Pyjo.Env.load('MYAPP_', 'db.port=i', 'secrets=s@', 'debug!')

:mod:`Pyjo.Env` loads the environment variables of a prefix into a dict, as
:mod:`Pyjo.YAML`, :mod:`Pyjo.TOML` and :mod:`Pyjo.INI` load their formats,
with the rules of ``env_prefix`` of :mod:`Pyjo.GetOpt`, so that a key of a
configuration and an option of a command are written the same way.
:mod:`Pyjoyment.Plugin.EnvConfig` merges it into the configuration of an
application.

Keys
----

A key is the name of the variable without the prefix, in lower case, and
``__`` nests it, as ``MYAPP_DB__PORT`` is the key ``port`` of the dict ``db``.
A variable whose name has lower case letters after the prefix, or an empty
part, and one that is empty, which is as one that is not set, are left out. ::

    # {'db': {'host': 'db.local'}, 'music_dir': '/music'}
    load('MYAPP_', environ={'MYAPP_DB__HOST': 'db.local', 'MYAPP_MUSIC_DIR': '/music'})

A variable that is a value and a dict at once, as ``MYAPP_DB`` next to
``MYAPP_DB__HOST``, is left out with a warning.

Types
-----

A value is a string, unless a specification of an option of
:mod:`Pyjo.GetOpt` types its key, with ``.`` for a nested one: ``=s``, ``=i``
and ``=f`` are a string, an integer and a float, ``!`` is a bool, which is
false as ``0``, ``false``, ``no`` and ``off``, and ``=s@`` and ``=s%`` are a
list and a dict, whose values are separated by commas. ::

    # {'debug': False, 'labels': {'tier': 'web'}, 'port': 8080}
    load(
        'MYAPP_',
        'debug!',
        'labels=s%',
        'port=i',
        environ={'MYAPP_DEBUG': 'off', 'MYAPP_LABELS': 'tier=web', 'MYAPP_PORT': '8080'},
    )

A value that is not valid is left out with a warning, as
``Value "x" invalid for option MYAPP_DB__PORT (integer number expected)``.

See also
--------

:mod:`Pyjoyment.Plugin.EnvConfig`, :mod:`Pyjo.GetOpt`,
https://mojolicious.org.
"""

import Pyjo.Exception
import Pyjo.GetOpt

from Pyjo.Util import warn

import os

from collections.abc import Mapping
from typing import Any, cast


def load(prefix: str, *specs: str, strict: bool = False, environ: Mapping[str, str] | None = None) -> dict[str, Any]:
    """::

        config = load('MYAPP_')
        config = load('MYAPP_', 'db.port=i', 'secrets=s@')
        config = load('MYAPP_', 'db.port=i', 'secrets=s@', strict=True)
        config = load('MYAPP_', environ={'MYAPP_DEBUG': '1'})

    Load the environment variables of a prefix into a nested dict, with the
    types of the specifications, see `Types`_. With ``strict``, only the
    variables of the specifications are loaded. ``environ`` defaults to
    :data:`os.environ`.
    """
    env = os.environ if environ is None else environ
    options = _options(specs)
    config: dict[str, Any] = {}

    # The keys of the specifications, in their order
    getopt = Pyjo.GetOpt.new()
    for name, (path, option) in options.items():
        if value := env.get(f'{prefix}{name}'):
            values: dict[str, Any] = {option.name: {} if option.multi == '%' else []}
            if getopt._environ(option, f'{prefix}{name}', value, values):  # pyright: ignore[reportPrivateUsage]
                _store(config, path, values[option.name], f'{prefix}{name}')

    # The others, sorted, as the order of an environment has no meaning
    if not strict:
        for variable in sorted(env):
            name = variable[len(prefix) :]
            if not variable.startswith(prefix) or not name or name in options or name != name.upper():
                continue
            path = name.lower().split('__')
            if all(path) and (value := env[variable]):
                _store(config, path, value, variable)

    return config


# The specifications by the names of their variables without the prefix, of which the last one counts
def _options(specs: tuple[str, ...]) -> dict[str, tuple[list[str], Any]]:
    options: dict[str, tuple[list[str], Any]] = {}
    for spec in specs:
        getopt = Pyjo.GetOpt.new().option(spec.replace('.', '__'))
        option = getopt._options[0]  # pyright: ignore[reportPrivateUsage]
        path = option.name.split('__')
        if not all(path):
            raise Pyjo.Exception.new(f'Error in option spec: "{spec}"')
        options[option.name.upper()] = path, option
    return options


# A value at its path, which is not lost silently where another variable has a dict there, or a value on the way
def _store(config: dict[str, Any], path: list[str], value: Any, variable: str) -> None:
    *parents, key = path
    for parent in parents:
        config = config.setdefault(parent, {})
        if not isinstance(config, dict):  # pyright: ignore[reportUnnecessaryIsInstance]
            return warn(f'Variable {variable} left out, as "{parent}" has a value')
    old: Any = config.get(key)
    if isinstance(old, dict):
        if not isinstance(value, dict):
            return warn(f'Variable {variable} left out, as "{key}" has nested keys')
        cast(dict[str, Any], old).update(cast(dict[str, Any], value))
    else:
        config[key] = value
