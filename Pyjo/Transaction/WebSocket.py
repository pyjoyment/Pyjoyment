r"""
Pyjo.Transaction.WebSocket - WebSocket transaction
==================================================
::

    from Pyjo.Transaction.WebSocket import WebSocket

    # Send and receive WebSocket messages
    ws = WebSocket()
    ws.send('Hello World!')
    ws.on('message', lambda ws, msg: print(f'Message: {msg}'))
    ws.on('finish', lambda ws, code, reason: print(f'WebSocket closed with status {code}.'))

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Transaction.WebSocket

    # Send and receive WebSocket messages
    ws = Pyjo.Transaction.WebSocket.new()
    ws.send('Hello World!')
    ws.on('message', lambda ws, msg: print(f'Message: {msg}'))
    ws.on('finish', lambda ws, code, reason: print(f'WebSocket closed with status {code}.'))

:mod:`Pyjo.Transaction.WebSocket` is a container for WebSocket transactions,
based on `RFC 6455 <https://tools.ietf.org/html/rfc6455>`_ and
`RFC 7692 <https://tools.ietf.org/html/rfc7692>`_.

Events
------

:mod:`Pyjo.Transaction.WebSocket` inherits all events from
:mod:`Pyjo.Transaction` and can emit the following new ones.

binary
~~~~~~
::

    ws.on('binary', lambda ws, data: ...)

Emitted when a complete WebSocket binary message has been received. ::

    ws.on('binary', lambda ws, data: print(f'Binary: {data}'))

continue
~~~~~~~~
::

    ws.on('continue', lambda ws: ...)

Emitted when all messages have been received with
:meth:`~Pyjo_Transaction_WebSocket.receive_p`, and more data can be read from
the connection. Note that this event is **EXPERIMENTAL** and might change
without warning!

drain
~~~~~
::

    ws.on('drain', lambda ws: ...)

Emitted once all data has been sent. ::

    ws.on('drain', lambda ws: ws.send(str(time.time())))

finish
~~~~~~
::

    ws.on('finish', lambda ws, code, reason: ...)

Emitted when the WebSocket connection has been closed.

frame
~~~~~
::

    ws.on('frame', lambda ws, frame: ...)

Emitted when a WebSocket frame has been received. ::

    @ws.on('frame')
    def frame(ws, frame):
        print(f'FIN: {frame[0]}')
        print(f'RSV1: {frame[1]}')
        print(f'RSV2: {frame[2]}')
        print(f'RSV3: {frame[3]}')
        print(f'Opcode: {frame[4]}')
        print(f'Payload: {frame[5]}')

json
~~~~
::

    ws.on('json', lambda ws, json: ...)

Emitted when a complete WebSocket message has been received, all text and
binary messages will be automatically JSON decoded. Note that this event only
gets emitted when it has at least one subscriber. ::

    ws.on('json', lambda ws, data: print(f'Message: {data["msg"]}'))

message
~~~~~~~
::

    ws.on('message', lambda ws, msg: ...)

Emitted when a complete WebSocket message has been received, text messages
will be automatically decoded. Note that this event only gets emitted when it
has at least one subscriber. ::

    ws.on('message', lambda ws, msg: print(f'Message: {msg}'))

resume
~~~~~~
::

    tx.on('resume', lambda tx: ...)

Emitted when transaction is resumed.

text
~~~~
::

    ws.on('text', lambda ws, data: ...)

Emitted when a complete WebSocket text message has been received. ::

    ws.on('text', lambda ws, data: print(f'Text: {data}'))

See also
--------

:mod:`Pyjoyment`, https://mojolicious.org.

Ported from `Mojo::Transaction::WebSocket <https://github.com/mojolicious/mojo/blob/v9.57/lib/Mojo/Transaction/WebSocket.pm>`_
of Mojolicious 9.57.
"""

import Pyjo.IOLoop
import Pyjo.Iterator
import Pyjo.Message.Request
import Pyjo.Message.Response
import Pyjo.Promise
import Pyjo.Transaction
import Pyjo.Transaction.HTTP
import Pyjo.WebSocket

