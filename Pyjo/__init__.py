"""
Pyjo - Web development toolkit
==============================
::

    # HTTP/WebSocket user agent
    import Pyjo.UserAgent
    ua = Pyjo.UserAgent.new()
    print(ua.get('www.mojolicious.org').result.headers.server)

    # HTML/XML DOM parser with CSS selectors
    import Pyjo.DOM
    dom = Pyjo.DOM.new('<div><b>Hello Pyjo!</b></div>')
    print(dom.at('div > b').text)

    # Python-ish templates
    import Pyjo.Template
    mt = Pyjo.Template.new(vars=True)
    print(mt.render('Hello <%= what %>!', {'what': 'Pyjo'}))

    # HTTP/WebSocket server
    import Pyjo.Server.Daemon
    daemon = Pyjo.Server.Daemon.new(listen=['http://*:8080'])

    @daemon.unsubscribe('request').on('request')
    def request(daemon, tx):
        tx.res.code = 200
        tx.res.body = b'Hello Pyjo!'
        tx.resume()

    daemon.run()

    # Event loop
    import Pyjo.IOLoop
    for seconds in range(1, 6):
        Pyjo.IOLoop.timer(seconds, lambda loop, seconds=seconds: print(seconds))
    Pyjo.IOLoop.start()

A powerful web development toolkit, with all the basic tools and helpers
needed to write simple web applications and higher level web frameworks, such
as :mod:`Pyjoyment`. Some of the most commonly used tools are
:mod:`Pyjo.UserAgent`, :mod:`Pyjo.DOM`, :mod:`Pyjo.JSON`,
:mod:`Pyjo.Server.Daemon`, :mod:`Pyjo.Server.Prefork`, :mod:`Pyjo.IOLoop` and
:mod:`Pyjo.Template`.

One-liners
----------
::

    $ python -m Pyjo 'g("mojolicious.org").dom().at("title").text'

A collection of functions for fun Python one-liners, which
``from Pyjo import *`` imports, and with which ``python -m Pyjo`` runs its
code: the value of an expression is printed, and the arguments after the code
are in :data:`sys.argv`, whose module :mod:`sys` the code has without an
import. ::

    $ python -m Pyjo 'g(sys.argv[1]).code' example.com

Ten redirects will be followed by default, you can change this behavior with
the ``PYJO_MAX_REDIRECTS`` environment variable. ::

    $ PYJO_MAX_REDIRECTS=0 python -m Pyjo 'g("example.com").code'

Proxy detection is enabled by default, but you can disable it with the
``PYJO_PROXY`` environment variable. ::

    $ PYJO_PROXY=0 python -m Pyjo 'g("example.com").body'

TLS certificate verification can be disabled with the ``PYJO_INSECURE``
environment variable. ::

    $ PYJO_INSECURE=1 python -m Pyjo 'g("https://127.0.0.1:3000").body'

HTTP/2 over TLS is negotiated with ALPN when the ``PYJO_ALPN`` environment
variable lists ``h2``, a URL ``h2://`` requires it, and a URL ``h2c://``
speaks it without TLS, with prior knowledge. ::

    $ PYJO_ALPN=h2,http/1.1 python -m Pyjo 'g("https://example.com").version'
    $ python -m Pyjo 'g("h2://example.com").version'
    $ python -m Pyjo 'g("h2c://127.0.0.1:3000").body'

If it is not already defined, ``python -m Pyjo`` will set the
``PYJO_LOG_LEVEL`` environment variable to ``fatal``.

:mod:`Pyjo` is a namespace package that may be split across multiple
distributions, as another reactor in :mod:`Pyjo.Reactor` comes from one of its
own.

See also
--------

:mod:`Pyjoyment`, https://mojolicious.org.

Ported from `Mojo <https://github.com/mojolicious/mojo/blob/v9.49/lib/Mojo.pm>`_
and `ojo <https://github.com/mojolicious/mojo/blob/v9.49/lib/ojo.pm>`_ of
Mojolicious 9.49.

Functions
---------
"""

import os
import sys
import time

from collections.abc import AsyncIterable, Callable, Iterable
from pkgutil import extend_path
from typing import TYPE_CHECKING, Any, overload


