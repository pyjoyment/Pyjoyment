"""
Pyjoyment.Command.routes - Routes command
=========================================
::

    Usage: APPLICATION routes [OPTIONS]

      ./myapp.py routes
      ./myapp.py routes -v
      ./myapp.py routes --json
      ./myapp.py routes --yaml

    Options:
      -h, --help                Show this summary of available options
          --home <path>         Path to home directory of your application,
                                defaults to the value of PYJO_HOME or
                                auto-detection
          --json                Print the routes as JSON, with all details, for a
                                program
          --log-format <name>   Format of log messages, "text", "plain" without
                                time and process, or "json", defaults to the
                                value of PYJO_LOG_FORMAT or "text"
      -m, --mode <name>         Operating mode for your application, defaults to
                                the value of PYJO_MODE or "development"
      -v, --verbose             Print additional details about routes, flags
                                indicate C=Conditions, P=Partial, U=Under and
                                W=WebSocket
          --yaml                Print the routes as YAML, with all details

:mod:`Pyjoyment.Command.routes` lists all your application routes.

With ``--json`` and ``--yaml``, the routes are a list for a program, as ``jq``, a
script or a coding agent, in the order in which the router tries them. Each
route is an object with the values:

* ``path``, the pattern of the whole route, with the ones of its parents, and
  ``pattern``, the one of the route itself;
* ``methods``, a list of the request methods, or ``null`` for all of them, and
  ``websocket``, whether the route is a WebSocket;
* ``name``, and ``custom_name``, whether the route was given it;
* ``controller``, ``action``, ``callback`` and ``app``, what the route runs, with
  what it inherits from its parents, as strings, or ``null``: a function and
  an application are the names of the function and of the class, with their
  module;
* ``placeholders``, a list of the names of the placeholders of ``pattern``, in
  the order of the groups of ``regex``, the regular expression that it is
  compiled to;
* ``conditions``, a list of the names of the conditions;
* ``partial``, whether the route has no specific end, as the one of a mounted
  application, and ``under``, whether it is an intermediate destination, whose
  action decides whether the routes below it run;
* ``children``, a list of the nested routes.

This prints the path of each route that runs a function, with its name: ::

    $ ./myapp.py routes --json | jq -r '.. | objects | select(.callback) | "\\(.path) \\(.callback)"'

This is a core command, that means it is always enabled and its code a good
example for learning to build new commands, you're welcome to fork it.

See :mod:`Pyjoyment.Commands` for a list of commands that are available by
default.

See also
--------

:mod:`Pyjoyment`, https://mojolicious.org.

Ported from `Mojolicious::Command::routes
<https://github.com/mojolicious/mojo/blob/v9.49/lib/Mojolicious/Command/routes.pm>`_ of Mojolicious 9.49.

Classes
-------
"""

import Pyjo.Exception
import Pyjo.YAML
import Pyjoyment.Command
import Pyjoyment.Routes.Route

from Pyjo.JSON import to_json
from Pyjo.Util import extract_usage, getopt, tablify

import functools

from typing import Any


class Pyjoyment_Command_routes(Pyjoyment.Command.object):
    """
    :mod:`Pyjoyment.Command.routes` inherits all attributes and methods from
    :mod:`Pyjoyment.Command` and implements the following new ones.
    """

    description = 'Show available routes'
    """::

        description = routes.description
        routes.description = 'Foo'

    Short description of this command, used for the command list.
    """

    usage = extract_usage()
    """::

        usage = routes.usage
        routes.usage = 'Foo'

    Usage information for this command, used for the help screen.
    """

    def run(self, *args: str) -> None:
        """::

            routes.run(*sys.argv[1:])
            routes.run('--json')

        Run this command.
        """
        arguments = list(args)
        if not (opts := getopt(arguments, {'json': None, 'v|verbose': None, 'yaml': None})):
            raise Pyjo.Exception.new(self.usage)

        # Not in Mojolicious: the routes for a program
        if opts.json and opts.yaml:
            raise Pyjo.Exception.new('The routes are printed as JSON or as YAML, not both')
        if opts.json or opts.yaml:
            routes = [_describe(route, {}) for route in self.app.routes.children]
            print(to_json(routes) + '\n' if opts.json else Pyjo.YAML.dump(routes), end='')
            return

        rows: list[list[str]] = []
        for route in self.app.routes.children:
            _walk(route, 0, rows, bool(opts.verbose))
        print(tablify(rows), end='')


# Not in Mojolicious: a route and its children as JSON has them, where the defaults of the parents are those that
# Pyjoyment.Routes.Match passes on
def _describe(route: Pyjoyment.Routes.Route.object, inherited: dict[str, Any]) -> dict[str, Any]:
    pattern = route.pattern
    pattern.match('/', route.is_endpoint and not route.partial)
    defaults = {**inherited, **pattern.defaults}
    app = defaults.get('app')
    methods: Any = route.methods()
    result: dict[str, Any] = {
        'path': route.to_str() or '/',
        'pattern': pattern.unparsed or '/',
        'methods': list(methods) if methods else None,
        'websocket': route.is_websocket,
        'name': route.name or None,
        'custom_name': route.has_custom_name,
        'controller': defaults.get('controller'),
        'action': defaults.get('action'),
        'callback': _name(defaults.get('cb')),
        'app': app if isinstance(app, str) else _name(app),
        'placeholders': list(pattern.placeholders),
        'regex': pattern.regex.pattern if pattern.regex is not None else None,
        'conditions': [name for name, _ in route.requires() or []],
        'partial': bool(route.partial),
        'under': bool(route.inline),
    }
    if route.inline:
        defaults = {key: value for key, value in defaults.items() if key not in ('app', 'cb')}
    result['children'] = [_describe(child, defaults) for child in route.children]
    return result


# Not in Mojolicious: the name of a function or of the class of an object, with its module
def _name(value: Any) -> str | None:
    if value is None:
        return None
    while isinstance(value, functools.partial):
        value = value.func  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
    if not hasattr(value, '__qualname__'):
        return _name(type(value))  # pyright: ignore[reportUnknownArgumentType]
    return f'{value.__module__}.{value.__qualname__}'


def _walk(route: Pyjoyment.Routes.Route.object, depth: int, rows: list[list[str]], verbose: bool) -> None:
    # Pattern
    prefix = ''
    if i := depth * 2:
        prefix += ' ' * i + '+'
    row = [prefix + (route.pattern.unparsed or '/')]
    rows.append(row)

    # Flags
    flags: list[str] = []
    flags.append('C' if route.requires() else '.')
    flags.append('P' if (partial := route.partial) else '.')
    flags.append('U' if route.inline else '.')
    flags.append('W' if route.is_websocket else '.')
    if verbose:
        row.append(''.join(flags))

    # Methods
    methods: Any = route.methods()
    row.append(','.join(methods).upper() if methods else '*')

    # Name
    name = route.name or ''
    row.append(f'"{name}"' if route.has_custom_name else name)

    # Regex (verbose)
    pattern = route.pattern
    pattern.match('/', route.is_endpoint and not partial)
    if verbose:
        row.append(pattern.regex.pattern if pattern.regex is not None else '')

    depth += 1
    for child in route.children:
        _walk(child, depth, rows, verbose)
    depth -= 1


new = Pyjoyment_Command_routes.new
object = Pyjoyment_Command_routes
