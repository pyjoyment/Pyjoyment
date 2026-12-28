"""
Pyjoyment.Plugin.EPRenderer - Embedded Python renderer plugin
=============================================================
::

    # Pyjoyment
    app.plugin('EPRenderer')
    app.plugin('EPRenderer', name='foo')
    app.plugin('EPRenderer', name='bar', template={'line_start': '.'})

    # Pyjoyment.Lite
    plugin('EPRenderer')
    plugin('EPRenderer', name='foo')
    plugin('EPRenderer', name='bar', template={'line_start': '.'})

:mod:`Pyjoyment.Plugin.EPRenderer` is a renderer for Embedded Python
templates, ``ep``, the default handler of :mod:`Pyjoyment`. They are
templates of :mod:`Pyjo.Template` with automatic escaping, in which the
values of the stash are variables, ``self`` and ``c`` are the current
controller, and the helpers are functions. ::

    % title('Welcome!')
    <p>Hello <%= name %>, this is <%= url_for('index') %>.</p>

A value of the stash hides a helper of the same name, which is still a
method of ``c``, as is the helper ``c``, which the variable ``c`` hides. ::

    % c.title('Welcome!')
    %= c.c('a', 'b', 'c').join(', ')

This is a core plugin, that means it is always enabled and its code a good
example for learning to build new plugins, you're welcome to fork it.

See :mod:`Pyjoyment.Plugins` for a list of plugins that are available by
default.

Options
-------

:mod:`Pyjoyment.Plugin.EPRenderer` supports the following options.

name ::

    # Pyjoyment.Lite
    plugin('EPRenderer', name='foo')

Handler name, defaults to ``ep``.

template ::

    # Pyjoyment.Lite
    plugin('EPRenderer', template={'line_start': '.'})

Attribute values passed to :mod:`Pyjo.Template` objects used to render
templates.

See also
--------

:mod:`Pyjoyment`, https://mojolicious.org.

Ported from `Mojolicious::Plugin::EPRenderer
<https://github.com/mojolicious/mojo/blob/v9.49/lib/Mojolicious/Plugin/EPRenderer.pm>`_ of Mojolicious 9.49.
"""

import Pyjo.Exception
import Pyjo.Template
import Pyjoyment.Plugin.EPLRenderer

from Pyjo.Util import encode, md5_sum

import io
import re
import sys
import threading
import types
import weakref

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, cast


if TYPE_CHECKING:
    import Pyjoyment
    import Pyjoyment.Controller
    import Pyjoyment.Renderer


