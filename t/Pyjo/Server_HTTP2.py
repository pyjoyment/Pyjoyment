import Pyjo.Exception
import Pyjo.HTTP2.Frame
import Pyjo.HTTP2.HPACK
import Pyjo.IOLoop
import Pyjo.IOLoop.TLS
import Pyjo.JSON
import Pyjo.Promise
import Pyjo.Server.Daemon
import Pyjo.UserAgent
import Pyjoyment

from Pyjo.HTTP2.Frame import (
    CANCEL,
    COMPRESSION_ERROR,
    CONTINUATION,
    DATA,
    END_HEADERS,
    END_STREAM,
    ENHANCE_YOUR_CALM,
    FLOW_CONTROL_ERROR,
    FRAME_SIZE_ERROR,
    GOAWAY,
    HEADERS,
    INTERNAL_ERROR,
    MAX_WINDOW_SIZE,
    NO_ERROR,
    PING,
    PREFACE,
    PROTOCOL_ERROR,
    REFUSED_STREAM,
    RST_STREAM,
    SETTINGS,
    SETTINGS_ENABLE_CONNECT_PROTOCOL,
    SETTINGS_INITIAL_WINDOW_SIZE,
    SETTINGS_MAX_CONCURRENT_STREAMS,
    SETTINGS_MAX_HEADER_LIST_SIZE,
    WINDOW_UPDATE,
)
from Pyjo.Test import *
from Pyjo.WebSocket import WS_CLOSE, WS_PING, WS_TEXT, build_frame, parse_frame

import os
import socket
import struct
import tempfile
import time


# Not in Mojolicious: HTTP/2 in the listen locations of Pyjo.Server.Daemon, which Mojolicious has no server for; the
# client of the test writes the frames of RFC 9113 itself, with Pyjo.HTTP2.Frame and Pyjo.HTTP2.HPACK


def frame(**options):
    return Pyjo.HTTP2.Frame.new(**options).to_bytes()


class Client:
    # A connection to the server, on the event loop that the server runs on, which decodes the field blocks in their
    # order, as HPACK has it, and gives back the windows of the DATA frames that it reads, unless it is told not to
    def __init__(self, preface=True, update=True, **options):
        self.buffer = bytearray()
        self.frames = []
        self.headers = {}
        self.bodies = {}
        self.closed = False
        self.stream = None
        self.update = update
        self.encoder = Pyjo.HTTP2.HPACK.new()
        self.decoder = Pyjo.HTTP2.HPACK.new()
        self._block = None

        # The windows of flow control that the server gives, of the connection and of each stream
        self.window = 65535
        self.windows = {}

        @Pyjo.IOLoop.client(**options)
        def connected(loop, err, stream):
            if err:
                raise Pyjo.Exception.new(err)
            self.stream = stream
            stream.on('read', lambda stream, chunk: self._read(chunk))
            stream.on('close', lambda stream: setattr(self, 'closed', True))

        self.wait(lambda: self.stream is not None)
        if preface:
            self.send(PREFACE + frame(type=SETTINGS))

    def _read(self, chunk):
        self.buffer += chunk
        while (f := Pyjo.HTTP2.Frame.parse(self.buffer, max_size=2**24 - 1)) is not None:
            self.frames.append(f)
            if f.type in (HEADERS, CONTINUATION):
                block = self._block = (self._block or b'') + f.data
                if f.end_headers:
                    self.headers.setdefault(f.stream, []).append(dict(self.decoder.decode(block)))
                    self._block = None
            elif f.type == WINDOW_UPDATE:
                if f.stream:
                    self.windows[f.stream] = self.windows.get(f.stream, 65535) + f.increment
                else:
                    self.window += f.increment
            elif f.type == DATA:
                self.bodies[f.stream] = self.bodies.get(f.stream, b'') + f.data
                if self.update and f.length:
                    self.send(frame(type=WINDOW_UPDATE, increment=f.length))
                    self.send(frame(type=WINDOW_UPDATE, stream=f.stream, increment=f.length))

    @staticmethod
    def wait(done, timeout=10):
        # The event loop runs until the condition is true or the time is up
        interval = Pyjo.IOLoop.recurring(0.01, lambda loop: None)
        try:
            for _ in range(int(timeout / 0.01)):
                if done():
                    return True
                Pyjo.IOLoop.one_tick()
            return bool(done())
        finally:
            Pyjo.IOLoop.remove(interval)

    def send(self, data):
        self.stream.write(data)
        return self

    def request(self, id, fields, body=None, end=True):
        block = self.encoder.encode(fields)
        frames = Pyjo.HTTP2.Frame.split_headers(id, block, end_stream=end and body is None)
        self.send(b''.join(f.to_bytes() for f in frames))
        if body is not None:
            self.data(id, body, end)
        return self

    def data(self, id, body, end=True):
        # DATA frames within the windows that the server gives, waiting for its WINDOW_UPDATE frames
        offset = 0
        while offset < len(body):
            self.wait(lambda: min(self.window, self.windows.get(id, 65535)) > 0 or self.closed)
            if self.closed:
                return self
            size = min(16384, self.window, self.windows.get(id, 65535), len(body) - offset)
            self.window -= size
            self.windows[id] = self.windows.get(id, 65535) - size
            last = end and offset + size >= len(body)
            self.send(frame(type=DATA, stream=id, flags=END_STREAM if last else 0, data=body[offset : offset + size]))
            offset += size
        if not body and end:
            self.send(frame(type=DATA, stream=id, flags=END_STREAM))
        return self

    def get(self, id, path='/hello', headers=(), **options):
        fields = [(':method', 'GET'), (':scheme', 'http'), (':authority', 'example.com'), (':path', path), *headers]
        return self.request(id, fields, **options)

    def ended(self, id):
        return any(f.stream == id and (f.type == RST_STREAM or f.end_stream) for f in self.frames)

    def response(self, id):
        self.wait(lambda: self.ended(id))
        headers = self.headers.get(id, [{}])[0]
        return headers, self.bodies.get(id, b''), self.reset(id)

    def reset(self, id):
        return next((f.error for f in self.frames if f.type == RST_STREAM and f.stream == id), None)

    def goaway(self):
        self.wait(lambda: any(f.type == GOAWAY for f in self.frames) or self.closed)
        return next((f for f in self.frames if f.type == GOAWAY), None)

    def close(self):
        if self.stream is not None:
            self.stream.close()


app = Pyjoyment.new()
app.log.level = 'fatal'
r = app.routes
released = Pyjo.Promise.new()
cancelled = []


@r.get('/hello')
def hello(c):
    c.render(
        json={
            'method': c.req.method,
            'url': c.req.url.to_abs().to_str(),
            'version': c.req.version,
            'cookie': c.req.headers.cookie,
            'agent': c.req.headers.user_agent,
            'remote': c.tx.remote_address,
        }
    )


@r.post('/echo')
def echo(c):
    if c.req.is_limit_exceeded:
        return c.render(text='Too large', status=413)
    c.render(data=c.req.body, format='bin')


