"""
Pyjo.UserAgent - Non-blocking I/O HTTP and WebSocket user agent
===============================================================
::

    from Pyjo.UserAgent import UserAgent

    # Fine grained response handling (raises on connection errors)
    ua = UserAgent()
    res = ua.get('docs.mojolicious.org').result
    if res.is_success:
        print(res.body)
    elif res.is_error:
        print(res.message)
    elif res.code == 301:
        print(res.headers.location)
    else:
        print('Whatever...')

    # Or import the module, as in Google Python Style Guide

    import Pyjo.IOLoop
    import Pyjo.Promise
    import Pyjo.URL
    import Pyjo.UserAgent

    # Fine grained response handling (raises on connection errors)
    ua = Pyjo.UserAgent.new()
    res = ua.get('docs.mojolicious.org').result
    if res.is_success:
        print(res.body)
    elif res.is_error:
        print(res.message)
    elif res.code == 301:
        print(res.headers.location)
    else:
        print('Whatever...')

    # Quick request with the user agent of the module, which follows redirects
    print(Pyjo.UserAgent.get('mojolicious.org').result.dom().at('title').text)

    # Say hello to the Unicode snowman and include an Accept header
    print(ua.get('www.☃.net?hello=there', {'Accept': '*/*'}).result.body)

    # Extract data from HTML and XML resources with CSS selectors
    print(ua.get('www.perl.org').result.dom().at('title').text)

    # Scrape the latest headlines from a news site
    print(ua.get('blogs.perl.org').result.dom().find('h2 > a').map('text').join('\\n'))

    # IPv6 PUT request with Content-Type header and content
    tx = ua.put('[::1]:3000', {'Content-Type': 'text/plain'}, b'Hi!')

    # Quick JSON API request with Basic authentication
    url = Pyjo.URL.new('https://example.com/test.json')
    url.userinfo = 'sri:☃'
    value = ua.get(url).result.json()

    # JSON POST (application/json) with TLS certificate authentication
    ua.cert, ua.key = 'tls.crt', 'tls.key'
    tx = ua.post('https://example.com', json={'top': 'secret'})

    # Form POST (application/x-www-form-urlencoded)
    tx = ua.post('https://metacpan.org/search', form={'q': 'mojo'})

    # Search DuckDuckGo anonymously through Tor
    ua.proxy.http = 'socks://127.0.0.1:9050'
    print(ua.get('api.3g2upl4pq6kufc4m.onion/?q=mojolicious&format=json').result.json('/Abstract'))

    # GET request via UNIX domain socket "/tmp/myapp.sock" (percent encoded slash)
    print(ua.get('http+unix://%2Ftmp%2Fmyapp.sock/test').result.body)

    # Follow redirects to download Mojolicious from GitHub
    ua.max_redirects = 5
    ua.get('https://www.github.com/mojolicious/mojo/tarball/main').result.save_to('/home/sri/mojo.tar.gz')

    # Non-blocking request
    ua.get('mojolicious.org', lambda ua, tx: print(tx.result.dom().at('title').text))
    if not Pyjo.IOLoop.is_running():
        Pyjo.IOLoop.start()

    # Concurrent non-blocking requests (synchronized with promises)
    mojo_promise = ua.get_p('mojolicious.org')
    cpan_promise = ua.get_p('cpan.org')


    @Pyjo.Promise.all(mojo_promise, cpan_promise).then
    def titles(mojo, cpan):
        print(mojo[0].result.dom().at('title').text)
        print(cpan[0].result.dom().at('title').text)


    titles.wait()


    # WebSocket connection sending and receiving JSON via UNIX domain socket
    @ua.websocket('ws+unix://%2Ftmp%2Fmyapp.sock/echo.json')
    def echo(ua, tx):
        if not tx.is_websocket:
            return print('WebSocket handshake failed!')

        @tx.on('json')
        def json(tx, hash):
            print(f'WebSocket message via JSON: {hash["msg"]}')
            tx.finish()

        tx.send({'json': {'msg': 'Hello World!'}})


    if not Pyjo.IOLoop.is_running():
        Pyjo.IOLoop.start()

:mod:`Pyjo.UserAgent` is a full featured non-blocking I/O HTTP and WebSocket
user agent, with IPv6, TLS, SNI, IDNA, HTTP/SOCKS5 proxy, UNIX domain socket,
Comet (long polling), Promises/A+, keep-alive, connection pooling, timeout,
cookie, multipart, gzip compression and multiple event loop support.

All connections will be reset automatically if a new process has been forked,
this allows multiple processes to share the same :mod:`Pyjo.UserAgent` object
safely.

Non-blocking name resolution, SOCKS5 and TLS support come with
:mod:`Pyjo.IOLoop` and the standard library. Individual features can be
disabled with the ``PYJO_NO_NNR``, ``PYJO_NO_SOCKS`` and ``PYJO_NO_TLS``
environment variables.

The end of a ``with`` block closes the connections and the server that the user
agent made.

The functions of the module, as ``Pyjo.UserAgent.get``, perform requests with
the :data:`singleton`, a user agent that the thread shares, which follows
redirects and detects proxies, as the one-liners of :mod:`Pyjo` do with it.

Events
------

:mod:`Pyjo.UserAgent` inherits all events from :mod:`Pyjo.EventEmitter` and
can emit the following new ones.

prepare
~~~~~~~
::

    ua.on('prepare', lambda ua, tx: ...)

Emitted whenever a new transaction is being prepared, before relative URLs
are rewritten and cookies added. This includes automatically prepared proxy
``CONNECT`` requests and followed redirects. ::

    @ua.on('prepare')
    def prepare(ua, tx):
        if tx.req.url.host == 'mojolicious.org':
            tx.req.url = Pyjo.URL.new('/mock-mojolicious')

start
~~~~~
::

    ua.on('start', lambda ua, tx: ...)

Emitted whenever a new transaction is about to start. This includes
automatically prepared proxy ``CONNECT`` requests and followed redirects. ::

    @ua.on('start')
    def start(ua, tx):
        tx.req.headers.header('X-Bender', 'Bite my shiny metal ass!')

Debugging
---------

You can set the ``PYJO_CLIENT_DEBUG`` environment variable to get some
advanced diagnostics information printed to :data:`sys.stderr`. ::

    PYJO_CLIENT_DEBUG=1

See also
--------

:mod:`Pyjoyment`, https://mojolicious.org.

Ported from `Mojo::UserAgent <https://github.com/mojolicious/mojo/blob/v9.57/lib/Mojo/UserAgent.pm>`_
of Mojolicious 9.57.

Classes and functions
---------------------
"""

import Pyjo.EventEmitter
import Pyjo.IOLoop
import Pyjo.IOLoop.Stream
import Pyjo.Metrics
import Pyjo.Promise
import Pyjo.Reactor
import Pyjo.Transaction
import Pyjo.Transaction.HTTP
import Pyjo.Transaction.WebSocket
import Pyjo.UserAgent.CookieJar
import Pyjo.UserAgent.HTTP2
import Pyjo.UserAgent.Proxy
import Pyjo.UserAgent.Server
import Pyjo.UserAgent.Transactor

from Pyjo.String.Unicode import split
from Pyjo.Util import steady_time, term_escape, warn

import builtins
import contextvars
import os
import re
import socket
import ssl
import sys
import threading
import weakref

from collections.abc import Callable
from types import TracebackType
from typing import Any, Self, cast, overload


type Anything = builtins.object

# The callback of a request gets the user agent and the transaction
type Callback = Callable[[Any, Any], Anything]

DEBUG = bool(os.environ.get('PYJO_CLIENT_DEBUG'))

# A host without the forbidden characters
_HOST = re.compile(r'\[[\w.:%-]+\]|[^\x00-\x20\x7f-\U0010ffff#%/:<>?@\[\\\]^|]*', re.ASCII)

# Not in Mojolicious: the singleton of each thread, as each thread has a singleton of Pyjo.IOLoop
_local = threading.local()


