r"""
Pyjo.Transaction - Transaction base class
=========================================
::

    from Pyjo.Transaction import Transaction

    class MyTransaction(Transaction):
        def client_read(self, chunk): ...
        def client_write(self): ...
        def server_read(self, chunk): ...
        def server_write(self): ...

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Transaction

    class MyTransaction(Pyjo.Transaction.object):
        def client_read(self, chunk): ...
        def client_write(self): ...
        def server_read(self, chunk): ...
        def server_write(self): ...

:mod:`Pyjo.Transaction` is an abstract base class for transactions, like
:mod:`Pyjo.Transaction.HTTP` and :mod:`Pyjo.Transaction.WebSocket`.

Events
------

:mod:`Pyjo.Transaction` inherits all events from :mod:`Pyjo.EventEmitter` and
can emit the following new ones.

abort
~~~~~
::

    tx.on('abort', lambda tx: ...)

Emitted when the transaction is aborted with :meth:`~Pyjo_Transaction.abort`,
for the server of its connection, which ends it. Note that this event is
**EXPERIMENTAL** and may change without warning!

connection
~~~~~~~~~~
::

    tx.on('connection', lambda tx, connection: ...)

Emitted when a connection has been assigned to transaction.

finish
~~~~~~
::

    tx.on('finish', lambda tx: ...)

Emitted when transaction is finished.

inactivity_timeout
~~~~~~~~~~~~~~~~~~
::

    tx.on('inactivity_timeout', lambda tx: ...)

Emitted when :attr:`~Pyjo_Transaction.inactivity_timeout` changes, for the
server of its connection, which applies it. Note that this event is
**EXPERIMENTAL** and may change without warning!

See also
--------

:mod:`Pyjoyment`, https://mojolicious.org.

Ported from `Mojo::Transaction <https://github.com/mojolicious/mojo/blob/v9.56/lib/Mojo/Transaction.pm>`_
of Mojolicious 9.56.
"""

import Pyjo.EventEmitter
import Pyjo.Exception
import Pyjo.IOLoop
import Pyjo.Message
import Pyjo.Message.Request
import Pyjo.Message.Response

from Pyjo.String.Unicode import split
from Pyjo.Util import network_contains, steady_time

import builtins
import contextvars

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Self


type Anything = builtins.object


# Not in Mojolicious: the exception of raise_for_status, with the transaction for its response
class Error(Pyjo.Exception.object):
    """
    The exception of :meth:`~Pyjo_Transaction.raise_for_status` for a
    transaction without a response of a success. ::

        try:
            ua.get('https://example.com/api').raise_for_status()
        except Pyjo.Transaction.Error as e:
            print(e.message, e.tx.res.text)
    """

    def __init__(self, message: Anything = None, tx: 'Pyjo_Transaction | None' = None) -> None:
        """::

            e = Pyjo.Transaction.Error.new('GET http://example.com: 404 Not Found', tx)

        Construct a new :class:`Error` object.
        """
        super().__init__(message)

        self.tx = tx
        """::

            tx = e.tx

        The transaction, whose response has the status and the body, which the
        message does not have, as it can be long or confidential.
        """


