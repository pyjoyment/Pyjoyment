import os


os.environ['PYJO_NO_NNR'] = os.environ['PYJO_NO_SOCKS'] = '1'

import Pyjo.HTTP2.Frame
import Pyjo.HTTP2.HPACK
import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Server.Daemon
import Pyjo.Server.HTTP2
import Pyjo.Test.Pyjo
import Pyjo.UserAgent
import Pyjo.UserAgent.HTTP2

from Pyjo.HTTP2.Frame import (
    GOAWAY,
    HEADERS,
    REFUSED_STREAM,
    RST_STREAM,
    SETTINGS,
    SETTINGS_INITIAL_WINDOW_SIZE,
    WINDOW_UPDATE,
)
from Pyjo.Test import *
from Pyjoyment.Lite import app, get, post, websocket

import random
import time

from unittest.mock import patch


# Not in Mojolicious: the client of HTTP/2 of Pyjo.UserAgent, with prior knowledge on h2c:// and with ALPN on https://

app.log.level = 'fatal'
events = []
large = bytes(range(256)) * 16384


@get('/hello')
def hello(c):
    c.render(json={'version': c.req.version, 'agent': c.req.headers.user_agent, 'cookie': c.req.headers.cookie})


@post('/echo')
def echo(c):
    c.render(data=c.req.body, format='bin')


@get('/redirect')
def redirect(c):
    c.cookie('session', 'abc')
    c.redirect_to('/hello')


@get('/secure')
def secure(c):
    c.cookie('token', 'xyz', {'secure': True})
    c.redirect_to(c.url_for('/hello').to_abs())


@get('/large')
def large_(c):
    c.render(data=large, format='bin')


@get('/trailers')
def trailers(c):
    c.res.trailers.header('Grpc-Status', '0')
    c.write_chunk(b'one ', lambda c: c.write_chunk(b'two', lambda c: c.write_chunk(b'')))


@get('/length')
def length_(c):
    c.res.headers.content_length = c.param('length')
    if c.param('empty'):
        return c.rendered(200)

    # The header is gone once it has been sent, as the server does not write more or less than it says
    def write(c):
        c.res.headers.remove('Content-Length')
        c.write(b'one', lambda c: c.write(b''))

    c.write(None, write)


@post('/trailers', {'stream_request': True})
async def request_trailers(c):
    size = 0
    async for chunk in c.req.content:
        size += len(chunk)
    c.render(json={'size': size, 'checksum': c.req.trailers.header('X-Checksum')})


@post('/bidi', {'stream_request': True})
async def bidi(c):
    async for chunk in c.req.content:
        c.write_chunk(chunk.upper())
    c.write_chunk(b'')


@websocket('/ws')
def ws(c):
    c.on('message', lambda c, msg: c.finish(4000, 'bye') if msg == 'bye' else c.send(f'{msg} {c.req.version}'))
    c.on('finish', lambda c, code, reason: events.append(('server', code)))


uploaded = []


@websocket('/ws/large')
def ws_large(c):
    c.tx.with_compression()
    c.on('message', lambda c, msg: uploaded.append((msg[:3], len(uploads))))
    c.on('finish', lambda c, code, reason: events.append(('large', code)))


@websocket('/ws/large_send')
def ws_large_send(c):
    c.tx.with_compression()

    @c.on('message')
    def message(c, msg):
        for i in range(100, 300):
            c.send(f'{i}' + 'a' * 200000)
        c.finish()


@websocket('/ws/idle')
def ws_idle(c):
    c.inactivity_timeout(0.3)
    c.on('message', lambda c, msg: None)


@get('/forever')
async def forever(c):
    try:
        await Pyjo.Promise.timer(10)
    finally:
        events.append('cancelled')


t = Pyjo.Test.Pyjo.new(app)
url = t.ua.server.url('h2c')

uploads = []

# A tick of the event loop waits for an event, which a request that waits does not give
ticker = Pyjo.IOLoop.recurring(0.01, lambda loop: None)


def wait(done, timeout=5):
    start = time.monotonic()
    while not done() and time.monotonic() - start < timeout:
        Pyjo.IOLoop.one_tick()
    return done()


def fetch(ua, url):
    results = []
    ua.get_p(url).then(results.append, results.append).wait()
    return results[0]


