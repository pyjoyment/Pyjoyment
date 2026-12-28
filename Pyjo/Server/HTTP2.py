"""
Pyjo.Server.HTTP2 - HTTP/2 connections of the servers
=====================================================
::

    import Pyjo.Server.Daemon

    daemon = Pyjo.Server.Daemon.new(listen=['h2c://127.0.0.1:3000'])

    @daemon.unsubscribe('request').on('request')
    def request(daemon, tx):
        # Request
        method = tx.req.method
        path = tx.req.url.path

        # Response
        tx.res.code = 200
        tx.res.headers.content_type = 'text/plain'
        tx.res.body = f'{method} request for {path}!'.encode()

        # Resume transaction
        tx.resume()

    daemon.run()

:mod:`Pyjo.Server.HTTP2` speaks HTTP/2 of :rfc:`9113` on the connections of
the listen locations ``h2c://`` and ``h2c+unix://`` of
:mod:`Pyjo.Server.Daemon`, and so of the servers built on it,
:mod:`Pyjo.Server.Prefork`, :mod:`Pyjo.Server.Hot` and
:mod:`Pyjo.Server.Reload`, with the same applications, timeouts, signals and
graceful shutdown as HTTP/1.1. It is HTTP/2 over TCP without TLS, with prior
knowledge, as a reverse proxy or a load balancer speaks it to an application,
as Caddy with ``reverse_proxy h2c://`` and Cloud Run with end-to-end HTTP/2,
and as ``curl --http2-prior-knowledge`` does. ::

    $ ./myapp.py daemon -l h2c://*:8080
    $ curl --http2-prior-knowledge http://127.0.0.1:8080/

It is HTTP/2 over TLS too, on the connections of a listen location
``https://`` whose parameter ``alpn`` has ``h2``, on which a client that
negotiates ``h2`` with ALPN speaks HTTP/2, as a browser does, and any other
one HTTP/1.1. ::

    $ ./myapp.py daemon -l 'https://*:8443?alpn=h2&alpn=http/1.1'
    $ curl --insecure --http2 https://127.0.0.1:8443/

A listen location ``h2://`` is HTTP/2 over TLS only: it offers ``h2`` alone
with ALPN, and closes a connection that does not negotiate it, as the URL
``h2://`` of :mod:`Pyjo.UserAgent` requires HTTP/2 of the server. ::

    $ ./myapp.py daemon -l 'h2://*:8443'
    $ curl --insecure --http2 https://127.0.0.1:8443/

The streams of a connection are requests at the same time, each with its own
transaction, and the content of their responses can come later, as with
HTTP/1.1. The request is built from the pseudo-headers and the headers of its
stream, and its body from its DATA frames, with the limits of the request of
HTTP/1.1, as ``max_message_size``. The response goes without the headers of
HTTP/1.1 that are specific to a connection, and without the framing of chunked
content.

WebSockets go over streams with the extended CONNECT of :rfc:`8441`, which the
server offers with ``SETTINGS_ENABLE_CONNECT_PROTOCOL``, as browsers use it,
next to the other streams of the connection, also on ``h2://`` and
``h2c://``, which have no HTTP/1.1 for them. The application gets the request
of the stream as the handshake of HTTP/1.1, a ``GET`` with ``Upgrade:
websocket``, so that its routes, its actions and :mod:`Pyjo.App.ASGI` are the
same, and its ``101`` is the ``200`` of the stream, whose DATA frames carry the
frames of the WebSocket. The close frames end the stream as the WebSocket ends
its connection of HTTP/1.1, with ``END_STREAM``, a client that ends its side
without one ends the WebSocket as a closed connection does, with ``1006``,
and a stream that is reset, by the client, by an inactivity timeout or by
:meth:`~Pyjo.Transaction.Pyjo_Transaction.abort`, as of a heartbeat that the
client has not answered, ends the WebSocket alone. Another protocol of the
extended CONNECT gets ``501 Not Implemented``. ::

    $ ./myapp.py daemon -l 'h2://*:8443'
    # new WebSocket('wss://localhost:8443/echo') of a browser

The trailers of a response,
:attr:`~Pyjo.Content.Pyjo_Content.trailers` of its content, end its stream
as the last HEADERS frame, after any body, chunked or not, and a response
without a body has them with its headers, in one HEADERS frame that ends the
stream, as the Trailers-Only response of gRPC. The trailers of a request are
the trailers of its content, as those of chunked content of HTTP/1.1 are. ::

    # The status of gRPC after the messages of a stream
    tx.res.content.write_chunk(message)
    tx.res.content.trailers.header('Grpc-Status', '0')
    tx.res.content.write_chunk(b'')

The connection keeps the flow control of HTTP/2 for its streams and for itself:
a response is written as fast as the windows of the client allow, and only as
much of its content is read as they let through, so that a client that does not
read keeps no more of it in memory. A stream that the client resets, or a
connection that it closes, ends the transaction of its request, which cancels
an ``async def`` action whose response has not ended.

The limits that protect the server from a client are the ones of the recent
attacks on HTTP/2: :attr:`~Pyjo_Server_HTTP2.max_streams` at the same time,
counted until their transactions end and not until their streams close, so that
a client that makes the server reset its streams does not get around them, the
size and the frames of a field block, the streams that are reset and the frames
of control in a period, and the windows, whose overflow ends the connection. The
frames of a WebSocket that come before the response of its handshake keep the
window of their stream. A field whose name or value has characters that HTTP/2
does not allow, as a line feed, which would add a header where an application
passes the request on with HTTP/1.1, resets its stream with ``PROTOCOL_ERROR``,
and so does a ``:path`` that does not start with a slash. A stream that makes no progress for its inactivity timeout, neither data of the
request nor of the response, is reset with ``CANCEL``, as of a client that keeps
the window of a response closed and its connection alive with other frames. The
inactivity timeout of a stream is the one of its transaction,
:attr:`~Pyjo.Transaction.Pyjo_Transaction.inactivity_timeout`, which an action
sets, as ``c.inactivity_timeout(300)`` for a long poll, or the one of the
server, and the other streams of the connection keep theirs. The connection has
no timeout of its own while it has streams, and its timeout of keep-alive
without them.

A connection ends with GOAWAY when the server stops gracefully, after the
streams in progress, and after
:attr:`~Pyjo.Server.Daemon.Pyjo_Server_Daemon.max_requests` streams, 1000
unless it is set, as a connection of HTTP/1.1 that is kept alive after 100
requests.

See also
--------

:mod:`Pyjo.HTTP2.Frame`, :mod:`Pyjo.HTTP2.HPACK`, :mod:`Pyjo.Server.Daemon`,
:mod:`Pyjoyment`, https://mojolicious.org.

It has no counterpart in Mojolicious, which has no HTTP/2.

Classes
-------
"""