if TYPE_CHECKING:
    import Pyjo.Collection
    import Pyjo.DOM
    import Pyjo.File
    import Pyjo.Iterator
    import Pyjo.JSON.Schema
    import Pyjo.Message.Response
    import Pyjo.String.Bytes
    import Pyjo.String.Unicode
    import Pyjo.URL

    import re


# Not in Mojolicious: a namespace package, as Python does not merge a regular package from every directory of sys.path
__path__ = extend_path(__path__, __name__)

# The functions of the one-liners of Pyjo, as of ojo, which the modules they use are imported for when they are called,
# so that a module of Pyjo does not import them
__all__ = ['a', 'b', 'c', 'd', 'f', 'g', 'h', 'i', 'j', 'l', 'n', 'o', 'p', 'q', 'r', 's', 't', 'u', 'w', 'x', 'y', 'z']

_read: 'dict[int, Pyjo.String.Bytes.object]' = {}
_written: 'Pyjo.String.Bytes.object | None' = None


# Unlike Mojolicious: the user agent of the functions is the singleton of Pyjo.UserAgent, whose server gets the
# application of Pyjoyment.Lite when a makes it, where ojo makes the application for the package that uses it and takes
# its user agent, as a module of Pyjo imports Pyjoyment only when a function needs it
# Left out from Mojolicious: the hook around_action that sets $_ to the controller, as an action gets it as its argument
def a(*args: Any, **constraints: Any) -> Any:
    """::

        app = a('/hello', lambda c: c.render(json={'hello': 'world'}))

    Create a route with ``any`` of :mod:`Pyjoyment.Lite` and return the
    current :mod:`Pyjoyment.Lite` object, the application of the module that
    calls it. ::

        $ python -m Pyjo 'a("/hello", {"text": "Hello Pyjo!"}).start()' daemon
    """
    import Pyjo.UserAgent
    import Pyjoyment.Lite

    functions = Pyjoyment.Lite._functions(sys._getframe(1))  # pyright: ignore[reportPrivateUsage]
    ua = Pyjo.UserAgent.singleton
    ua.server.app = functions['app']
    functions['any'](*args, **constraints)
    return ua.server.app


def b(*parts: object) -> 'Pyjo.String.Bytes.object':
    """::

        stream = b(b'lalala')

    Turn bytes into a :mod:`Pyjo.String.Bytes` object. ::

        $ python -m Pyjo 'b(g("mojolicious.org").body).html_unescape()'
    """
    import Pyjo.String.Bytes

    return Pyjo.String.Bytes.b(*parts)


def c[T](*elements: T) -> 'Pyjo.Collection.object[T]':
    """::

        collection = c(1, 2, 3)

    Turn list into a :mod:`Pyjo.Collection` object.
    """
    import Pyjo.Collection

    return Pyjo.Collection.c(*elements)


def d(*args: Any, **kwargs: Any) -> 'Pyjo.Message.Response.object':
    """::

        res = d('example.com')
        res = d('http://example.com', {'Accept': '*/*'}, b'Hi!')
        res = d('http://example.com', {'Accept': '*/*'}, form={'a': 'b'})
        res = d('http://example.com', {'Accept': '*/*'}, json={'a': 'b'})

    Perform ``DELETE`` request with :func:`Pyjo.UserAgent.delete`
    and return resulting :mod:`Pyjo.Message.Response` object.
    """
    import Pyjo.UserAgent

    return Pyjo.UserAgent.delete(*args, **kwargs).result


def f(*parts: object) -> 'Pyjo.File.object':
    """::

        path = f('/home/sri/foo.txt')

    Turn string into a :mod:`Pyjo.File` object. ::

        $ python -m Pyjo 'r(j(f("hello.json").slurp()))'
    """
    import Pyjo.File

    return Pyjo.File.path(*parts)


def g(*args: Any, **kwargs: Any) -> 'Pyjo.Message.Response.object':
    """::

        res = g('example.com')
        res = g('http://example.com', {'Accept': '*/*'}, b'Hi!')
        res = g('http://example.com', {'Accept': '*/*'}, form={'a': 'b'})
        res = g('http://example.com', {'Accept': '*/*'}, json={'a': 'b'})

    Perform ``GET`` request with :func:`Pyjo.UserAgent.get` and
    return resulting :mod:`Pyjo.Message.Response` object. ::

        $ python -m Pyjo 'g("mojolicious.org").dom("h1").map("text").join("\\n")'

    A connection error raises an exception, and
    :meth:`Pyjo.Message.Response.Pyjo_Message_Response.raise_for_status` of the
    response raises one for a response of an error, instead of printing
    nothing. ::

        $ python -m Pyjo 'g("mojolicious.org").raise_for_status().dom().at("h1").text'
    """
    import Pyjo.UserAgent

    return Pyjo.UserAgent.get(*args, **kwargs).result