def connections(ua):
    return {id for id, c in ua._connections.items() if c.get('h2') is not None}


with subtest('Requests with prior knowledge'):
    t.get_ok('/hello').status_is(200).json_is('/version', '2').json_like('/agent', r'Pyjoyment')
    is_ok(t.tx.res.version, '2', 'version of the response')
    is_ok(url.scheme, 'h2c', 'URL of the server')
    times = t.tx.times
    ok(times['start'] <= times['response'] <= times['finish'], 'times of the transaction')
    t.post_ok('/echo', large).status_is(200)
    ok(t.tx.res.body == large, 'body over the windows both ways')
    t.head_ok('/hello').status_is(200).content_is('')
    t.get_ok('/missing').status_is(404)
    t.get_ok('/large').status_is(200)
    ok(t.tx.res.body == large, 'large response')

with subtest('Redirects and cookies'):
    t.ua.max_redirects = 1
    t.get_ok('/redirect').status_is(200).json_is('/cookie', 'session=abc').json_is('/version', '2')
    is_ok(len(t.tx.redirects()), 1, 'redirect')
    t.ua.max_redirects = 0

with subtest('Streams of one connection, more than the server takes at once'):
    ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
    results = []
    Pyjo.Promise.all(*[ua.get_p(url.clone().set(path='/hello')) for _ in range(150)]).then(
        lambda *txs: results.extend(tx for tx, *_ in txs)
    ).wait()
    is_ok(len(results), 150, 'responses')
    ok(all(tx.res.code == 200 for tx in results), 'all successful')
    is_ok(len({tx.connection for tx in results}), 1, 'one connection')
    ua.close()

with subtest('Trailers both ways'):
    t.get_ok('/trailers').status_is(200).content_is('one two')
    is_ok(t.tx.res.trailers.header('Grpc-Status'), '0', 'trailers of the response')
    tx = t.ua.build_tx('POST', '/trailers')
    tx.req.content.write_chunk(b'Hello')
    tx.req.trailers.header('X-Checksum', 'abc')
    tx.req.content.write_chunk(b'')
    t.request_ok(tx).status_is(200).json_is('/size', 5).json_is('/checksum', 'abc')

with subtest('Body of another length than its Content-Length'):
    ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)

    def length(query, method='GET'):
        tx = ua.build_tx(method, url.clone().set(path='/length', query=query))
        ua.start_p(tx).catch(lambda err: None).wait()
        return tx

    tx = length({'length': 6})
    is_ok((tx.res.code, tx.res.body), (200, b'one'), 'part of the body')
    is_deeply_ok(tx.error, {'message': 'HTTP/2 response of 3 octets with the Content-Length 6'}, 'too short')
    tx = length({'length': 2})
    is_deeply_ok(tx.error, {'message': 'HTTP/2 response of 3 octets with the Content-Length 2'}, 'too long')
    tx = length({'length': 6, 'empty': 1})
    is_ok((tx.res.code, tx.res.body), (200, b''), 'no body')
    is_deeply_ok(tx.error, {'message': 'HTTP/2 response of 0 octets with the Content-Length 6'}, 'without a body')
    tx = length({'length': 3})
    is_ok((tx.res.body, tx.error), (b'one', None), 'right length')
    tx = length({'length': 6}, 'HEAD')
    is_ok((tx.res.code, tx.res.headers.content_length, tx.error), (200, '6', None), 'length of a response to HEAD')
    is_ok(len(connections(ua)), 1, 'connection goes on')
    ua.close()

with subtest('Both ways at once'):
    tx = t.ua.build_tx('POST', '/bidi')
    tx.req.content.write_chunk(b'abc ')
    chunks = []
    tx.res.content.unsubscribe('read').on('read', lambda content, chunk: chunk and chunks.append(chunk))
    finished = []
    t.ua.start(tx, lambda ua, tx: finished.append(tx))
    ok(wait(lambda: chunks == [b'ABC ']), 'first chunk answered before the next one')
    tx.req.content.write_chunk(b'def', lambda content, *args: content.write_chunk(b''))
    tx.resume()
    ok(wait(lambda: finished), 'end')
    is_deeply_ok(chunks, [b'ABC ', b'DEF'], 'chunks')
    is_ok(tx.error, None, 'no error')