from Pyjo.JSON import decode_json, encode_json, j
from Pyjo.Util import _append, _bind_context, decode, encode, steady_time, trim  # pyright: ignore[reportPrivateUsage]
from Pyjo.WebSocket import WS_BINARY, WS_CLOSE, WS_PING, WS_PONG, WS_TEXT, Frame

import builtins
import os
import struct
import weakref
import zlib

from collections.abc import AsyncGenerator, AsyncIterator, Callable, Iterable, Mapping, Sequence
from typing import Any, Self, cast


type Anything = builtins.object

# Maximum number of pong frames waiting to be written
_MAX_PONGS = 100

_MESSAGE_EVENTS = ('binary', 'json', 'message', 'text')

# Not in Mojolicious: the end of the messages for iterate, as None is a message too, the null of JSON
_END: Any = builtins.object()


class Pyjo_Transaction_WebSocket(Pyjo.Transaction.object):
    """
    :mod:`Pyjo.Transaction.WebSocket` inherits all methods from
    :mod:`Pyjo.Transaction` and implements the following new ones.
    """

    def __init__(
        self,
        *,
        compressed: bool | None = None,
        established: bool | None = None,
        handshake: Pyjo.Transaction.HTTP.object | None = None,
        masked: bool | None = None,
        max_websocket_size: int | None = None,
        **kwargs: Any,
    ) -> None:
        """::

            ws = Pyjo.Transaction.WebSocket.new()
            ws = Pyjo.Transaction.WebSocket.new(compressed=True)

        Construct a new :mod:`Pyjo.Transaction.WebSocket` object.
        """
        super().__init__(**kwargs)

        self.compressed = compressed
        """::

            boolean = ws.compressed
            ws.compressed = boolean

        Compress messages with ``permessage-deflate`` extension.
        """

        self.established = established
        """::

            boolean = ws.established
            ws.established = boolean

        WebSocket connection established.
        """

        self.handshake = handshake if handshake is not None else Pyjo.Transaction.HTTP.new()
        """::

            handshake = ws.handshake
            ws.handshake = Pyjo.Transaction.HTTP.new()

        The original handshake transaction, usually a
        :mod:`Pyjo.Transaction.HTTP` object.
        """

        self.masked = masked
        """::

            boolean = ws.masked
            ws.masked = boolean

        Mask outgoing frames with XOR cipher and a random 32-bit key.
        """

        self._max_websocket_size: int | None = max_websocket_size

        # The state of the transaction, as the keys of Mojo's hash
        self._close: list[Any] | None = None
        self._closing = False
        # Not in Mojolicious: whether the other side has sent its close frame, and the bytes of a frame to discard, see
        # _discard
        self._close_received = False
        self._discarding = 0
        self._heartbeat: _Heartbeat | None = None
        self._inflate: Any = None
        self._inflated = 0
        self._json = False
        self._message: bytearray | None = None
        self._op: int | None = None
        self._pending = False
        self._pmc = False
        self._pong: bytes | None = None
        self._pongs = 0
        self._promises = False
        self._queued: tuple[int, bytes, Any] | None = None
        self._read = bytearray()
        self._receivers: list[tuple[Pyjo.Promise.object, Any]] = []
        self._senders: set[Pyjo.Promise.object] = set()
        self._write: bytes | bytearray | None = None

    @property
    def max_websocket_size(self) -> int:
        """::

            size = ws.max_websocket_size
            ws.max_websocket_size = 1024

        Maximum WebSocket message size in bytes, defaults to the value of the
        ``PYJO_MAX_WEBSOCKET_SIZE`` environment variable or ``262144``
        (256KiB).
        """
        if self._max_websocket_size is None:
            self._max_websocket_size = int(os.environ.get('PYJO_MAX_WEBSOCKET_SIZE') or 262144)
        return self._max_websocket_size

    @max_websocket_size.setter
    def max_websocket_size(self, value: int) -> None:
        self._max_websocket_size = value

    # Not in Mojolicious: Perl has no asynchronous iterators
    def __aiter__(self) -> AsyncIterator[Any]:
        """::

            async for msg in ws:
                ...

        Same as :meth:`iterate`.
        """
        return aiter(self.iterate())

    def accept(self, *, compression: bool = False, json: bool = False, protocols: Iterable[str] = ()) -> Self:
        """::

            ws = ws.accept()
            ws = ws.accept(compression=True)
            ws = ws.accept(json=True)
            ws = ws.accept(protocols=['v2.proto', 'v1.proto'])

        Prepare WebSocket handshake response and wait for messages to be
        received with :meth:`receive_p`, usually called with
        :meth:`Pyjoyment.Controller.Pyjoyment_Controller.accept`. Note that this
        method is **EXPERIMENTAL** and might change without warning!

        These options are currently available:

        compression ::

            compression=True

        Negotiate ``permessage-deflate`` extension with
        :meth:`with_compression`.

        json ::

            json=True

        Encode all messages sent with :meth:`send` and :meth:`send_p`, and
        decode all messages received with :meth:`receive_p`, as JSON. The
        connection will be closed with a ``1007`` status if a message is not
        valid JSON. ::

            # Data structures instead of text and binary messages
            ws.accept(json=True).send({'test': [1, 2, 3]})

        protocols ::

            protocols=['v2.proto', 'v1.proto']

        Negotiate subprotocol with :meth:`with_protocols`, the result is
        available as :attr:`protocol`.
        """
        if compression:
            self.with_compression()
        if protocols:
            self.with_protocols(*protocols)

        # Messages can arrive before the first one is requested
        self._json, self._promises = json, True

        return self

    def build_message(self, frame: str | Mapping[str, Any]) -> Frame:
        """::

            frame = ws.build_message({'binary': data})
            frame = ws.build_message({'text': data})
            frame = ws.build_message({'json': {'test': [1, 2, 3]}})
            frame = ws.build_message(chars)

        Build WebSocket message.
        """
        # Text
        message = {'text': encode('UTF-8', frame)} if isinstance(frame, str) else dict(frame)

        # JSON
        if 'json' in message:
            message['text'] = encode_json(message['json'])

        # Raw text or binary
        op, payload = (WS_TEXT, message['text']) if 'text' in message else (WS_BINARY, message['binary'])

        # "permessage-deflate" extension
        if not self.compressed:
            return (1, 0, 0, 0, op, payload)
        # A new context for each message, as deflateReset gives
        deflate = zlib.compressobj(zlib.Z_DEFAULT_COMPRESSION, zlib.DEFLATED, -15, 8)
        out = deflate.compress(payload) + deflate.flush(zlib.Z_SYNC_FLUSH)

        return (1, 1, 0, 0, op, out[:-4])

    def client_read(self, chunk: bytes) -> None:
        """::

            ws.client_read(data)

        Read data client-side, used to implement user agents such as
        :mod:`Pyjo.UserAgent`.
        """
        self.server_read(chunk)

    def client_write(self) -> bytes:
        """::

            data = ws.client_write()

        Write data client-side, used to implement user agents such as
        :mod:`Pyjo.UserAgent`.
        """
        return self.server_write()

    # Not in Mojolicious: the context of the handshake, so that the events of the WebSocket have what its action has set
    def _in_context[**P, R](self, cb: Callable[P, R], *args: P.args, **kwargs: P.kwargs) -> R:
        return self.handshake._in_context(cb, *args, **kwargs)

    def closed(self) -> Self:
        """::

            ws = ws.closed()

        Same as :meth:`Pyjo.Transaction.Pyjo_Transaction.completed`, but also
        indicates that all transaction data has been sent.
        """
        # Not in Mojolicious: the end of the times of the WebSocket, which has times of its own next to the handshake's
        self.times.setdefault('finish', steady_time())
        self.completed()
        args = list(self._close) if self._close else [1006]
        self._in_context(self.emit, 'finish', *(args if len(args) > 1 else [*args, None]))
        receivers, self._receivers = self._receivers, []
        for promise, end in receivers:
            promise.resolve(end)
        senders, self._senders = self._senders, set[Pyjo.Promise.object]()
        for promise in senders:
            promise.reject('Connection closed')
        return self

    @property
    def connection(self) -> str | None:
        """::

            id = ws.connection

        Connection identifier.
        """
        return self.handshake.connection

    # Not in Mojolicious: setting it sets the handshake's, which Mojo's getter ignores
    @connection.setter
    def connection(self, value: str | None) -> None:
        self.handshake.connection = value

    def finish(self, code: int | None = None, reason: str | None = None) -> Self:
        """::

            ws = ws.finish()
            ws = ws.finish(1000)
            ws = ws.finish(1003, 'Cannot accept data!')

        Close WebSocket connection gracefully.
        """
        close = self._close = [code, reason] if reason is not None else [code] if code is not None else []
        payload = struct.pack('>H', close[0]) if close and close[0] else b''
        if reason is not None:
            payload += encode('UTF-8', reason)
        if not close:
            close.append(1005)
        elif close[0] is None:
            close[0] = 1005
        self._send_frame((1, 0, 0, 0, WS_CLOSE, payload))._closing = True

        # Messages that have not been received yet are ignored
        if self._queued is not None:
            self._queued = None
            self.emit('continue')

        return self

    @property
    def has_message(self) -> bool:
        """::

            boolean = ws.has_message

        Check if there is a message waiting to be received with
        :meth:`receive_p`. Note that this attribute is **EXPERIMENTAL** and might
        change without warning!
        """
        return self._queued is not None

    # Not in Mojolicious: the pings that ASGI servers and other WebSocket servers send, so that an application does not
    # repeat a recurring timer and its end for every WebSocket
    def heartbeat(self, interval: float | None = 20, timeout: float | None = 20) -> Self:
        """::

            ws = ws.heartbeat()
            ws = ws.heartbeat(60, 10)
            ws = ws.heartbeat(None)

        Send a ``Ping`` frame every ``interval`` seconds while the WebSocket
        connection is established, so that the inactivity timeout of the
        connection does not close a WebSocket without messages, and close the
        connection, with the status ``1006`` of the event ``finish``, when the
        peer sends no frame, as the ``Pong`` that answers it, within
        ``timeout`` seconds. The timers are of :data:`Pyjo.IOLoop.singleton`,
        whose connection :attr:`connection` is. An ``interval`` of ``None``
        or ``0`` stops the pings, and a ``timeout`` of ``None`` or ``0`` waits
        for no frame. ::

            # Keep the WebSocket of a route alive
            @websocket('/echo')
            def echo(c):
                c.tx.heartbeat()
                c.on('message', lambda c, msg: c.send(f'echo: {msg}'))
        """
        if (heartbeat := self._heartbeat) is not None:
            self._heartbeat = None
            heartbeat.stop()
        if interval:
            self._heartbeat = _Heartbeat(self, interval, timeout)
        return self

    @property
    def is_websocket(self) -> bool:
        """::

            boolean = ws.is_websocket

        True, this is a :mod:`Pyjo.Transaction.WebSocket` object.
        """
        return True

    # Not in Mojolicious: Perl has no asynchronous iterators
    def iterate(self) -> Pyjo.Iterator.object[Any]:
        """::

            async for msg in ws.iterate():
                ...

        The messages as a :mod:`Pyjo.Iterator`, until the connection has been
        closed, which :meth:`receive_p` receives. A ``None`` is a message too,
        the ``null`` of JSON, with the option ``json`` of :meth:`accept`. ::

            # Echo messages until the connection is closed
            async for msg in ws:
                await ws.send_p(f'echo: {msg}')

            # The same in a chain
            async for msg in ws.iterate().map(lambda msg: f'echo: {msg}'):
                await ws.send_p(msg)
        """
        return Pyjo.Iterator.object(self._iterate())

    async def _iterate(self) -> AsyncGenerator[Any]:
        while (msg := await self._receive(_END)) is not _END:
            yield msg

    @property
    def kept_alive(self) -> bool | None:
        """::

            boolean = ws.kept_alive

        Connection has been kept alive.
        """
        return self.handshake.kept_alive

    # Not in Mojolicious: setting it sets the handshake's, which Mojo's getter ignores
    @kept_alive.setter
    def kept_alive(self, value: bool | None) -> None:
        self.handshake.kept_alive = value

    @property
    def local_address(self) -> str | None:
        """::

            address = ws.local_address

        Local interface address.
        """
        return self.handshake.local_address

    # Not in Mojolicious: setting it sets the handshake's, which Mojo's getter ignores
    @local_address.setter
    def local_address(self, value: str | None) -> None:
        self.handshake.local_address = value

    @property
    def local_port(self) -> int | None:
        """::

            port = ws.local_port

        Local interface port.
        """
        return self.handshake.local_port

    # Not in Mojolicious: setting it sets the handshake's, which Mojo's getter ignores
    @local_port.setter
    def local_port(self, value: int | None) -> None:
        self.handshake.local_port = value

    def on(self, name: Any, cb: Any = None) -> Any:
        """::

            cb = ws.on('message', lambda ws, msg: ...)

        Subscribe to event. A message waiting to be received with
        :meth:`receive_p` will be passed on to new subscribers for the events
        ``binary``, ``json``, ``message`` and ``text``.
        """
        # A decorator, which calls this method again
        value = super().on(name, cb)
        if not isinstance(name, str) or cb is None:
            return value

        # A message that has not been received yet is for the new subscriber
        if self._queued is not None and self._has_message_events():
            self.emit('continue')

        return value

    def parse_message(self, frame: Sequence[Any]) -> Anything:
        """::

            ws.parse_message((fin, rsv1, rsv2, rsv3, op, payload))

        Parse WebSocket message.
        """
        self.emit('frame', frame)

        # Control frames are limited to 125 bytes and cannot be fragmented
        op, payload = frame[4], bytes(frame[5])
        if op >= WS_CLOSE and (not frame[0] or len(payload) > 125):
            return self.finish(1002)

        # Ping/Pong (only the most recent ping needs a response if the other side can't keep up)
        if op == WS_PING:
            if self._pongs >= _MAX_PONGS:
                self._pong = payload
                return None
            self._pongs += 1
            return self._send_frame((1, 0, 0, 0, WS_PONG, payload))
        if op == WS_PONG:
            return None

        # Close
        if op == WS_CLOSE:
            self._close_received = True
            if not len(payload) >= 2:
                return self.finish()
            return self.finish(struct.unpack('>H', payload[:2])[0], decode('UTF-8', payload[2:]))

        # Append chunk and check message size
        if self._op is None:
            self._op, self._pmc = op, bool(self.compressed and frame[1])
        if self._message is None:
            self._message = bytearray()
        self._message += payload
        max = self.max_websocket_size
        if len(self._message) > max:
            return self.finish(1009)

        # No FIN bit (Continuation)
        if not frame[0]:
            return None

        # "permessage-deflate" extension (handshake and RSV1)
        msg, self._message = bytes(self._message), None
        if self.compressed and self._pmc:
            if self._inflate is None:
                self._inflate = zlib.decompressobj(-15)
            out = self._inflate.decompress(msg + b'\x00\x00\xff\xff', max)
            if len(self._inflate.unconsumed_tail):
                return self.finish(1009)
            msg = out
            self._inflated += len(msg)

        op, self._op = cast(int, self._op), None
        if self._promises and not self._has_message_events():
            self._queue(op, msg)
        else:
            self._emit_message(op, msg)
        return None

    @property
    def protocol(self) -> str | None:
        """::

            proto = ws.protocol

        Return negotiated subprotocol or ``None``.
        """
        return self.res.headers.sec_websocket_protocol

    def receive_p(self) -> Pyjo.Promise.object:
        """::

            promise = ws.receive_p()

        Receive the next WebSocket message, returns a :mod:`Pyjo.Promise`
        object that resolves with the message, or ``None`` if the connection
        has been closed. Text messages will be automatically decoded. Note that
        this method is **EXPERIMENTAL** and might change without warning! ::

            # Receive messages until the connection is closed
            while (msg := await ws.receive_p()) is not None:
                print(f'Message: {msg}')

        Once this method or :meth:`send_p` has been used, a message that has
        not been received yet will stop more data from being read from the
        connection. This does not apply if there are subscribers for the events
        ``binary``, ``json``, ``message`` or ``text``.
        """
        return self._receive(None)

    # Not in Mojolicious: with the value that the promise has once the connection has been closed, for iterate
    def _receive(self, end: Any) -> Pyjo.Promise.object:
        self._promises = True
        promise = Pyjo.Promise.new()

        # Continue reading once there are no more messages in the buffer
        if self._queued is not None:
            (_, _, msg), self._queued = self._queued, None
            promise.resolve(msg)
            self._in_context(self._parse_frames)
            if self._queued is None:
                self.emit('continue')

        elif self.is_finished:
            promise.resolve(end)
        else:
            self._receivers.append((promise, end))

        return promise

    @property
    def remote_address(self) -> str | None:
        """::

            address = ws.remote_address

        Remote interface address.
        """
        return self.handshake.remote_address

    # Not in Mojolicious: setting it sets the handshake's, which Mojo's getter ignores
    @remote_address.setter
    def remote_address(self, value: str | None) -> None:
        self.handshake.remote_address = value

    @property
    def remote_port(self) -> int | None:
        """::

            port = ws.remote_port

        Remote interface port.
        """
        return self.handshake.remote_port

    # Not in Mojolicious: setting it sets the handshake's, which Mojo's getter ignores
    @remote_port.setter
    def remote_port(self, value: int | None) -> None:
        self.handshake.remote_port = value

    @property
    def req(self) -> Pyjo.Message.Request.object:
        """::

            req = ws.req

        Handshake request, usually a :mod:`Pyjo.Message.Request` object.
        """
        return self.handshake.req

    # Not in Mojolicious: setting it sets the handshake's, which Mojo's getter ignores
    @req.setter
    def req(self, value: Pyjo.Message.Request.object) -> None:
        self.handshake.req = value

    @property
    def res(self) -> Pyjo.Message.Response.object:
        """::

            res = ws.res

        Handshake response, usually a :mod:`Pyjo.Message.Response` object.
        """
        return self.handshake.res

    # Not in Mojolicious: setting it sets the handshake's, which Mojo's getter ignores
    @res.setter
    def res(self, value: Pyjo.Message.Response.object) -> None:
        self.handshake.res = value

    def resume(self) -> Self:
        """::

            ws = ws.resume()

        Resume :attr:`handshake` transaction.
        """
        self.handshake.resume()
        return self

    # Not in Mojolicious: the route of the transaction, which the metrics take
    @property
    def route(self) -> str | None:
        """::

            route = ws.route

        The pattern of the route that a framework has dispatched the handshake
        to, as ``/users/:id``.
        """
        return self.handshake.route

    @route.setter
    def route(self, value: str | None) -> None:
        self.handshake.route = value

    def send(self, msg: Any, cb: Callable[..., Anything] | None = None) -> Self:
        """::

            ws = ws.send({'binary': data})
            ws = ws.send({'text': data})
            ws = ws.send({'json': {'test': [1, 2, 3]}})
            ws = ws.send((fin, rsv1, rsv2, rsv3, op, payload))
            ws = ws.send(chars)
            ws = ws.send(chars, lambda ws: ...)

        Send message or frame non-blocking via WebSocket, the optional drain
        callback will be executed once all data has been written. ::

            # Send "Ping" frame
            from Pyjo.WebSocket import WS_PING
            ws.send((1, 0, 0, 0, WS_PING, b'Hello World!'))
        """
        if cb is not None:
            self.once('drain', _bind_context(cb))
        if self._json:
            return self._send_frame(self.build_message({'json': msg}))
        return self._send_frame(self.build_message(cast(Any, msg)) if isinstance(msg, str | Mapping) else msg)

    def send_p(self, msg: Any) -> Pyjo.Promise.object:
        """::

            promise = ws.send_p({'json': {'test': [1, 2, 3]}})
            promise = ws.send_p(chars)

        Same as :meth:`send`, but returns a :mod:`Pyjo.Promise` object instead
        of accepting a callback. The promise will be rejected if the connection
        is closed before all data has been written. Note that this method is
        **EXPERIMENTAL** and might change without warning! ::

            ws.send_p('Hello World!').then(lambda *args: ws.finish()).catch(lambda e: print(f'WebSocket error: {e}'))
        """
        self._promises = True
        promise = Pyjo.Promise.new()
        if self.is_finished:
            return promise.reject('Connection closed')

        # The drain callback is never called if the connection gets closed first
        def drain(ws: Self) -> None:
            ws._senders.discard(promise)
            promise.resolve()

        self.send(msg, drain)
        self._senders.add(promise)

        return promise

    def server_read(self, chunk: bytes) -> None:
        """::

            ws.server_read(data)

        Read data server-side, used to implement web servers such as
        :mod:`Pyjo.Server.Daemon`.
        """
        self._in_context(self._server_read, chunk)

    def _server_read(self, chunk: bytes) -> None:
        self._read += chunk
        self._inflated = 0
        self._parse_frames()

    # Not in Mojolicious: the frames after our close frame, discarded without their payload in memory, until the close frame
    # of the other side, which ends the closing handshake, so that a server closes the connection only then
    def _discard(self, chunk: bytes = b'') -> bool:
        buffer = self._read
        buffer += chunk
        while not self._close_received:
            size = min(self._discarding, len(buffer))
            del buffer[:size]
            self._discarding -= size
            if self._discarding or len(buffer) < 2:
                return False
            length = buffer[1] & 0b01111111
            extended = {126: 2, 127: 8}.get(length, 0)
            if len(buffer) < 2 + extended:
                return False
            if buffer[0] & 0b00001111 == WS_CLOSE:
                self._close_received = True
            if extended:
                length = int.from_bytes(buffer[2 : 2 + extended])
            self._discarding = 2 + extended + (4 if buffer[1] & 0b10000000 else 0) + length
        buffer.clear()
        return True

    def server_write(self) -> bytes:
        """::

            data = ws.server_write()

        Write data server-side, used to implement web servers such as
        :mod:`Pyjo.Server.Daemon`.
        """
        if self._write is None:
            self._write = b''
        if not len(self._write):
            pong, self._pong = self._pong, None
            self._pongs = 0
            if pong is not None and not self._closing:
                self._write = Pyjo.WebSocket.build_frame(self.masked, 1, 0, 0, 0, WS_PONG, pong)
            if self.has_subscribers('drain'):
                self._in_context(self.emit, 'drain')
        if not len(self._write or b'') and self._closing:
            self.completed()
        write, self._write = bytes(self._write or b''), None
        return write

    def with_compression(self) -> None:
        """::

            ws.with_compression()

        Negotiate ``permessage-deflate`` extension for this WebSocket
        connection.
        """
        # "permessage-deflate" extension
        if 'permessage-deflate' in (self.req.headers.sec_websocket_extensions or ''):
            self.compressed = True
            self.res.headers.sec_websocket_extensions = 'permessage-deflate'

    def with_protocols(self, *protos: str) -> str | None:
        """::

            proto = ws.with_protocols('v2.proto', 'v1.proto')

        Negotiate subprotocol for this WebSocket connection.
        """
        offered = {trim(p) for p in (self.req.headers.sec_websocket_protocol or '').split(',')}
        if (proto := next((p for p in protos if p in offered), None)) is None:
            return None

        self.res.headers.sec_websocket_protocol = proto
        return proto

    def _emit_message(self, op: int, msg: bytes) -> None:
        if self.has_subscribers('json'):
            self.emit('json', j(msg))
        self.emit('text' if op == WS_TEXT else 'binary', msg)
        if self.has_subscribers('message'):
            self.emit('message', decode('UTF-8', msg) if op == WS_TEXT else msg)

    def _has_message_events(self) -> bool:
        return any(self.has_subscribers(name) for name in _MESSAGE_EVENTS)

    def _parse_frames(self) -> None:
        # Subscribers can be added after a message has been queued
        if self._queued is not None and self._has_message_events():
            (op, msg, _), self._queued = self._queued, None
            self._emit_message(op, msg)

        # Limit how long compressed messages can block (server and user agent continue after handling other events)
        max = self.max_websocket_size
        while True:
            self._pending = self._queued is not None or self._inflated > max
            if self._pending or self._closing:
                break
            if not (frame := Pyjo.WebSocket.parse_frame(self._read, max)):
                break
            if isinstance(frame, tuple):
                self.parse_message(frame)
            else:
                self.finish(1009)

        # Ignore everything after we have sent a close frame
        # Unlike Mojolicious: up to the close frame of the other side, where Mojo discards the bytes without their frames
        if self._closing:
            self._message = None
            self._discard()

    def _queue(self, op: int, data: bytes) -> None:
        # JSON
        msg: Any = data
        if self._json:
            try:
                msg = decode_json(data)
            except Exception:
                self.finish(1007, 'Invalid JSON')
                return

        # Text messages have to be valid UTF-8 (RFC 6455 8.1)
        elif op == WS_TEXT and (msg := decode('UTF-8', data)) is None:
            self.finish(1007)
            return

        # No more messages are parsed until this one has been received
        if self._receivers:
            promise, _ = self._receivers.pop(0)
            promise.resolve(msg)
        else:
            self._queued = (op, data, msg)

    def _send_frame(self, frame: Sequence[Any]) -> Self:
        fin, rsv1, rsv2, rsv3, op, payload = frame
        self._write = _append(self._write, Pyjo.WebSocket.build_frame(self.masked, fin, rsv1, rsv2, rsv3, op, payload))
        return self.emit('resume')

    # Not in Mojolicious: what a server and a user agent do once more data can be read from the connection, in one place
    # for HTTP/1.1 and HTTP/2, at once, or when the message that waits has been received
    def _when_received(self, cb: Callable[[], Anything]) -> None:
        if self._queued is None:
            cb()
        else:

            def received(ws: Self) -> None:
                cb()

            self.once('continue', received)