@r.get('/big')
def big(c):
    c.render(data=bytes(range(256)) * 1200, format='bin')


@r.get('/chunked')
def chunked(c):
    c.write_chunk(
        b'one ', lambda c: c.write_chunk(b'two ', lambda c: c.write_chunk(b'three', lambda c: c.write_chunk(b'')))
    )


@r.get('/trailers/<kind>')
def trailers(c):
    c.res.trailers.header('Grpc-Status', '0').header('Grpc-Message', 'OK')
    if c.stash('kind') == 'chunked':
        return c.write_chunk(b'one ', lambda c: c.write_chunk(b'two', lambda c: c.write_chunk(b'')))
    c.render(data=b'body' if c.stash('kind') == 'body' else b'', format='bin')


@r.post('/trailers')
def request_trailers(c):
    c.render(
        json={
            'body': c.req.text,
            'trailers': c.req.trailers.to_dict(),
            'header': c.req.headers.header('X-Checksum'),
            'te': c.req.headers.te,
        }
    )


@r.get('/length')
def length(c):
    c.res.headers.content_length = 5
    c.write(c.param('body').encode(), lambda c: c.write(b''))


@r.post('/bidi', {'stream_request': True})
async def bidi(c):
    async for chunk in c.req.content:
        c.write_chunk(chunk)
    c.res.trailers.header('Grpc-Status', '0').header('X-Checksum', c.req.trailers.header('X-Checksum') or '')
    c.write_chunk(b'')


gate = {}


@r.post('/gated', {'stream_request': True})
async def gated(c):
    chunks = aiter(c.req.content)
    gate['promise'] = Pyjo.Promise.new()
    await gate['promise']
    size = 0
    async for chunk in chunks:
        size += len(chunk)
    c.render(text=str(size))


@r.get('/slow')
def slow(c):
    c.render_later()
    Pyjo.IOLoop.timer(0.2, lambda loop: c.render(text='slow'))


@r.get('/poll')
def poll(c):
    c.inactivity_timeout(5)
    c.render_later()
    Pyjo.IOLoop.timer(0.8, lambda loop: c.render(text='polled'))


deadlines = []


@r.get('/deadline', {'request_timeout': 0.2})
async def deadline(c):
    if c.param('stream'):
        c.write_chunk(b'started')
    try:
        await Pyjo.Promise.timer(5)
    finally:
        deadlines.append(c.param('stream') or 'response')


@r.get('/abort')
def abort_(c):
    c.write_chunk(b'started', lambda c: c.tx.abort())


@r.get('/quiet')
def quiet(c):
    c.inactivity_timeout(0)
    c.render_later()
    Pyjo.IOLoop.timer(0.8, lambda loop: c.render(text='quiet'))


@r.get('/wait')
async def wait_(c):
    try:
        await released
        c.render(text='released')
    finally:
        cancelled.append(True)


with Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1'], silent=True) as daemon:
    port = daemon.start().ports()[0]

    with subtest('Settings of the server'):
        client = Client(port=port)
        client.wait(lambda: any(f.type == SETTINGS and f.ack for f in client.frames))
        first = client.frames[0]
        is_ok(first.type, SETTINGS, 'first frame of the server is SETTINGS')
        is_deeply_ok(
            dict(first.settings),
            {
                SETTINGS_MAX_CONCURRENT_STREAMS: 100,
                SETTINGS_INITIAL_WINDOW_SIZE: 1048576,
                SETTINGS_MAX_HEADER_LIST_SIZE: 65536,
                SETTINGS_ENABLE_CONNECT_PROTOCOL: 1,
            },
            'settings',
        )
        client.send(frame(type=PING, data=b'pingpong'))
        client.wait(lambda: any(f.type == PING for f in client.frames))
        ping = next(f for f in client.frames if f.type == PING)
        ok(ping.ack, 'PING acknowledged')
        is_ok(ping.data, b'pingpong', 'same data')
        client.close()

    with subtest('GET'):
        client = Client(port=port)
        client.get(1, headers=[('user-agent', 'Pyjo'), ('cookie', 'a=1'), ('cookie', 'b=2')])
        headers, body, reset = client.response(1)
        is_ok(headers[':status'], '200', 'status')
        is_ok(headers['content-type'], 'application/json;charset=UTF-8', 'content-type')
        is_ok(headers['server'], 'Pyjoyment (Python)', 'server')
        ok('connection' not in headers, 'no Connection')
        is_deeply_ok(
            Pyjo.JSON.decode_json(body),
            {
                'method': 'GET',
                'url': 'http://example.com/hello',
                'version': '2',
                'cookie': 'a=1; b=2',
                'agent': 'Pyjo',
                'remote': '127.0.0.1',
            },
            'request',
        )
        is_ok(reset, None, 'not reset')

        # HEAD, without a body
        client.request(3, [(':method', 'HEAD'), (':scheme', 'http'), (':path', '/hello')])
        headers, body, reset = client.response(3)
        is_ok(headers[':status'], '200', 'status of HEAD')
        is_ok(body, b'', 'no body')
        client.close()

    with subtest('Bodies'):
        client = Client(port=port)
        fields = [(':method', 'POST'), (':scheme', 'http'), (':path', '/echo')]
        client.request(1, [*fields, ('content-length', '11')], body=b'Hello World')
        is_ok(client.response(1)[1], b'Hello World', 'body with Content-Length')
        body = os.urandom(200000)
        client.request(3, fields, body=body)
        headers, received, reset = client.response(3)
        is_ok(headers[':status'], '200', 'status')
        ok(received == body, 'body of 200000 octets without Content-Length, over the windows')
        client.close()

    with subtest('Trailers'):
        client = Client(port=port)
        trailers = {'grpc-status': '0', 'grpc-message': 'OK'}

        def frames(id, type):
            return [f for f in client.frames if f.stream == id and f.type == type]

        # After a chunked body and after one that is not chunked, as the last HEADERS frame
        for id, kind, body in ((1, 'chunked', b'one two'), (3, 'body', b'body')):
            client.get(id, path=f'/trailers/{kind}')
            headers, received, reset = client.response(id)
            is_ok(received, body, f'{kind}: body')
            ok('grpc-status' not in headers and 'transfer-encoding' not in headers, f'{kind}: headers without them')
            is_deeply_ok(client.headers[id][1:], [trailers], f'{kind}: trailers after the body')
            ok(not any(f.end_stream for f in frames(id, DATA)), f'{kind}: no DATA frame ends the stream')
            ok(frames(id, HEADERS)[-1].end_stream, f'{kind}: the trailers end the stream')

        # Trailers-Only, in the HEADERS frame of a response without a body
        client.get(5, path='/trailers/empty')
        headers, received, reset = client.response(5)
        is_ok(headers[':status'], '200', 'empty: status')
        is_ok(headers.get('grpc-status'), '0', 'empty: trailers with the headers')
        is_ok(len(client.headers[5]), 1, 'empty: one field block')
        ok(frames(5, HEADERS)[0].end_stream and not frames(5, DATA), 'empty: the headers end the stream')

        # Trailers of a request, with Content-Length and without, and TE: trailers
        fields = [(':method', 'POST'), (':scheme', 'http'), (':path', '/trailers'), ('te', 'trailers')]
        for id, length in ((7, [('content-length', '5')]), (9, [])):
            client.request(id, [*fields, *length], body=b'Hello', end=False)
            client.request(id, [('x-checksum', 'abc')])
            headers, received, reset = client.response(id)
            is_deeply_ok(
                Pyjo.JSON.decode_json(received),
                {'body': 'Hello', 'trailers': {'x-checksum': 'abc'}, 'header': None, 'te': 'trailers'},
                f'trailers of a request{" with Content-Length" if length else ""}',
            )
        for id, field in ((11, (':path', '/')), (13, ('connection', 'close')), (15, ('Upper', 'case'))):
            client.request(id, fields, body=b'Hello', end=False)
            client.request(id, [field])
            is_ok(client.response(id)[2], PROTOCOL_ERROR, f'malformed trailers {field[0]}')
        client.request(17, fields, body=b'Hello', end=False)
        client.request(17, [(f'x-trailer-{i}', 'a' * 100) for i in range(500)])
        is_ok(client.response(17)[0][':status'], '431', 'trailers over SETTINGS_MAX_HEADER_LIST_SIZE')
        client.get(19)
        is_ok(client.response(19)[0][':status'], '200', 'the connection goes on')
        client.close()

    with subtest('A request whose body streams into its action, both ways at once'):
        client = Client(port=port)
        fields = [(':method', 'POST'), (':scheme', 'http'), (':path', '/bidi')]
        client.request(1, fields, body=b'one ', end=False)
        ok(client.wait(lambda: client.bodies.get(1) == b'one '), 'first chunk answered before the next one')
        client.data(1, b'two', end=True)
        headers, body, reset = client.response(1)
        is_ok((headers[':status'], body, reset), ('200', b'one two', None), 'response')
        is_deeply_ok(client.headers[1][1:], [{'grpc-status': '0', 'x-checksum': ''}], 'trailers of the response')

        # With the trailers of the request, and with Content-Length
        client.request(3, [*fields, ('content-length', '5')], body=b'Hello', end=False)
        client.request(3, [('x-checksum', 'abc')])
        headers, body, reset = client.response(3)
        is_ok(body, b'Hello', 'body with Content-Length')
        is_ok(client.headers[3][-1].get('x-checksum'), 'abc', 'trailers of the request')
        client.close()

    with subtest('Backpressure of a body that streams into its action'):
        client = Client(port=port)
        body = bytes(4 * 1048576)
        client.request(1, [(':method', 'POST'), (':scheme', 'http'), (':path', '/gated')], end=False)
        client.wait(lambda: 'promise' in gate)

        def send(timeout):
            # DATA frames as long as the server gives the window of the stream
            global sent
            while sent < len(body) and client.wait(
                lambda: min(client.window, client.windows.get(1, 65535)) > 0, timeout
            ):
                size = min(16384, client.window, client.windows.get(1, 65535), len(body) - sent)
                client.window -= size
                client.windows[1] = client.windows.get(1, 65535) - size
                last = sent + size >= len(body)
                client.send(frame(type=DATA, stream=1, flags=END_STREAM if last else 0, data=body[sent : sent + size]))
                sent += size

        sent = 0
        send(0.5)
        ok(sent < 2 * 1048576, f'the window of the stream kept while the action does not take the body ({sent})')
        gate.pop('promise').resolve()
        send(10)
        headers, received, reset = client.response(1)
        is_ok((headers[':status'], received, reset), ('200', b'4194304', None), 'whole body once taken')
        client.close()

    with subtest('Request timeout and abort of a stream'):
        client = Client(port=port)
        client.get(1, path='/deadline')
        client.get(3, path='/poll')
        headers, body, reset = client.response(1)
        is_ok(headers[':status'], '504', 'deadline before the response')
        client.get(5, path='/deadline?stream=1')
        headers, body, reset = client.response(5)
        is_ok((headers[':status'], body), ('200', b'started'), 'response started')
        is_ok(reset, CANCEL, 'stream reset at the deadline')
        client.get(7, path='/abort')
        headers, body, reset = client.response(7)
        is_ok((body, reset), (b'started', CANCEL), 'aborted transaction resets its stream')
        headers, body, reset = client.response(3)
        is_ok((body, reset), (b'polled', None), 'another stream goes on')
        ok(not client.closed, 'connection not closed')
        ok(client.wait(lambda: len(deadlines) == 2), 'actions cancelled')
        is_deeply_ok(sorted(deadlines), ['1', 'response'], 'both actions')
        client.close()

    with subtest('Responses over the windows'):
        client = Client(port=port)
        client.get(1, path='/big')
        headers, body, reset = client.response(1)
        is_ok(headers['content-length'], '307200', 'content-length')
        ok(body == bytes(range(256)) * 1200, 'body of 307200 octets')
        client.get(3, path='/chunked')
        headers, body, reset = client.response(3)
        is_ok(body, b'one two three', 'chunked content without its framing')
        ok('transfer-encoding' not in headers, 'no Transfer-Encoding')
        client.close()

        # A client that does not give the windows back gets no more than they allow
        client = Client(port=port, update=False)
        client.get(1, path='/big')
        client.wait(lambda: len(client.bodies.get(1, b'')) >= 65535, timeout=2)
        client.wait(lambda: False, timeout=0.2)
        is_ok(len(client.bodies.get(1, b'')), 65535, 'the initial window')
        client.send(frame(type=WINDOW_UPDATE, increment=300000))
        client.send(frame(type=WINDOW_UPDATE, stream=1, increment=300000))
        headers, body, reset = client.response(1)
        is_ok(len(body), 307200, 'the rest after WINDOW_UPDATE')
        client.close()

    with subtest('Streams at the same time'):
        client = Client(port=port)
        client.get(1, path='/slow')
        client.get(3, path='/hello')
        client.wait(lambda: client.ended(1) and client.ended(3))
        ends = [f.stream for f in client.frames if f.end_stream]
        is_deeply_ok(ends, [3, 1], 'the fast one first')
        is_ok(client.bodies[1], b'slow', 'slow response')
        client.close()

    with subtest('Errors of the connection'):
        for name, data, error in (
            ('not SETTINGS first', PREFACE + frame(type=PING, data=bytes(8)), PROTOCOL_ERROR),
            ('DATA on stream 0', PREFACE + frame(type=SETTINGS) + bytes.fromhex('000000000000000000'), PROTOCOL_ERROR),
            (
                'HEADERS on an even stream',
                PREFACE + frame(type=SETTINGS) + frame(type=HEADERS, stream=2, flags=END_HEADERS, data=b'\x82'),
                PROTOCOL_ERROR,
            ),
            (
                'HPACK that is not valid',
                PREFACE + frame(type=SETTINGS) + frame(type=HEADERS, stream=1, flags=END_HEADERS, data=b'\x80'),
                COMPRESSION_ERROR,
            ),
            (
                'frame too large',
                PREFACE + frame(type=SETTINGS) + (16385).to_bytes(3, 'big') + bytes((0, 0)) + (1).to_bytes(4, 'big'),
                FRAME_SIZE_ERROR,
            ),
            (
                'field block interrupted',
                PREFACE
                + frame(type=SETTINGS)
                + frame(type=HEADERS, stream=1, data=b'\x82')
                + frame(type=PING, data=bytes(8)),
                PROTOCOL_ERROR,
            ),
            (
                'window of the connection over 2^31-1',
                PREFACE + frame(type=SETTINGS) + frame(type=WINDOW_UPDATE, increment=MAX_WINDOW_SIZE),
                FLOW_CONTROL_ERROR,
            ),
        ):
            client = Client(port=port, preface=False)
            client.send(data)
            goaway = client.goaway()
            is_ok(goaway and goaway.error, error, f'{name}: GOAWAY')
            # The lambda runs in the iteration that makes it, in wait
            ok(client.wait(lambda: client.closed), f'{name}: closed')  # noqa: B023

        client = Client(port=port, preface=False)
        client.send(b'GET / HTTP/1.1\r\nHost: example.com\r\n\r\n')
        ok(client.wait(lambda: client.closed), 'not HTTP/2: closed')

    with subtest('Errors of a stream'):
        client = Client(port=port)
        for id, fields in (
            (1, [(':method', 'GET'), (':scheme', 'http')]),
            (3, [(':method', 'GET'), (':scheme', 'http'), (':path', '/'), ('Upper', 'case')]),
            (5, [(':method', 'GET'), (':scheme', 'http'), (':path', '/'), ('connection', 'close')]),
            (7, [(':method', 'GET'), (':scheme', 'http'), (':path', '/'), ('te', 'gzip')]),
            (9, [(':method', 'GET'), ('x', 'y'), (':path', '/'), (':scheme', 'http')]),
        ):
            client.request(id, fields)
            is_ok(client.response(id)[2], PROTOCOL_ERROR, f'malformed request {id}')
        client.request(
            11, [(':method', 'POST'), (':scheme', 'http'), (':path', '/echo'), ('content-length', '5')], body=b'abc'
        )
        is_ok(client.response(11)[2], PROTOCOL_ERROR, 'Content-Length that the DATA frames do not match')
        client.get(13, path='/slow', end=False)
        client.send(frame(type=WINDOW_UPDATE, stream=13, increment=MAX_WINDOW_SIZE))
        is_ok(client.response(13)[2], FLOW_CONTROL_ERROR, 'window of a stream over 2^31-1')
        for id, value in ((21, '\xb2'), (23, '+3'), (25, '1_0'), (27, '')):
            client.request(
                id, [(':method', 'POST'), (':scheme', 'http'), (':path', '/echo'), ('content-length', value)], body=b'a'
            )
            is_ok(client.response(id)[2], PROTOCOL_ERROR, f'Content-Length {value!r}')
        client.get(29)
        is_ok(client.response(29)[0][':status'], '200', 'the connection goes on')
        client.close()

    # A field that would end its line where an application passes it on with HTTP/1.1, and values that raised an exception
    with subtest('Characters of the fields'):
        client = Client(port=port)
        fields = {':method': 'GET', ':scheme': 'http', ':authority': 'example.com', ':path': '/hello'}
        id = 1
        for name, value in (
            ('x-foo\x0d\x0ax-bar', '1'),
            ('x-foo: 1, x-bar', '1'),
            ('x foo', '1'),
            ('x-f\xf6\xf6', '1'),
            ('x-foo', '1\x0d\x0ax-bar: 1'),
            ('x-foo', '1\x00'),
            (':method', 'GET / HTTP/1.1\x0d\x0ax: y\x0d\x0a\x0d\x0aGET'),
            (':method', ''),
            (':scheme', 'http\x0d\x0ax'),
            (':path', '/hello\x0d\x0ax: y'),
            (':path', '/hello HTTP/1.1'),
            (':path', 'hello'),
            (':path', 'http://example.com/hello'),
            (':path', '*'),
            (':authority', 'example.com\x0d\x0ax: y'),
            (':authority', 'example.com?foo'),
            (':authority', 'user@example.com'),
            (':authority', 'example.com:' + '1' * 5000),
            ('host', 'example.com:' + '1' * 5000),
        ):
            client.request(id, list({**fields, name: value}.items()))
            is_ok(client.response(id)[2], PROTOCOL_ERROR, f'{name[:20]!r} of {value[:20]!r}')
            id += 2

        client.request(id, list({**fields, 'x-foo': '\xf6 \t"'}.items()))
        is_ok(client.response(id)[0][':status'], '200', 'any other character of a value')
        client.request(id + 2, list({**fields, ':authority': '[::1]:8080'}.items()))
        url = Pyjo.JSON.decode_json(client.response(id + 2)[1])['url']
        is_ok(url, 'http://[::1]:8080/hello', 'address of IPv6 with a port')
        client.request(id + 4, list({**fields, ':method': 'OPTIONS', ':path': '*'}.items()))
        is_ok(client.response(id + 4)[2], None, 'OPTIONS of the server')
        client.close()

        # Trailers
        client = Client(port=port)
        client.request(1, [*fields.items()][1:] + [(':method', 'POST')], body=b'a', end=False)
        client.request(1, [('x-foo\x0d\x0ax-bar', '1')])
        is_ok(client.response(1)[2], PROTOCOL_ERROR, 'name of a trailer')
        client.close()

    with subtest('Body does not match Content-Length'):
        client = Client(port=port)
        client.get(1, path='/length?body=Hello')
        is_deeply_ok(client.response(1)[1:], (b'Hello', None), 'right content')
        client.get(3, path='/length?body=Hello!')
        is_deeply_ok(client.response(3)[1:], (b'Hello', None), 'never more than announced')
        client.get(5, path='/length?body=Hell')
        is_deeply_ok(client.response(5)[1:], (b'Hell', INTERNAL_ERROR), 'stream has been reset')
        client.get(7)
        is_ok(client.response(7)[0][':status'], '200', 'the connection goes on')
        client.close()

    with subtest('Trusted proxies'):
        daemon.reverse_proxy, daemon.trusted_proxies = True, ['127.0.0.0/8']
        client = Client(port=port)
        client.get(1, headers=[('x_forwarded_for', '10.10.10.10'), ('x-forwarded-for', '192.0.2.1')])
        is_ok(Pyjo.JSON.decode_json(client.response(1)[1])['remote'], '192.0.2.1', 'not the name with underscores')
        client.get(3, headers=[('x_forwarded_for', '10.10.10.10')])
        is_ok(Pyjo.JSON.decode_json(client.response(3)[1])['remote'], '127.0.0.1', 'no header')
        daemon.trusted_proxies = ['11.0.0.0/8']
        client.get(5, headers=[('x-forwarded-for', '10.10.10.10'), ('x-forwarded-proto', 'https')])
        got = Pyjo.JSON.decode_json(client.response(5)[1])
        is_ok(got['remote'], '127.0.0.1', 'not a trusted proxy')
        like_ok(got['url'], r'^http://', 'scheme of the connection')
        daemon.reverse_proxy, daemon.trusted_proxies = False, []
        client.close()

    with subtest('A request that is too large is answered at once'):
        app.max_request_size = 1000
        client = Client(port=port)
        fields = [(':method', 'POST'), (':scheme', 'http'), (':path', '/echo'), ('content-length', '5000')]
        client.request(1, fields, body=bytes(2000), end=False)
        headers, body, reset = client.response(1)
        is_ok(headers[':status'], '413', 'status')
        is_ok(reset, NO_ERROR, 'the rest of the request stopped with RST_STREAM')
        app.max_request_size = 16777216
        client.close()

    with subtest('A header list that is too large'):
        client = Client(port=port)
        client.get(1, headers=[('x-large', 'a' * 70000)])
        client.wait(lambda: client.ended(1) or client.closed)
        if client.headers.get(1):
            is_ok(client.headers[1][0][':status'], '431', 'status')
        else:
            goaway = client.goaway()
            is_ok(goaway and goaway.error, ENHANCE_YOUR_CALM, 'field block too large ends the connection')
        client.close()
        client = Client(port=port)
        client.get(1, headers=[(f'x-header-{i}', 'a' * 100) for i in range(500)])
        headers, body, reset = client.response(1)
        is_ok(headers[':status'], '431', 'status of a list over SETTINGS_MAX_HEADER_LIST_SIZE')
        client.get(3)
        is_ok(client.response(3)[0][':status'], '200', 'the dynamic table goes on')
        client.close()

    with subtest('A reset stream cancels its action'):
        cancelled.clear()
        client = Client(port=port)
        client.get(1, path='/wait')
        client.wait(lambda: False, timeout=0.1)
        client.send(frame(type=RST_STREAM, stream=1, error=0x8))
        ok(client.wait(lambda: cancelled), 'action cancelled')
        client.get(3)
        is_ok(client.response(3)[0][':status'], '200', 'the connection goes on')
        client.close()

    with subtest('A closed connection cancels its actions'):
        cancelled.clear()
        client = Client(port=port)
        client.get(1, path='/wait')
        client.get(3, path='/wait')
        client.wait(lambda: False, timeout=0.1)
        client.close()
        ok(client.wait(lambda: len(cancelled) == 2), 'both actions cancelled')

    with subtest('1000 requests of a connection of HTTP/2 unless max_requests is set'):
        client = Client(port=port)
        for id in range(1, 400, 2):
            client.get(id)
        client.wait(lambda: all(client.ended(id) for id in range(1, 400, 2)))
        is_ok(sum(1 for f in client.frames if f.end_stream), 200, '200 streams, over the 100 of HTTP/1.1')
        is_ok(next((f for f in client.frames if f.type == GOAWAY), None), None, 'no GOAWAY')
        client.close()

    with subtest('Maximum number of streams'):
        cancelled.clear()
        client = Client(port=port)
        for id in range(1, 203, 2):
            client.get(id, path='/wait')
        is_ok(client.response(201)[2], REFUSED_STREAM, 'stream 101 refused')

        # A stream that the server resets, as of MadeYouReset, frees its slot with the cancellation of its action
        client.send(frame(type=WINDOW_UPDATE, stream=1, increment=0))
        ok(client.wait(lambda: client.reset(1) == PROTOCOL_ERROR and cancelled), 'action of the reset stream cancelled')
        client.get(203, path='/wait')
        client.wait(lambda: False, timeout=0.1)
        is_ok(client.reset(203), None, 'its slot taken by a new stream')
        client.close()
        client.wait(lambda: len(cancelled) == 101)

    # Over the limit of the resets, before the one of the requests of a connection
    daemon.max_requests = 10000

    with subtest('Rapid Reset'):
        client = Client(port=port)
        for id in range(1, 410, 2):
            client.get(id, path='/wait')
            client.send(frame(type=RST_STREAM, stream=id, error=0x8))
        goaway = client.goaway()
        is_ok(goaway and goaway.error, ENHANCE_YOUR_CALM, 'GOAWAY')
        client.close()

    with subtest('MadeYouReset'):
        client = Client(port=port)
        for id in range(1, 410, 2):
            client.get(id, path='/wait')
            client.send(frame(type=WINDOW_UPDATE, stream=id, increment=0))
        goaway = client.goaway()
        is_ok(goaway and goaway.error, ENHANCE_YOUR_CALM, 'resets of the server count too')
        client.close()

    daemon.max_requests = None

    with subtest('GOAWAY of the client'):
        client = Client(port=port)
        client.get(1, path='/slow')
        client.send(frame(type=GOAWAY, last_stream=0, error=0xFF))
        client.send(frame(type=PING, data=b'h2spec  '))
        ok(client.wait(lambda: any(f.type == PING and f.ack for f in client.frames)), 'PING answered')
        is_ok(client.response(1)[1], b'slow', 'the stream in progress ends')
        client.get(3)
        is_ok(client.response(3)[0][':status'], '200', 'and a new one')
        is_ok(next((f for f in client.frames if f.type == GOAWAY), None), None, 'no GOAWAY of the server')
        ok(not client.closed, 'connection open')
        client.close()

    with subtest('PING flood'):
        client = Client(port=port)
        client.send(frame(type=PING, data=bytes(8)) * 1100)
        goaway = client.goaway()
        is_ok(goaway and goaway.error, ENHANCE_YOUR_CALM, 'GOAWAY')
        client.close()

    # The streams are written once for the data that is read, not for each frame, which is a small part of its size
    with subtest('Frames of the windows of many streams'):
        client = Client(port=port, preface=False, update=False)
        client.send(PREFACE + frame(type=SETTINGS, settings=[(SETTINGS_INITIAL_WINDOW_SIZE, 0)]))
        for id in range(1, 41, 2):
            client.get(id, path='/big')
        client.wait(lambda: len(client.headers) == 20)

        written = []
        write = Pyjo.Server.HTTP2.object._write

        def count(self, stream):
            written.append(stream['id'])
            write(self, stream)

        Pyjo.Server.HTTP2.object._write = count
        try:
            client.send(frame(type=WINDOW_UPDATE, increment=1) * 2000)
            settings = [(SETTINGS_INITIAL_WINDOW_SIZE, i % 2 * 10) for i in range(1, 2001)]
            client.send(frame(type=SETTINGS, settings=[*settings, (SETTINGS_INITIAL_WINDOW_SIZE, 7)]))
            client.wait(lambda: len(client.bodies) == 20)
        finally:
            Pyjo.Server.HTTP2.object._write = write
        cmp_ok(len(written), '<', 1000, 'writes of 20 streams for 2000 frames')
        is_deeply_ok({len(body) for body in client.bodies.values()}, {7}, 'the last of the initial windows')
        client.send(frame(type=WINDOW_UPDATE, stream=5, increment=3))
        client.wait(lambda: len(client.bodies[5]) > 7)
        is_ok(client.bodies[5], bytes(range(10)), 'window of one stream')
        client.close()

    with subtest('CONTINUATION flood'):
        client = Client(port=port)
        client.send(frame(type=HEADERS, stream=1, data=b'\x82') + frame(type=CONTINUATION, stream=1) * 200)
        goaway = client.goaway()
        is_ok(goaway and goaway.error, ENHANCE_YOUR_CALM, 'GOAWAY')
        client.close()

    with subtest('Maximum number of requests'):
        daemon.max_requests = 2
        client = Client(port=port)
        client.get(1)
        client.get(3)
        goaway = client.goaway()
        is_ok(goaway and goaway.error, NO_ERROR, 'GOAWAY without an error')
        is_ok(goaway and goaway.last_stream, 3, 'last stream')
        is_ok(client.response(3)[0][':status'], '200', 'the last stream is answered')
        ok(client.wait(lambda: client.closed), 'closed after it')
        daemon.max_requests = None

    with subtest('Graceful stop'):
        client = Client(port=port)
        client.get(1, path='/slow')
        client.wait(lambda: False, timeout=0.05)
        Pyjo.IOLoop.singleton.emit('finish')
        goaway = client.goaway()
        is_ok(goaway and goaway.error, NO_ERROR, 'GOAWAY without an error')
        is_ok(goaway and goaway.last_stream, 1, 'last stream')
        is_ok(client.response(1)[1], b'slow', 'the stream in progress is answered')
        ok(client.wait(lambda: client.closed), 'closed after it')

    released.resolve()