class _Request:
    # A method for a common HTTP method, as Mojo makes them with monkey_patch
    def __init__(self, method: str, promise: bool) -> None:
        self.method = method
        name = method.lower()
        if promise:
            self.__doc__ = f"""::

            promise = ua.{name}_p('http://example.com')

        Same as :attr:`{name}`, but performs all requests non-blocking and
        returns a :mod:`Pyjo.Promise` object instead of accepting a callback. ::

            @ua.{name}_p('http://example.com', json={{'a': 'b'}}).then
            def ok(tx):
                print(tx.result.body)

            ok.catch(lambda err: warn(f'Connection error: {{err}}')).wait()
        """
        else:
            self.__doc__ = f"""::

            tx = ua.{name}('example.com')
            tx = ua.{name}('http://example.com', {{'Accept': '*/*'}}, b'Content!')
            tx = ua.{name}('http://example.com', {{'Accept': '*/*'}}, form={{'a': 'b'}})
            tx = ua.{name}('http://example.com', {{'Accept': '*/*'}}, json={{'a': 'b'}})

        Perform blocking ``{method}`` request and return resulting
        :mod:`Pyjo.Transaction.HTTP` object, takes the same arguments as
        :meth:`Pyjo.UserAgent.Transactor.Pyjo_UserAgent_Transactor.tx`
        (except for the ``{method}`` method, which is implied). You can also
        append a callback, or pass it as ``cb``, to perform requests
        non-blocking. ::

            ua.{name}('http://example.com', lambda ua, tx: print(tx.result.body), json={{'a': 'b'}})
            ua.{name}('http://example.com', json={{'a': 'b'}}, cb=lambda ua, tx: print(tx.result.body))
            if not Pyjo.IOLoop.is_running():
                Pyjo.IOLoop.start()
        """
        self.promise = promise

    @overload
    def __get__(self, ua: None, owner: type | None = None) -> Self: ...

    @overload
    def __get__(self, ua: 'Pyjo_UserAgent', owner: type | None = None) -> Callable[..., Any]: ...

    # The arguments of the transactor come before the callback, so the method is not typed further
    def __get__(self, ua: 'Pyjo_UserAgent | None', owner: type | None = None) -> Self | Callable[..., Any]:
        if ua is None:
            return self
        method = self.method

        if self.promise:

            def request_p(*args: Any, **generator: Any) -> Pyjo.Promise.object:
                return ua.start_p(ua.build_tx(method, *args, **generator))

            return request_p

        # Unlike Mojolicious: the callback is also the keyword argument cb
        def request(*args: Any, cb: Callback | None = None, **generator: Any) -> Any:
            args, cb = _callback(args, cb)
            return ua.start(ua.build_tx(method, *args, **generator), cb)

        return request