with subtest('Backpressure of a response that an iterator takes'):
    tx = t.ua.build_tx('GET', '/large')
    content = tx.res.content
    chunks = aiter(content)
    finished = []
    t.ua.start(tx, lambda ua, tx: finished.append(tx))
    wait(lambda: content.progress > 0)
    wait(lambda: False, 0.3)
    ok(content.progress < 2 * 1048576, f'response read up to the buffer while the iterator waits ({content.progress})')

    async def take():
        body = b''
        async for chunk in chunks:
            body += chunk
        return body

    taken = []
    Pyjo.IOLoop.singleton.reactor.run_coroutine(take(), taken.append, lambda e: taken.append(e))
    ok(wait(lambda: taken and finished), 'whole response once taken')
    ok(taken[0] == large, 'right content')

with subtest('Request timeout and cancellation of a stream'):
    events.clear()
    ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton, request_timeout=0.3)
    results = {}
    ua.get_p(url.clone().set(path='/hello')).then(lambda tx: results.setdefault('first', tx)).wait()
    ua.get_p(url.clone().set(path='/forever')).catch(lambda err: results.setdefault('forever', err))
    ua.get_p(url.clone().set(path='/hello')).then(lambda tx: results.setdefault('other', tx))
    ok(wait(lambda: len(results) == 3), 'results')
    is_ok(results['forever'], 'Request timeout', 'request timeout')
    is_ok(results['other'].res.code, 200, 'another stream')
    is_ok(len({results['first'].connection, results['other'].connection}), 1, 'on the same connection')
    ok(wait(lambda: events == ['cancelled']), 'action cancelled by the reset of the stream')

    events.clear()
    ua.request_timeout = 0
    promise = ua.get_p(url.clone().set(path='/forever'))
    cancelled = []
    promise.catch(cancelled.append)
    wait(lambda: False, 0.2)
    promise.cancel()
    ok(wait(lambda: cancelled), 'cancelled')
    is_ok(cancelled[0], 'Request cancelled', 'rejected')
    ok(wait(lambda: events == ['cancelled']), 'action cancelled')
    is_ok(len(connections(ua)), 1, 'the connection goes on')
    ua.close()

with subtest('GOAWAY of the server after its last stream'):
    with Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1'], max_requests=4, silent=True) as daemon:
        port = daemon.start().ports()[0]
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
        results = []
        Pyjo.Promise.all(*[ua.get_p(f'h2c://127.0.0.1:{port}/hello') for _ in range(10)]).then(
            lambda *txs: results.extend(tx for tx, *_ in txs)
        ).wait()
        is_ok(len(results), 10, 'responses')
        ok(all(tx.res.code == 200 for tx in results), 'all successful, the ones after the last stream again')
        ok(len({tx.connection for tx in results}) >= 3, 'on new connections')
        ua.close()