# A request of HTTP/1.1 on a connection of its own, whose response the server ends with the connection
def http1(port, **options):
    response = {'data': b'', 'closed': False}

    @Pyjo.IOLoop.client(port=port, **options)
    def connected(loop, err, stream):
        if err:
            raise Pyjo.Exception.new(err)
        response['protocol'] = stream.handle.selected_alpn_protocol()
        stream.on('read', lambda stream, chunk: response.update(data=response['data'] + chunk))
        stream.on('close', lambda stream: response.update(closed=True))
        stream.write(b'GET /hello HTTP/1.1\r\nHost: example.com\r\nConnection: close\r\n\r\n')

    Client.wait(lambda: response['closed'])
    return response


with subtest('ALPN h2 on TLS'):
    ca = os.path.join(os.path.dirname(Pyjo.IOLoop.TLS.CERT), 'ca.crt')
    tls = {'address': '127.0.0.1', 'tls': True, 'tls_ca': ca}
    with Pyjo.Server.Daemon.new(app=app, listen=['https://127.0.0.1?alpn=h2&alpn=http/1.1'], silent=True) as daemon:
        port = daemon.start().ports()[0]

        client = Client(port=port, tls_alpn=['h2'], **tls)
        is_ok(client.stream.handle.selected_alpn_protocol(), 'h2', 'h2 negotiated')
        fields = [(':method', 'GET'), (':scheme', 'https'), (':authority', 'example.com'), (':path', '/hello')]
        headers, body, _ = client.request(1, fields).response(1)
        is_ok(headers[':status'], '200', 'status')
        json = Pyjo.JSON.decode_json(body)
        is_ok(json['version'], '2', 'HTTP/2')
        is_ok(json['url'], 'https://example.com/hello', 'URL of https')
        client.close()

        response = http1(port, tls_alpn=['http/1.1'], **tls)
        is_ok(response['protocol'], 'http/1.1', 'http/1.1 negotiated')
        like_ok(response['data'], rb'^HTTP/1\.1 200 OK\r\n', 'HTTP/1.1')
        like_ok(response['data'], rb'"version":"1\.1"', 'version of the request')

        response = http1(port, **tls)
        is_ok(response['protocol'], None, 'no protocol without ALPN of the client')
        like_ok(response['data'], rb'^HTTP/1\.1 200 OK\r\n', 'HTTP/1.1')

    with Pyjo.Server.Daemon.new(app=app, listen=['https://127.0.0.1?alpn=h2,http/1.1'], silent=True) as daemon:
        port = daemon.start().ports()[0]
        client = Client(port=port, tls_alpn=['h2'], **tls)
        is_ok(client.stream.handle.selected_alpn_protocol(), 'h2', 'protocols separated with commas')
        is_ok(client.get(1).response(1)[0][':status'], '200', 'status')
        client.close()

    # HTTPS without the parameter, as Mojolicious has it
    with Pyjo.Server.Daemon.new(app=app, listen=['https://127.0.0.1'], silent=True) as daemon:
        port = daemon.start().ports()[0]
        response = http1(port, tls_alpn=['h2', 'http/1.1'], **tls)
        is_ok(response['protocol'], None, 'no ALPN without alpn')
        like_ok(response['data'], rb'^HTTP/1\.1 200 OK\r\n', 'HTTP/1.1')