class Pyjo_UserAgent(Pyjo.EventEmitter.object):
    """
    :mod:`Pyjo.UserAgent` inherits all methods from :mod:`Pyjo.EventEmitter`
    and implements the following new ones.
    """

    def __init__(
        self,
        *,
        alpn: list[str] | None = None,
        ca: str | None = None,
        cert: str | None = None,
        connect_timeout: float | None = None,
        cookie_jar: 'Pyjo.UserAgent.CookieJar.object | None' = None,
        inactivity_timeout: float | None = None,
        insecure: bool | None = None,
        ioloop: Pyjo.IOLoop.object | None = None,
        key: str | None = None,
        max_connections: int = 5,
        max_redirects: int | None = None,
        max_response_size: int | None = None,
        metrics: Pyjo.Metrics.object | None = None,
        proxy: 'Pyjo.UserAgent.Proxy.object | None' = None,
        request_timeout: float | None = None,
        server: 'Pyjo.UserAgent.Server.object | None' = None,
        source_address: tuple[str, int] | None = None,
        tls_context: ssl.SSLContext | None = None,
        transactor: 'Pyjo.UserAgent.Transactor.object | None' = None,
    ) -> None:
        """::

            ua = Pyjo.UserAgent.new()
            ua = Pyjo.UserAgent.new(max_redirects=3, request_timeout=5)

        Construct a new :mod:`Pyjo.UserAgent` object.
        """
        super().__init__()
        env = os.environ

        # Not in Mojolicious: the protocols that TLS offers with ALPN, as the parameter alpn of a listen location
        self.alpn = alpn if alpn is not None else _alpn(env.get('PYJO_ALPN')) or None
        """::

            protocols = ua.alpn
            ua.alpn = ['h2', 'http/1.1']

        Protocols that a connection of TLS offers to the server with ALPN, in
        the order of preference, as the parameter ``alpn`` of a listen location
        of :mod:`Pyjo.Server.Daemon`, defaults to the value of the
        ``PYJO_ALPN`` environment variable split on commas, or none. A
        server that chooses ``h2`` speaks HTTP/2 with
        :mod:`Pyjo.UserAgent.HTTP2`, and one that chooses ``http/1.1``, or
        none, HTTP/1.1, also with :attr:`tls_context`, whose protocols of ALPN
        it sets. A URL ``h2://`` speaks only HTTP/2 over TLS, which it offers
        alone, whatever this attribute has, and is ``https://`` otherwise, and a
        URL ``h2c://`` speaks HTTP/2 without TLS, with prior knowledge, as the
        listen locations of the daemon. Note that this attribute is
        **EXPERIMENTAL** and may change without warning! ::

            # HTTP/2 when the server can
            ua = Pyjo.UserAgent.new(alpn=['h2', 'http/1.1'])

            # Only HTTP/2
            ua.get('h2://example.com')
        """

        # Left out from Mojolicious: the example with set_defaults of IO::Socket::SSL, which ssl does not have
        self.ca = ca if ca is not None else env.get('PYJO_CA_FILE')
        """::

            ca = ua.ca
            ua.ca = '/etc/tls/ca.crt'

        Path to TLS certificate authority file used to verify the peer
        certificate, defaults to the value of the ``PYJO_CA_FILE``
        environment variable.
        """

        self.cert = cert if cert is not None else env.get('PYJO_CERT_FILE')
        """::

            cert = ua.cert
            ua.cert = '/etc/tls/client.crt'

        Path to TLS certificate file, defaults to the value of the
        ``PYJO_CERT_FILE`` environment variable.
        """

        self.connect_timeout: float = (
            connect_timeout if connect_timeout is not None else _number(env.get('PYJO_CONNECT_TIMEOUT'), True) or 10
        )
        """::

            timeout = ua.connect_timeout
            ua.connect_timeout = 5

        Maximum amount of time in seconds establishing a connection may take
        before getting canceled, defaults to the value of the
        ``PYJO_CONNECT_TIMEOUT`` environment variable or ``10``.
        """

        # Left out from Mojolicious: the example with IO::Socket::SSL::PublicSuffix, which ssl does not have
        self.cookie_jar = cookie_jar if cookie_jar is not None else Pyjo.UserAgent.CookieJar.new()
        """::

            cookie_jar = ua.cookie_jar
            ua.cookie_jar = Pyjo.UserAgent.CookieJar.new()

        Cookie jar to use for requests performed by this user agent, defaults
        to a :mod:`Pyjo.UserAgent.CookieJar` object. ::

            # Ignore all cookies
            ua.cookie_jar.ignore = lambda cookie: True

            # Add custom cookie to the jar
            ua.cookie_jar.add(
                Pyjo.Cookie.Response.new(
                    name='foo', value='bar', domain='docs.mojolicious.org', path='/Mojolicious'
                )
            )
        """

        self.inactivity_timeout: float = (
            inactivity_timeout
            if inactivity_timeout is not None
            else _number(env.get('PYJO_INACTIVITY_TIMEOUT'), False, 40)
        )
        """::

            timeout = ua.inactivity_timeout
            ua.inactivity_timeout = 15

        Maximum amount of time in seconds a connection can be inactive before
        getting closed, defaults to the value of the
        ``PYJO_INACTIVITY_TIMEOUT`` environment variable or ``40``. Setting the
        value to ``0`` will allow connections to be inactive indefinitely.
        """

        self.insecure = insecure if insecure is not None else env.get('PYJO_INSECURE') not in (None, '', '0')
        """::

            boolean = ua.insecure
            ua.insecure = boolean

        Do not require a valid TLS certificate to access HTTPS/WSS sites,
        defaults to the value of the ``PYJO_INSECURE`` environment variable. ::

            # Disable TLS certificate verification for testing
            ua.insecure = True
            print(ua.get('https://127.0.0.1:3000').result.code)
        """

        self._ioloop = ioloop

        self.key = key if key is not None else env.get('PYJO_KEY_FILE')
        """::

            key = ua.key
            ua.key = '/etc/tls/client.crt'

        Path to TLS key file, defaults to the value of the ``PYJO_KEY_FILE``
        environment variable.
        """

        self.max_connections = max_connections
        """::

            max = ua.max_connections
            ua.max_connections = 5

        Maximum number of keep-alive connections that the user agent will
        retain before it starts closing the oldest ones, defaults to ``5``.
        Setting the value to ``0`` will prevent any connections from being
        kept alive.
        """

        self.max_redirects: int = (
            max_redirects if max_redirects is not None else int(_number(env.get('PYJO_MAX_REDIRECTS'), True) or 0)
        )
        """::

            max = ua.max_redirects
            ua.max_redirects = 3

        Maximum number of redirects the user agent will follow before it
        fails, defaults to the value of the ``PYJO_MAX_REDIRECTS`` environment
        variable or ``0``.
        """

        self.max_response_size = max_response_size
        """::

            max = ua.max_response_size
            ua.max_response_size = 16777216

        Maximum response size in bytes, defaults to the value of
        :attr:`Pyjo.Message.Response.Pyjo_Message_Response.max_message_size`.
        Setting the value to ``0`` will allow responses of indefinite size.
        Note that increasing this value can also drastically increase memory
        usage, should you for example attempt to parse an excessively large
        response body with the methods ``dom`` or ``json`` of
        :mod:`Pyjo.Message`.
        """

        # Not in Mojolicious: the metrics of the requests
        self.metrics: Pyjo.Metrics.object = metrics if metrics is not None else Pyjo.Metrics.singleton
        """::

            metrics = ua.metrics
            ua.metrics = Pyjo.Metrics.new()

        The metrics that the duration of each request is recorded to, as
        ``http.client.request.duration`` of the semantic conventions of
        OpenTelemetry, while an exporter reads them, defaults to
        :data:`Pyjo.Metrics.singleton`.
        """

        self.proxy = proxy if proxy is not None else Pyjo.UserAgent.Proxy.new()
        """::

            proxy = ua.proxy
            ua.proxy = Pyjo.UserAgent.Proxy.new()

        Proxy manager, defaults to a :mod:`Pyjo.UserAgent.Proxy` object. ::

            # Detect proxy servers from environment
            ua.proxy.detect()

            # Manually configure HTTP proxy (using CONNECT for HTTPS/WebSockets)
            ua.proxy.http = ua.proxy.https = 'http://127.0.0.1:8080'

            # Manually configure Tor (SOCKS5)
            ua.proxy.http = ua.proxy.https = 'socks://127.0.0.1:9050'

            # Manually configure UNIX domain socket (using CONNECT for HTTPS/WebSockets)
            ua.proxy.http = ua.proxy.https = 'http+unix://%2Ftmp%2Fproxy.sock'
        """

        self.request_timeout: float = (
            request_timeout if request_timeout is not None else _number(env.get('PYJO_REQUEST_TIMEOUT'), False, 0)
        )
        """::

            timeout = ua.request_timeout
            ua.request_timeout = 5

        Maximum amount of time in seconds establishing a connection, sending
        the request and receiving a whole response may take before getting
        canceled, defaults to the value of the ``PYJO_REQUEST_TIMEOUT``
        environment variable or ``0``. Setting the value to ``0`` will allow
        the user agent to wait indefinitely. The timeout will reset for every
        followed redirect. ::

            # Total limit of 5 seconds, of which 3 seconds may be spent connecting
            ua.max_redirects, ua.connect_timeout, ua.request_timeout = 0, 3, 5
        """

        self._server = server
        self._own_server = False

        # Unlike Mojolicious: socket_options of IO::Socket::IP is source_address, as socket.create_connection has it
        self.source_address = source_address
        """::

            address = ua.source_address
            ua.source_address = ('127.0.0.1', 0)

        Local address and port to connect from when opening new connections,
        as :func:`socket.create_connection` takes it.
        """

        # Unlike Mojolicious: tls_options of IO::Socket::SSL is an ssl.SSLContext
        self.tls_context = tls_context
        """::

            context = ua.tls_context
            ua.tls_context = ssl.create_default_context()

        The :class:`ssl.SSLContext` to use for TLS connections instead of the
        one that :attr:`ca`, :attr:`cert` and :attr:`key` make.
        """

        self.transactor = transactor if transactor is not None else Pyjo.UserAgent.Transactor.new()
        """::

            t = ua.transactor
            ua.transactor = Pyjo.UserAgent.Transactor.new()

        Transaction builder, defaults to a :mod:`Pyjo.UserAgent.Transactor`
        object. ::

            # Change name of user agent
            ua.transactor.name = 'MyUA 1.0'

            # Disable compression
            ua.transactor.compressed = False
        """

        self._connections: dict[str, dict[str, Any]] = {}
        self._pid: int | None = None

        # Not in Mojolicious: the metrics of the last request that was measured, and their histogram
        self._measured: tuple[Pyjo.Metrics.object, Pyjo.Metrics.Histogram] | None = None

        self._queue: dict[Pyjo.IOLoop.object, list[tuple[str, str]]] = {}

        # Not in Mojolicious: the connections of HTTP/2 of each endpoint, the ones that are being made, whose protocol
        # the requests of the endpoint wait for, and the endpoints whose servers have chosen HTTP/1.1
        self._http2: dict[tuple[Pyjo.IOLoop.object, str], str] = {}
        self._pending: dict[tuple[Pyjo.IOLoop.object, str], str] = {}
        self._http1: set[tuple[Pyjo.IOLoop.object, str]] = set()

    # Common HTTP methods
    delete = _Request('DELETE', False)
    delete_p = _Request('DELETE', True)
    get = _Request('GET', False)
    get_p = _Request('GET', True)
    head = _Request('HEAD', False)
    head_p = _Request('HEAD', True)
    options = _Request('OPTIONS', False)
    options_p = _Request('OPTIONS', True)
    patch = _Request('PATCH', False)
    patch_p = _Request('PATCH', True)
    post = _Request('POST', False)
    post_p = _Request('POST', True)
    put = _Request('PUT', False)
    put_p = _Request('PUT', True)
    query = _Request('QUERY', False)
    query_p = _Request('QUERY', True)

    def __del__(self) -> None:
        try:
            if sys.is_finalizing():
                return
            # Not in Mojolicious: the reactor that the user agent has, without making one
            reactor = getattr(getattr(self, '_ioloop', None), '_reactor', None)
            Pyjo.Reactor._finalize(self._release, reactor)  # pyright: ignore[reportPrivateUsage]
        except Exception:
            pass

    # Not in Mojolicious: a context manager, which closes the connections and the server that the user agent made where
    # the block ends, as PyPy frees the object only when its garbage collector runs
    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, type: type[BaseException] | None, value: BaseException | None, traceback: TracebackType | None
    ) -> None:
        self.close()

    def _release(self) -> None:
        self._cleanup()
        # Not in Mojolicious: the server that the user agent made is closed here, as Perl closes it when it frees it, and
        # PyPy frees it only when its garbage collector runs
        if self._own_server and self._server is not None:
            self._server.restart()

    @property
    def ioloop(self) -> Pyjo.IOLoop.object:
        """::

            loop = ua.ioloop
            ua.ioloop = Pyjo.IOLoop.new()

        Event loop object to use for blocking I/O operations, defaults to a
        :mod:`Pyjo.IOLoop` object.
        """
        if self._ioloop is None:
            self._ioloop = Pyjo.IOLoop.new()
        return self._ioloop

    @ioloop.setter
    def ioloop(self, value: Pyjo.IOLoop.object) -> None:
        self._ioloop = value

    @property
    def server(self) -> 'Pyjo.UserAgent.Server.object':
        """::

            server = ua.server
            ua.server = Pyjo.UserAgent.Server.new()

        Application server relative URLs will be processed with, defaults to a
        :mod:`Pyjo.UserAgent.Server` object. ::

            # Mock web service
            ua.server.app = Pyjoyment.new()
            ua.server.app.get('/time', lambda c: c.render(json={'now': time.time()}))
            now = ua.get('/time').result.json()['now']

            # Change log level
            ua.server.app.log.level = 'fatal'

            # Port currently used for processing relative URLs blocking
            print(ua.server.url().port)

            # Port currently used for processing relative URLs non-blocking
            print(ua.server.nb_url().port)

        The server runs on :attr:`ioloop`, the event loop of the blocking
        requests, not on the one of the :mod:`Pyjo.IOLoop` singleton, which an
        application uses for a :mod:`Pyjo.Promise`, a coroutine or a timer of
        :mod:`Pyjo.IOLoop` by default. A blocking request to an application
        whose action waits for one of them gets no response until its
        ``request_timeout``, or never without it, as nothing runs the event loop
        of the singleton then. On :mod:`Pyjo.Reactor.Asyncio`, the reactor of the
        singleton follows the event loop of asyncio that runs, unless it is given
        a loop, so such a request gets its response there. The blocking requests
        of such an application run on the singleton, as those of
        :mod:`Pyjo.Test.Pyjo` do, so that they do not depend on the reactor. ::

            # An application whose action settles a promise
            app = Pyjoyment.new()
            app.routes.get('/later', lambda c: Pyjo.Promise.timer(0.1, 'Later!').then(lambda text: c.render(text=text)))
            ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
            ua.server.app = app
            text = ua.get('/later').result.text
        """
        if self._server is None:
            self._server = Pyjo.UserAgent.Server.new(ioloop=self.ioloop)
            self._own_server = True
        return self._server

    @server.setter
    def server(self, value: 'Pyjo.UserAgent.Server.object') -> None:
        self._server = value

    def build_tx(self, *args: Any, **generator: Any) -> Pyjo.Transaction.HTTP.object:
        """::

            tx = ua.build_tx('GET', 'example.com')
            tx = ua.build_tx('PUT', 'http://example.com', {'Accept': '*/*'}, b'Content!')
            tx = ua.build_tx('PUT', 'http://example.com', {'Accept': '*/*'}, form={'a': 'b'})
            tx = ua.build_tx('PUT', 'http://example.com', {'Accept': '*/*'}, json={'a': 'b'})

        Generate :mod:`Pyjo.Transaction.HTTP` object with
        :meth:`Pyjo.UserAgent.Transactor.Pyjo_UserAgent_Transactor.tx`. ::

            # Request with custom cookie
            tx = ua.build_tx('GET', 'https://example.com/account')
            tx.req.cookies({'name': 'user', 'value': 'sri'})
            tx = ua.start(tx)

            # Deactivate gzip compression
            tx = ua.build_tx('GET', 'example.com')
            tx.req.headers.remove('Accept-Encoding')
            tx = ua.start(tx)

            # Interrupt response by raising an error
            tx = ua.build_tx('GET', 'http://example.com')

            @tx.res.on('progress')
            def progress(res):
                if (server := res.headers.server) and 'IIS' in server:
                    res.error = {'message': 'Oh noes, it is IIS!'}

            tx = ua.start(tx)
        """
        return self.transactor.tx(*args, **generator)

    def build_websocket_tx(self, *args: Any) -> Pyjo.Transaction.HTTP.object:
        """::

            tx = ua.build_websocket_tx('ws://example.com')
            tx = ua.build_websocket_tx('ws://example.com', {'DNT': 1}, ['v1.proto'])

        Generate :mod:`Pyjo.Transaction.HTTP` object with
        :meth:`Pyjo.UserAgent.Transactor.Pyjo_UserAgent_Transactor.websocket`. ::

            # Custom WebSocket handshake with cookie
            tx = ua.build_websocket_tx('wss://example.com/echo')
            tx.req.cookies({'name': 'user', 'value': 'sri'})

            def echo(ua, tx):
                if not tx.is_websocket:
                    return print('WebSocket handshake failed!')

                @tx.on('message')
                def message(tx, msg):
                    print(f'WebSocket message: {msg}')
                    tx.finish()

                tx.send('Hi!')

            ua.start(tx, echo)
            if not Pyjo.IOLoop.is_running():
                Pyjo.IOLoop.start()
        """
        return self.transactor.websocket(*args)

    # Not in Mojolicious: the release of the connections, which Perl does in DESTROY, also at the end of a with block
    def close(self) -> None:
        """::

            ua.close()

        Close the connections of the user agent, and the server that it made
        for relative URLs, as the end of a ``with`` block does. The user agent
        makes new ones when it is used again.
        """
        self._release()

    # Not in Mojolicious: a user agent that the thread shares, which ojo has for its functions
    @classmethod
    def singleton(cls) -> 'Pyjo_UserAgent':
        """::

            ua = Pyjo.UserAgent.object.singleton()
            ua = Pyjo.UserAgent.singleton

        The global :mod:`Pyjo.UserAgent` singleton, used to share a user
        agent, with its connections and cookies, from everywhere inside the
        thread, which is also the :data:`singleton` of the module, whose
        functions perform requests with it, and the user agent of the
        one-liners of :mod:`Pyjo`. Each thread has one of its own, as it has a
        :mod:`Pyjo.IOLoop` singleton. It follows ten redirects, unless the
        ``PYJO_MAX_REDIRECTS`` environment variable is set, and detects
        proxies, unless the ``PYJO_PROXY`` environment variable is set. ::

            # Change name of user agent for the functions of the module
            Pyjo.UserAgent.singleton.transactor.name = 'MyUA 1.0'
            print(Pyjo.UserAgent.get('example.com').result.body)
        """
        try:
            return _local.singleton
        except AttributeError:
            _local.singleton = ua = Pyjo_UserAgent()
            if os.environ.get('PYJO_MAX_REDIRECTS') is None:
                ua.max_redirects = 10
            if os.environ.get('PYJO_PROXY') is None:
                ua.proxy.detect()
            return ua

    @overload
    def start(self, tx: Pyjo.Transaction.HTTP.object) -> Any: ...

    @overload
    def start(self, tx: Pyjo.Transaction.HTTP.object, cb: Callback) -> str | None: ...

    @overload
    def start(self, tx: Pyjo.Transaction.HTTP.object, cb: None) -> Any: ...

    def start(self, tx: Pyjo.Transaction.HTTP.object, cb: Callback | None = None) -> Any:
        """::

            tx = ua.start(Pyjo.Transaction.HTTP.new())

        Perform blocking request for a custom :mod:`Pyjo.Transaction.HTTP`
        object, which can be prepared manually or with :meth:`build_tx`. You
        can also append a callback to perform requests non-blocking. ::

            tx = ua.build_tx('GET', 'http://example.com')
            ua.start(tx, lambda ua, tx: print(tx.result.body))
            if not Pyjo.IOLoop.is_running():
                Pyjo.IOLoop.start()

        A blocking request cannot wait for its response while :attr:`ioloop`
        is running, as in an event loop of :mod:`asyncio` that runs already, in
        a coroutine or in an action of an application on
        :mod:`Pyjo.Reactor.Asyncio`, as asyncio does not nest event loops: it
        raises :class:`RuntimeError`. Await the promise of :meth:`start_p`, or
        of a method like :attr:`get_p`, there.
        """
        # Fork-safety
        pid = os.getpid()
        if self._pid is not None and self._pid != pid:
            self._cleanup().server.restart()
        if self._pid is None:
            self._pid = pid

        # Non-blocking
        if cb is not None:
            if DEBUG:
                warn(f'-- Non-blocking request ({_url(tx)})\n')
            return self._start(Pyjo.IOLoop.object.singleton(), tx, cb)

        # Blocking
        if DEBUG:
            warn(f'-- Blocking request ({_url(tx)})\n')

        # Not in Mojolicious: an error of a blocking request in an event loop that runs already, as of asyncio, which
        # does not nest event loops, before the request starts, where Mojo would fail in start of the event loop
        if self.ioloop.is_running:
            raise RuntimeError(
                'Blocking request in a running event loop, await a promise of a request, as of get_p, instead'
            )

        result = [tx]

        def blocking(ua: Pyjo_UserAgent, tx: Pyjo.Transaction.HTTP.object) -> None:
            ua.ioloop.stop()
            result[0] = tx

        self._start(self.ioloop, tx, blocking)
        self.ioloop.start()
        return result[0]

    def start_p(self, tx: Pyjo.Transaction.HTTP.object) -> Pyjo.Promise.object:
        """::

            promise = ua.start_p(Pyjo.Transaction.HTTP.new())

        Same as :meth:`start`, but performs all requests non-blocking and
        returns a :mod:`Pyjo.Promise` object instead of accepting a callback. ::

            tx = ua.build_tx('GET', 'http://example.com')

            @ua.start_p(tx).then
            def ok(tx):
                print(tx.result.body)

            ok.catch(lambda err: warn(f'Connection error: {err}')).wait()

        The promise closes the connection of the request when it is cancelled
        with :meth:`Pyjo.Promise.Pyjo_Promise.cancel`, as when the coroutine
        that awaits it is cancelled, and is rejected with
        ``Request cancelled``. ::

            # Stop a request that nothing waits for
            promise = ua.start_p(tx)
            promise.cancel()
        """

        def done(ua: Pyjo_UserAgent, tx: Pyjo.Transaction.HTTP.object) -> None:
            ua.transactor.promisify(promise, tx)

        # Not in Mojolicious: the connection of the request, which a redirect replaces with the same callback, weakly,
        # as the promise keeps the function of its cancellation
        ref, callback = weakref.ref(self), weakref.ref(done)

        def cancel() -> None:
            if (ua := ref()) is None or (cb := callback()) is None:
                return
            for id, c in list(ua._connections.items()):
                if c.get('cb') is cb:
                    ua._in_context(id, '_error', 'Request cancelled')
                # Not in Mojolicious: a stream of HTTP/2, and a request that waits for a connection
                elif (h2 := c.get('h2')) is not None:
                    h2.cancel('Request cancelled', cb=cb)
                elif waiting := [request for request in c.get('waiting', ()) if request[1] is cb]:
                    for request in waiting:
                        c['waiting'].remove(request)
                        request[0].res.error = {'message': 'Request cancelled'}
                        ua._done(c['ioloop'], request[0], request[1], True)

        promise = Pyjo.Promise.new(cancel=cancel)
        self.start(tx, done)
        return promise

    # The arguments of the transactor come before the callback, so the method is not typed further; unlike
    # Mojolicious, the callback is also the keyword argument cb
    def websocket(self, *args: Any, cb: Callback | None = None) -> Any:
        """::

            ua.websocket('ws://example.com', lambda ua, tx: ...)
            ua.websocket('ws://example.com', {'DNT': 1}, ['v1.proto'], lambda ua, tx: ...)
            ua.websocket('ws://example.com', cb=lambda ua, tx: ...)

        Open a non-blocking WebSocket connection with transparent handshake,
        takes the same arguments as
        :meth:`Pyjo.UserAgent.Transactor.Pyjo_UserAgent_Transactor.websocket`.
        The callback will receive either a :mod:`Pyjo.Transaction.WebSocket`
        or :mod:`Pyjo.Transaction.HTTP` object, depending on if the handshake
        was successful. Without it the method is a decorator, and the decorated
        name is the id of the connection. ::

            @ua.websocket('wss://example.com/echo', ['v1.proto'])
            def echo(ua, tx):
                if not tx.is_websocket:
                    return print('WebSocket handshake failed!')
                if not tx.protocol:
                    return print('Subprotocol negotiation failed!')
                tx.on('finish', lambda tx, code, reason: print(f'WebSocket closed with status {code}.'))

                @tx.on('message')
                def message(tx, msg):
                    print(f'WebSocket message: {msg}')
                    tx.finish()

                tx.send('Hi!')

            if not Pyjo.IOLoop.is_running():
                Pyjo.IOLoop.start()

        You can activate ``permessage-deflate`` compression by setting the
        ``Sec-WebSocket-Extensions`` header, this can result in much better
        performance, but also increases memory usage by up to 300KiB per
        connection. ::

            ua.websocket('ws://example.com/foo', {'Sec-WebSocket-Extensions': 'permessage-deflate'}, lambda ua, tx: ...)
        """
        args, cb = _callback(args, cb)

        # Not in Mojolicious: a decorator without the callback
        if cb is None:

            def decorator(cb: Callback) -> str | None:
                return self.start(self.build_websocket_tx(*args), cb)

            return decorator

        return self.start(self.build_websocket_tx(*args), cb)

    def websocket_p(self, *args: Any) -> Pyjo.Promise.object:
        """::

            promise = ua.websocket_p('ws://example.com')

        Same as :meth:`websocket`, but returns a :mod:`Pyjo.Promise` object
        instead of accepting a callback. ::

            @ua.websocket_p('wss://example.com/echo').then
            def ok(tx):
                promise = Pyjo.Promise.new()
                tx.on('finish', lambda tx, code, reason: promise.resolve())

                @tx.on('message')
                def message(tx, msg):
                    print(f'WebSocket message: {msg}')
                    tx.finish()

                tx.send('Hi!')
                return promise

            ok.catch(lambda err: warn(f'WebSocket error: {err}')).wait()
        """
        return self.start_p(self.build_websocket_tx(*args))

    def _cleanup(self) -> Self:
        self._pid = None
        for id in list(self._connections):
            self._in_context(id, '_finish', True, True)
        self._http2, self._pending, self._http1 = {}, {}, set()
        return self

    def _connect(self, loop: Pyjo.IOLoop.object, tx: Pyjo.Transaction.object, handle: Any = None) -> str:
        t = self.transactor
        proto, host, port = t.endpoint(tx) if handle is not None else t.peer(tx)

        options: dict[str, Any] = {'timeout': self.connect_timeout}
        if proto in ('http+unix', 'h2c+unix'):
            options['path'] = host
        else:
            options['address'], options['port'] = host, port
        # Unlike Mojolicious: socket_options of IO::Socket::IP is source_address
        if self.source_address is not None:
            options['source_address'] = self.source_address
        if handle is not None:
            options['handle'] = handle

        # SOCKS
        if proto == 'socks':
            options['socks_address'], options['socks_port'] = options['address'], options['port']
            proto, options['address'], options['port'] = t.endpoint(tx)
            req = tx.req
            req.via_proxy = False
            if req.proxy is not None and (userinfo := req.proxy.userinfo):
                user, *password = [part or '' for part in split(':', userinfo)]
                options['socks_user'], options['socks_pass'] = user, password[0] if password else None

        # TLS
        # Not in Mojolicious: TLS of h2, which offers h2 alone with ALPN
        if options.setdefault('tls', proto in ('https', 'h2')):
            options['tls_ca'], options['tls_cert'], options['tls_key'] = self.ca, self.cert, self.key
            # Not in Mojolicious: ALPN, also of tls_context, without h2 for a WebSocket, which goes over HTTP/2 only on a
            # connection whose server has told that it takes it
            alpn = [name for name in self.alpn or () if name != 'h2' or not tx.req.is_handshake]
            if proto == 'h2':
                alpn = ['h2']
            if alpn:
                options['tls_alpn'] = alpn
            context = self.tls_context
            if context is not None and alpn:
                context.set_alpn_protocols(alpn)
            if context is not None:
                options['tls_context'] = context
            # Unlike Mojolicious: tls_verify, where Mojo sets SSL_verify_mode of a copy of tls_options, as an
            # ssl.SSLContext cannot be copied
            if self.insecure:
                options['tls_verify'] = False

        ref = weakref.ref(self)
        id = ''

        def connected(loop: Pyjo.IOLoop.object, err: Any, stream: Pyjo.IOLoop.Stream.object) -> None:
            # Connection error
            if ref() is None:
                return
            if err:
                return _call(ref, '_error', id, err)

            # Connection established
            def timeout(stream: Pyjo.IOLoop.Stream.object) -> None:
                _call(ref, '_error', id, 'Inactivity timeout')

            def close(stream: Pyjo.IOLoop.Stream.object) -> None:
                _call(ref, '_finish', id, True)

            def error(stream: Pyjo.IOLoop.Stream.object, err: Any) -> None:
                _call(ref, '_error', id, err)

            def read(stream: Pyjo.IOLoop.Stream.object, chunk: bytes) -> None:
                _call(ref, '_read', id, chunk)

            stream.on('timeout', timeout)
            stream.on('close', close)
            stream.on('error', error)
            stream.on('read', read)
            _call(ref, '_process', id)

        id = loop.client(connected, **options)
        return id

    def _connect_proxy(self, loop: Pyjo.IOLoop.object, old: Pyjo.Transaction.HTTP.object, cb: Callback) -> str | None:
        # Start CONNECT request
        if (new := self.transactor.proxy_connect(old)) is None:
            return None
        id: str | None = None

        def connected(ua: Pyjo_UserAgent, tx: Pyjo.Transaction.HTTP.object) -> None:
            nonlocal id
            assert id is not None

            # Real transaction
            old.previous = tx
            old.req.via_proxy = False
            if not old._retries:  # pyright: ignore[reportPrivateUsage]
                old._deadline = None  # pyright: ignore[reportPrivateUsage]
            c = ua._connections[id] = {'cb': cb, 'insecure': ua.insecure, 'ioloop': loop, 'tx': old}

            # CONNECT failed
            if tx.error or not tx.res.is_success or not tx.keep_alive:
                return ua._error(id, 'Proxy connection failed')

            # Start real transaction without TLS upgrade
            if tx.req.url.protocol not in ('https', 'h2'):
                ua._request_timeout(id)
                return ua._process(id)

            # TLS upgrade before starting the real transaction
            handle = loop.stream(id).steal_handle()
            ua._remove(id)
            id = ua._connect(loop, old, handle)
            ua._connections[id] = c
            ua._request_timeout(id)

        id = self._start(loop, new, connected)
        return id

    def _connection(self, loop: Pyjo.IOLoop.object, tx: Pyjo.Transaction.HTTP.object, cb: Callback) -> str | None:
        # Invalid host (with forbidden characters from the URL Living Standard)
        proto, host, port = endpoint = self.transactor.endpoint(tx)
        if not proto.endswith('+unix') and not _HOST.fullmatch(tx.req.url.ihost or ''):
            return self._reject(loop, tx, cb, 'Invalid host')

        # Not in Mojolicious: a stream of a connection of HTTP/2, or the connection that is being made, whose protocol
        # the request waits for
        name = _name(endpoint, self.insecure)
        key = (loop, name)
        http2 = self._is_http2(proto, tx, key)
        if http2:
            if (id := self._http2.get(key)) is not None and (h2 := self._connections.get(id, {}).get('h2')) is not None:
                if h2.is_available:
                    self._start_http2(h2, loop.stream(id), tx, cb)
                    return id
            if (id := self._pending.get(key)) is not None and (c := self._connections.get(id)) is not None:
                c.setdefault('waiting', []).append((tx, cb))
                return id

        # Reuse connection
        if id := self._dequeue(loop, name, True):
            if DEBUG:
                warn(f'-- Reusing connection {id} ({proto}://{host}:{port})\n')
            c = self._connections[id]
            c['cb'], c['tx'] = cb, tx
            if tx.connection is None:
                tx.kept_alive = True

            # Connection might not end at the proxy
            if tx.req.proxy is not None and self.transactor.peer(tx) != endpoint:
                tx.req.via_proxy = False
            self._process(id)
            return id

        # CONNECT request to proxy required
        if id := self._connect_proxy(loop, tx, cb):
            return id

        # New connection
        if proto not in ('http', 'https', 'http+unix', 'h2', 'h2c', 'h2c+unix'):
            return self._reject(loop, tx, cb, f'Unsupported protocol: {proto}')
        id = self._connect(loop, tx)
        if DEBUG:
            warn(f'-- Connect {id} ({proto}://{host}:{port})\n')
        self._connections[id] = {'cb': cb, 'insecure': self.insecure, 'ioloop': loop, 'tx': tx}
        if http2:
            self._pending[key] = id

        return id

    # Not in Mojolicious: the end of a transaction of a stream of HTTP/2, or of one that has waited for a connection,
    # with its cookies, its redirect and its callback, as of _finish
    def _done(self, loop: Pyjo.IOLoop.object, tx: Pyjo.Transaction.HTTP.object, cb: Callback, close: bool) -> None:
        tx._in_context(self._end, loop, tx, cb, close)  # pyright: ignore[reportPrivateUsage]

    def _end(self, loop: Pyjo.IOLoop.object, tx: Pyjo.Transaction.HTTP.object, cb: Callback, close: bool) -> None:
        res = tx.res
        if close and not res.code and not res.error:
            res.error = {'message': 'Premature connection close'}
        res.finish()
        tx.closed()
        self.cookie_jar.collect(tx)
        if res.is_error:
            res.error = {'message': res.message or '', 'code': res.code or 0}
        new = self.transactor.redirect(tx)
        if new is not None and len(tx.redirects()) < self.max_redirects:
            self._start(loop, new, cb)
            return
        cb(self, tx)

    # Not in Mojolicious: a request of HTTP/2 again, which the server has not processed, on another connection, through the
    # proxy again, and within the same request timeout
    def _start_again(self, loop: Pyjo.IOLoop.object, tx: Pyjo.Transaction.HTTP.object, cb: Callback) -> None:
        tx.req.via_proxy = tx._via_proxy  # pyright: ignore[reportPrivateUsage]
        if (id := self._connection(loop, tx, cb)) and self._connections.get(id, {}).get('tx') is tx:
            self._request_timeout(id)

    # Not in Mojolicious: a request as a stream of a connection of HTTP/2, which ends at the server, not at the proxy
    def _start_http2(
        self,
        h2: 'Pyjo.UserAgent.HTTP2.object',
        stream: Pyjo.IOLoop.Stream.object,
        tx: Pyjo.Transaction.HTTP.object,
        cb: Callback,
    ) -> None:
        tx.req.via_proxy = False
        self._addresses(tx, stream)
        h2.start(tx, cb, self._timeout(tx))

    # Not in Mojolicious: what is left of the request timeout of a transaction, which starts once and goes on when the
    # request goes again
    def _timeout(self, tx: Pyjo.Transaction.HTTP.object) -> float:
        if not (timeout := self.request_timeout):
            return 0
        now = steady_time()
        if tx._deadline is None:  # pyright: ignore[reportPrivateUsage]
            tx._deadline = now + timeout  # pyright: ignore[reportPrivateUsage]
        return max(tx._deadline - now, 0.001)  # pyright: ignore[reportPrivateUsage]

    # Not in Mojolicious: a request that can go over HTTP/2, with prior knowledge or with ALPN, and a WebSocket with ALPN
    # only on a connection of HTTP/2 whose server takes the extended CONNECT of RFC 8441, as a browser does, which goes
    # over a connection of HTTP/1.1 of its own otherwise
    def _is_http2(self, proto: str, tx: Pyjo.Transaction.HTTP.object, key: tuple[Pyjo.IOLoop.object, str]) -> bool:
        req = tx.req
        if req.method.upper() == 'CONNECT':
            return False
        if proto in ('h2', 'h2c', 'h2c+unix'):
            return True
        if proto != 'https' or 'h2' not in (self.alpn or ()):
            return False
        if req.is_handshake:
            id = self._http2.get(key)
            h2 = self._connections.get(id, {}).get('h2') if id is not None else None
            return h2 is not None and h2.is_available and h2.enable_connect_protocol
        return key not in self._http1

    def _unregister(self, id: str) -> None:
        for registry in (self._http2, self._pending):
            for key in [key for key, value in registry.items() if value == id]:
                del registry[key]

    def _dequeue(self, loop: Pyjo.IOLoop.object, name: str, test: bool = False) -> str | None:
        old = self._queue.setdefault(loop, [])
        found: str | None = None
        new: list[tuple[str, str]] = []
        for queued in old:
            if found or name not in queued:
                new.append(queued)
                continue

            # Search for id/name and sort out corrupted connections if necessary
            if (stream := loop.stream(queued[1])) is None:
                continue
            if test and stream.is_readable:
                stream.close()
            else:
                found = queued[1]
        old[:] = new

        return found

    def _error(self, id: str, err: Any) -> None:
        # Not in Mojolicious: the requests of a connection of HTTP/2
        if (h2 := self._connections.get(id, {}).get('h2')) is not None:
            h2.closed(str(err))
            return self._remove(id)
        if (tx := self._connections.get(id, {}).get('tx')) is not None:
            tx.res.error = {'message': str(err)}
        self._finish(id, True)

    def _finish(self, id: str, close: bool = False, local: bool = False) -> None:
        # Remove request timeout and finish transaction
        if (c := self._connections.get(id)) is None:
            return None
        if (timeout := c.pop('timeout', None)) is not None and (loop := c.get('ioloop')) is not None:
            loop.remove(timeout)

        # Not in Mojolicious: the requests of a connection of HTTP/2, and the ones that have waited for a connection
        # that has not been made
        if (h2 := c.get('h2')) is not None:
            h2.closed()
            return self._remove(id)
        for tx, cb in c.pop('waiting', ()):
            error = c['tx'].res.error if c.get('tx') is not None else None
            tx.res.error = error or {'message': 'Premature connection close'}
            self._done(c['ioloop'], tx, cb, True)
        self._unregister(id)

        if (old := c.get('tx')) is None:
            return self._reuse(id, close)

        # Premature connection close (RFC 9112 8: only close-delimited bodies may end with the server closing the connection)
        res = old.res
        content = res.content
        premature = not res.code or (not res.is_finished and (local or content.is_chunked or not content.relaxed))
        if close and premature and not res.error:
            res.error = {'message': 'Premature connection close'}

        # Finish events need to see the error
        res.finish()
        old.closed()

        # Always remove connection for WebSockets
        if old.is_websocket:
            return self._remove(id)
        self.cookie_jar.collect(old)

        # Upgrade connection to WebSocket
        if (new := self.transactor.upgrade(old)) is not None:
            ref = weakref.ref(self)

            def resume(tx: Pyjo.Transaction.object) -> None:
                _call(ref, '_write', id)

            new.on('resume', resume)
            c['tx'] = new
            c['cb'](self, new)
            if not c.get('draining'):
                self._write(id)

            # Promises have to be settled before messages sent together with the handshake can be processed
            loop = c['ioloop']
            if self._connections.get(id) is not c or (stream := loop.stream(id)) is None:
                return
            c['stopped'] = not stream._paused
            stream.stop()
            leftovers = old.res.content.leftovers()

            def resume_reading(loop: Any) -> None:
                _call(ref, '_resume', id, leftovers)

            # Unlike Mojolicious: with a timer after the next tick, as asyncio goes on with a coroutine that awaits the
            # promise in the next iteration of its loop, where the one of Perl goes on in the tick itself
            def settled(loop: Any) -> None:
                loop.timer(0, resume_reading)

            return loop.next_tick(settled)

        # CONNECT requests always have a follow-up request
        if old.req.method.upper() != 'CONNECT':
            self._reuse(id, close)
        if res.is_error:
            res.error = {'message': res.message, 'code': res.code}
        if not self._redirect(c, old):
            c['cb'](self, old)

    def _drain(self, id: str) -> None:
        if (c := self._connections.get(id)) is not None:
            c.pop('draining', None)
            self._write(id)

    # Not in Mojolicious: a method for a connection in the context of contextvars of its request, as the reactor calls it in
    # the one of the request that has opened the connection
    def _in_context(self, id: str, method: str, *args: Any) -> None:
        cb = getattr(self, method)
        if (tx := self._connections.get(id, {}).get('tx')) is None:
            cb(id, *args)
        else:
            tx._in_context(cb, id, *args)

    def _process(self, id: str) -> None:
        c = self._connections[id]
        loop = c['ioloop']
        stream = loop.stream(id)
        stream.timeout = self.inactivity_timeout
        tx = c['tx']

        # Not in Mojolicious: HTTP/2, with prior knowledge or chosen by the server with ALPN, and the requests that have
        # waited for the protocol of the connection
        endpoint = self.transactor.endpoint(tx)
        proto, key = endpoint[0], (loop, _name(endpoint, c['insecure']))
        if self._pending.get(key) == id:
            del self._pending[key]
        handle = stream.handle
        alpn = handle.selected_alpn_protocol() if isinstance(handle, ssl.SSLSocket) else None
        if self._is_http2(proto, tx, key) and (proto != 'https' or alpn == 'h2'):
            if proto == 'h2' and alpn != 'h2':
                return self._error(id, 'HTTP/2 not negotiated with ALPN')
            return self._process_http2(id, key)
        if (
            proto == 'https'
            and 'h2' in (self.alpn or ())
            and not tx.req.is_handshake
            and tx.req.method.upper() != 'CONNECT'
        ):
            self._http1.add(key)
        for waiting, cb in c.pop('waiting', ()):
            self._start_again(loop, waiting, cb)

        tx.connection = id
        self._addresses(tx, stream)

        ref = weakref.ref(self)

        def resume(tx: Pyjo.Transaction.object) -> None:
            _call(ref, '_write', id)

        tx.on('resume', resume)
        self._write(id)

    # Not in Mojolicious: a connection of HTTP/2, which the requests that have waited for it, and the next ones to the
    # same endpoint, go as its streams
    def _process_http2(self, id: str, key: tuple[Pyjo.IOLoop.object, str]) -> None:
        c = self._connections[id]
        loop = c['ioloop']
        if (timeout := c.pop('timeout', None)) is not None:
            loop.remove(timeout)
        requests = [(c.pop('tx'), c.pop('cb')), *c.pop('waiting', ())]
        h2 = c['h2'] = Pyjo.UserAgent.HTTP2.new(self, id, loop)
        if self.max_connections:
            self._http2[key] = id
        stream = loop.stream(id)
        for tx, cb in requests:
            self._start_http2(h2, stream, tx, cb)

    # The addresses of the connection of a transaction
    @staticmethod
    def _addresses(tx: Pyjo.Transaction.HTTP.object, stream: Pyjo.IOLoop.Stream.object) -> None:
        handle = stream.handle
        if handle.family != getattr(socket, 'AF_UNIX', None):
            tx.local_address, tx.local_port = _address(handle.getsockname)
            tx.remote_address, tx.remote_port = _address(handle.getpeername)

    def _read(self, id: str, chunk: bytes) -> None:
        # Not in Mojolicious: the frames of a connection of HTTP/2
        if (h2 := self._connections.get(id, {}).get('h2')) is not None:
            return h2.read(chunk)

        # Corrupted connection
        if (tx := self._connections.get(id, {}).get('tx')) is None:
            return self._remove(id)
        if DEBUG:
            warn(term_escape(f'-- Client <<< Server ({_url(tx)})\n{chunk.decode("latin-1")}\n'))
        tx.client_read(chunk)
        if tx.is_finished:
            return self._finish(id)

        # Stop reading until there are no more pending WebSocket messages
        if not tx._pending or (c := self._connections.get(id)) is None or 'stopped' in c:
            return
        loop = c['ioloop']
        if (stream := loop.stream(id)) is None:
            return
        c['stopped'] = not stream._paused
        stream.stop()
        ref = weakref.ref(self)

        def resume(loop: Any) -> None:
            _call(ref, '_resume', id)

        ws = cast(Pyjo.Transaction.WebSocket.object, tx)
        ws._when_received(lambda: loop.timer(0, resume))  # pyright: ignore[reportPrivateUsage]

    def _redirect(self, c: dict[str, Any], old: Pyjo.Transaction.HTTP.object) -> bool:
        if (new := self.transactor.redirect(old)) is None:
            return False
        if not len(old.redirects()) < self.max_redirects:
            return False
        self._start(c['ioloop'], new, c.pop('cb'))
        return True

    def _reject(self, loop: Pyjo.IOLoop.object, tx: Pyjo.Transaction.HTTP.object, cb: Callback, err: str) -> None:
        tx.res.error = {'message': err}
        loop.next_tick(lambda loop: cb(self, tx))

    def _remove(self, id: str) -> None:
        self._unregister(id)
        if (c := self._connections.pop(id, None)) is None or (loop := c.get('ioloop')) is None:
            return
        self._dequeue(loop, id)
        loop.remove(id)

    def _request_timeout(self, id: str) -> None:
        c = self._connections.get(id, {})
        if (tx := c.get('tx')) is None or c.get('timeout') or not (timeout := self._timeout(tx)):
            return
        ref = weakref.ref(self)

        def expired(loop: Any) -> None:
            _call(ref, '_error', id, 'Request timeout')

        c['timeout'] = c['ioloop'].timer(timeout, expired)

    def _resume(self, id: str, chunk: bytes | None = None) -> None:
        if (c := self._connections.get(id)) is None:
            return
        if c.pop('stopped', False) and (stream := c['ioloop'].stream(id)) is not None:
            stream.start()
        if (tx := c.get('tx')) is not None and (chunk is not None or tx._pending):
            self._read(id, chunk or b'')

    def _reuse(self, id: str, close: bool) -> None:
        # Connection close (or request has not been sent completely)
        c = self._connections.get(id, {})
        tx = c.pop('tx', None)
        max = self.max_connections
        if close or tx is None or not max or not tx.keep_alive or not tx.req.is_finished or tx.error:
            return self._remove(id)

        # Keep connection alive
        queue = self._queue.setdefault(c['ioloop'], [])
        while len(queue) and len(queue) >= max:
            self._remove(queue.pop(0)[1])
        queue.append((_name(self.transactor.endpoint(tx), c['insecure']), id))

    def _start(self, loop: Pyjo.IOLoop.object, tx: Pyjo.Transaction.HTTP.object, cb: Callback) -> str | None:
        # Not in Mojolicious: the context of contextvars in which the request is started, for its events and its callback
        tx._context = contextvars.copy_context()  # pyright: ignore[reportPrivateUsage]
        tx._deadline, tx._retries, tx._via_proxy = None, 0, tx.req.via_proxy  # pyright: ignore[reportPrivateUsage]

        # Not in Mojolicious: the start of the transaction, rather than the moment that it was built
        tx.times['start'] = steady_time()
        if (metrics := self.metrics).recording:
            # The histogram of the metrics that the last request had, looked up once, not for each request
            if (measured := self._measured) is None or measured[0] is not metrics:
                measured = self._measured = (metrics, _duration(metrics))
            _measure(tx, measured[1])

        # Application server
        self.emit('prepare', tx)
        url = tx.req.url
        if not url.is_abs:
            server = self.server
            base = server.url() if loop is self.ioloop else server.nb_url()
            url.scheme, url.host, url.port = base.scheme, base.host, base.port

        for helper in (self.proxy, self.cookie_jar):
            helper.prepare(tx)
        if (max := self.max_response_size) is not None:
            tx.res.max_message_size = max
        self.emit('start', tx)

        # Not in Mojolicious: an error of the caller, rather than of the I/O, which only the request timeout would end
        tx.req._checked_method()  # pyright: ignore[reportPrivateUsage]

        # Allow test servers sharing the same event loop to clean up connections
        if not loop.is_running:
            loop.next_tick(lambda loop: None)
            loop.one_tick()
        if not (id := self._connection(loop, tx, cb)):
            return None

        # Not in Mojolicious: a stream of HTTP/2 and a request that waits for a connection have their own timeouts
        c = self._connections.get(id, {})
        if c.get('h2') is not None or any(request[0] is tx for request in c.get('waiting', ())):
            return id
        self._request_timeout(id)

        return id

    def _write(self, id: str) -> None:
        # Protect from resume event recursion
        c = self._connections.get(id)
        if c is None or (tx := c.get('tx')) is None or c.get('writing'):
            return
        writing = c.get('writing')
        c['writing'] = True
        try:
            chunk = tx.client_write()
            if DEBUG:
                warn(term_escape(f'-- Client >>> Server ({_url(tx)})\n{chunk.decode("latin-1")}\n'))
            if not len(chunk):
                return

            ref = weakref.ref(self)

            def written(stream: Pyjo.IOLoop.Stream.object) -> None:
                _call(ref, '_drain', id)

            # One drain callback at a time is enough
            stream = c['ioloop'].stream(id)
            if c.get('draining'):
                stream.write(chunk)
                return
            c['draining'] = True
            stream.write(chunk, written)
        finally:
            c['writing'] = writing