def h(*args: Any, **kwargs: Any) -> 'Pyjo.Message.Response.object':
    """::

        res = h('example.com')
        res = h('http://example.com', {'Accept': '*/*'}, b'Hi!')
        res = h('http://example.com', {'Accept': '*/*'}, form={'a': 'b'})
        res = h('http://example.com', {'Accept': '*/*'}, json={'a': 'b'})

    Perform ``HEAD`` request with :func:`Pyjo.UserAgent.head` and
    return resulting :mod:`Pyjo.Message.Response` object.
    """
    import Pyjo.UserAgent

    return Pyjo.UserAgent.head(*args, **kwargs).result


# Not in Mojolicious: a lazy iterator, as c makes a collection
def i[T](iterable: Iterable[T] | AsyncIterable[T] = ()) -> 'Pyjo.Iterator.object[T]':
    """::

        iterator = i(range(1, 4))

    Turn iterable or asynchronous iterable into a :mod:`Pyjo.Iterator`
    object. ::

        # "2, 4, 6"
        i(range(1, 4)).map(lambda n: n * 2).join(', ')
    """
    import Pyjo.Iterator

    return Pyjo.Iterator.new(iterable)


# Unlike Mojolicious: JSON that is not valid raises an exception, as YAML of y does, where j of ojo is the one of
# Mojo::JSON, which gives undef, as python -m Pyjo prints nothing for None, not even the warning of say of Perl, and an
# empty output reads as a value that is not there
def j(value: list[Any] | tuple[Any, ...] | dict[Any, Any] | bytes | bytearray | str) -> Any:
    """::

        data = j([1, 2, 3])
        data = j({'foo': 'bar'})
        value = j(data)

    Encode Python data structure with :func:`Pyjo.JSON.encode_json` or decode
    JSON with :func:`Pyjo.JSON.decode_json`, which raises a
    :exc:`ValueError` if decoding fails, where :func:`Pyjo.JSON.j` returns
    ``None``. ::

        $ python -m Pyjo 'f("hello.json").spew(j({"hello": "world!"}))'
    """
    import Pyjo.JSON

    if isinstance(value, (list, tuple, dict)):
        return Pyjo.JSON.encode_json(value)
    return Pyjo.JSON.decode_json(value)


def l(*args: Any) -> 'Pyjo.URL.object':  # noqa: E743
    """::

        url = l('https://mojolicious.org')

    Turn a string into a :mod:`Pyjo.URL` object. ::

        $ python -m Pyjo 'l("/perldoc").to_abs(l("https://mojolicious.org"))'
    """
    import Pyjo.URL

    return Pyjo.URL.new(*args)


def n(cb: Callable[[], object], count: int = 1) -> None:
    """::

        n(lambda: ...)
        n(lambda: ..., 100)

    Benchmark callback and print the results to ``sys.stderr``, with an
    optional number of iterations, which defaults to ``1``. ::

        $ python -m Pyjo 'n(lambda: print(g("mojolicious.org").code))'
    """
    # Not in Mojolicious: the timing of Benchmark, which Python does not have, without the time of an empty loop
    start, times = time.perf_counter(), os.times()
    for _ in range(count):
        cb()
    wall, end = time.perf_counter() - start, os.times()
    usr, sys_ = end.user - times.user, end.system - times.system
    line = f'{wall:2g} wallclock secs ({usr:5.2f} usr + {sys_:5.2f} sys = {usr + sys_:5.2f} CPU)'
    if usr + sys_ > 0:
        line += f' @ {count / (usr + sys_):5.2f}/s (n={count})'
    print(line, file=sys.stderr)


def o(*args: Any, **kwargs: Any) -> 'Pyjo.Message.Response.object':
    """::

        res = o('example.com')
        res = o('http://example.com', {'Accept': '*/*'}, b'Hi!')
        res = o('http://example.com', {'Accept': '*/*'}, form={'a': 'b'})
        res = o('http://example.com', {'Accept': '*/*'}, json={'a': 'b'})

    Perform ``OPTIONS`` request with :func:`Pyjo.UserAgent.options` and
    return resulting :mod:`Pyjo.Message.Response` object.
    """
    import Pyjo.UserAgent

    return Pyjo.UserAgent.options(*args, **kwargs).result


