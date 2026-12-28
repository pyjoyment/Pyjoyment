"""
Pyjo.UserAgent.HTTP2 - HTTP/2 connections of the user agent
===========================================================
::

    import Pyjo.UserAgent

    # HTTP/2 over TLS, when the server chooses it with ALPN
    ua = Pyjo.UserAgent.new(alpn=['h2', 'http/1.1'])
    print(ua.get('https://example.com/').result.version)

    # Only HTTP/2 over TLS
    print(ua.get('h2://example.com/').result.version)

    # HTTP/2 without TLS, with prior knowledge
    print(ua.get('h2c://127.0.0.1:3000/').result.body)

:mod:`Pyjo.UserAgent.HTTP2` speaks HTTP/2 of :rfc:`9113` on a connection of
:mod:`Pyjo.UserAgent`, which makes it for a URL ``h2c://`` or ``h2c+unix://``,
with prior knowledge, for a URL ``h2://``, over TLS whose ALPN offers ``h2``
alone, as the listen locations of :mod:`Pyjo.Server.Daemon`, and for a URL
``https://`` whose server chooses ``h2`` of the protocols of
:attr:`~Pyjo.UserAgent.Pyjo_UserAgent.alpn` with ALPN. A URL ``h2://`` is
``https://`` otherwise, for its port, its secure cookies and its proxy, and a
redirect to ``https://`` of the same host stays ``h2://``.

The requests to the same host go as streams of one connection at the same
time, as many as the server lets with ``SETTINGS_MAX_CONCURRENT_STREAMS``, and
the others wait for a free stream. A request is written from the pseudo-headers
of its method, its URL and its ``Host``, and its body as DATA frames, as the
flow control of the server lets them, and its trailers; the response is read
into its transaction as it arrives, with its trailers, and the body of a
response that an iterator of its content takes, ``async for chunk in
tx.res.content``, keeps the window of its stream until the iterator takes it.
A request that the server refuses with ``REFUSED_STREAM``, or that a GOAWAY of
the server has left unprocessed, goes again on another connection when its
body can be written again, up to five times and within the same request
timeout. A request to ``http://`` through a proxy goes over HTTP/1.1, and one to
``https://`` through the tunnel that the proxy opens for it, as without a proxy.

A WebSocket goes over a stream with the extended CONNECT of :rfc:`8441` to a
URL ``h2c://`` or ``h2://``, once the server has told with
``SETTINGS_ENABLE_CONNECT_PROTOCOL`` that it takes it, and fails without it,
and to a URL ``wss://`` on a connection of HTTP/2 to the same host whose server
has told it, as a browser does, and over HTTP/1.1 otherwise. Its handshake
gets the ``200`` of the stream as the ``101`` of HTTP/1.1, with its
challenge, so that a WebSocket is the same on both protocols, and the close
frames end the stream with ``END_STREAM``. ::

    # A WebSocket over HTTP/2
    ua.websocket('h2c://127.0.0.1:3000/echo', lambda ua, tx: tx.send('Hi!'))

See also
--------

:mod:`Pyjo.HTTP2.Frame`, :mod:`Pyjo.HTTP2.HPACK`, :mod:`Pyjo.Server.HTTP2`,
:mod:`Pyjo.UserAgent`, https://mojolicious.org.

It has no counterpart in Mojolicious, which has no HTTP/2.

Classes
-------
"""

import Pyjo.Base
import Pyjo.Content.Single
import Pyjo.HTTP2.Frame
import Pyjo.HTTP2.HPACK
import Pyjo.IOLoop
import Pyjo.Transaction.HTTP
import Pyjo.Transaction.WebSocket

from Pyjo.HTTP2.Frame import (
    CANCEL,
    CONTINUATION,
    DATA,
    END_STREAM,
    FLOW_CONTROL_ERROR,
    GOAWAY,
    HEADERS,
    MAX_WINDOW_SIZE,
    NO_ERROR,
    PING,
    PREFACE,
    PROTOCOL_ERROR,
    PUSH_PROMISE,
    REFUSED_STREAM,
    RST_STREAM,
    SETTINGS,
    SETTINGS_ENABLE_CONNECT_PROTOCOL,
    SETTINGS_ENABLE_PUSH,
    SETTINGS_HEADER_TABLE_SIZE,
    SETTINGS_INITIAL_WINDOW_SIZE,
    SETTINGS_MAX_CONCURRENT_STREAMS,
    SETTINGS_MAX_FRAME_SIZE,
    WINDOW_UPDATE,
)
from Pyjo.HTTP2.HPACK import is_valid
from Pyjo.WebSocket import server_handshake

import weakref

from typing import TYPE_CHECKING, Any


if TYPE_CHECKING:
    import Pyjo.UserAgent


# The initial window of flow control, of a stream and of the connection
_WINDOW = 65535

# The windows that the client gives the server, as Pyjo.Server.HTTP2 gives the client
_STREAM_WINDOW = 1048576
_CONNECTION_WINDOW = 4194304