# The protocols of ALPN separated with commas
def _alpn(value: str | None) -> list[str]:
    return [name.strip() for name in (value or '').split(',') if name.strip()]


# The callback, the last of the arguments or the keyword argument cb, and the arguments before it
def _callback(args: tuple[Any, ...], cb: Callback | None) -> tuple[tuple[Any, ...], Callback | None]:
    if args and callable(args[-1]):
        if cb is not None:
            raise TypeError('callback given twice, as the last argument and as cb')
        return args[:-1], args[-1]
    return args, cb


# The address of a socket, or none, as sockhost and peerhost of IO::Socket give undef, not an error, of a connection that
# the peer has closed already, as a server of TLS 1.3 that rejects the certificate of the client after its handshake
def _address(name: Callable[[], Any]) -> tuple[str | None, int | None]:
    try:
        address = name()
    except OSError:
        return None, None
    return address[0], address[1]


# A method of the user agent, as long as it exists, as Mojo weakens the user agent in its callbacks
def _call(ref: 'weakref.ref[Any]', method: str, id: str, *args: Any) -> None:
    if (ua := ref()) is not None:
        ua._in_context(id, method, *args)


# The name of the connections to an endpoint, which are not reused after the mode without verification has been changed
def _name(endpoint: tuple[str, str | None, int], insecure: bool) -> str:
    name = ':'.join(str(part) for part in endpoint)
    return f'{name}:insecure' if insecure else name