def p(*args: Any, **kwargs: Any) -> 'Pyjo.Message.Response.object':
    """::

        res = p('example.com')
        res = p('http://example.com', {'Accept': '*/*'}, b'Hi!')
        res = p('http://example.com', {'Accept': '*/*'}, form={'a': 'b'})
        res = p('http://example.com', {'Accept': '*/*'}, json={'a': 'b'})

    Perform ``POST`` request with :func:`Pyjo.UserAgent.post` and
    return resulting :mod:`Pyjo.Message.Response` object.
    """
    import Pyjo.UserAgent

    return Pyjo.UserAgent.post(*args, **kwargs).result


# Not in Mojolicious: a regular expression, as qr// of Perl makes it, which re.compile makes long in a one-liner
def q(pattern: str, flags: int = 0) -> 're.Pattern[str]':
    """::

        regex = q(r'/phpinfo\\.php')
        regex = q(r'/php(?P<path>/.*)?')

    Compile a regular expression with :func:`re.compile`, as ``qr//`` does in
    Perl, as the whole path that :mod:`Pyjoyment.Plugin.Mount` mounts an
    application under. ::

        $ python -m Pyjo 'bool(q(r"\\d+").fullmatch("42"))'
    """
    import re

    return re.compile(pattern, flags)


def r(*values: object) -> str:
    """::

        python = r({'data': 'structure'})

    Dump a Python data structure with :func:`Pyjo.Util.dumper`. ::

        $ python -m Pyjo 'r(g("example.com").headers.to_dict())'
    """
    import Pyjo.Util

    return Pyjo.Util.dumper(*values)


# Not in Mojolicious: the standard input and output, as bytes, which ojo has no function for, as perl -n and <STDIN> give
# the input
@overload
def s(*, fd: int = 0) -> 'Pyjo.String.Bytes.object': ...


@overload
def s(part: object, /, *parts: object, fd: int = 1) -> 'Pyjo.String.Bytes.object': ...


def s(*parts: object, fd: int | None = None) -> 'Pyjo.String.Bytes.object':
    """::

        data = s()
        data = s(fd=3)
        data = s(data)
        data = s(chars, data)
        data = s(data, fd=2)

    Read the whole standard input, or the file descriptor ``fd``, once, as a
    :mod:`Pyjo.String.Bytes` object, which another call returns again, or
    write the parts to the standard output, or to ``fd``, as they are, without
    a line break, bytes as bytes and anything else as ``UTF-8`` characters, as
    :func:`b` joins them, and return what it wrote, so that the calls nest
    and write to several streams, as ``tee`` does. ``python -m Pyjo`` does not
    print what was written to the standard output already. A terminal is read
    until its end, as ``cat`` reads it. The bytes keep their encoding for
    :func:`j` and :func:`y`, which detect it, with a byte order mark too, and
    the output its bytes, as of an image. ::

        $ kubectl get pod myapp -o json | python -m Pyjo 'j(s())["status"]["phase"]'
        $ python -m Pyjo 's(g("https://mojolicious.org/mojo/logo-white.png").body)' > logo-white.png
        $ kubectl get pod myapp -o yaml | python -m Pyjo 's(s(s(), fd=2))' > pod.yaml
    """
    import Pyjo.String.Bytes

    global _written
    if not parts:
        fd = 0 if fd is None else fd
        if (data := _read.get(fd)) is None:
            data = _read[fd] = Pyjo.String.Bytes.b(_slurp(fd))
        return data

    fd = 1 if fd is None else fd
    data = Pyjo.String.Bytes.b(*parts)
    stream = {1: sys.stdout, 2: sys.stderr}.get(fd)
    if stream is None:
        view = memoryview(data.to_bytes())
        while view:
            view = view[os.write(fd, view) :]
        return data

    stream.flush()
    if (out := getattr(stream, 'buffer', None)) is None:
        stream.write(data.to_str())
    else:
        out.write(data.to_bytes())
        out.flush()
    if fd == 1:
        _written = data
    return data


