Status
======

Pyjoyment is an evolution of `Mojolicious <https://mojolicious.org>`_, the
real-time web framework for Perl. It keeps the API of Mojolicious with Python
names, so its documentation and experience carry over, and the tests of
Mojolicious, ported with each module, are the specification that the code
follows. A ported module names the Mojolicious version it was ported from in
its documentation.

The Mojolicious project has a framework for Python of its own,
`mojo.py <https://github.com/mojolicious/mojo.py>`_, installed as
``mojolicious``, which follows `mojo.js <https://mojojs.org>`_, the Mojolicious
of JavaScript, more than the one of Perl: a context ``ctx`` in place of the controller of
Mojolicious, ``async``/``await`` throughout, Jinja2 templates,
and ASGI and libraries of the Python ecosystem under it. It is not a port of
Mojolicious 1:1, as Pyjoyment is, which has the modules of Mojolicious with
their names, methods and tests, its own event loop, servers and user agent,
and no runtime dependencies, so that an application, a test or a guide of
Mojolicious ports with few changes.

Pyjoyment requires Python 3.12 or newer and runs on PyPy on a best-effort
basis. It runs on Linux, macOS and Windows. On Windows, Python has no
``os.fork`` and no UNIX domain sockets, so ``Pyjo.Server.Prefork``,
``Pyjo.Server.Hot``, ``Pyjo.Server.Reload`` and ``Pyjo.IOLoop.Subprocess`` do not
run there, and ``Pyjo.Server.Prethread`` runs the workers in threads instead.
The event loop watches up to 512 sockets there, with the ``select`` of Windows,
and a server stops with Ctrl-C, gracefully, or with Ctrl-Break, immediately.
Windows is supported on a best-effort basis too: a reactor without that limit,
as the one of Pyjo-Reactor-Winloop, takes more connections, but neither the
performance nor the stability is guaranteed above 1000 of them at a time.