with subtest('Inactivity timeout of each stream'):
    with Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1'], inactivity_timeout=0.4, silent=True) as daemon:
        port = daemon.start().ports()[0]

        # A client that keeps the window of its response closed, and the connection alive with PING frames
        client = Client(port=port, preface=False)
        client.send(PREFACE + frame(type=SETTINGS, settings=[(SETTINGS_INITIAL_WINDOW_SIZE, 0)]))
        client.get(1, path='/big')
        start = time.monotonic()
        while not client.ended(1) and time.monotonic() - start < 5:
            client.send(frame(type=PING, data=bytes(8)))
            client.wait(lambda: client.ended(1), timeout=0.1)
        headers, body, error = client.response(1)
        is_ok(headers.get(':status'), '200', 'headers of the response')
        is_ok(body, b'', 'no data in a closed window')
        is_ok(error, CANCEL, 'stream reset')
        ok(not client.closed, 'the connection goes on')
        client.close()

        # The timeout that an action sets, for a long poll, applies to its stream, also after another stream
        client = Client(port=port)
        client.get(1, path='/poll')
        client.wait(lambda: False, timeout=0.1)
        client.get(3)
        is_ok(client.response(3)[0][':status'], '200', 'another stream')
        headers, body, error = client.response(1)
        is_ok(body, b'polled', 'long poll answered')
        is_ok(error, None, 'not reset')
        client.close()

        # Each stream has its own timeout: a long poll and a stream without a timeout, as while an application of
        # Pyjo.App.Lambda runs, do not keep a stream with a closed window from its reset
        client = Client(port=port, preface=False)
        client.send(PREFACE + frame(type=SETTINGS, settings=[(SETTINGS_INITIAL_WINDOW_SIZE, 0)]))
        client.get(1, path='/poll')
        client.get(3, path='/quiet')
        for id in (1, 3):
            client.send(frame(type=WINDOW_UPDATE, stream=id, increment=1000))
        client.get(5, path='/big')
        start = time.monotonic()
        while not client.ended(5) and time.monotonic() - start < 5:
            client.send(frame(type=PING, data=bytes(8)))
            client.wait(lambda: client.ended(5), timeout=0.1)
        is_ok(client.reset(5), CANCEL, 'stream with a closed window reset')
        ok(time.monotonic() - start < 0.7, 'at the timeout of the server')
        for id, body in ((1, b'polled'), (3, b'quiet')):
            is_ok(client.response(id)[1:], (body, None), f'{body.decode()} answered, not reset')
        ok(not client.closed, 'the connection goes on')
        client.close()