def _slurp(fd: int) -> bytes:
    # The bytes of the standard input, or the characters of a stream that replaces it, as io.StringIO
    if fd == 0:
        data = getattr(sys.stdin, 'buffer', sys.stdin).read()
        return data if isinstance(data, bytes) else str(data).encode('UTF-8')
    chunks: list[bytes] = []
    while chunk := os.read(fd, 131072):
        chunks.append(chunk)
    return b''.join(chunks)


def t(*args: Any, **kwargs: Any) -> 'Pyjo.Message.Response.object':
    """::

        res = t('example.com')
        res = t('http://example.com', {'Accept': '*/*'}, b'Hi!')
        res = t('http://example.com', {'Accept': '*/*'}, form={'a': 'b'})
        res = t('http://example.com', {'Accept': '*/*'}, json={'a': 'b'})

    Perform ``PATCH`` request with :func:`Pyjo.UserAgent.patch`
    and return resulting :mod:`Pyjo.Message.Response` object.
    """
    import Pyjo.UserAgent

    return Pyjo.UserAgent.patch(*args, **kwargs).result


# Not in Mojolicious: characters, as Pyjo.String.Unicode is Mojo::ByteStream for them, where b is for bytes
def u(*parts: object) -> 'Pyjo.String.Unicode.object':
    """::

        stream = u('lalala')

    Turn string into a :mod:`Pyjo.String.Unicode` object. ::

        $ python -m Pyjo 'u(g("mojolicious.org").text).html_unescape()'
    """
    import Pyjo.String.Unicode

    return Pyjo.String.Unicode.u(*parts)


# Renamed from Mojolicious: u, as u is for characters, as in Pyjo.String.Unicode
def w(*args: Any, **kwargs: Any) -> 'Pyjo.Message.Response.object':
    """::

        res = w('example.com')
        res = w('http://example.com', {'Accept': '*/*'}, b'Hi!')
        res = w('http://example.com', {'Accept': '*/*'}, form={'a': 'b'})
        res = w('http://example.com', {'Accept': '*/*'}, json={'a': 'b'})

    Perform ``PUT`` request with :func:`Pyjo.UserAgent.put` and
    return resulting :mod:`Pyjo.Message.Response` object.
    """
    import Pyjo.UserAgent

    return Pyjo.UserAgent.put(*args, **kwargs).result


def x(*args: Any) -> 'Pyjo.DOM.object':
    """::

        dom = x('<div>Hello!</div>')

    Turn HTML/XML input into :mod:`Pyjo.DOM` object. ::

        $ python -m Pyjo 'x(f("test.html").slurp()).at("title").text'
    """
    import Pyjo.DOM

    return Pyjo.DOM.new(*args)


# Not in Mojolicious: YAML, as j is for JSON
def y(*values: Any) -> Any:
    """::

        documents = y(string)
        string = y({'foo': 'bar'})
        string = y({'foo': 'bar'}, {'baz': 1})

    Load YAML into a :mod:`Pyjo.Collection` of its documents, or dump values
    to YAML, one document for each, with :func:`Pyjo.YAML.y`. ::

        $ python -m Pyjo 'y(j(f("hello.json").slurp()))'
        $ python -m Pyjo 'r(y(f("hello.yaml").slurp()).first())'
    """
    import Pyjo.YAML

    return Pyjo.YAML.y(*values)


# Not in Mojolicious: the builder of Pyjo.JSON.Schema, as z of zod, which imports the module when one of its methods is
# read, so that from Pyjo import * does not import it
class _Builder:
    def __getattr__(self, name: str) -> Any:
        import Pyjo.JSON.Schema

        return getattr(Pyjo.JSON.Schema.z, name)

    def __repr__(self) -> str:
        return 'Pyjo.JSON.Schema.z'


if TYPE_CHECKING:
    z = Pyjo.JSON.Schema.z
else:
    z = _Builder()
    """::

        schema = z.object(name=z.string(), stars=z.int().min(0))

    The builder of :mod:`Pyjo.JSON.Schema`, its class ``z``, after ``z`` of
    zod, whose schemas validate a value, as the JSON of a response. ::

        $ python -m Pyjo 'z.object(port=z.int()).validate(j(f("config.json").slurp()))'
        $ python -m Pyjo 'z.object(id=z.int()).validate(g("api.github.com/repos/pyjoyment/Pyjoyment").json()).is_valid'
    """