with subtest('A server that does not take the request'):
    opened, seen, answer = [], [], [None]

    @Pyjo.IOLoop.server(address='127.0.0.1')
    def refusing(loop, stream, id):
        opened.append(id)
        buffer = bytearray()
        stream.write(Pyjo.HTTP2.Frame.new(type=SETTINGS).to_bytes())

        @stream.on('read')
        def read(stream, chunk):
            nonlocal buffer
            buffer += chunk
            if buffer.startswith(b'PRI'):
                del buffer[:24]
            while (frame := Pyjo.HTTP2.Frame.parse(buffer, 16384)) is not None:
                if frame.type == HEADERS:
                    seen.append(frame.stream)
                    answer[0](stream, frame.stream)

    def goaway(stream, id):
        stream.write(Pyjo.HTTP2.Frame.new(type=GOAWAY, last_stream=0, error=0).to_bytes())

    def refuse(stream, id):
        stream.write(Pyjo.HTTP2.Frame.new(type=RST_STREAM, stream=id, error=REFUSED_STREAM).to_bytes())

    port = Pyjo.IOLoop.acceptor(refusing).port
    url_ = f'h2c://127.0.0.1:{port}/'

    with subtest('GOAWAY'):
        answer[0] = goaway
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
        tx = ua.get(url_)
        is_ok(tx.error['message'], 'HTTP/2 connection closed with NO_ERROR', 'right error')
        is_ok(len(opened), 6, 'five more connections')
        ua.close()

    with subtest('REFUSED_STREAM'):
        seen.clear()
        answer[0] = refuse
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
        tx = ua.get(url_)
        is_ok(tx.error['message'], 'HTTP/2 stream reset with REFUSED_STREAM', 'right error')
        is_ok(len(seen), 6, 'five more streams')
        ua.close()

    with subtest('One request timeout'):
        seen.clear()
        answer[0] = lambda stream, id: Pyjo.IOLoop.timer(0.2, lambda loop: refuse(stream, id))
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton, request_timeout=0.5)
        start = time.monotonic()
        tx = ua.get(url_)
        is_ok(tx.error['message'], 'Request timeout', 'right error')
        ok(time.monotonic() - start < 1, 'the timeout does not start again')
        ok(1 < len(seen) < 6, 'the request has gone again')
        ua.close()

    with subtest('A body that cannot be written again'):
        seen.clear()
        answer[0] = refuse
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
        tx = ua.build_tx('POST', url_)
        tx.req.content.write_chunk(b'one')
        results = []
        ua.start(tx, lambda ua, tx: results.append(tx.error))
        ok(wait(lambda: results), 'the request has ended')
        is_ok(results[0]['message'], 'HTTP/2 stream reset with REFUSED_STREAM', 'right error')
        is_ok(len(seen), 1, 'the request has not gone again')
        ua.close()

    with subtest('Limits and subscribers of the response'):
        with Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1'], max_requests=1, silent=True) as daemon:
            port = daemon.start().ports()[0]
            ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton, max_response_size=1000)
            txs = [ua.build_tx('GET', f'h2c://127.0.0.1:{port}/large') for _ in range(2)]
            finished = []
            for tx in txs:
                tx.res.on('finish', lambda res: finished.append(res))
            results = []
            for tx in txs:
                ua.start(tx, lambda ua, tx: results.append(tx))
            ok(wait(lambda: len(results) == 2), 'both have ended')
            isnt_ok(txs[0].connection, txs[1].connection, 'the second one has gone again')
            is_deeply_ok(
                [tx.error['message'] for tx in results], ['Maximum message size exceeded'] * 2, 'the limit is kept'
            )
            is_ok(len(finished), 2, 'the subscribers are kept')
            ua.close()

    with subtest('Characters of the fields of the response'):
        fields = [('x-foo', '1')]

        def respond(stream, id):
            block = Pyjo.HTTP2.HPACK.new().encode([(':status', '204'), *fields])
            stream.write(Pyjo.HTTP2.Frame.new(type=HEADERS, stream=id, flags=5, data=block).to_bytes())

        answer[0] = respond
        for name, value in (('x\x0d\x0ax-bar', '1'), ('x foo', '1'), ('x-foo', '1\x0ax-bar: 1'), ('x-foo', '\x00')):
            fields[0] = (name, value)
            ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
            is_ok(ua.get(url_).error, {'message': 'HTTP/2 malformed response'}, f'{name!r} of {value!r}')
            ua.close()
        fields[0] = ('x-foo', '\xf6 1')
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
        is_ok(ua.get(url_).res.headers.header('X-Foo'), '\xf6 1', 'any other character of a value')
        ua.close()

    with subtest('Frames of the windows'):
        written = []
        write = Pyjo.UserAgent.HTTP2.object._write

        def count(self, stream):
            written.append(stream['id'])
            write(self, stream)

        def grow(stream, id):
            settings = [(SETTINGS_INITIAL_WINDOW_SIZE, i % 2 * 10) for i in range(2000)]
            stream.write(
                Pyjo.HTTP2.Frame.new(type=WINDOW_UPDATE, increment=1).to_bytes() * 1000
                + Pyjo.HTTP2.Frame.new(type=SETTINGS, settings=settings).to_bytes()
            )
            respond(stream, id)

        answer[0] = grow
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
        with patch.object(Pyjo.UserAgent.HTTP2.object, '_write', count):
            is_ok(ua.get(url_).res.code, 204, 'right status')
        cmp_ok(len(written), '<', 100, 'the stream is not written for each frame')
        ua.close()

    Pyjo.IOLoop.remove(refusing)