# The headers of HTTP/1.1 that are specific to a connection, which a request of HTTP/2 leaves out
_CONNECTION = frozenset(('connection', 'host', 'keep-alive', 'proxy-connection', 'transfer-encoding', 'upgrade'))

# Maximum number of times that a request goes again on another connection
_MAX_RETRIES = 5

# The last id of a stream of a client, after which a connection takes no new streams
_LAST_STREAM = 2**31 - 1


class Pyjo_UserAgent_HTTP2(Pyjo.Base.object):
    """
    :mod:`Pyjo.UserAgent.HTTP2` is the HTTP/2 side of a connection of
    :mod:`Pyjo.UserAgent`, which makes it once the connection speaks HTTP/2.
    """

    def __init__(self, ua: 'Pyjo.UserAgent.object', id: str, loop: Pyjo.IOLoop.object) -> None:
        """::

            h2 = Pyjo.UserAgent.HTTP2.new(ua, id, loop)

        Construct a new :mod:`Pyjo.UserAgent.HTTP2` object for the connection
        ``id`` of the user agent in the event loop, and send its preface and
        its settings.
        """
        super().__init__()

        self.id = id
        """::

            id = h2.id

        Id of the connection in the event loop.
        """

        self.max_streams = 100
        """::

            max = h2.max_streams

        Maximum number of streams at the same time, which the server sets with
        ``SETTINGS_MAX_CONCURRENT_STREAMS``, ``100`` until it does.
        """

        self.enable_connect_protocol = False
        """::

            boolean = h2.enable_connect_protocol

        The server takes WebSockets with the extended CONNECT of :rfc:`8441`,
        which it tells with ``SETTINGS_ENABLE_CONNECT_PROTOCOL``.
        """

        self._ua = weakref.ref(ua)
        self._settings = False
        self._loop = weakref.ref(loop)
        self._buffer = bytearray()
        self._closing = False
        self._goaway = False
        self._next = 1
        self._streams: dict[int, dict[str, Any]] = {}
        self._queue: list[dict[str, Any]] = []
        self._block: dict[str, Any] | None = None
        self._decoder = Pyjo.HTTP2.HPACK.new()
        self._encoder = Pyjo.HTTP2.HPACK.new()

        # The flow control: what the server lets the client send, and what the client lets the server send
        self._send_window = _WINDOW
        self._recv_window = _CONNECTION_WINDOW

        # What the frames of a chunk have inflated, of each stream with a WebSocket
        self._inflated: dict[int, int] = {}
        self._initial_window = _WINDOW
        self._max_frame_size = Pyjo.HTTP2.Frame.MIN_FRAME_SIZE

        settings = [(SETTINGS_ENABLE_PUSH, 0), (SETTINGS_INITIAL_WINDOW_SIZE, _STREAM_WINDOW)]
        self._send(
            PREFACE
            + Pyjo.HTTP2.Frame.new(type=SETTINGS, settings=settings).to_bytes()
            + Pyjo.HTTP2.Frame.new(type=WINDOW_UPDATE, increment=_CONNECTION_WINDOW - _WINDOW).to_bytes()
        )

    @property
    def is_available(self) -> bool:
        """::

            boolean = h2.is_available

        Check if the connection takes new requests, before GOAWAY and the
        last id of a stream.
        """
        return not self._closing and not self._goaway and self._next < _LAST_STREAM

    @property
    def is_idle(self) -> bool:
        """::

            boolean = h2.is_idle

        Check if the connection has no requests.
        """
        return not self._streams and not self._queue

    def cancel(self, message: str, tx: Pyjo.Transaction.HTTP.object | None = None, cb: Any = None) -> bool:
        """::

            boolean = h2.cancel('Request timeout', tx=tx)
            boolean = h2.cancel('Request cancelled', cb=cb)

        End the request of a transaction, or of a callback, with an error,
        which resets its stream, and tell if the connection had it.
        """
        for request in list(self._queue):
            if request['tx'] is tx or (cb is not None and request['cb'] is cb):
                self._queue.remove(request)
                self._done(request, message)
                return True
        for stream in list(self._streams.values()):
            if stream['tx'] is tx or (cb is not None and stream['cb'] is cb):
                self._reset(stream, CANCEL)
                self._done(stream, message)
                return True
        return False

    def closed(self, message: str = 'Premature connection close') -> None:
        """::

            h2.closed()
            h2.closed('Inactivity timeout')

        The connection has been closed, which ends the requests that it has
        with an error.
        """
        self._closing = True
        for request in self._queue + list(self._streams.values()):
            self._done(request, message)
        self._queue = []
        self._streams = {}

    def read(self, chunk: bytes) -> None:
        """::

            h2.read(chunk)

        Read the frames of a chunk of data from the server.
        """
        buffer = self._buffer
        buffer += chunk
        self._inflated = {}
        updates = 0
        windows = bytearray()
        while not self._closing:
            try:
                frame = Pyjo.HTTP2.Frame.parse(buffer, Pyjo.HTTP2.Frame.MIN_FRAME_SIZE)
            except Pyjo.HTTP2.Frame.Error as e:
                if e.stream and (stream := self._streams.get(e.stream)) is not None:
                    self._reset(stream, e.code)
                    self._done(stream, f'HTTP/2 stream error: {e.message}')
                    continue
                return self._fail(e.code, e.message)
            if frame is None:
                break
            if frame.type == DATA:
                updates += frame.length
                windows += self._data(frame)
            else:
                self._frame(frame)

        # The streams are written once for a chunk that has let the windows grow, whatever the number of its frames
        if self._grown and not self._closing:
            self._grown = False
            for stream in list(self._streams.values()):
                self._write(stream)

        # The flow control of the connection gives back what has been read, in one write with the one of the streams
        if updates and not self._closing:
            windows += Pyjo.HTTP2.Frame.new(type=WINDOW_UPDATE, increment=updates).to_bytes()
            self._recv_window += updates
        if windows and not self._closing:
            self._send(bytes(windows))

    def start(self, tx: Pyjo.Transaction.HTTP.object, cb: Any, timeout: float = 0) -> None:
        """::

            h2.start(tx, lambda ua, tx: ...)
            h2.start(tx, lambda ua, tx: ..., timeout=5)

        Start the request of a transaction as a stream, or as soon as the
        connection has a free stream, with its request timeout.
        """
        request: dict[str, Any] = {'tx': tx, 'cb': cb}
        tx.connection = self.id
        if timeout and (loop := self._loop()) is not None:
            ref = weakref.ref(self)

            def expired(loop: Any) -> None:
                if (this := ref()) is not None:
                    request.pop('timer', None)
                    this.cancel('Request timeout', tx=tx)

            request['timer'] = loop.timer(timeout, expired)
        self._queue.append(request)
        self._next_stream()

    # The ends of the transactions that a GOAWAY of the server leaves without a stream, which go again on another
    # connection when their bodies can be written again
    def _again(self, request: dict[str, Any], message: str) -> None:
        tx: Pyjo.Transaction.HTTP.object = request['tx']
        if (ua := self._ua()) is None or (loop := self._loop()) is None:
            return
        retries = tx._retries  # pyright: ignore[reportPrivateUsage]
        if tx.req.content.is_dynamic or request.get('response') or request.get('upgraded') or retries >= _MAX_RETRIES:
            request['ended'] = False
            return self._done(request, message)
        tx._retries = retries + 1  # pyright: ignore[reportPrivateUsage]
        if (timer := request.pop('timer', None)) is not None:
            loop.remove(timer)
        if (resume := request.pop('resume', None)) is not None:
            tx.unsubscribe('resume', resume)
        ua._start_again(loop, tx, request['cb'])  # pyright: ignore[reportPrivateUsage]

    def _data(self, frame: Pyjo.HTTP2.Frame.object) -> bytes:
        self._recv_window -= frame.length
        if (stream := self._streams.get(frame.stream)) is None:
            return b''
        if stream.get('upgraded'):
            return self._data_websocket(stream, frame)
        if not stream.get('response'):
            self._reset(stream, PROTOCOL_ERROR)
            self._done(stream, 'HTTP/2 DATA frame before the headers of the response')
            return b''
        stream['recv_window'] -= frame.length
        if stream['recv_window'] < 0:
            self._reset(stream, FLOW_CONTROL_ERROR)
            self._done(stream, 'HTTP/2 DATA frame over the window of the stream')
            return b''
        if frame.data:
            stream['received'] = stream.get('received', 0) + len(frame.data)
            self._read(stream, f'{len(frame.data):x}\x0d\x0a'.encode() + frame.data + b'\x0d\x0a')
        if frame.end_stream:
            stream['ended_remote'] = True
            self._end(stream, [])
            return b''

        # The window of the stream goes back once the data has been read, or once the iterator of the response has
        # taken it
        if not frame.length or stream.get('ended') or self._closing:
            return b''
        if stream.get('paused'):
            stream['withheld'] = stream.get('withheld', 0) + frame.length
            return b''
        stream['recv_window'] += frame.length
        return Pyjo.HTTP2.Frame.new(type=WINDOW_UPDATE, stream=frame.stream, increment=frame.length).to_bytes()

    # The frames of a WebSocket, which ends once the server has answered its close frame, or has ended its side, after
    # the close frame that answers the one of the server, as the user agent ends a WebSocket of HTTP/1.1
    def _data_websocket(self, stream: dict[str, Any], frame: Pyjo.HTTP2.Frame.object) -> bytes:
        stream['recv_window'] -= frame.length
        if stream['recv_window'] < 0:
            self._reset(stream, FLOW_CONTROL_ERROR)
            self._done(stream)
            return b''
        if frame.end_stream:
            stream['ended_remote'] = True
        self._read_websocket(stream, frame.data)
        if stream.get('ended') or not frame.length or stream.get('ended_remote') or self._closing:
            return b''
        if stream.get('reading'):
            stream['withheld'] = stream.get('withheld', 0) + frame.length
            return b''
        stream['recv_window'] += frame.length
        return Pyjo.HTTP2.Frame.new(type=WINDOW_UPDATE, stream=frame.stream, increment=frame.length).to_bytes()

    # The end of a transaction, with an error or without one
    def _done(self, request: dict[str, Any], error: str | None = None) -> None:
        if request.get('ended'):
            return
        # A WebSocket ends its stream, and finishes with the code of its close frame, or without one
        if request.get('upgraded'):
            return self._done_websocket(request)
        request['ended'] = True
        if (stream_id := request.get('id')) is not None:
            self._streams.pop(stream_id, None)
        tx: Pyjo.Transaction.HTTP.object = request['tx']
        if (resume := request.get('resume')) is not None:
            tx.unsubscribe('resume', resume)
        if (loop := self._loop()) is not None and (timer := request.pop('timer', None)) is not None:
            loop.remove(timer)
        if error is not None and not tx.res.error:
            tx.res.error = {'message': error}
        if (ua := self._ua()) is not None and (loop := self._loop()) is not None:
            ua._done(loop, tx, request['cb'], error is not None)  # pyright: ignore[reportPrivateUsage]
        self._next_stream()
        if self._goaway and not self._streams and not self._queue and (ua := self._ua()) is not None:
            ua._remove(self.id)  # pyright: ignore[reportPrivateUsage]

    def _end(self, stream: dict[str, Any], trailers: list[tuple[str, str]]) -> None:
        # A body of another length than its Content-Length is malformed (RFC 9113 8.1.1), as one that a proxy has cut
        # short, which has no end of a connection to tell
        received = stream.get('received', 0)
        if (length := stream.get('length')) is not None and received != length:
            return self._done(stream, f'HTTP/2 response of {received} octets with the Content-Length {length}')

        # The end of the body, with the trailers of the response as trailing headers of chunked content
        lines = b''.join(f'{name}: {value}\x0d\x0a'.encode('latin-1', 'replace') for name, value in trailers)
        self._read(stream, b'0\x0d\x0a' + lines + b'\x0d\x0a')
        if not stream.get('ended'):
            self._done(stream, 'HTTP/2 stream ended before the response')

    def _fail(self, error: int, message: str) -> None:
        # An error of the connection ends it with GOAWAY, and its requests with the error
        if self._closing:
            return
        frame = Pyjo.HTTP2.Frame.new(type=GOAWAY, last_stream=0, error=error, data=message.encode('latin-1', 'replace'))
        self._send(frame.to_bytes())
        self.closed(f'HTTP/2 connection error: {message}')
        if (ua := self._ua()) is not None:
            ua._remove(self.id)  # pyright: ignore[reportPrivateUsage]

    def _frame(self, frame: Pyjo.HTTP2.Frame.object) -> None:
        type = frame.type

        # A field block goes on in CONTINUATION frames of its stream, and nothing else
        if (block := self._block) is not None:
            if type != CONTINUATION or frame.stream != block['stream']:
                return self._fail(PROTOCOL_ERROR, 'Frame in a field block')
            block['data'] += frame.data
            if frame.end_headers:
                self._block = None
                self._headers(block['stream'], bytes(block['data']), block['end'])
            return

        if type == HEADERS:
            if frame.end_headers:
                self._headers(frame.stream, frame.data, frame.end_stream)
            else:
                self._block = {'stream': frame.stream, 'data': bytearray(frame.data), 'end': frame.end_stream}
        elif type == SETTINGS:
            self._settings_frame(frame)
        elif type == PING:
            if not frame.ack:
                self._send(Pyjo.HTTP2.Frame.new(type=PING, flags=Pyjo.HTTP2.Frame.ACK, data=frame.data).to_bytes())
        elif type == WINDOW_UPDATE:
            self._window_update(frame)
        elif type == RST_STREAM:
            if (stream := self._streams.get(frame.stream)) is not None:
                stream['ended_remote'] = True
                stream['reset'] = True
                name = Pyjo.HTTP2.Frame.ERRORS.get(frame.error, str(frame.error))
                if frame.error == REFUSED_STREAM:
                    self._streams.pop(frame.stream, None)
                    stream['ended'] = True
                    self._again(stream, f'HTTP/2 stream reset with {name}')
                    self._next_stream()
                elif frame.error == NO_ERROR and stream.get('response'):
                    # The response has ended before the rest of the request, which the server does not need
                    stream['local'] = True
                else:
                    self._done(stream, f'HTTP/2 stream reset with {name}')
        elif type == GOAWAY:
            self._goaway_frame(frame)
        elif type == PUSH_PROMISE:
            self._fail(PROTOCOL_ERROR, 'PUSH_PROMISE frame with push disabled')
        elif type == CONTINUATION:
            self._fail(PROTOCOL_ERROR, 'CONTINUATION frame without a field block')

    def _goaway_frame(self, frame: Pyjo.HTTP2.Frame.object) -> None:
        # The streams after the last one that the server takes go again on another connection, and the connection
        # takes no new ones
        self._goaway = True
        if (ua := self._ua()) is not None:
            ua._unregister(self.id)  # pyright: ignore[reportPrivateUsage]
        message = f'HTTP/2 connection closed with {Pyjo.HTTP2.Frame.ERRORS.get(frame.error, str(frame.error))}'
        for stream in [stream for stream in self._streams.values() if stream['id'] > frame.last_stream]:
            self._streams.pop(stream['id'], None)
            stream['ended'] = True
            self._again(stream, message)
        queue, self._queue = self._queue, []
        for request in queue:
            self._again(request, message)
        if not self._streams and (ua := self._ua()) is not None:
            ua._remove(self.id)  # pyright: ignore[reportPrivateUsage]

    def _headers(self, id: int, block: bytes, end: bool) -> None:
        # The block is decoded first, as the dynamic table of the decoder has to follow every block of the server
        try:
            fields = self._decoder.decode(block)
        except Pyjo.HTTP2.HPACK.Error as e:
            return self._fail(Pyjo.HTTP2.Frame.COMPRESSION_ERROR, e.message)
        if (stream := self._streams.get(id)) is None:
            return
        if not all(is_valid(name, value) for name, value in fields):
            self._reset(stream, PROTOCOL_ERROR)
            return self._done(stream, 'HTTP/2 malformed response')

        # Trailers of the response, which end its stream
        if stream.get('response'):
            if not end:
                self._reset(stream, PROTOCOL_ERROR)
                return self._done(stream, 'HTTP/2 HEADERS frame without the end of the stream')
            stream['ended_remote'] = True
            return self._end(stream, [(name, value) for name, value in fields if not name.startswith(':')])

        # Informational responses are left out
        status = next((value for name, value in fields if name == ':status'), '')
        if not status.isdigit() or len(status) != 3:
            self._reset(stream, PROTOCOL_ERROR)
            return self._done(stream, 'HTTP/2 response without its status')
        if status.startswith('1'):
            return

        # A WebSocket that the server takes with a 2xx, whose stream goes on, and a handshake that fails otherwise
        if stream.get('handshake') and status.startswith('2') and not end:
            return self._upgrade(stream, fields)

        # The response as HTTP/1.1, with its body as chunked content, which the transaction parses as it arrives
        stream['response'] = True
        if end:
            stream['ended_remote'] = True
        headers = [(name, value) for name, value in fields if not name.startswith(':') and name != 'transfer-encoding']

        # The length of the body, which the response to HEAD and the ones without a body can have for another response
        if stream['tx'].req.method.upper() != 'HEAD' and status not in ('204', '304'):
            length = next((value for name, value in headers if name == 'content-length'), '')
            stream['length'] = int(length) if length.isascii() and length.isdigit() else None
        malformed = end and stream.get('length')
        if end:
            if stream['tx'].req.method.upper() != 'HEAD' and not malformed:
                headers = [(name, value) for name, value in headers if name != 'content-length']
                headers.append(('content-length', '0'))
        else:
            headers.append(('transfer-encoding', 'chunked'))
        head = f'HTTP/1.1 {status}\x0d\x0a' + ''.join(f'{name}: {value}\x0d\x0a' for name, value in headers)
        self._read(stream, head.encode('latin-1', 'replace') + b'\x0d\x0a')
        if stream.get('ended'):
            return
        tx: Pyjo.Transaction.HTTP.object = stream['tx']
        tx.res.version = '2'

        # The iterator of the body of the response keeps the window of the stream until it takes the body
        ref, stream_id = weakref.ref(self), id

        def backpressure(content: Any, full: bool) -> None:
            if (this := ref()) is not None and (current := this._streams.get(stream_id)) is not None:
                this._backpressure(current, full)

        tx.res.content.on('backpressure', backpressure)
        if malformed:
            self._end(stream, [])
        elif end:
            self._done(stream)

    def _backpressure(self, stream: dict[str, Any], full: bool) -> None:
        stream['paused'] = full
        if full or not (withheld := stream.pop('withheld', 0)) or self._closing:
            return
        stream['recv_window'] += withheld
        self._send(Pyjo.HTTP2.Frame.new(type=WINDOW_UPDATE, stream=stream['id'], increment=withheld).to_bytes())

    # The next requests that wait for a free stream
    def _next_stream(self) -> None:
        ref = weakref.ref(self)
        while self._queue and len(self._streams) < self.max_streams and self.is_available:
            # A WebSocket waits for the settings of the server, which tell if it takes the extended CONNECT of RFC 8441,
            # without which the client must not send it
            request = next((r for r in self._queue if self._settings or not r['tx'].req.is_handshake), None)
            if request is None:
                break
            self._queue.remove(request)
            if request['tx'].req.is_handshake and not self.enable_connect_protocol:
                self._done(request, 'HTTP/2 server without WebSockets')
                continue
            request['id'] = id = self._next
            self._next += 2
            request['send_window'] = self._initial_window
            request['recv_window'] = _STREAM_WINDOW
            self._streams[id] = request

            def resume(tx: Any, request: dict[str, Any] = request) -> None:
                if (this := ref()) is not None:
                    this._write(request)

            request['resume'] = resume
            request['tx'].on('resume', resume)
            self._write(request)

    def _read(self, stream: dict[str, Any], chunk: bytes) -> None:
        # What the transaction has of the response, which ends it once it is whole
        tx: Pyjo.Transaction.HTTP.object = stream['tx']
        tx.client_read(chunk)
        if not tx.is_finished or stream.get('ended'):
            return
        if not stream.get('ended_remote') and not stream.get('remote'):
            # A response that ends before the stream, as one over the limit of its size, stops the stream
            self._reset(stream, CANCEL)
        self._done(stream)

    def _reset(self, stream: dict[str, Any], error: int) -> None:
        if not self._closing and not stream.get('ended_remote') and stream.get('id') is not None:
            self._send(Pyjo.HTTP2.Frame.new(type=RST_STREAM, stream=stream['id'], error=error).to_bytes())
            stream['ended_remote'] = True
            stream['reset'] = True

    def _send(self, data: bytes, cb: Any = None) -> None:
        if (loop := self._loop()) is not None and (stream := loop.stream(self.id)) is not None:
            stream.write(data, cb)

    def _settings_frame(self, frame: Pyjo.HTTP2.Frame.object) -> None:
        if frame.ack:
            return
        window = self._initial_window
        for identifier, value in frame.settings:
            if identifier == SETTINGS_HEADER_TABLE_SIZE:
                self._encoder.max_table_size = min(value, 4096)
            elif identifier == SETTINGS_MAX_FRAME_SIZE:
                self._max_frame_size = value
            elif identifier == SETTINGS_MAX_CONCURRENT_STREAMS:
                self.max_streams = value
            elif identifier == SETTINGS_ENABLE_CONNECT_PROTOCOL:
                self.enable_connect_protocol = value == 1
            elif identifier == SETTINGS_INITIAL_WINDOW_SIZE:
                window = value

        # The last of the initial windows, as a frame can have thousands of them, each for all the streams
        if delta := window - self._initial_window:
            self._initial_window = window
            for stream in self._streams.values():
                stream['send_window'] += delta
                if stream['send_window'] > MAX_WINDOW_SIZE:
                    return self._fail(FLOW_CONTROL_ERROR, 'SETTINGS_INITIAL_WINDOW_SIZE over the window')
        self._settings = self._grown = True
        self._send(Pyjo.HTTP2.Frame.new(type=SETTINGS, flags=Pyjo.HTTP2.Frame.ACK).to_bytes())
        self._next_stream()

    def _window_update(self, frame: Pyjo.HTTP2.Frame.object) -> None:
        if not frame.stream:
            self._send_window += frame.increment
            if self._send_window > MAX_WINDOW_SIZE:
                return self._fail(FLOW_CONTROL_ERROR, 'WINDOW_UPDATE frame over the window of the connection')
            self._grown = True
            return
        if (stream := self._streams.get(frame.stream)) is None:
            return
        stream['send_window'] += frame.increment
        if stream['send_window'] > MAX_WINDOW_SIZE:
            self._reset(stream, FLOW_CONTROL_ERROR)
            return self._done(stream, 'HTTP/2 WINDOW_UPDATE frame over the window of the stream')
        self._grown = True

    def _write(self, stream: dict[str, Any]) -> None:
        # Protect from resume event recursion, and a stream waits for the window of its flow control
        if stream.get('ended') or stream.get('writing') or stream.get('local'):
            return
        stream['writing'] = True
        try:
            self._write_frames(stream)
        finally:
            stream['writing'] = False

    def _write_frames(self, stream: dict[str, Any]) -> None:
        if stream.get('upgraded'):
            return self._write_websocket(stream)
        if stream.get('handshake'):
            return
        tx: Pyjo.Transaction.HTTP.object = stream['tx']
        req = tx.req
        id = stream['id']

        # Request headers, with the method, the URL and the host as pseudo-headers, and a WebSocket handshake as the
        # extended CONNECT of RFC 8441, without its challenge, whose stream goes on with the WebSocket
        if 'offset' not in stream:
            req.fix_headers()
            url = req.url
            path = url.path_query
            handshake = req.is_handshake
            fields = (
                [(':method', 'CONNECT'), (':protocol', 'websocket')] if handshake else [(':method', req.method.upper())]
            )
            fields += [
                (':scheme', 'https' if url.protocol in ('https', 'h2') else 'http'),
                (':authority', req.headers.host or url.host_port or ''),
                (':path', path if path.startswith('/') else f'/{path}'),
            ]
            for name, value in req.headers.to_list():
                if (name := name.lower()) not in _CONNECTION and (name != 'te' or value == 'trailers'):
                    if not handshake or name != 'sec-websocket-key':
                        fields.append((name, value))
            if handshake:
                frames = Pyjo.HTTP2.Frame.split_headers(id, self._encoder.encode(fields), max_size=self._max_frame_size)
                self._send(b''.join(frame.to_bytes() for frame in frames))
                stream.update(offset=0, pending=b'', handshake=True)
                req.finish()
                return
            empty = not req.content.is_dynamic and not req.body_size and not len(req.content.trailers.to_list())
            frames = Pyjo.HTTP2.Frame.split_headers(
                id, self._encoder.encode(fields), max_size=self._max_frame_size, end_stream=empty
            )
            self._send(b''.join(frame.to_bytes() for frame in frames))
            stream['offset'] = 0
            stream['pending'] = b''
            stream['unchunk'] = _Unchunk() if req.content.is_chunked else None
            if empty:
                stream['local'] = True
                req.finish()
                return

        # Request body, as much as the windows let through
        if not len(stream['pending']):
            chunk = req.get_body_chunk(stream['offset'])

            # No content yet, the resume event comes when there is some
            if chunk is None:
                return
            stream['offset'] += len(chunk)
            last = not len(chunk) or (not req.content.is_dynamic and stream['offset'] >= req.body_size)
            data = stream['unchunk'].parse(chunk) if stream['unchunk'] is not None else chunk
            if stream['unchunk'] is not None:
                last = stream['unchunk'].finished
            stream['pending'], stream['last'] = data, last

        window = min(self._send_window, stream['send_window'])
        if window <= 0 and len(stream['pending']):
            return
        pending = memoryview(stream['pending'])
        data, stream['pending'] = pending[:window], pending[window:]
        end = bool(stream.get('last')) and not len(stream['pending'])
        trailers = self._trailers(stream) if end else b''
        frames = Pyjo.HTTP2.Frame.data_frames(id, data, self._max_frame_size, end_stream=end and not trailers)
        self._send_window -= len(data)
        stream['send_window'] -= len(data)
        if end:
            self._send(frames + trailers)
            stream['local'] = True
            req.finish()
            return

        # The next chunk once these are written, as the stream of the connection drains
        ref = weakref.ref(self)

        def written(handle: Any) -> None:
            if (this := ref()) is not None:
                this._write(stream)

        if len(stream['pending']):
            return self._send(frames)
        self._send(frames, written)

    # The trailers of a request, as the HEADERS frames that end its stream, or nothing without them
    def _trailers(self, stream: dict[str, Any]) -> bytes:
        tx: Pyjo.Transaction.HTTP.object = stream['tx']
        trailers = tx.req.content.trailers.to_list()
        if not (fields := [(name.lower(), value) for name, value in trailers if name.lower() not in _CONNECTION]):
            return b''
        frames = Pyjo.HTTP2.Frame.split_headers(
            stream['id'], self._encoder.encode(fields), max_size=self._max_frame_size, end_stream=True
        )
        return b''.join(frame.to_bytes() for frame in frames)

    # The WebSocket of a handshake that the server has taken, whose response is the 101 of HTTP/1.1, with its challenge,
    # so that the transactor upgrades it and the application gets it as one of HTTP/1.1
    def _upgrade(self, stream: dict[str, Any], fields: list[tuple[str, str]]) -> None:
        tx: Pyjo.Transaction.HTTP.object = stream['tx']
        if (ua := self._ua()) is None or (loop := self._loop()) is None:
            return
        headers = [(name, value) for name, value in fields if not name.startswith(':') and name not in _CONNECTION]
        headers += [('upgrade', 'websocket'), ('connection', 'Upgrade')]
        head = 'HTTP/1.1 101 Switching Protocols\x0d\x0a' + ''.join(
            f'{name}: {value}\x0d\x0a' for name, value in headers
        )
        tx.client_read(head.encode('latin-1', 'replace') + b'\x0d\x0a')
        server_handshake(tx)
        tx.res.version = '2'
        if (resume := stream.pop('resume', None)) is not None:
            tx.unsubscribe('resume', resume)
        if (timer := stream.pop('timer', None)) is not None:
            loop.remove(timer)
        if (ws := ua.transactor.upgrade(tx)) is None:
            self._reset(stream, CANCEL)
            return self._done(stream, 'WebSocket handshake failed')
        tx.res.finish()
        tx.closed()
        ua.cookie_jar.collect(tx)
        stream.update(tx=ws, upgraded=True, pending=b'')
        del stream['handshake']
        ref = weakref.ref(self)

        def resume(ws: Any) -> None:
            if (this := ref()) is not None:
                this._write(stream)

        def abort(ws: Any) -> None:
            if (this := ref()) is not None:
                this._reset(stream, CANCEL)
                this._done(stream)

        stream['resume'] = resume
        ws.on('resume', resume)
        ws.on('abort', abort)
        read = self._continue(stream)
        ws._in_context(stream['cb'], ua, ws)  # pyright: ignore[reportPrivateUsage]
        # The promise of the WebSocket has to be settled before its first messages, as in Pyjo.UserAgent
        loop.next_tick(lambda loop: loop.timer(0, read))
        self._write(stream)

    # The messages of a WebSocket, whose rest waits for other events, as in Pyjo.UserAgent, and with it the window of the
    # stream and its end. The limit is the one of all the frames of a chunk, as each message comes in a frame of its own.
    def _read_websocket(self, stream: dict[str, Any], data: bytes) -> None:
        ws: Pyjo.Transaction.WebSocket.object = stream['tx']
        if stream.get('reading'):
            ws._read += data  # pyright: ignore[reportPrivateUsage]
            return
        ws.client_read(data)
        if stream.get('ended'):
            return
        inflated = self._inflated[stream['id']] = self._inflated.get(stream['id'], 0) + ws._inflated  # pyright: ignore[reportPrivateUsage]
        if not ws._pending and inflated <= ws.max_websocket_size:  # pyright: ignore[reportPrivateUsage]
            if ws.is_finished or stream.get('ended_remote'):
                self._write(stream)
                self._done(stream)
            elif (withheld := stream.pop('withheld', 0)) and not self._closing:
                stream['recv_window'] += withheld
                self._send(Pyjo.HTTP2.Frame.new(type=WINDOW_UPDATE, stream=stream['id'], increment=withheld).to_bytes())
            return
        if (loop := self._loop()) is not None:
            read = self._continue(stream)
            ws._when_received(lambda: loop.timer(0, read))  # pyright: ignore[reportPrivateUsage]

    # A callback that goes on with the messages of a WebSocket, whose frames wait for it
    def _continue(self, stream: dict[str, Any]) -> Any:
        stream['reading'] = True
        ref = weakref.ref(self)

        def read(loop: Any) -> None:
            if (this := ref()) is not None and not stream.get('ended'):
                stream['reading'] = False
                this._inflated = {}
                this._read_websocket(stream, b'')

        return read

    # The frames of a WebSocket, as much as the windows let through, and the end of its side once it has finished
    def _write_websocket(self, stream: dict[str, Any]) -> None:
        ws: Pyjo.Transaction.WebSocket.object = stream['tx']
        id = stream['id']
        if not len(stream['pending']):
            stream['pending'] = ws.client_write()
        if not len(stream['pending']):
            if ws.is_finished:
                self._send(Pyjo.HTTP2.Frame.new(type=DATA, stream=id, flags=END_STREAM).to_bytes())
                stream['local'] = True
            return

        window = min(self._send_window, stream['send_window'])
        if window <= 0:
            return
        pending = memoryview(stream['pending'])
        data, stream['pending'] = pending[:window], pending[window:]
        frames = Pyjo.HTTP2.Frame.data_frames(id, data, self._max_frame_size)
        self._send_window -= len(data)
        stream['send_window'] -= len(data)
        if len(stream['pending']):
            return self._send(frames)

        # The next frames once these are written, which the drain event of the WebSocket waits for, and the end of its
        # side after its close frame, with one drain callback at a time
        if stream.get('draining'):
            return self._send(frames)
        stream['draining'] = True
        ref = weakref.ref(self)

        def written(handle: Any) -> None:
            stream['draining'] = False
            if (this := ref()) is not None:
                this._write(stream)

        self._send(frames, written)

    def _done_websocket(self, stream: dict[str, Any]) -> None:
        stream['ended'] = True
        self._streams.pop(stream['id'], None)
        if not stream.get('local') and not stream.get('reset') and not self._closing:
            self._send(Pyjo.HTTP2.Frame.new(type=DATA, stream=stream['id'], flags=END_STREAM).to_bytes())
        ws: Pyjo.Transaction.WebSocket.object = stream['tx']
        if (resume := stream.get('resume')) is not None:
            ws.unsubscribe('resume', resume)
        ws.closed()
        self._next_stream()
        if self._goaway and not self._streams and not self._queue and (ua := self._ua()) is not None:
            ua._remove(self.id)  # pyright: ignore[reportPrivateUsage]


# Chunked content without its framing, as in Pyjo.Server.HTTP2
class _Unchunk:
    def __init__(self) -> None:
        self.finished = False
        self._chunks: list[bytes] = []
        self._parser = Pyjo.Content.Single.new()
        self._parser.unsubscribe('read').on('read', self._read)
        self._parser.parse(b'Transfer-Encoding: chunked\x0d\x0a\x0d\x0a')

    def _read(self, content: Pyjo.Content.Single.object, chunk: bytes) -> None:
        self._chunks.append(chunk)

    def parse(self, chunk: bytes) -> bytes:
        self._parser.parse(chunk)
        self.finished = self._parser.is_finished
        chunks, self._chunks = self._chunks, []
        return b''.join(chunks)


new = Pyjo_UserAgent_HTTP2.new
object = Pyjo_UserAgent_HTTP2
HTTP2 = Pyjo_UserAgent_HTTP2
