Distributions
=============

Pyjoyment needs nothing besides the Python standard library, so what needs
another library is a distribution of its own, and so is what follows a
specification that is revised more often than Pyjoyment is released. A
distribution adds a module to a namespace of Pyjoyment, as ``Pyjo.Reactor``
for a reactor, ``Pyjoyment.Plugin`` for a plugin or ``Pyjo`` for a protocol.
A distribution is installed from PyPI, as ``pip install Pyjo-MCP``, or from its
Git repository while it is not there.

Reactors
--------

A reactor runs the I/O and the timers of :mod:`Pyjo.IOLoop` on another event
loop, which ``PYJO_REACTOR`` selects before :mod:`Pyjo.IOLoop` is loaded. Its
API is the one of :mod:`Pyjo.Reactor`, which :mod:`Pyjo.IOLoop` calls, so an
application uses it through :mod:`Pyjo.IOLoop`, as it uses
:mod:`Pyjo.Reactor.Asyncio` and :mod:`Pyjo.Reactor.Poll`, and needs nothing
of its own for it. A reactor passes the whole test suite of Pyjoyment.

- `Pyjo.Reactor.Gevent - Low-level event reactor on gevent
  <https://pyjoyment.readthedocs.io/projects/pyjo-reactor-gevent/en/stable/>`_
- `Pyjo.Reactor.Trio - Low-level event reactor on Trio
  <https://pyjoyment.readthedocs.io/projects/pyjo-reactor-trio/en/stable/>`_
- `Pyjo.Reactor.Twisted - Low-level event reactor with Twisted support
  <https://pyjoyment.readthedocs.io/projects/pyjo-reactor-twisted/en/stable/>`_
- `Pyjo.Reactor.Uvloop - Low-level event reactor on uvloop
  <https://pyjoyment.readthedocs.io/projects/pyjo-reactor-uvloop/en/stable/>`_
- `Pyjo.Reactor.Winloop - Low-level event reactor on Winloop
  <https://pyjoyment.readthedocs.io/projects/pyjo-reactor-winloop/en/stable/>`_

Plugins
-------

A plugin is a module of the namespace ``Pyjoyment.Plugin``, which
:meth:`Pyjoyment.Pyjoyment_App.plugin` loads by its name, as the plugins of
Pyjoyment, and which adds what needs another library, as a handler of
:mod:`Pyjoyment.Renderer` for the templates of another template system.

- `Pyjoyment.Plugin.JinjaRenderer - Jinja template renderer plugin for Pyjoyment
  <https://pyjoyment.readthedocs.io/projects/pyjoyment-plugin-jinjarenderer/en/stable/>`_

Metrics
-------

An exporter gives the metrics of :mod:`Pyjo.Metrics`, those of an application
and of Pyjoyment itself, to a backend: a plugin that adds it to an application,
with modules of the namespace ``Pyjo`` that do without one.

- `Pyjoyment.Plugin.OpenTelemetry - OpenTelemetry plugin
  <https://pyjoyment.readthedocs.io/projects/pyjo-opentelemetry/>`_,
  which pushes them with OTLP to a collector
- `Pyjoyment.Plugin.Prometheus - Prometheus metrics plugin
  <https://pyjoyment.readthedocs.io/projects/pyjo-prometheus/>`_,
  whose text format a scrape reads

Clouds
------

A cloud is a package of the namespace ``Pyjo``, with the credentials that the
SDKs of the cloud find and the clients of its APIs, which sign or authorize
the requests of :mod:`Pyjo.UserAgent`, without an SDK, blocking in a script
and non-blocking in an action, as :mod:`Pyjo.Steps` runs them.

- `Pyjo.AWS - Amazon Web Services for Pyjoyment
  <https://pyjoyment.readthedocs.io/projects/pyjo-aws/en/stable/>`_
- `Pyjo.GCP - Google Cloud for Pyjoyment
  <https://pyjoyment.readthedocs.io/projects/pyjo-gcp/en/stable/>`_

Layers of AWS Lambda
--------------------

The public layers of AWS Lambda with Python and with Pyjoyment, which
:mod:`Pyjoyment.Command.Author.generate.lambda_zip` builds, are published
for the event functions of Pyjoyment, which take them by their ARNs.

- `Pyjoyment-Lambda-Layers - Public layers of AWS Lambda with Python and Pyjoyment
  <https://github.com/pyjoyment/Pyjoyment-Lambda-Layers>`_

Protocols
---------

A protocol is a package of the namespace ``Pyjo``, with a server and a client
made with Pyjoyment: a route of an application of :mod:`Pyjoyment` and the user
agent of :mod:`Pyjo.UserAgent`.

- `Pyjo.MCP - Model Context Protocol for Pyjoyment
  <https://pyjoyment.readthedocs.io/projects/pyjo-mcp/en/stable/>`_,
  with a `tutorial of its servers
  <https://pyjoyment.readthedocs.io/projects/pyjo-mcp/en/stable/guides/tutorial.html>`_