# A number of the environment, where a false value is the default with "||" and only a missing one with "//"
def _number(value: str | None, or_: bool, default: float = 0) -> float:
    if value is None or (or_ and value in ('', '0')):
        return default
    number = float(value)
    return int(number) if number.is_integer() else number


def _url(tx: Pyjo.Transaction.object) -> str:
    return str(tx.req.url.to_abs())


# Not in Mojolicious: the duration of a request, as the semantic conventions of HTTP of OpenTelemetry have it
def _duration(metrics: Pyjo.Metrics.object) -> Pyjo.Metrics.Histogram:
    return metrics.meter('Pyjo.UserAgent').create_histogram(
        'http.client.request.duration',
        unit='s',
        description='Duration of HTTP client requests.',
        explicit_bucket_boundaries_advisory=Pyjo.Metrics.HTTP_DURATION_BOUNDARIES,
    )


def _measure(tx: Pyjo.Transaction.HTTP.object, duration: Pyjo.Metrics.Histogram) -> None:
    def finish(tx: Pyjo.Transaction.HTTP.object) -> None:
        req, res = tx.req, tx.res
        url = req.url
        scheme = 'https' if (url.scheme or '').lower() in ('https', 'wss', 'h2') else 'http'
        attributes: dict[str, Any] = {'http.request.method': Pyjo.Metrics.http_method(req.method), 'url.scheme': scheme}
        if host := url.host:
            attributes['server.address'] = host
        # A UNIX domain socket has its path as the address, and no port
        if not (url.scheme or '').lower().endswith('+unix'):
            attributes['server.port'] = url.port or (443 if scheme == 'https' else 80)
        if (code := res.code) is not None:
            attributes['http.response.status_code'] = code
            if version := res.version:
                attributes['network.protocol.version'] = version
        if code is None or code >= 400:
            attributes['error.type'] = str(code) if code is not None else '_OTHER'
        times = tx.times
        duration.record(times.get('finish', times['start']) - times['start'], attributes)

    tx.on('finish', finish)