class Pyjoyment_Plugin_EPRenderer(Pyjoyment.Plugin.EPLRenderer.object):
    """
    :mod:`Pyjoyment.Plugin.EPRenderer` inherits all methods from
    :mod:`Pyjoyment.Plugin.EPLRenderer` and implements the following new ones.
    """

    def register(self, app: 'Pyjoyment.object', conf: dict[str, Any] | None = None) -> None:
        """::

            plugin.register(Pyjoyment.new())
            plugin.register(Pyjoyment.new(), {'name': 'foo'})

        Register renderer in :mod:`Pyjoyment` application.
        """
        conf = conf or {}
        self._helpers = False

        # Auto escape by default to prevent XSS attacks
        ep: dict[str, Any] = {'auto_escape': True, **(conf.get('template') or {}), 'vars': True}
        ns = ep['namespace'] = ep.get('namespace') or f'Pyjo.Template.Sandbox.{md5_sum(repr(self).encode())}'

        # Unlike Mojolicious: the namespace is a module, which the plugin makes when it is not loaded, and the plugin
        # removes the names that it adds, where Mojo removes all the names of the package, even of one that the option
        # "template" names
        module = sys.modules.get(ns)
        if module is None:
            module = sys.modules[ns] = types.ModuleType(ns)

            # No spec, as the module has no source that linecache could read, which warns of a spec without a loader
            del module.__spec__
        else:
            ns = None
        names: list[str] = []
        weakref.finalize(self, _teardown, module, names, ns)

        # Unlike Mojolicious: "_C" of the namespace has a controller for each thread, where Mojo replaces it for a
        # render, as the threads of Pyjo.Server.Prethread render the templates of one application at the same time
        if not isinstance(current := module.__dict__.get('_C'), _Current):
            current = module.__dict__['_C'] = _Current()

        # Make "self" and "c" available in templates
        ep['prepend'] = 'self = c = _C()' + (f'\n{ep["prepend"]}' if ep.get('prepend') else '')

        # Add "ep" handler and make it the default
        def handler(
            renderer: 'Pyjoyment.Renderer.object',
            c: 'Pyjoyment.Controller.object',
            output: io.StringIO,
            options: dict[str, Any],
        ) -> None:
            name = options.get('inline')
            if name is None:
                name = renderer.template_name(options)
            if name is None:
                return
            key = md5_sum(encode('UTF-8', name))

            # Unlike Mojolicious: a template that is not compiled yet is not taken from the cache, as another thread of
            # Pyjo.Server.Prethread may be parsing it
            cache = renderer.cache
            if (mt := cache.get(key)) is None or cast(Pyjo.Template.object, mt).compiled is None:
                cache.set(key, mt := Pyjo.Template.new(**ep))

            # Export helpers only once
            if not self._helpers:
                _helpers(module, renderer.helpers, names)
                self._helpers = True

            # Make current controller available and render with "epl" handler
            saved, current.c = current.c, c
            try:
                Pyjoyment.Plugin.EPLRenderer._render(  # pyright: ignore[reportPrivateUsage]
                    renderer, c, output, options, cast(Pyjo.Template.object, mt), c.stash()
                )
            except Pyjo.Exception.object as e:
                # Not in Mojolicious: a value of the stash that hides a helper, which Perl tells apart by its sigil
                if 'object is not callable' in e.message and (
                    hidden := [k for k, v in c.stash().items() if k in names and not callable(v)]
                ):
                    e.message += ''.join(
                        f', the value "{k}" of the stash hides the helper {k}(), which c.{k}(...) calls' for k in hidden
                    )
                raise
            finally:
                current.c = saved

        app.renderer.default_handler = 'ep'
        app.renderer.add_handler(conf.get('name') or 'ep', handler)


# The current controller of the templates of a namespace in each thread, None outside of a render
class _Current(threading.local):
    c: 'Pyjoyment.Controller.object | None' = None

    def __call__(self) -> 'Pyjoyment.Controller.object | None':
        return self.c


# A helper of the templates, which the controller of the template calls, and whose missing attribute names the call of
# the helper, as ua.get_p(...) is a common mistake for ua().get_p(...)
class _Helper:
    __slots__ = ('_module', '_name', '_sub')

    def __init__(self, module: types.ModuleType, name: str, sub: Callable[..., Any]) -> None:
        self._module, self._name, self._sub = module, name, sub

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        return self._sub(self._module.__dict__['_C'](), *args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        if name.startswith('_'):
            raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'", name=name, obj=self)
        message = f'Helper "{self._name}" has no attribute "{name}", call the helper first: {self._name}().{name}'
        raise AttributeError(message, name=name, obj=self)


def _helpers(module: types.ModuleType, helpers: dict[str, Callable[..., Any]], names: list[str]) -> None:
    for method in [method for method in helpers if re.fullmatch(r'\w+', method)]:
        setattr(module, method, _Helper(module, method, helpers[method]))
        names.append(method)


def _teardown(module: types.ModuleType, names: list[str], ns: str | None) -> None:
    # "_C" stays, as another application may render with the namespace
    for name in names:
        module.__dict__.pop(name, None)
    if ns is not None and sys.modules.get(ns) is module:
        del sys.modules[ns]


new = Pyjoyment_Plugin_EPRenderer.new
object = Pyjoyment_Plugin_EPRenderer
EPRenderer = Pyjoyment_Plugin_EPRenderer