with subtest('The tunnel of a proxy'):
    proxied, tunnels = [], []

    @Pyjo.IOLoop.server(address='127.0.0.1')
    def tunnel(loop, stream, id):
        target = []

        @stream.on('read')
        def read(stream, chunk):
            if target:
                target[0].write(chunk)
                return
            proxied.append(chunk)

            def connected(loop, err, out):
                target.append(out)
                tunnels.append(out.handle.getsockname()[1])
                out.on('read', lambda out, chunk: stream.write(chunk))
                out.on('close', lambda out: stream.close())
                stream.on('close', lambda stream: out.close())
                stream.write(b'HTTP/1.1 200 OK\x0d\x0a\x0d\x0a')

            Pyjo.IOLoop.client(connected, address='127.0.0.1', port=int(chunk.split()[1].split(b':')[1]))

    proxy = f'http://user:secret@127.0.0.1:{Pyjo.IOLoop.acceptor(tunnel).port}'

    @get('/proxied')
    def proxied_(c):
        c.render(
            json={
                'version': c.req.version,
                'auth': c.req.headers.proxy_authorization,
                'tunnel': c.tx.remote_port in tunnels,
            }
        )

    listen = ['https://127.0.0.1?alpn=h2&alpn=http/1.1']
    with Pyjo.Server.Daemon.new(app=app, listen=listen, max_requests=2, silent=True) as daemon:
        port = daemon.start().ports()[0]
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton, insecure=True, alpn=['h2', 'http/1.1'])
        ua.proxy.https = proxy
        url_ = f'https://127.0.0.1:{port}/proxied'
        for name in ('first request', 'the same connection'):
            tx = ua.get(url_)
            is_ok(tx.error, None, 'no error')
            is_deeply_ok(tx.res.json(), {'version': '2', 'auth': None, 'tunnel': True}, name)
        is_ok(len(proxied), 1, 'one CONNECT request')
        ok(b'Proxy-Authorization: Basic ' in proxied[0], 'with the credentials')

        # The ones after the last stream of a connection go again, not around the proxy
        results = []
        Pyjo.Promise.all(*[ua.get_p(url_) for _ in range(5)]).then(
            lambda *txs: results.extend(tx.res.json() for tx, *_ in txs)
        ).wait()
        is_deeply_ok(results, [{'version': '2', 'auth': None, 'tunnel': True}] * 5, 'all of them through the proxy')

        # The connections that are not verified are not used once the certificates are verified again
        ua.insecure = False
        like_ok(ua.get(url_).error['message'], r'certificate verify failed', 'right error')
        ua.close()
    Pyjo.IOLoop.remove(tunnel)

with subtest('The server closes the connection'):
    with Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1'], silent=True) as daemon:
        port = daemon.start().ports()[0]
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
        errors = []
        ua.get_p(f'h2c://127.0.0.1:{port}/forever').catch(errors.append)
        wait(lambda: connections(ua) and daemon._connections)
        for id in list(daemon._connections):
            Pyjo.IOLoop.remove(id)
        ok(wait(lambda: errors), 'error')
        is_ok(errors[0], 'Premature connection close', 'premature connection close')
        is_ok(connections(ua), set(), 'connection removed')
        ua.close()

with subtest('ALPN on TLS'):
    listen = ['https://127.0.0.1?alpn=h2&alpn=http/1.1', 'https://127.0.0.1']
    with Pyjo.Server.Daemon.new(app=app, listen=listen, silent=True) as daemon:
        h2, http1 = daemon.start().ports()
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton, insecure=True, alpn=['h2', 'http/1.1'])
        tx = fetch(ua, f'https://127.0.0.1:{h2}/hello')
        is_deeply_ok((tx.res.code, tx.res.json('/version')), (200, '2'), 'HTTP/2 that the server chooses')
        tx = fetch(ua, f'https://127.0.0.1:{http1}/hello')
        is_deeply_ok((tx.res.code, tx.res.json('/version')), (200, '1.1'), 'HTTP/1.1 of a server without ALPN')
        tx = fetch(ua, f'https://127.0.0.1:{http1}/hello')
        is_ok(tx.res.json('/version'), '1.1', 'again')
        ua.close()

        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton, insecure=True)
        tx = fetch(ua, f'https://127.0.0.1:{h2}/hello')
        is_ok(tx.res.json('/version'), '1.1', 'HTTP/1.1 without alpn')
        ua.close()