new = Pyjo_UserAgent.new
object = Pyjo_UserAgent
UserAgent = Pyjo_UserAgent

singleton: Pyjo_UserAgent
"""::

    ua = Pyjo.UserAgent.singleton

The global :mod:`Pyjo.UserAgent` singleton, as :meth:`Pyjo_UserAgent.singleton`
gives it, the one of the thread.
"""


# Not in Mojolicious: the singleton is found in the thread that asks for it, as a module has the same attributes in all
# threads
def __getattr__(name: str) -> Any:
    if name == 'singleton':
        return Pyjo_UserAgent.singleton()
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


# Not in Mojolicious: what ojo requests with its user agent is a function of the module that works with the singleton,
# the one of the thread that calls it, as the methods of Pyjo.IOLoop are
def _shortcut(method: str) -> Callable[..., Any]:
    name = method.lower()

    def shortcut(*args: Any, **kwargs: Any) -> Any:
        return getattr(Pyjo_UserAgent.singleton(), name)(*args, **kwargs)

    shortcut.__name__ = shortcut.__qualname__ = name
    shortcut.__doc__ = f"""::

        tx = Pyjo.UserAgent.{name}('example.com')
        tx = Pyjo.UserAgent.{name}('http://example.com', {{'Accept': '*/*'}}, b'Content!')
        tx = Pyjo.UserAgent.{name}('http://example.com', {{'Accept': '*/*'}}, form={{'a': 'b'}})
        tx = Pyjo.UserAgent.{name}('http://example.com', {{'Accept': '*/*'}}, json={{'a': 'b'}})

    Perform blocking ``{method}`` request with :attr:`Pyjo_UserAgent.{name}` of
    the :data:`singleton` and return resulting :mod:`Pyjo.Transaction.HTTP`
    object. ::

        print(Pyjo.UserAgent.{name}('example.com').result.code)
    """
    return shortcut


delete = _shortcut('DELETE')
get = _shortcut('GET')
head = _shortcut('HEAD')
options = _shortcut('OPTIONS')
patch = _shortcut('PATCH')
post = _shortcut('POST')
put = _shortcut('PUT')
query = _shortcut('QUERY')