import Pyjo.Base
import Pyjo.Content.Single
import Pyjo.Headers
import Pyjo.HTTP2.Frame
import Pyjo.HTTP2.HPACK
import Pyjo.Transaction.HTTP
import Pyjo.Transaction.WebSocket

from Pyjo.HTTP2.Frame import (
    CANCEL,
    CONTINUATION,
    DATA,
    END_STREAM,
    ENHANCE_YOUR_CALM,
    FLOW_CONTROL_ERROR,
    GOAWAY,
    HEADERS,
    MAX_WINDOW_SIZE,
    NO_ERROR,
    PING,
    PREFACE,
    PRIORITY,
    PROTOCOL_ERROR,
    PUSH_PROMISE,
    REFUSED_STREAM,
    RST_STREAM,
    SETTINGS,
    SETTINGS_ENABLE_CONNECT_PROTOCOL,
    SETTINGS_HEADER_TABLE_SIZE,
    SETTINGS_INITIAL_WINDOW_SIZE,
    SETTINGS_MAX_CONCURRENT_STREAMS,
    SETTINGS_MAX_FRAME_SIZE,
    SETTINGS_MAX_HEADER_LIST_SIZE,
    STREAM_CLOSED,
    WINDOW_UPDATE,
)
from Pyjo.HTTP2.HPACK import is_valid
from Pyjo.Message.Request import AUTHORITY_RE, TOKEN_RE
from Pyjo.Util import url_unescape
from Pyjo.WebSocket import server_handshake

import re
import time
import weakref

from typing import TYPE_CHECKING, Any, cast


if TYPE_CHECKING:
    import Pyjo.Server.Daemon


# The initial window of flow control, of a stream and of the connection
_WINDOW = 65535

# The windows that the server gives the client, of a stream and of the connection, larger than the initial one, as a
# client that has to wait for the window after 64 KiB sends a body in more round trips and smaller reads, which cost
# the parser of the request each; the data goes to the parser at once, so they buffer nothing more in the server
_STREAM_WINDOW = 1048576
_CONNECTION_WINDOW = 4194304

# The headers of HTTP/1.1 that are specific to a connection, which a request of HTTP/2 must not have and a response
# leaves out
_CONNECTION = frozenset(('connection', 'keep-alive', 'proxy-connection', 'transfer-encoding', 'upgrade'))

# The pseudo-headers of a request, with the one of the extended CONNECT of RFC 8441, and the values that they may have: a
# token, the scheme and the authority of a URL, and a path without whitespace, as an application may pass them on with
# HTTP/1.1, where they would end the line or its part
_PSEUDO: dict[str, re.Pattern[str]] = {
    ':method': TOKEN_RE,
    ':scheme': re.compile(r'[A-Za-z][A-Za-z0-9+\-.]*'),
    ':authority': AUTHORITY_RE,
    ':path': re.compile(r'[^\x00-\x20\x7f]*'),
    ':protocol': TOKEN_RE,
}

# The headers of a WebSocket handshake of HTTP/1.1 that a response of the extended CONNECT leaves out, as its 200 has no
# content, and no challenge but the one of a key that a proxy passes on from a handshake of HTTP/1.1, as Envoy does,
# which answers its client with the challenge of the response
_HANDSHAKE = frozenset(('content-length', 'sec-websocket-accept'))