with subtest('Backpressure of a proxy on the window of its stream'):
    large = os.urandom(4 * 1048576)
    sources = []

    @r.get('/large')
    def large_(c):
        c.render(data=large, format='bin')

    @r.get('/proxy')
    def proxy(c):
        source_tx = c.ua().build_tx('GET', f'http://127.0.0.1:{c.param("port")}/large')
        source_tx.req.headers.remove('Accept-Encoding')
        sources.append(source_tx)
        c.proxy.start_p(source_tx)

    with Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1', 'http://127.0.0.1'], silent=True) as daemon:
        port, http = daemon.start().ports()
        client = Client(port=port, preface=False)
        client.send(PREFACE + frame(type=SETTINGS, settings=[(SETTINGS_INITIAL_WINDOW_SIZE, 0)]))
        client.get(1, path=f'/proxy?port={http}')
        client.wait(lambda: 1 in client.headers)
        client.wait(lambda: False, timeout=0.5)
        progress = sources[0].res.content.progress
        ok(progress < 2 * 1048576, f'source read up to the high water mark while the window is closed ({progress})')
        client.send(frame(type=WINDOW_UPDATE, stream=1, increment=MAX_WINDOW_SIZE))
        headers, body, reset = client.response(1)
        is_ok((headers[':status'], len(body), reset), ('200', len(large), None), 'whole response once it opens')
        ok(body == large, 'right content')
        client.close()