with subtest('HTTP/2 only over TLS with h2://'):
    listen = ['h2://127.0.0.1', 'https://127.0.0.1']
    with Pyjo.Server.Daemon.new(app=app, listen=listen, silent=True) as daemon:
        h2, http1 = daemon.start().ports()
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton, insecure=True, max_redirects=1)
        tx = fetch(ua, f'h2://127.0.0.1:{h2}/hello')
        is_deeply_ok((tx.res.code, tx.res.json('/version')), (200, '2'), 'h2:// of both sides')

        # A redirect to https of the same host stays h2, with its secure cookies
        tx = fetch(ua, f'h2://127.0.0.1:{h2}/secure')
        is_deeply_ok(
            (tx.req.url.protocol, tx.res.json('/version'), tx.res.json('/cookie')),
            ('h2', '2', 'token=xyz'),
            'redirect to https of the same host',
        )

        # A server without h2, and a client without it
        error = fetch(ua, f'h2://127.0.0.1:{http1}/hello')
        is_ok(error, 'HTTP/2 not negotiated with ALPN', 'server without h2')
        ua.close()
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton, insecure=True)
        error = fetch(ua, f'https://127.0.0.1:{h2}/hello')
        ok(isinstance(error, str), f'connection without h2 closed ({error})')
        ua.close()

    t2 = Pyjo.Test.Pyjo.new(app)
    t2.ua.insecure = True
    is_ok(t2.ua.server.url('h2').scheme, 'h2', 'server of the user agent')
    t2.get_ok('/hello').status_is(200).json_is('/version', '2')

with subtest('PYJO_ALPN'):
    with patch.dict(os.environ, PYJO_ALPN='h2, http/1.1'):
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton, insecure=True)
    is_deeply_ok(ua.alpn, ['h2', 'http/1.1'], 'protocols')
    with Pyjo.Server.Daemon.new(app=app, listen=['https://127.0.0.1?alpn=h2&alpn=http/1.1'], silent=True) as daemon:
        port = daemon.start().ports()[0]
        is_ok(fetch(ua, f'https://127.0.0.1:{port}/hello').res.json('/version'), '2', 'HTTP/2')
    ua.close()


def opened(ua, url):
    # A WebSocket, or the error of its handshake
    results = []
    ua.websocket_p(url).then(results.append, results.append).wait()
    return results[0]


def roundtrip(ws, text):
    messages = []
    ws.once('message', lambda ws, msg: messages.append(msg))
    ws.send(text)
    wait(lambda: messages)
    return messages[0] if messages else None


def closes(ws):
    codes = []
    ws.on('finish', lambda ws, code, reason: codes.append((code, reason)))
    return codes


with subtest('WebSockets with the extended CONNECT of RFC 8441'):
    events.clear()
    ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
    first = fetch(ua, url.clone().set(path='/hello'))
    ws = opened(ua, url.clone().set(path='/ws'))
    ok(ws.is_websocket, 'WebSocket')
    is_ok((ws.handshake.res.code, ws.handshake.res.version), (101, '2'), 'handshake of HTTP/2 as the 101 of HTTP/1.1')
    is_ok(ws.connection, first.connection, 'on the connection of the requests')
    is_ok(roundtrip(ws, 'hello'), 'hello 2', 'message both ways')
    other = opened(ua, url.clone().set(path='/ws'))
    is_ok(roundtrip(other, 'other'), 'other 2', 'another WebSocket at the same time')
    is_ok(fetch(ua, url.clone().set(path='/hello')).res.code, 200, 'a request at the same time')
    is_ok(roundtrip(ws, 'again'), 'again 2', 'the first goes on')

    # The close frame of the client, and the one of the server
    codes = closes(ws)
    ws.finish(1000)
    ok(wait(lambda: codes and ('server', 1000) in events), 'closed by the client')
    is_ok(codes[0][0], 1000, 'code of the client')
    codes = closes(other)
    other.send('bye')
    ok(wait(lambda: codes), 'closed by the server')
    is_deeply_ok(codes[0], (4000, 'bye'), 'code and reason of the server')
    is_ok(fetch(ua, url.clone().set(path='/hello')).connection, first.connection, 'the connection goes on')

    # The inactivity timeout of the stream of a WebSocket, which the server resets alone
    idle = opened(ua, url.clone().set(path='/ws/idle'))
    codes = closes(idle)
    ok(wait(lambda: codes), 'idle WebSocket ended')
    is_ok(codes[0][0], 1006, 'without a close frame')
    is_ok(fetch(ua, url.clone().set(path='/hello')).connection, first.connection, 'the connection goes on')
    is_ok(len(connections(ua)), 1, 'one connection')
    ua.close()