# The pings of a WebSocket, whose timers refer to it weakly, and which end with it
class _Heartbeat:
    def __init__(self, ws: Pyjo_Transaction_WebSocket, interval: float, timeout: float | None) -> None:
        self.loop = Pyjo.IOLoop.object.singleton()
        self.pong: str | None = None
        self.timeout = timeout
        self.ws = weakref.ref(ws)
        ref = weakref.ref(self)

        def ping(loop: Any) -> None:
            if (this := ref()) is not None:
                this.ping()

        def frame(ws: Any, frame: Any) -> None:
            if (this := ref()) is not None:
                this.frame()

        def finish(ws: Any, *args: Any) -> None:
            if (this := ref()) is not None:
                this.stop()

        self.events = [ws.on('frame', frame), ws.on('finish', finish)]
        self.timer = self.loop.recurring(interval, ping)

    # A frame of the peer, which is there
    def frame(self) -> None:
        if (pong := self.pong) is not None:
            self.pong = None
            self.loop.remove(pong)

    # The connection of a peer that has not answered, or the stream of HTTP/2 that the WebSocket has, which a server
    # ends with abort, without the other streams of its connection
    def gone(self) -> None:
        self.pong = None
        if (ws := self.ws()) is None:
            return
        if ws.has_subscribers('abort'):
            ws.abort()
        elif (connection := ws.connection) is not None:
            self.loop.remove(connection)

    def ping(self) -> None:
        if (ws := self.ws()) is None:
            return self.stop()
        if not ws.established or self.pong is not None:
            return
        ws._send_frame((1, 0, 0, 0, WS_PING, b''))  # pyright: ignore[reportPrivateUsage]
        if self.timeout:
            ref = weakref.ref(self)

            def gone(loop: Any) -> None:
                if (this := ref()) is not None:
                    this.gone()

            self.pong = self.loop.timer(self.timeout, gone)

    def stop(self) -> None:
        self.loop.remove(self.timer)
        if (pong := self.pong) is not None:
            self.pong = None
            self.loop.remove(pong)
        if (ws := self.ws()) is not None:
            ws.unsubscribe('frame', self.events[0]).unsubscribe('finish', self.events[1])


new = Pyjo_Transaction_WebSocket.new
object = Pyjo_Transaction_WebSocket
WebSocket = Pyjo_Transaction_WebSocket