with subtest('WebSocket with the extended CONNECT of RFC 8441'):
    finished = {}

    @r.websocket('/ws')
    def ws(c):
        def message(c, msg):
            if msg == 'bye':
                return c.finish(1000, 'bye')
            c.send(f'echo {msg} {c.req.version} {c.req.method}')

        c.on('message', message)
        c.on('finish', lambda c, code, reason: finished.update({c.param('id'): code}))

    @r.websocket('/ws/later')
    async def ws_later(c):
        await Pyjo.Promise.timer(0.2)
        c.on('message', lambda c, msg: c.send(f'later {msg}'))

    @r.websocket('/ws/denied')
    def ws_denied(c):
        c.render(text='denied', status=403)

    @r.websocket('/ws/gone')
    def ws_gone(c):
        c.tx.heartbeat(0.1, 0.1)
        c.on('message', lambda c, msg: None)
        c.on('finish', lambda c, code, reason: finished.update({'gone': code}))

    def connect(client, id, path='/ws', method='CONNECT', protocol='websocket', headers=()):
        fields = [
            (':method', method),
            (':protocol', protocol),
            (':scheme', 'http'),
            (':authority', 'example.com'),
            (':path', path),
            ('sec-websocket-version', '13'),
            *headers,
        ]
        return client.request(id, fields, end=False)

    def message(text=None, op=WS_TEXT, payload=b''):
        return build_frame(True, 1, 0, 0, 0, op, text.encode() if text is not None else payload)

    def messages(client, id):
        buffer = bytearray(client.bodies.get(id, b''))
        frames = []
        while isinstance(frame := parse_frame(buffer, 262144), tuple):
            frames.append((frame[4], bytes(frame[5])))
        return frames

    def answered(client):
        # A round trip of the connection, after which the server has answered what came before
        count = sum(f.type == PING for f in client.frames)
        client.send(frame(type=PING, data=bytes(8)))
        client.wait(lambda: sum(f.type == PING for f in client.frames) > count)

    with Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1'], silent=True) as daemon:
        port = daemon.start().ports()[0]
        client = Client(port=port)

        # The handshake, and the messages both ways, while the other streams of the connection go on
        connect(client, 1, '/ws?id=1')
        client.wait(lambda: 1 in client.headers)
        headers = client.headers[1][0]
        is_ok(headers[':status'], '200', 'handshake answered with 200')
        ok(not {'upgrade', 'connection', 'sec-websocket-accept', 'content-length'} & set(headers), 'no fields of 101')
        ok(not client.ended(1), 'stream goes on')
        client.data(1, message('hi'), end=False)
        client.wait(lambda: messages(client, 1))
        is_deeply_ok(messages(client, 1), [(WS_TEXT, b'echo hi 2 GET')], 'message answered')
        is_ok(client.get(3).response(3)[0][':status'], '200', 'another stream at the same time')
        client.data(1, message('again'), end=False)
        client.wait(lambda: len(messages(client, 1)) > 1)
        is_ok(messages(client, 1)[1], (WS_TEXT, b'echo again 2 GET'), 'next message')

        # The close frame of the client, and the end of its side, which the server answers with its own
        client.data(1, message(op=WS_CLOSE, payload=struct.pack('>H', 1000)))
        ok(client.wait(lambda: client.ended(1)), 'stream ended')
        is_ok(messages(client, 1)[-1], (WS_CLOSE, struct.pack('>H', 1000)), 'close frame answered')
        is_ok(client.reset(1), None, 'not reset')
        client.wait(lambda: '1' in finished)
        is_ok(finished.get('1'), 1000, 'finished with the code of the client')

        # The close frame of the server, whose stream the answer of the client ends without a reset
        connect(client, 5, '/ws?id=5')
        client.data(5, message('bye'), end=False)
        ok(client.wait(lambda: client.ended(5)), 'stream ended by the server')
        is_ok(messages(client, 5), [(WS_CLOSE, struct.pack('>H', 1000) + b'bye')], 'close frame of the server')
        client.data(5, message(op=WS_CLOSE, payload=struct.pack('>H', 1000)))
        answered(client)
        is_ok(client.reset(5), None, 'answer of the client taken without a reset')
        is_ok(finished.get('5'), 1000, 'finished with the code of the server')

        # The end of the side of the client without a close frame, as a connection of HTTP/1.1 that is closed
        connect(client, 7, '/ws?id=7')
        client.wait(lambda: 7 in client.headers)
        client.data(7, b'')
        ok(client.wait(lambda: client.ended(7)), 'stream ended')
        is_ok(client.reset(7), None, 'not reset')
        client.wait(lambda: '7' in finished)
        is_ok(finished.get('7'), 1006, 'finished without a close frame')

        # A stream that the client resets
        connect(client, 9, '/ws?id=9')
        client.wait(lambda: 9 in client.headers)
        client.send(frame(type=RST_STREAM, stream=9, error=CANCEL))
        client.wait(lambda: '9' in finished)
        is_ok(finished.get('9'), 1006, 'reset stream finished')

        # The frames that the client sends before the response of the handshake
        connect(client, 11, '/ws/later')
        client.data(11, message('early'), end=False)
        client.wait(lambda: messages(client, 11))
        is_ok(client.headers[11][0][':status'], '200', 'handshake answered later')
        is_deeply_ok(messages(client, 11), [(WS_TEXT, b'later early')], 'frames before it answered')
        client.send(frame(type=RST_STREAM, stream=11, error=CANCEL))

        # The window of the stream waits for the response of the handshake, which limits what the server keeps until then,
        # and the one of the connection does not, for the other streams
        early = Client(port=port)
        connect(early, 1, '/ws/later')
        connect(early, 3, '/ws/later')
        answered(early)
        window = early.window
        data = message('x' * 100000)
        for id, count in (1, 10), (3, 11):
            for offset in range(0, len(data) * count, 16384):
                early.send(frame(type=DATA, stream=id, data=(data * count)[offset : offset + 16384]))
        is_ok(early.response(3)[2], FLOW_CONTROL_ERROR, 'no more than the window of the stream')
        answered(early)
        ok(1 not in early.headers and 1 not in early.windows, 'window not given back before the response')
        cmp_ok(early.window - window, '>', len(data) * 20, 'window of the connection given back')
        early.wait(lambda: len(messages(early, 1)) == 10 or early.closed)
        is_ok(len(messages(early, 1)), 10, 'messages answered after the response')
        cmp_ok(early.windows.get(1, 0) - 65535, '>=', len(data) * 10, 'window given back after it')
        early.close()

        # A handshake that the application refuses
        headers, body, _ = connect(client, 13, '/ws/denied').response(13)
        is_ok((headers[':status'], body), ('403', b'denied'), 'refused handshake')
        ok('sec-websocket-accept' not in headers, 'no challenge')

        # Another protocol than WebSocket, and the pseudo-header of the protocol on a request that is not CONNECT
        is_ok(connect(client, 15, protocol='connect-udp').response(15)[0][':status'], '501', 'other protocol')
        is_ok(connect(client, 17, method='GET').response(17)[2], PROTOCOL_ERROR, ':protocol of GET malformed')

        # The heartbeat of a WebSocket whose client does not answer resets its stream, not the connection
        connect(client, 19, '/ws/gone')
        ok(client.wait(lambda: client.ended(19)), 'stream ended')
        is_ok(client.reset(19), CANCEL, 'stream reset')
        is_ok(messages(client, 19)[0][0], WS_PING, 'after a ping')
        client.wait(lambda: 'gone' in finished)
        is_ok(finished.get('gone'), 1006, 'finished')
        is_ok(client.get(21).response(21)[0][':status'], '200', 'the connection goes on')

        # The key of a handshake of HTTP/1.1 that a proxy passes on, as Envoy does, which gets its challenge
        connect(client, 23, '/ws?id=23', headers=[('sec-websocket-key', 'dGhlIHNhbXBsZSBub25jZQ==')])
        client.wait(lambda: 23 in client.headers)
        headers = client.headers[23][0]
        is_ok(headers.get('sec-websocket-accept'), 's3pPLMBiTxaQ9kYGzzhZRbK+xOo=', 'challenge of the key')
        ok('content-length' not in headers, 'no Content-Length')
        client.send(frame(type=RST_STREAM, stream=23, error=CANCEL))

        ok(not client.closed, 'connection not closed')
        client.close()