with subtest('Many large compressed messages at once'):
    ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
    extensions = {'Sec-WebSocket-Extensions': 'permessage-deflate'}

    def started(path):
        results = []
        ua.websocket_p(url.clone().set(path=path), extensions).then(results.append, results.append).wait()
        return results[0]

    # The server, whose event loop has other events between the messages, which take more than the window of the stream,
    # with random bytes that do not compress
    events.clear()
    ws = started('/ws/large')
    ok(ws.compressed, 'compressed')
    noise = random.Random(1).randbytes(20000).hex()
    ticks = Pyjo.IOLoop.recurring(0, lambda loop: uploads.append(1))
    for i in range(100, 200):
        ws.send(f'{i}' + noise + 'a' * 200000)
    ws.finish(1000)
    ok(wait(lambda: events), 'finished')
    Pyjo.IOLoop.remove(ticks)
    is_deeply_ok(events, [('large', 1000)], 'closed by the client after the messages')
    is_deeply_ok([msg for msg, _ in uploaded], [str(i) for i in range(100, 200)], 'all messages in the right order')
    ok(len({tick for _, tick in uploaded}) > 10, 'other events are handled between messages')

    # The user agent
    ws = started('/ws/large_send')
    codes, received, progress = closes(ws), [], {}

    @ws.on('message')
    def message(ws, msg):
        received.append(msg[:3])
        Pyjo.IOLoop.timer(0, lambda loop: progress.setdefault('first', len(received)))

    ws.send('start')
    ok(wait(lambda: codes), 'finished')
    is_deeply_ok(received, [str(i) for i in range(100, 300)], 'all messages in the right order')
    ok(progress['first'] < 10, 'event loop is not blocked')
    is_ok(codes[0][0], 1005, 'right status')
    is_ok(fetch(ua, url.clone().set(path='/hello')).res.code, 200, 'the connection goes on')
    ua.close()

with subtest('A server of HTTP/2 without WebSockets'):
    with patch.object(Pyjo.Server.HTTP2, 'SETTINGS_ENABLE_CONNECT_PROTOCOL', 0xF0):
        with Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1'], silent=True) as daemon:
            port = daemon.start().ports()[0]
            ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
            is_ok(opened(ua, f'h2c://127.0.0.1:{port}/ws'), 'HTTP/2 server without WebSockets', 'handshake failed')
            is_ok(fetch(ua, f'h2c://127.0.0.1:{port}/hello').res.code, 200, 'the requests go on')
            ua.close()

with subtest('WebSockets with ALPN on TLS'):
    with Pyjo.Server.Daemon.new(
        app=app, listen=['https://127.0.0.1?alpn=h2,http/1.1', 'h2://127.0.0.1'], silent=True
    ) as daemon:
        port, h2 = daemon.start().ports()
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton, insecure=True, alpn=['h2', 'http/1.1'])

        # A connection of HTTP/1.1 of its own, without a connection of HTTP/2 to the server, as a browser has it
        ws = opened(ua, f'wss://127.0.0.1:{port}/ws')
        is_ok(ws.handshake.res.version, '1.1', 'HTTP/1.1 without a connection of HTTP/2')
        is_ok(roundtrip(ws, 'hi'), 'hi 1.1', 'message')
        ws.finish()

        # A stream of the connection of HTTP/2 of the requests
        tx = fetch(ua, f'https://127.0.0.1:{port}/hello')
        is_ok(tx.res.json('/version'), '2', 'request of HTTP/2')
        ws = opened(ua, f'wss://127.0.0.1:{port}/ws')
        is_ok((ws.handshake.res.version, ws.connection), ('2', tx.connection), 'on the connection of HTTP/2')
        is_ok(roundtrip(ws, 'hi'), 'hi 2', 'message')
        ws.finish()

        # Only HTTP/2 over TLS
        ws = opened(ua, f'h2://127.0.0.1:{h2}/ws')
        is_ok(ws.handshake.res.version, '2', 'h2:// of both sides')
        is_ok(roundtrip(ws, 'hi'), 'hi 2', 'message')
        ws.finish()
        ua.close()

Pyjo.IOLoop.remove(ticker)

done_testing()
