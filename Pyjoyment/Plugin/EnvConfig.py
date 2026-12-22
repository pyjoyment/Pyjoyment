"""
Pyjoyment.Plugin.EnvConfig - Configuration from environment variables
=====================================================================
::

    # myapp.toml
    port = 3000
    secrets = ["Change this secret"]

    [db]
    host = "localhost"
    port = 5432

    # MYAPP_DB__HOST=db.local MYAPP_SECRETS=s3cret,0ld python myapp.py daemon

    # Pyjoyment
    app.plugin('TOMLConfig')
    config = app.plugin('EnvConfig')
    print(config['db']['host'])

    # Pyjoyment.Lite
    plugin('TOMLConfig')
    config = plugin('EnvConfig')
    print(config['db']['host'])

    # Everything can be customized with options
    config = plugin('EnvConfig', prefix='SHOP_', options=['db.port=i', 'secrets=s@'])

:mod:`Pyjoyment.Plugin.EnvConfig` merges the environment variables of a
prefix into the configuration of the application, over the values of a plugin
of a configuration file that is loaded before it, as
:mod:`Pyjoyment.Plugin.TOMLConfig`, or without one. In a container, the file
of the image has the defaults, and the environment the settings of a
deployment and its secrets.

The variables are those of :mod:`Pyjo.Env`: the name of a key in upper case
after the prefix, with ``__`` for a nested one, as ``MYAPP_DB__HOST``, which
changes ``host`` of ``db`` and keeps its other keys. The prefix is the
:attr:`~Pyjoyment.Pyjoyment_App.moniker` of the application in upper case and
``_``, as ``MY_APP_`` of ``my_app``.

A key that the configuration has already gets the type of its value: an
integer, a float, a bool, which is false as ``0``, ``false``, ``no`` and
``off``, a list, whose values are separated by commas, and a dict of strings,
as ``tier=web,zone=a``. A list of integers or of floats has the type of its
values. ``MYAPP_PORT=8080`` over ``port = 3000`` is the number ``8080``, and
``MYAPP_PORT=x`` is left out with a warning. A key that the configuration
does not have is a string, unless ``options`` types it.

These configuration values are currently reserved:

``config_override``
    If this configuration value has been set in
    :meth:`Pyjoyment.Pyjoyment_App.config` when this plugin is loaded, it will
    not do anything.

Kubernetes sets variables of the services of its namespace in each container,
as ``MYAPP_PORT=tcp://10.0.0.1:80`` of a service ``myapp``, which are those of
an application of the same name too. ``enableServiceLinks: false`` in the
specification of the pod, which the manifests of
:mod:`Pyjoyment.Command.Author.generate.kubernetes` have, turns them off.

See :mod:`Pyjoyment.Plugins` for a list of plugins that are available by
default.

Options
-------

:mod:`Pyjoyment.Plugin.EnvConfig` supports the following options.

options
~~~~~~~
::

    # Pyjoyment.Lite
    plugin('EnvConfig', options=['db.port=i', 'secrets=s@', 'debug!'])

Specifications of options of :mod:`Pyjo.GetOpt` for the types of the keys,
over the ones of the configuration, see :mod:`Pyjo.Env`.

prefix
~~~~~~
::

    # Pyjoyment.Lite
    plugin('EnvConfig', prefix='SHOP_')

Prefix of the environment variables, defaults to the one of the moniker of the
application.

strict
~~~~~~
::

    # Pyjoyment.Lite
    plugin('EnvConfig', strict=True)

Take only the variables of the keys that the configuration has and of
``options``, and leave the others of the prefix out.

See also
--------

:mod:`Pyjo.Env`, :mod:`Pyjoyment`, https://mojolicious.org.

Classes
-------
"""

import Pyjo.Env
import Pyjoyment.Plugin

from Pyjo.Util import warn

import re

from collections.abc import Iterator
from typing import TYPE_CHECKING, Any, cast


if TYPE_CHECKING:
    import Pyjoyment


class Pyjoyment_Plugin_EnvConfig(Pyjoyment.Plugin.object):
    """
    :mod:`Pyjoyment.Plugin.EnvConfig` inherits all methods from
    :mod:`Pyjoyment.Plugin` and implements the following new ones.
    """

    def register(self, app: 'Pyjoyment.object', conf: dict[str, Any] | None = None) -> dict[str, Any]:
        """::

            config = plugin.register(Pyjoyment.new())
            config = plugin.register(Pyjoyment.new(), {'prefix': 'SHOP_'})

        Register plugin in :mod:`Pyjoyment` application and merge
        configuration.
        """
        conf = conf or {}
        config = app.config()

        # Override
        if config.get('config_override'):
            return config

        if (prefix := conf.get('prefix')) is None:
            prefix = re.sub(r'\W', '_', app.moniker).upper() + '_'
        options: list[str] = conf.get('options') or []
        specs = [*_specs(config), *options]
        env = Pyjo.Env.load(prefix, *specs, strict=bool(conf.get('strict')))
        return app.config(_merge(config, env, prefix)).config()


# The name of a key in a variable, in lower case, as Pyjo.Env gives it
def _name(key: Any) -> str:
    return str(key).replace('-', '_').lower()


# The environment over the configuration, whose keys keep their names, as "musicDir" of MYAPP_MUSICDIR
def _merge(config: dict[str, Any], env: dict[str, Any], prefix: str) -> dict[str, Any]:
    names = {_name(key): key for key in config}
    result = dict(config)
    for key, value in env.items():
        name = key if key in config else names.get(_name(key), key)
        old = config.get(name)
        if isinstance(old, dict):
            variable = prefix + _name(key).upper()
            # A string would take all the keys of the dict away
            if not isinstance(value, dict):
                warn(f'Variable {variable} left out, as "{name}" has nested keys')
                continue
            value = _merge(cast(dict[str, Any], old), cast(dict[str, Any], value), f'{variable}__')
        result[name] = value
    return result


# The specifications of the keys of the configuration that a variable can name, by the types of their values
def _specs(config: dict[str, Any], prefix: str = '') -> Iterator[str]:
    for key, value in config.items():
        name = _name(key)
        if not re.fullmatch(r'\w+', name) or '__' in name or name.startswith('_') or name.endswith('_'):
            continue
        if (type := _type(value)) is not None:
            yield f'{prefix}{name}{type}'
        if isinstance(value, dict):
            yield from _specs(cast(dict[str, Any], value), f'{prefix}{name}.')


# A dict whose values are not all strings has no type, as its keys have types of their own
def _type(value: Any) -> str | None:
    if isinstance(value, bool):
        return '!'
    if isinstance(value, int):
        return '=i'
    if isinstance(value, float):
        return '=f'
    if isinstance(value, dict):
        return '=s%' if all(isinstance(item, str) for item in cast(dict[str, Any], value).values()) else None
    if isinstance(value, list):
        types = {_type(item) for item in cast(list[Any], value)}
        return f'{types.pop()}@' if types in ({'=i'}, {'=f'}) else '=s@'
    return '=s'


new = Pyjoyment_Plugin_EnvConfig.new
object = Pyjoyment_Plugin_EnvConfig
EnvConfig = Pyjoyment_Plugin_EnvConfig