class Pyjo_Server_HTTP2(Pyjo.Base.object):
    """
    :mod:`Pyjo.Server.HTTP2` is the HTTP/2 side of a connection of
    :mod:`Pyjo.Server.Daemon`, which makes it for the connections of its
    listen locations ``h2c://``, ``h2c+unix://`` and ``h2://``, and of
    ``https://`` with ``h2`` of ALPN.
    """

    def __init__(self, daemon: 'Pyjo.Server.Daemon.object', id: str) -> None:
        """::

            h2 = Pyjo.Server.HTTP2.new(daemon, id)

        Construct a new :mod:`Pyjo.Server.HTTP2` object for the connection
        ``id`` of the daemon, and send its settings.
        """
        super().__init__()

        self.id = id
        """::

            id = h2.id

        Id of the connection in the event loop of the daemon.
        """

        self.max_streams = 100
        """::

            max = h2.max_streams
            h2.max_streams = 250

        Maximum number of streams of the connection whose transactions run at
        the same time, ``SETTINGS_MAX_CONCURRENT_STREAMS``, defaults to
        ``100``. A stream over it is refused with ``REFUSED_STREAM``.
        """

        self.max_header_list_size = 65536
        """::

            size = h2.max_header_list_size
            h2.max_header_list_size = 16384

        Maximum size of the headers of a request, as
        ``SETTINGS_MAX_HEADER_LIST_SIZE`` counts it, defaults to ``65536``. A
        request over it gets ``431 Request Header Fields Too Large``, and a
        field block that is larger than it ends the connection.
        """

        self.max_resets = 200
        """::

            max = h2.max_resets
            h2.max_resets = 1000

        Maximum number of streams that are reset in 10 seconds, by the client
        or by the server for an error of the client, as of Rapid Reset and
        MadeYouReset, defaults to ``200``, after which the connection ends with
        ``ENHANCE_YOUR_CALM``.
        """

        self.max_control_frames = 1000
        """::

            max = h2.max_control_frames
            h2.max_control_frames = 5000

        Maximum number of frames that cost the server work without data in 10
        seconds, as PING, SETTINGS, PRIORITY and empty DATA, defaults to
        ``1000``, after which the connection ends with ``ENHANCE_YOUR_CALM``.
        """

        self._daemon = weakref.ref(daemon)
        self._buffer = bytearray()
        self._preface = False
        self._settings = False
        self._closing = False
        self._goaway = False
        self._last_stream = 0
        self._requests = 0
        self._streams: dict[int, dict[str, Any]] = {}
        self._closed: dict[int, None] = {}
        self._inbox: dict[int, dict[str, Any]] = {}
        self._block: dict[str, Any] | None = None
        self._decoder = Pyjo.HTTP2.HPACK.new(max_header_list_size=self.max_header_list_size)
        self._encoder = Pyjo.HTTP2.HPACK.new()
        self._counts: dict[str, list[float]] = {}
        self._timer: str | None = None
        self._interval = 0.0
        self._grown = False

        # The flow control: what the client lets the server send, and what the server lets the client send
        self._send_window = _WINDOW
        self._recv_window = _CONNECTION_WINDOW
        self._initial_window = _WINDOW
        self._max_frame_size = Pyjo.HTTP2.Frame.MIN_FRAME_SIZE

        settings = [
            (SETTINGS_MAX_CONCURRENT_STREAMS, self.max_streams),
            (SETTINGS_INITIAL_WINDOW_SIZE, _STREAM_WINDOW),
            (SETTINGS_MAX_HEADER_LIST_SIZE, self.max_header_list_size),
            (SETTINGS_ENABLE_CONNECT_PROTOCOL, 1),
        ]
        increment = _CONNECTION_WINDOW - _WINDOW
        self._send(
            Pyjo.HTTP2.Frame.new(type=SETTINGS, settings=settings).to_bytes()
            + Pyjo.HTTP2.Frame.new(type=WINDOW_UPDATE, increment=increment).to_bytes()
        )

        # The graceful stop of the event loop ends the connection with GOAWAY after the streams in progress
        ref = weakref.ref(self)

        def finish(loop: Any) -> None:
            if (this := ref()) is not None:
                this.goaway()

        self._finished = daemon.ioloop.once('finish', finish)

    def closed(self) -> None:
        """::

            h2.closed()

        The connection has been closed, which finishes the transactions of its
        streams.
        """
        self._closing = True
        if (daemon := self._daemon()) is not None:
            daemon.ioloop.unsubscribe('finish', self._finished)
        self._unwatch()
        for stream in list(self._streams.values()):
            self._end(stream)

    def goaway(self, error: int = NO_ERROR, message: str = '') -> None:
        """::

            h2.goaway()
            h2.goaway(Pyjo.HTTP2.Frame.PROTOCOL_ERROR, 'DATA frame on stream 0')

        End the connection with GOAWAY: at once for an error, after the streams
        in progress without one.
        """
        if self._closing:
            return
        if not self._goaway:
            self._goaway = True
            frame = Pyjo.HTTP2.Frame.new(
                type=GOAWAY, last_stream=self._last_stream, error=error, data=message.encode('latin-1', 'replace')
            )
            self._send(frame.to_bytes())
        if error != NO_ERROR:
            if message:
                self._trace(message)
            self._close()
        elif not self._streams:
            self._close(linger=True)

    def read(self, chunk: bytes) -> None:
        """::

            h2.read(chunk)

        Read the frames of a chunk of data from the client.
        """
        buffer = self._buffer
        buffer += chunk

        # The preface of the client, without which it is not HTTP/2
        if not self._preface:
            if len(buffer) < len(PREFACE):
                if not PREFACE.startswith(bytes(buffer)):
                    self._close()
                return
            if bytes(buffer[: len(PREFACE)]) != PREFACE:
                return self._close()
            del buffer[: len(PREFACE)]
            self._preface = True

        updates = 0
        while not self._closing:
            try:
                frame = Pyjo.HTTP2.Frame.parse(buffer, Pyjo.HTTP2.Frame.MIN_FRAME_SIZE)
            except Pyjo.HTTP2.Frame.Error as e:
                if e.stream:
                    self._reset(e.stream, e.code, e.message)
                    continue
                return self.goaway(e.code, e.message)
            if frame is None:
                break
            updates += self._frame(frame)

        # The DATA frames of a stream of this chunk go to its request at once, as the parser of a request costs the
        # same for each call, whatever the size of its data, and HTTP/2 splits a body in frames of 16 KiB
        windows = bytearray()
        for stream in list(self._inbox.values()):
            windows += self._flush(stream)
        self._inbox = {}

        # The streams are written once for a chunk that has let the windows grow, whatever the number of its frames, as
        # each of them, of 13 octets, would go through all the streams of the connection otherwise
        if self._grown and not self._closing:
            self._grown = False
            for stream in list(self._streams.values()):
                self._write(stream)

        # The flow control of the connection and of the streams gives back what has been read, in one write
        if updates and not self._closing:
            windows += Pyjo.HTTP2.Frame.new(type=WINDOW_UPDATE, increment=updates).to_bytes()
            self._recv_window += updates
        if windows and not self._closing:
            self._send(bytes(windows))

    # A transaction that is aborted resets its stream, which the resets of the client do not count, and the other
    # streams go on
    def _abort(self, stream: dict[str, Any]) -> None:
        if stream.get('ended'):
            return
        self._trace(f'Stream {stream["id"]} aborted')
        self._send(Pyjo.HTTP2.Frame.new(type=RST_STREAM, stream=stream['id'], error=CANCEL).to_bytes())
        self._end(stream)

    # The window of a stream whose body waits for its action, which it gets back once the action has taken it
    def _backpressure(self, stream: dict[str, Any], full: bool) -> None:
        stream['paused'] = full
        if full or not (withheld := stream.pop('withheld', 0)) or stream['remote'] or self._closing:
            return
        stream['recv_window'] += withheld
        self._send(Pyjo.HTTP2.Frame.new(type=WINDOW_UPDATE, stream=stream['id'], increment=withheld).to_bytes())

    def _body(self, stream: dict[str, Any], data: bytes, end: bool) -> None:
        stream['received'] += len(data)

        # The frames of a WebSocket, and those that come before the response of its handshake, which wait for it, and with
        # them the window of the stream, so that a client cannot send more than the window until the action answers
        if stream.get('upgraded'):
            if data:
                self._read_websocket(stream, data)
            if end:
                self._write(stream)
            return
        if stream.get('ws') is not None:
            stream.setdefault('early', bytearray()).extend(data)
            stream['paused'] = True
            return

        tx: Pyjo.Transaction.HTTP.object = stream['tx']
        parse = tx._in_context  # pyright: ignore[reportPrivateUsage]

        # The rest of a request whose transaction runs already, as one that is too large, is counted and discarded, but
        # the body of one that streams into its action
        if stream.get('dispatched') and not tx.stream_request:
            pass
        elif stream['chunked']:
            if data:
                parse(tx.req.parse, f'{len(data):x}\r\n'.encode() + data + b'\r\n')
            if end:
                parse(tx.req.parse, b'0\r\n\r\n')
        elif data:
            parse(tx.req.parse, data)

        # The length of the content and the DATA frames have to agree
        if (length := stream['length']) is not None and (
            stream['received'] > length or (end and stream['received'] != length)
        ):
            return self._reset(stream['id'], PROTOCOL_ERROR, f'Content-Length {length} of {stream["received"]} octets')

        if end:
            stream['remote'] = True

        # A request that is whole, or that has an error, as one that is too large, which is answered at once
        if not stream.get('dispatched') and (end or tx.req.error):
            self._request(stream)

    # The end of the connection once what has been written is, and after the last response of a GOAWAY without an
    # error, with what the client still sends read and discarded until it closes, as _linger of the daemon does for
    # HTTP/1.1, as a close with unread data, as the WINDOW_UPDATE frames that the client sends for the last response,
    # resets the connection, which loses the response on Windows
    def _close(self, linger: bool = False) -> None:
        self._closing = True
        if (daemon := self._daemon()) is None or (stream := daemon.ioloop.stream(self.id)) is None:
            return
        if not linger:
            return stream.close_gracefully()
        ref, id = weakref.ref(daemon), self.id

        def written(*args: Any) -> None:
            if (daemon := ref()) is not None:
                daemon._linger(id)  # pyright: ignore[reportPrivateUsage]

        if stream.is_writing:
            stream.once('drain', written)
        else:
            written()

    # The frames that cost the server work without data, and the streams that are reset, in 10 seconds
    def _count(self, kind: str, max: int) -> bool:
        now = time.monotonic()
        count = self._counts.setdefault(kind, [now, 0])
        if now - count[0] > 10:
            count[0], count[1] = now, 0
        count[1] += 1
        if count[1] <= max:
            return True
        self.goaway(ENHANCE_YOUR_CALM, f'Too many {kind}')
        return False

    def _data(self, frame: Pyjo.HTTP2.Frame.object) -> None:
        # The connection counts every DATA frame against its window, also of a stream that is gone
        if frame.length > self._recv_window:
            return self.goaway(FLOW_CONTROL_ERROR, f'DATA frame of {frame.length} octets over the window')
        self._recv_window -= frame.length
        if not frame.length and not frame.end_stream and not self._count('empty frames', self.max_control_frames):
            return

        if (stream := self._streams.get(frame.stream)) is None:
            if frame.stream > self._last_stream:
                return self.goaway(PROTOCOL_ERROR, f'DATA frame on idle stream {frame.stream}')
            # The rest of a WebSocket that the server has closed, as its answer to the close frame of the server
            if frame.stream in self._closed:
                if frame.end_stream:
                    del self._closed[frame.stream]
                return
            return self._reset(frame.stream, STREAM_CLOSED, f'DATA frame on closed stream {frame.stream}')
        if stream['remote']:
            return self._reset(frame.stream, STREAM_CLOSED, f'DATA frame on half-closed stream {frame.stream}')
        if frame.length > stream['recv_window']:
            return self._reset(frame.stream, FLOW_CONTROL_ERROR, f'DATA frame over the window of stream {frame.stream}')
        stream['recv_window'] -= frame.length
        if frame.length:
            stream['active'] = time.monotonic()

        # The data of the stream waits for the end of the chunk, and its end too, after it
        stream.setdefault('inbox', []).append(frame.data)
        stream['consumed'] = stream.get('consumed', 0) + frame.length
        if frame.end_stream:
            stream['remote'] = stream['inbox_end'] = True
        self._inbox[frame.stream] = stream

    # The fields of headers, without those of a connection, which HTTP/2 has none of
    @staticmethod
    def _fields(headers: Pyjo.Headers.object) -> list[tuple[str, str]]:
        return [(name.lower(), value) for name, value in headers.to_list() if name.lower() not in _CONNECTION]

    # The data of a stream that the chunk had, to its request, and the WINDOW_UPDATE frame of the stream that gives back
    # what has been read, while the stream goes on
    def _flush(self, stream: dict[str, Any]) -> bytes:
        parts = stream.pop('inbox', None)
        end = stream.pop('inbox_end', False)
        consumed = stream.pop('consumed', 0)
        if parts is None or stream.get('ended'):
            return b''
        self._body(stream, b''.join(parts) if len(parts) > 1 else parts[0], end)
        if not consumed or end or stream.get('ended'):
            return b''
        if stream.get('paused'):
            stream['withheld'] = stream.get('withheld', 0) + consumed
            return b''
        stream['recv_window'] += consumed
        return Pyjo.HTTP2.Frame.new(type=WINDOW_UPDATE, stream=stream['id'], increment=consumed).to_bytes()

    def _end(self, stream: dict[str, Any]) -> None:
        # Once, as the transaction of a stream that is reset or whose connection closes is finished too
        if stream.get('ended'):
            return
        stream['ended'] = True
        self._streams.pop(stream['id'], None)
        if (tx := stream.get('tx')) is not None:
            if (resume := stream.get('resume')) is not None:
                tx.unsubscribe('resume', resume)
            tx.closed()
        # The WebSocket of a handshake that has failed, or whose response has not been written
        if (ws := stream.pop('ws', None)) is not None:
            ws.closed()

        if self._closing:
            return
        if self._goaway and not self._streams:
            return self._close(linger=True)
        if not self._streams and (daemon := self._daemon()) is not None:
            self._unwatch()
            if (handle := daemon.ioloop.stream(self.id)) is not None:
                handle.timeout = daemon.keep_alive_timeout

    def _frame(self, frame: Pyjo.HTTP2.Frame.object) -> int:
        type = frame.type

        # The first frame of the client is its SETTINGS
        if not self._settings:
            if type != SETTINGS or frame.ack:
                self.goaway(PROTOCOL_ERROR, 'First frame is not SETTINGS')
                return 0
            self._settings = True

        # A field block goes on in CONTINUATION frames of its stream, and nothing else
        if (block := self._block) is not None:
            if type != CONTINUATION or frame.stream != block['stream']:
                self.goaway(PROTOCOL_ERROR, f'{Pyjo.HTTP2.Frame.TYPES.get(type, type)} frame in a field block')
                return 0
            block['data'] += frame.data
            block['frames'] += 1
            if len(block['data']) > self.max_header_list_size or block['frames'] > 100:
                self.goaway(ENHANCE_YOUR_CALM, f'Field block of stream {frame.stream} too large')
                return 0
            if frame.end_headers:
                self._block = None
                self._headers(block['stream'], bytes(block['data']), block['end'])
            return 0

        if type == DATA:
            self._data(frame)
            return frame.length
        if type == HEADERS:
            if frame.end_headers:
                self._headers(frame.stream, frame.data, frame.end_stream)
            else:
                self._block = {
                    'stream': frame.stream,
                    'data': bytearray(frame.data),
                    'end': frame.end_stream,
                    'frames': 1,
                }
        elif type == SETTINGS:
            if frame.ack or self._count('control frames', self.max_control_frames):
                self._settings_frame(frame)
        elif type == PING:
            if self._count('control frames', self.max_control_frames) and not frame.ack:
                self._send(Pyjo.HTTP2.Frame.new(type=PING, flags=Pyjo.HTTP2.Frame.ACK, data=frame.data).to_bytes())
        elif type == WINDOW_UPDATE:
            self._window_update(frame)
        elif type == RST_STREAM:
            self._rst_stream(frame)
        # A GOAWAY of the client asks the server to start no streams, which it never does, and nothing else, as RFC 9113
        # 6.8 says, so that the streams in progress end and PING frames are answered until the client closes the
        # connection, or its timeout
        elif type == GOAWAY:
            self._count('control frames', self.max_control_frames)
        elif type == PRIORITY:
            self._count('control frames', self.max_control_frames)
        elif type == PUSH_PROMISE:
            self.goaway(PROTOCOL_ERROR, 'PUSH_PROMISE frame of a client')
        elif type == CONTINUATION:
            self.goaway(PROTOCOL_ERROR, f'CONTINUATION frame without a field block on stream {frame.stream}')
        return 0

    def _headers(self, id: int, block: bytes, end: bool) -> None:
        # The block is decoded first, as the dynamic table of the decoder has to follow every block of the client
        too_large = False
        try:
            fields = self._decoder.decode(block)
        except Pyjo.HTTP2.HPACK.Error as e:
            if e.compression:
                return self.goaway(Pyjo.HTTP2.Frame.COMPRESSION_ERROR, e.message)
            fields, too_large = [], True

        # Trailers of a request, which end its stream, in the trailers of its content, as those of chunked content are
        if (current := self._streams.get(id)) is not None:
            if current['remote'] or not end:
                return self._reset(id, PROTOCOL_ERROR, f'HEADERS frame on stream {id} without the end of the stream')
            if any(not self._field(name, value) for name, value in fields):
                return self._reset(id, PROTOCOL_ERROR, f'Malformed trailers on stream {id}')
            if (window := self._flush(current)) and not current.get('ended'):
                self._send(window)
            self._inbox.pop(id, None)
            tx: Pyjo.Transaction.HTTP.object = current['tx']
            if not current.get('dispatched') or tx.stream_request:
                # Trailers that are too large are answered as headers that are, without the action
                if too_large and not current.get('dispatched'):
                    tx.res.code = 431
                    current['remote'] = True
                    return self._respond(current)
                for name, value in fields:
                    tx.req.content.trailers.add(name, value)
            return self._body(current, b'', True)

        if id % 2 == 0 or id <= self._last_stream:
            if id % 2 == 0 or id > self._last_stream:
                return self.goaway(PROTOCOL_ERROR, f'HEADERS frame on stream {id}')
            return self.goaway(STREAM_CLOSED, f'HEADERS frame on closed stream {id}')
        self._last_stream = id

        # No new stream after GOAWAY, and none over the limit, until the transactions end
        if self._goaway:
            return self._reset(id, REFUSED_STREAM)
        if len(self._streams) >= self.max_streams:
            return self._reset(id, REFUSED_STREAM, f'Stream {id} over {self.max_streams} streams')

        if (daemon := self._daemon()) is None:
            return
        stream: dict[str, Any] = {
            'id': id,
            'remote': end,
            'received': 0,
            'recv_window': _STREAM_WINDOW,
            'send_window': self._initial_window,
            'active': time.monotonic(),
        }

        # The connection that was kept alive has no timeout of its own while it has streams, as the inactivity timeout
        # of each, of its transaction, as of a long poll, or of the server, ends the stream, and the connection without
        # streams has its timeout of keep-alive again
        if not self._streams and (handle := daemon.ioloop.stream(self.id)) is not None:
            handle.timeout = 0
        self._streams[id] = stream
        tx = stream['tx'] = self._build_tx(daemon)
        ref = weakref.ref(self)

        def abort(tx: Any) -> None:
            if (this := ref()) is not None:
                this._abort(stream)

        def inactivity_timeout(tx: Any) -> None:
            if (this := ref()) is not None and not stream.get('ended'):
                stream['active'] = time.monotonic()
                this._watch()

        tx.on('abort', abort)
        tx.on('inactivity_timeout', inactivity_timeout)
        self._watch()

        if too_large:
            tx.res.code = 431
            stream['remote'] = True
            return self._respond(stream)

        if (environ := self._environ(fields)) is None:
            return self._reset(id, PROTOCOL_ERROR, f'Malformed request on stream {id}')
        env, scheme, protocol, target = environ

        # The extended CONNECT of a WebSocket is its handshake, as of HTTP/1.1, so that the routes and the applications
        # take it as one, and the stream carries its frames; another protocol is not one the server speaks
        if protocol is not None:
            if protocol != 'websocket':
                tx.res.code = 501
                return self._respond(stream)
            env.pop('CONTENT_LENGTH', None)
            env.update(REQUEST_METHOD='GET', HTTP_UPGRADE='websocket', HTTP_CONNECTION='Upgrade')
            stream['websocket'] = True
        stream['length'] = int(env['CONTENT_LENGTH']) if env.get('CONTENT_LENGTH') else None
        stream['chunked'] = stream['length'] is None and not end and not stream.get('websocket')
        if stream['chunked']:
            env['HTTP_TRANSFER_ENCODING'] = 'chunked'
        tx.req.parse(env)
        tx.req._target = target  # pyright: ignore[reportPrivateUsage]

        # The scheme of the request, where the environment of CGI has the protocol of SERVER_PROTOCOL
        tx.req.url.base.scheme = scheme

        # The last of the streams that the server takes, after which the connection ends
        self._requests += 1
        if self._requests >= (1000 if daemon.max_requests is None else daemon.max_requests):
            self.goaway()
        if end:
            if stream['length']:
                return self._reset(id, PROTOCOL_ERROR, f'Content-Length {stream["length"]} of 0 octets')
            self._request(stream)

        # A request whose body streams into its action, which the application has chosen in the event body of its
        # content, and a WebSocket handshake, run once their headers are complete
        elif tx.stream_request or stream.get('websocket'):
            self._request(stream)

    def _build_tx(self, daemon: 'Pyjo.Server.Daemon.object') -> Pyjo.Transaction.HTTP.object:
        tx = daemon.build_tx()
        tx.connection = self.id
        c = daemon._connections.get(self.id, {})  # pyright: ignore[reportPrivateUsage]
        tx.management = daemon._management(c)  # pyright: ignore[reportPrivateUsage]
        # The context of contextvars of the request is a copy of the one of the connection, as with HTTP/1.1
        if (context := c.get('context')) is not None:
            tx._context = context.copy()  # pyright: ignore[reportPrivateUsage]
        # Unlike Mojolicious: Pyjoyment names itself
        tx.res.headers.server = 'Pyjoyment (Python)'
        if (handle := daemon.ioloop.stream(self.id)) is not None:
            try:
                local, remote = handle.handle.getsockname(), handle.handle.getpeername()
            except OSError:
                local = remote = None
            if isinstance(local, tuple) and isinstance(remote, tuple):
                address = cast(str, remote[0])
                tx.local_address, tx.local_port = local[0], local[1]
                daemon._remote_address(tx, address)  # pyright: ignore[reportPrivateUsage]
                tx.remote_port = remote[1]
        return tx

    # The environment of CGI that Pyjo.Message.Request parses, of the pseudo-headers and the headers of a request, or
    # None for a request that HTTP/2 calls malformed
    def _environ(self, fields: list[tuple[str, str]]) -> tuple[dict[str, str], str, str | None, str | None] | None:
        pseudo: dict[str, str] = {}
        headers: dict[str, list[str]] = {}
        for name, value in fields:
            if name.startswith(':'):
                if headers or name not in _PSEUDO or name in pseudo or not _PSEUDO[name].fullmatch(value):
                    return None
                pseudo[name] = value
                continue
            if not self._field(name, value):
                return None
            headers.setdefault(name, []).append(value)

        # The extended CONNECT of RFC 8441 has a scheme and a path, as any other request but CONNECT
        method = pseudo.get(':method')
        protocol = pseudo.get(':protocol')
        if method is None or (protocol is not None and method != 'CONNECT'):
            return None
        if any(not AUTHORITY_RE.fullmatch(host) for host in headers.get('host', ())):
            return None
        target = pseudo.get(':path', '')
        if method != 'CONNECT' or protocol is not None:
            if ':scheme' not in pseudo or not (target.startswith('/') or target == '*' and method == 'OPTIONS'):
                return None
        path, _, query = target.partition('?')
        env = {
            'REQUEST_METHOD': method,
            'PATH_INFO': url_unescape(path),
            'QUERY_STRING': query,
            'SERVER_PROTOCOL': 'HTTP/2',
        }
        if pseudo.get(':scheme') == 'https':
            env['HTTPS'] = 'on'
        if authority := pseudo.get(':authority'):
            env['HTTP_HOST'] = authority

        # The crumbs of a cookie, which HTTP/2 lets a client send apart, are one header again. A name with an underscore
        # is left out, as nginx does, since it would be the one with a dash, as x_forwarded_for that a client sends
        # through a proxy that sets X-Forwarded-For
        for name, values in headers.items():
            if '_' in name:
                continue
            key = 'HTTP_' + name.upper().replace('-', '_')
            env.setdefault(key, ('; ' if name == 'cookie' else ', ').join(values))
        if 'HTTP_CONTENT_LENGTH' in env:
            length = env.pop('HTTP_CONTENT_LENGTH')
            if not re.fullmatch(r'[0-9]{1,1024}', length):
                return None
            env['CONTENT_LENGTH'] = length
        if 'HTTP_CONTENT_TYPE' in env:
            env['CONTENT_TYPE'] = env.pop('HTTP_CONTENT_TYPE')
        return env, pseudo.get(':scheme', 'http').lower(), protocol, pseudo.get(':path')

    # A field of headers or trailers, which HTTP/2 has in lowercase, without pseudo-headers and those of a connection
    @staticmethod
    def _field(name: str, value: str) -> bool:
        return not (
            not is_valid(name, value)
            or name.startswith(':')
            or name != name.lower()
            or name in _CONNECTION
            or (name == 'te' and value != 'trailers')
        )

    def _request(self, stream: dict[str, Any]) -> None:
        stream['dispatched'] = True
        if (daemon := self._daemon()) is None:
            return
        tx: Pyjo.Transaction.HTTP.object = stream['tx']
        if error := tx.req.error:
            self._trace(error['message'])

        # Bad requests never reach the application
        if tx.req._bad:  # pyright: ignore[reportPrivateUsage]
            tx.res.code = 400
            return self._respond(stream)

        ref = weakref.ref(self)

        # The response is written once the transaction is resumed, as the content of a response can come later
        def resume(tx: Any) -> None:
            stream['resumed'] = True
            if (this := ref()) is not None:
                this._write(stream)

        stream['resume'] = resume
        tx.on('resume', resume)

        # A body that streams into its action, whose chunks wait for it, keeps the window of the stream until the
        # action takes them, by its id, as the content of the request refers to the stream
        if tx.stream_request:
            id = stream['id']

            def backpressure(content: Any, full: bool) -> None:
                if (this := ref()) is not None and (current := this._streams.get(id)) is not None:
                    this._backpressure(current, full)

            tx.req.content.on('backpressure', backpressure)

        # WebSocket, whose handshake succeeds with a 101, as of HTTP/1.1, which the stream answers with a 200
        if stream.get('websocket') and tx.req.is_handshake:
            ws = stream['ws'] = Pyjo.Transaction.WebSocket.new(handshake=tx)

            # The inactivity timeout and the abort of the WebSocket are the ones of its stream, also as its action sets
            # them before the response of its handshake
            def abort(ws: Any) -> None:
                if (this := ref()) is not None:
                    this._abort(stream)

            def inactivity_timeout(ws: Any) -> None:
                if (this := ref()) is not None and not stream.get('ended'):
                    stream['active'] = time.monotonic()
                    this._watch()

            ws.on('abort', abort)
            ws.on('inactivity_timeout', inactivity_timeout)
            tx._in_context(daemon.emit, 'request', server_handshake(ws))  # pyright: ignore[reportPrivateUsage]

        # HTTP
        else:
            tx._in_context(daemon.emit, 'request', tx)  # pyright: ignore[reportPrivateUsage]
        self._write(stream)

    def _reset(self, id: int, error: int, message: str = '') -> None:
        # A stream that the server resets counts as one that the client resets, as of MadeYouReset, and its transaction
        # ends now, as its slot is free only then
        if message:
            self._trace(message)
        if not self._count('resets', self.max_resets):
            return
        self._send(Pyjo.HTTP2.Frame.new(type=RST_STREAM, stream=id, error=error).to_bytes())
        if (stream := self._streams.get(id)) is not None:
            self._end(stream)

    def _respond(self, stream: dict[str, Any]) -> None:
        stream['resumed'] = True
        self._write(stream)

    def _rst_stream(self, frame: Pyjo.HTTP2.Frame.object) -> None:
        if frame.stream > self._last_stream:
            return self.goaway(PROTOCOL_ERROR, f'RST_STREAM frame on idle stream {frame.stream}')
        if not self._count('resets', self.max_resets):
            return
        if (stream := self._streams.get(frame.stream)) is not None:
            self._end(stream)

    def _send(self, data: bytes, cb: Any = None) -> None:
        if (daemon := self._daemon()) is not None and (stream := daemon.ioloop.stream(self.id)) is not None:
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
            elif identifier == SETTINGS_INITIAL_WINDOW_SIZE:
                window = value

        # The last of the initial windows, as a frame can have thousands of them, each for all the streams
        if delta := window - self._initial_window:
            self._initial_window = window
            for stream in self._streams.values():
                stream['send_window'] += delta
                if stream['send_window'] > MAX_WINDOW_SIZE:
                    return self.goaway(FLOW_CONTROL_ERROR, 'SETTINGS_INITIAL_WINDOW_SIZE over the window')
            self._grown = True
        self._send(Pyjo.HTTP2.Frame.new(type=SETTINGS, flags=Pyjo.HTTP2.Frame.ACK).to_bytes())

    def _trace(self, message: str) -> None:
        if (daemon := self._daemon()) is not None:
            daemon.app.log.trace(message)

    # The streams that make no progress for the timeout of the connection are reset, as of a client that keeps the window
    # of a response closed and the connection alive with other frames, which the timeout of the connection does not see
    # The inactivity timeout of a stream, of its transaction, or of the server
    def _timeout(self, stream: dict[str, Any], daemon: 'Pyjo.Server.Daemon.object') -> float:
        tx: Pyjo.Transaction.HTTP.object | None = stream.get('tx')
        if tx is not None and (timeout := tx.inactivity_timeout) is not None:
            return timeout
        return daemon.inactivity_timeout

    def _idle(self) -> None:
        if (daemon := self._daemon()) is None:
            return
        now = time.monotonic()
        for stream in list(self._streams.values()):
            if (timeout := self._timeout(stream, daemon)) and now - stream['active'] >= timeout:
                self._trace(f'Inactivity timeout of stream {stream["id"]} (see FAQ for more)')
                self._send(Pyjo.HTTP2.Frame.new(type=RST_STREAM, stream=stream['id'], error=CANCEL).to_bytes())
                self._end(stream)

    def _unwatch(self) -> None:
        if (timer := self._timer) is not None:
            self._timer = None
            if (daemon := self._daemon()) is not None:
                daemon.ioloop.remove(timer)

    # A timer of the inactivity timeouts of the streams, which checks them at a quarter of the shortest one, and at
    # least each second
    def _watch(self) -> None:
        if (daemon := self._daemon()) is None:
            return
        timeouts = [timeout for stream in self._streams.values() if (timeout := self._timeout(stream, daemon)) > 0]
        if not timeouts:
            return self._unwatch()
        interval = min(1.0, min(timeouts) / 4)
        if self._timer is not None and self._interval <= interval:
            return
        self._unwatch()
        ref = weakref.ref(self)

        def idle(loop: Any) -> None:
            if (this := ref()) is not None:
                this._idle()

        self._interval = interval
        self._timer = daemon.ioloop.recurring(interval, idle)

    def _window_update(self, frame: Pyjo.HTTP2.Frame.object) -> None:
        if not frame.stream:
            self._send_window += frame.increment
            if self._send_window > MAX_WINDOW_SIZE:
                return self.goaway(FLOW_CONTROL_ERROR, 'WINDOW_UPDATE frame over the window of the connection')
            self._grown = True
            return
        if (stream := self._streams.get(frame.stream)) is None:
            if frame.stream > self._last_stream:
                return self.goaway(PROTOCOL_ERROR, f'WINDOW_UPDATE frame on idle stream {frame.stream}')
            return
        stream['send_window'] += frame.increment
        if stream['send_window'] > MAX_WINDOW_SIZE:
            return self._reset(
                frame.stream, FLOW_CONTROL_ERROR, f'WINDOW_UPDATE frame over the window of stream {frame.stream}'
            )
        self._grown = True

    def _write(self, stream: dict[str, Any]) -> None:
        # Protect from resume event recursion, and a stream waits for the window of its flow control
        if not stream.get('resumed') or stream.get('ended') or stream.get('writing') or stream.get('local'):
            return
        stream['writing'] = True
        try:
            self._write_frames(stream)
        finally:
            stream['writing'] = False

    def _write_frames(self, stream: dict[str, Any]) -> None:
        if stream.get('upgraded'):
            return self._write_websocket(stream)
        if stream.get('upgrading'):
            return
        tx: Pyjo.Transaction.HTTP.object = stream['tx']
        res = tx.res
        id = stream['id']
        ref = weakref.ref(self)

        # Response headers, with the status as a pseudo-header
        if 'offset' not in stream:
            res.fix_headers()

            # The 101 of a WebSocket handshake is a 200 of the extended CONNECT, whose stream goes on with the WebSocket
            # once it is written, as the daemon upgrades a connection of HTTP/1.1, after the action has subscribed to
            # the messages that the client has sent before it
            if stream.get('ws') is not None and res.code == 101:
                stream['upgrading'] = True
                fields = [(':status', '200')]
                left_out = _HANDSHAKE if not tx.req.headers.sec_websocket_key else {'content-length'}
                fields += [field for field in self._fields(res.headers) if field[0] not in left_out]
                frames = Pyjo.HTTP2.Frame.split_headers(id, self._encoder.encode(fields), max_size=self._max_frame_size)

                def upgrade(handle: Any) -> None:
                    if (this := ref()) is not None and not stream.get('ended'):
                        this._upgrade(stream)

                return self._send(b''.join(frame.to_bytes() for frame in frames), upgrade)
            fields = [(':status', str(res.code or 404)), *self._fields(res.headers)]
            if stream.get('websocket'):
                fields = [field for field in fields if field[0] != 'sec-websocket-accept']
            empty = tx.is_empty or res.code == 431

            # A response without a body ends with its headers, which its trailers join, as the Trailers-Only response
            # of gRPC
            if not empty and not res.content.is_dynamic and not res.body_size:
                empty = True
                fields += self._fields(res.content.trailers)
            frames = Pyjo.HTTP2.Frame.split_headers(
                id, self._encoder.encode(fields), max_size=self._max_frame_size, end_stream=empty
            )
            self._send(b''.join(frame.to_bytes() for frame in frames))
            stream['offset'] = 0
            stream['active'] = time.monotonic()
            stream['pending'] = b''
            stream['unchunk'] = _Unchunk() if res.content.is_chunked else None
            if empty:
                return self._finish(stream)

        # Response body, as much as the windows let through
        if not len(stream['pending']):
            chunk = res.get_body_chunk(stream['offset'])

            # No content yet, the resume event comes when there is some
            if chunk is None:
                return

            # Never more than announced, since files might still be growing, and no end of a body with less of it, as in
            # Pyjo.Transaction.HTTP
            length = None if stream['unchunk'] is not None else res.content._number(res.headers.content_length)  # pyright: ignore[reportPrivateUsage]
            if length is not None:
                chunk = chunk[: length - stream['offset']]
            stream['offset'] += len(chunk)
            if not len(chunk) and length is not None and stream['offset'] < length:
                res.error = {'message': 'Premature end of body'}
                return self._reset(id, Pyjo.HTTP2.Frame.INTERNAL_ERROR, f'Premature end of body on stream {id}')
            if not len(chunk):
                self._send(
                    self._trailers(stream) or Pyjo.HTTP2.Frame.new(type=DATA, stream=id, flags=END_STREAM).to_bytes()
                )
                return self._finish(stream)
            data = stream['unchunk'].parse(chunk) if stream['unchunk'] is not None else chunk
            if stream['unchunk'] is not None and stream['unchunk'].finished:
                stream['pending'], stream['last'] = data, True
            else:
                stream['pending'] = data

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
        if len(data):
            stream['active'] = time.monotonic()
        if end:
            self._send(frames + trailers)
            return self._finish(stream)

        # The next chunk once these are written, as the stream of the connection drains
        def written(handle: Any) -> None:
            if (this := ref()) is not None:
                this._write(stream)

        if len(stream['pending']):
            return self._send(frames)
        self._send(frames, written)

    # The trailers of a response, as the HEADERS frames that end its stream, or nothing without them
    def _trailers(self, stream: dict[str, Any]) -> bytes:
        tx: Pyjo.Transaction.HTTP.object = stream['tx']
        if not (fields := self._fields(tx.res.content.trailers)):
            return b''
        frames = Pyjo.HTTP2.Frame.split_headers(
            stream['id'], self._encoder.encode(fields), max_size=self._max_frame_size, end_stream=True
        )
        return b''.join(frame.to_bytes() for frame in frames)

    # The WebSocket of a handshake that has succeeded, which takes the stream, as the daemon upgrades a connection of
    # HTTP/1.1, with the frames that the client has sent before the response
    def _upgrade(self, stream: dict[str, Any]) -> None:
        tx: Pyjo.Transaction.HTTP.object = stream['tx']
        ws: Pyjo.Transaction.WebSocket.object = stream.pop('ws')
        if (resume := stream.pop('resume', None)) is not None:
            tx.unsubscribe('resume', resume)
        tx.closed()
        ws.established = True
        stream.update(tx=ws, upgraded=True, offset=0, pending=b'', active=time.monotonic())
        ref = weakref.ref(self)

        def resume(ws: Any) -> None:
            if (this := ref()) is not None:
                this._write(stream)

        stream['resume'] = resume
        ws.on('resume', resume)
        self._watch()
        if early := stream.pop('early', None):
            self._read_websocket(stream, bytes(early))
        self._write(stream)

    # The messages of a WebSocket, whose rest waits for other events, as in Pyjo.Server.Daemon, and with it the window of the
    # stream and its end
    def _read_websocket(self, stream: dict[str, Any], data: bytes) -> None:
        ws: Pyjo.Transaction.WebSocket.object = stream['tx']
        if stream.get('reading'):
            ws._read += data  # pyright: ignore[reportPrivateUsage]
            return
        ws.server_read(data)
        if stream.get('ended'):
            return
        if not ws._pending:  # pyright: ignore[reportPrivateUsage]
            if stream.get('paused'):
                self._backpressure(stream, False)
                if stream['remote']:
                    self._write(stream)
            return
        stream['paused'] = True
        if (daemon := self._daemon()) is None:
            return
        stream['reading'] = True
        ref = weakref.ref(self)

        def read(loop: Any) -> None:
            if (this := ref()) is not None and not stream.get('ended'):
                stream['reading'] = False
                this._read_websocket(stream, b'')

        loop = daemon.ioloop
        ws._when_received(lambda: loop.timer(0, read))  # pyright: ignore[reportPrivateUsage]

    # The frames of a WebSocket, as much as the windows let through, and the end of its stream once it has finished, or
    # once the client has ended its side without the close frame, as a connection of HTTP/1.1 that is closed
    def _write_websocket(self, stream: dict[str, Any]) -> None:
        ws: Pyjo.Transaction.WebSocket.object = stream['tx']
        id = stream['id']
        if not len(stream['pending']):
            stream['pending'] = ws.server_write()
        if not len(stream['pending']):
            if ws.is_finished or (stream['remote'] and not stream.get('reading')):
                self._send(Pyjo.HTTP2.Frame.new(type=DATA, stream=id, flags=END_STREAM).to_bytes())
                stream['local'] = True
                if not stream['remote']:
                    self._closed[id] = None
                    while len(self._closed) > self.max_streams:
                        del self._closed[next(iter(self._closed))]
                self._end(stream)
            return

        window = min(self._send_window, stream['send_window'])
        if window <= 0:
            return
        pending = memoryview(stream['pending'])
        data, stream['pending'] = pending[:window], pending[window:]
        frames = Pyjo.HTTP2.Frame.data_frames(id, data, self._max_frame_size)
        self._send_window -= len(data)
        stream['send_window'] -= len(data)
        stream['active'] = time.monotonic()
        if len(stream['pending']):
            return self._send(frames)

        # The next frames once these are written, as the stream of the connection drains, which the drain event of the
        # WebSocket waits for, and its end after its close frame, with one drain callback at a time
        if stream.get('draining'):
            return self._send(frames)
        stream['draining'] = True
        ref = weakref.ref(self)

        def written(handle: Any) -> None:
            stream['draining'] = False
            if (this := ref()) is not None:
                this._write(stream)

        self._send(frames, written)

    def _finish(self, stream: dict[str, Any]) -> None:
        # The response has ended; a request that goes on is reset, so that the client stops sending it
        stream['local'] = True
        if not stream['remote']:
            self._send(Pyjo.HTTP2.Frame.new(type=RST_STREAM, stream=stream['id'], error=NO_ERROR).to_bytes())
        self._end(stream)


# Chunked content without its framing, as in Pyjo.Server.FastCGI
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


new = Pyjo_Server_HTTP2.new
object = Pyjo_Server_HTTP2
HTTP2 = Pyjo_Server_HTTP2