with subtest('Ping flood of a WebSocket without reading pongs'):
    flooded = {'frames': 0, 'waiting': 0}

    @r.websocket('/ws/flood')
    def ws_flood(c):
        stream = Pyjo.IOLoop.stream(c.tx.connection)
        stream.high_water_mark = 16384
        stream.handle.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)

        @c.on('frame')
        def ws_frame(c, frame):
            flooded['frames'] += 1
            flooded['waiting'] = max(flooded['waiting'], stream.bytes_waiting)

    with Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1'], silent=True) as daemon:
        port = daemon.start().ports()[0]
        client = Client(port=port)
        client.send(frame(type=SETTINGS, settings=[(SETTINGS_INITIAL_WINDOW_SIZE, MAX_WINDOW_SIZE)]))
        client.send(frame(type=WINDOW_UPDATE, increment=MAX_WINDOW_SIZE - 65535))
        connect(client, 1, '/ws/flood')
        client.wait(lambda: 1 in client.headers)

        # The client does not read any more, not even the WINDOW_UPDATE frames, whose windows it takes for granted
        client.stream.stop()
        client.stream.handle.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        ping = message(op=WS_PING, payload=b'x' * 125)
        for _ in range(160):
            client.send(frame(type=DATA, stream=1, data=ping * 120))
        client.wait(lambda: flooded['frames'] >= 160 * 120, timeout=2)
        ok(flooded['frames'] > 0, 'frames have been received')
        ok(flooded['waiting'] < 262144, f'pong responses do not pile up ({flooded["waiting"]})')
        client.close()

with subtest('Normalized path'):
    with Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1'], silent=True) as daemon:
        paths, raw = [], []
        daemon.unsubscribe('request')

        @daemon.on('request')
        def normalized_request(server, tx):
            paths.append(list(tx.req.url.path.parts))
            raw.append(tx.req.raw_path)
            tx.res.code = 200
            tx.resume()

        client = Client(port=daemon.start().ports()[0])
        client.get(1, '/caf%C3%A9/a%2Fb/%2561?a=%2F')
        is_ok(client.response(1)[0][':status'], '200', 'right status')
        is_deeply_ok(paths, [['café', 'a', 'b', '%61']], 'unescaped once')
        is_deeply_ok(raw, ['/caf%C3%A9/a%2Fb/%2561'], 'right raw path')
        client.get(3, '/foo%2F..%2Fbar')
        is_ok(client.response(3)[0][':status'], '400', 'right status')
        connect(client, 5, '/ws/../bar')
        client.wait(lambda: 5 in client.headers)
        is_ok(client.headers[5][0][':status'], '400', 'WebSocket is rejected')
        client.get(7, '/hello')
        is_ok(client.response(7)[0][':status'], '200', 'connection is still usable')
        is_ok(len(paths), 2, 'bad requests have not reached the application')
        client.close()

with subtest('UNIX domain socket'):
    if not hasattr(__import__('socket'), 'AF_UNIX'):
        plan(skip_all='UNIX domain sockets are required')
    with tempfile.TemporaryDirectory() as dir:
        path = os.path.join(dir, 'h2.sock')
        url = 'h2c+unix://' + path.replace('/', '%2F')
        with Pyjo.Server.Daemon.new(app=app, listen=[url], silent=True) as daemon:
            daemon.start()
            client = Client(path=path)
            client.get(1)
            is_ok(client.response(1)[0][':status'], '200', 'status')
            client.close()

            # Pyjo.UserAgent sends the path of the socket as the authority
            ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
            tx = ua.get(f'{url}/hello')
            is_ok(tx.error, None, 'no error of the user agent')
            is_ok(tx.res.json('/version'), '2', 'HTTP/2')
            ua.close()

done_testing()