class Pyjo_Transaction(Pyjo.EventEmitter.object):
    """
    :mod:`Pyjo.Transaction` inherits all methods from :mod:`Pyjo.EventEmitter`
    and implements the following new ones.
    """

    # The messages that a WebSocket has left for the next read, which a server and a user agent call after other events
    _pending = False
    _promises = False

    def __init__(
        self,
        *,
        kept_alive: bool | None = None,
        local_address: str | None = None,
        local_port: int | None = None,
        management: bool | None = None,
        original_remote_address: str | None = None,
        remote_port: int | None = None,
        req: Pyjo.Message.Request.object | None = None,
        res: Pyjo.Message.Response.object | None = None,
    ) -> None:
        """::

            tx = Pyjo.Transaction.HTTP.new()
            tx = Pyjo.Transaction.HTTP.new(req=Pyjo.Message.Request.new())

        Construct a new transaction object.
        """
        super().__init__()

        self.original_remote_address = original_remote_address
        """::

            address = tx.original_remote_address
            tx.original_remote_address = '127.0.0.1'

        Remote interface address.
        """

        # Not in Mojolicious: the moments of the transaction, which the instrumentation and the plugins take
        self.times: dict[str, float] = {'start': steady_time()}
        """::

            times = tx.times
            duration = tx.times['finish'] - tx.times['start']

        The moments of the transaction, in the seconds of
        :func:`~Pyjo.Util.steady_time`: ``start``, once a server has built it
        for a request, or a user agent has started it, ``response``, once the
        application has resumed it with its response in a server, or the first
        data of the response has been read in a user agent, and ``finish``,
        once it has finished, so that the metrics and the access log take the
        same times, rather than each of them a clock of its own. A WebSocket has
        times of its own, without ``response``, from its opening to its close,
        next to the ones of its ``handshake``.
        """

        self._kept_alive = kept_alive
        self._local_address = local_address
        self._local_port = local_port
        self._management = management
        self._remote_port = remote_port
        self._req = req
        self._res = res
        self._route: str | None = None

        # The state of the transaction, as the keys of Mojo's hash
        self._aborted = False
        self._completed = False
        self._connection: str | None = None

        # Not in Mojolicious: the context of contextvars of the transaction
        self._context: contextvars.Context | None = None
        self._entered = False
        self._inactivity_timeout: float | None = None

    if not TYPE_CHECKING:
        # Not in Mojolicious: the transaction of a blocking request used as a decorator, as @ua.get(url) over a
        # callback; out of the sight of type checkers, which would take a transaction for a callable
        def __call__(self, *args: Any, **kwargs: Any) -> Any:
            raise TypeError(
                f"'{type(self).__name__}' object is not callable: a request without a callback is blocking and returns"
                ' its transaction, a non-blocking one takes its callback as the last argument or cb=..., or is a promise'
                ' of get_p(...)'
            )

    # Not in Mojolicious: the inactivity timeout of one transaction, where Mojolicious changes the one of its connection,
    # which on HTTP/2 has other transactions
    @property
    def inactivity_timeout(self) -> float | None:
        """::

            timeout = tx.inactivity_timeout
            tx.inactivity_timeout = 300

        Maximum amount of time in seconds the transaction can be inactive,
        ``0`` for none, or ``None`` for the one of the server, which the
        server of its connection applies: to the connection on HTTP/1.1, and
        to its stream on HTTP/2, whose other streams keep theirs. A
        transaction that no server takes care of, with the event
        ``inactivity_timeout``, changes the timeout of its connection. Note
        that this attribute is **EXPERIMENTAL** and may change without
        warning!
        """
        return self._inactivity_timeout

    @inactivity_timeout.setter
    def inactivity_timeout(self, value: float | None) -> None:
        self._inactivity_timeout = value
        if self.has_subscribers('inactivity_timeout'):
            self.emit('inactivity_timeout')
        elif (
            value is not None and (id := self.connection) is not None and (stream := Pyjo.IOLoop.stream(id)) is not None
        ):
            stream.timeout = value

    @property
    def kept_alive(self) -> bool | None:
        """::

            boolean = tx.kept_alive
            tx.kept_alive = boolean

        Connection has been kept alive.
        """
        return self._kept_alive

    @kept_alive.setter
    def kept_alive(self, value: bool | None) -> None:
        self._kept_alive = value

    @property
    def local_address(self) -> str | None:
        """::

            address = tx.local_address
            tx.local_address = '127.0.0.1'

        Local interface address.
        """
        return self._local_address

    @local_address.setter
    def local_address(self, value: str | None) -> None:
        self._local_address = value

    @property
    def local_port(self) -> int | None:
        """::

            port = tx.local_port
            tx.local_port = 8080

        Local interface port.
        """
        return self._local_port

    @local_port.setter
    def local_port(self, value: int | None) -> None:
        self._local_port = value

    # Not in Mojolicious: the management port of Pyjo.Server.Daemon, for the routes of the services of the operation
    @property
    def management(self) -> bool | None:
        """::

            management = tx.management
            tx.management = True

        ``True`` for a request that came through a listen socket of management
        of :attr:`Pyjo.Server.Daemon.Pyjo_Server_Daemon.listen`, ``False``
        through another one of a server that has such a socket, and ``None``
        for a server without them, which the condition ``management`` of
        :mod:`Pyjoyment.Routes` takes.
        """
        return self._management

    @management.setter
    def management(self, value: bool | None) -> None:
        self._management = value

    @property
    def remote_port(self) -> int | None:
        """::

            port = tx.remote_port
            tx.remote_port = 8081

        Remote interface port.
        """
        return self._remote_port

    @remote_port.setter
    def remote_port(self, value: int | None) -> None:
        self._remote_port = value

    @property
    def req(self) -> Pyjo.Message.Request.object:
        """::

            req = tx.req
            tx.req = Pyjo.Message.Request.new()

        HTTP request, defaults to a :mod:`Pyjo.Message.Request` object. ::

            # Access request information
            method = tx.req.method
            url = tx.req.url.to_abs()
            info = tx.req.url.to_abs().userinfo
            host = tx.req.url.to_abs().host
            agent = tx.req.headers.user_agent
            custom = tx.req.headers.header('Custom-Header')
            data = tx.req.body
            string = tx.req.text
            params = tx.req.params.to_dict()
            all = tx.req.uploads()
            value = tx.req.json()
            foo = tx.req.json('/23/foo')
            dom = tx.req.dom()
            bar = tx.req.dom('div.bar').first().text
        """
        if self._req is None:
            self._req = Pyjo.Message.Request.new()
        return self._req

    @req.setter
    def req(self, value: Pyjo.Message.Request.object) -> None:
        self._req = value

    @property
    def res(self) -> Pyjo.Message.Response.object:
        """::

            res = tx.res
            tx.res = Pyjo.Message.Response.new()

        HTTP response, defaults to a :mod:`Pyjo.Message.Response` object. ::

            # Access response information
            code = tx.res.code
            message = tx.res.message
            server = tx.res.headers.server
            custom = tx.res.headers.header('Custom-Header')
            data = tx.res.body
            string = tx.res.text
            value = tx.res.json()
            foo = tx.res.json('/23/foo')
            dom = tx.res.dom()
            bar = tx.res.dom('div.bar').first().text
        """
        if self._res is None:
            self._res = Pyjo.Message.Response.new()
        return self._res

    @res.setter
    def res(self, value: Pyjo.Message.Response.object) -> None:
        self._res = value

    # Not in Mojolicious: the end of one transaction, where Mojolicious closes its connection, which on HTTP/2 has other
    # transactions
    def abort(self) -> Self:
        """::

            tx = tx.abort()

        End the transaction before its response has ended, as when its time
        is over: the server of its connection closes the connection, after
        what has been written to it, on HTTP/1.1, and resets its stream with
        ``CANCEL`` on HTTP/2, whose other streams go on. A server without
        connections of its own, as :mod:`Pyjo.Server.WSGI`,
        :mod:`Pyjo.Server.ASGI`, :mod:`Pyjo.Server.CGI` and
        :mod:`Pyjo.Server.Lambda`, ends the response with an exception, for
        which the server that runs it does not end the response as a whole
        one. A transaction that no server takes care of, with the event
        ``abort``, closes its connection. Note that this method is
        **EXPERIMENTAL** and may change without warning!
        """
        if self.is_finished:
            return self
        self._aborted = True
        if self.has_subscribers('abort'):
            return self.emit('abort')
        if (id := self.connection) is not None and (stream := Pyjo.IOLoop.stream(id)) is not None:
            stream.close_gracefully()
        return self

    def client_read(self, chunk: bytes) -> Anything:
        """::

            tx.client_read(data)

        Read data client-side, used to implement user agents such as
        :mod:`Pyjo.UserAgent`. Meant to be overloaded in a subclass.
        """
        raise NotImplementedError('Method "client_read" not implemented by subclass')

    def client_write(self) -> bytes:
        """::

            data = tx.client_write()

        Write data client-side, used to implement user agents such as
        :mod:`Pyjo.UserAgent`. Meant to be overloaded in a subclass.
        """
        raise NotImplementedError('Method "client_write" not implemented by subclass')

    def closed(self) -> Self:
        """::

            tx = tx.closed()

        Same as :meth:`completed`, but also indicates that all transaction data
        has been sent.
        """
        self.times.setdefault('finish', steady_time())
        return self._in_context(self.completed().emit, 'finish') if self.has_subscribers('finish') else self.completed()

    def completed(self) -> Self:
        """::

            tx = tx.completed()

        Low-level method to finalize transaction.
        """
        self._completed = True
        return self

    @property
    def connection(self) -> str | None:
        """::

            id = tx.connection
            tx.connection = id

        Connection identifier, setting it emits the ``connection`` event.
        """
        return self._connection

    @connection.setter
    def connection(self, value: str | None) -> None:
        self._connection = value
        self.emit('connection', value)

    @property
    def error(self) -> Pyjo.Message.Error | None:
        """::

            err = tx.error

        Get request or response error and return ``None`` if there is no
        error. ::

            # Longer version
            err = tx.req.error or tx.res.error

            # Check for 4xx/5xx response and connection errors
            if err := tx.error:
                if 'code' in err:
                    raise Exception(f'{err["code"]} response: {err["message"]}')
                raise Exception(f'Connection error: {err["message"]}')
        """
        return self.req.error or self.res.error

    # Not in Mojolicious: the end of a transaction by abort, for a server without a connection to close
    @property
    def is_aborted(self) -> bool:
        """::

            boolean = tx.is_aborted

        Check if transaction has been ended with :meth:`abort`. Note that this
        attribute is **EXPERIMENTAL** and may change without warning!
        """
        return self._aborted

    @property
    def is_finished(self) -> bool:
        """::

            boolean = tx.is_finished

        Check if transaction is finished.
        """
        return self._completed

    @property
    def is_websocket(self) -> bool:
        """::

            boolean = tx.is_websocket

        False, this is not a :mod:`Pyjo.Transaction.WebSocket` object.
        """
        return False

    # Not in Mojolicious: a success or an exception in a chain, as raise_for_status of httpx, where Perl has the suffix
    # "die $res->message if $res->is_error". It is here and not in the response, which does not know its request.
    def raise_for_status(self) -> Pyjo.Message.Response.object:
        """::

            res = tx.raise_for_status()

        Returns the :mod:`Pyjo.Message.Response` object from :attr:`res` like
        :attr:`result`, or raises an :class:`Error` if a connection error has
        occurred, and also if the status of the response is not ``2xx``, as of
        a ``4xx`` and ``5xx`` response, or of a redirect that has not been
        followed. The message names the request, with its URL without
        :attr:`~Pyjo.URL.Pyjo_URL.userinfo`. An established WebSocket is a
        success. Note that this method is **EXPERIMENTAL** and may change
        without warning! ::

            # One value of a response, or an exception
            token = ua.post('https://example.com/token', json=login).raise_for_status().json('/token')

            # "GET https://example.com/missing: 404 Not Found"
            ua.get('https://example.com/missing').raise_for_status()
        """
        res = self.res
        err = self.error
        if err and not err.get('code'):
            reason = err['message']
        elif self.is_websocket or res.is_success:
            return res
        elif res.code:
            # A response of HTTP/2 has no message
            reason = f'{res.code} {res.message or res.default_message()}'.strip()
        else:
            reason = 'No response'
        raise Error.new(f'{self.req.method} {self.req.url}: {reason}', self)

    @property
    def remote_address(self) -> str | None:
        """::

            address = tx.remote_address
            tx.remote_address = '127.0.0.1'

        Same as :attr:`original_remote_address` unless :attr:`req` has been
        performed via a
        :attr:`Pyjo.Message.Request.Pyjo_Message_Request.reverse_proxy`. If so
        then the last value of ``X-Forwarded-For`` header is returned.
        Additionally if
        :attr:`Pyjo.Message.Request.Pyjo_Message_Request.trusted_proxies` are
        also provided then the original address must be trusted and any
        ``X-Forwarded-For`` entries that are trusted are ignored, returning
        the last untrusted address or the first address if all are trusted.
        """
        if not self.req.reverse_proxy:
            return self.original_remote_address

        # Reverse proxy (only try to match whitespace from where it starts, or it takes quadratic time)
        forwarded = split(r'(?:(?<!\s)\s+)?+,\s*', self.req.headers.header('X-Forwarded-For') or '')
        addrs: list[str | None] = [a for a in forwarded if a is not None]
        trusted = self.req.trusted_proxies
        if not len(trusted):
            return addrs[-1] if addrs else self.original_remote_address

        addrs.append(self.original_remote_address)
        for addr in reversed(addrs):
            if not any(network_contains(t, addr or '') for t in trusted):
                return addr
        return addrs[0]

    @remote_address.setter
    def remote_address(self, value: str | None) -> None:
        self.original_remote_address = value

    @property
    def result(self) -> Pyjo.Message.Response.object:
        """::

            res = tx.result

        Returns the :mod:`Pyjo.Message.Response` object from :attr:`res` or
        raises an exception if a connection error has occurred. ::

            # Fine grained response handling (raises on connection errors)
            res = tx.result
            if res.is_success:
                print(res.body)
            elif res.is_error:
                print(res.message)
            elif res.code == 301:
                print(res.headers.location)
            else:
                print('Whatever...')
        """
        err = self.error
        if not err or err.get('code'):
            return self.res
        raise Pyjo.Exception.new(err['message'])

    # Not in Mojolicious: the route of the transaction, which the metrics take
    @property
    def route(self) -> str | None:
        """::

            route = tx.route
            tx.route = '/users/:id'

        The pattern of the route that a framework has dispatched the
        transaction to, as :mod:`Pyjoyment.Routes` sets it, the whole pattern of
        the first router that matches, which the metrics of a server take for
        the attribute ``http.route`` of OpenTelemetry, as the path of a request
        with the values of its placeholders would make a series for each
        value. The one of a WebSocket is the one of its handshake.
        """
        return self._route

    @route.setter
    def route(self, value: str | None) -> None:
        self._route = value

    # Not in Mojolicious: what the transaction calls for its application runs in a context of contextvars of its own, so
    # that the events of a request have what the request has set, and not another one of the same connection. The context
    # is the one of the first call, unless a server or a user agent has given it, and a call inside of another one gets a
    # copy, as a context cannot be entered twice
    def _in_context[**P, R](self, cb: Callable[P, R], *args: P.args, **kwargs: P.kwargs) -> R:
        if (context := self._context) is None:
            context = self._context = contextvars.copy_context()
        if self._entered:
            return context.copy().run(cb, *args, **kwargs)
        self._entered = True
        try:
            return context.run(cb, *args, **kwargs)
        finally:
            self._entered = False

    def server_read(self, chunk: bytes) -> Anything:
        """::

            tx.server_read(data)

        Read data server-side, used to implement web servers such as
        :mod:`Pyjo.Server.Daemon`. Meant to be overloaded in a subclass.
        """
        raise NotImplementedError('Method "server_read" not implemented by subclass')

    def server_write(self) -> bytes:
        """::

            data = tx.server_write()

        Write data server-side, used to implement web servers such as
        :mod:`Pyjo.Server.Daemon`. Meant to be overloaded in a subclass.
        """
        raise NotImplementedError('Method "server_write" not implemented by subclass')


new = Pyjo_Transaction.new
object = Pyjo_Transaction
Transaction = Pyjo_Transaction
