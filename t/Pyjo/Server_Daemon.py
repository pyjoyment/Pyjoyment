import os


os.environ['PYJO_NO_TLS'] = '1'
# Left out from Mojolicious: MOJO_REACTOR, as the tests run on the reactor that Pyjo.Reactor.detect gives

import Pyjo.App
import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Server
import Pyjo.Server.Daemon
import Pyjo.Transaction.HTTP
import Pyjo.URL
import Pyjo.UserAgent
import Pyjo.WebSocket
import Pyjoyment
import Pyjoyment.HelloWorld

from Pyjo.File import tempdir
from Pyjo.Test import *
from Pyjo.WebSocket import WS_TEXT, build_frame

import contextlib
import gc
import io
import re
import socket

from unittest.mock import patch


class TestApp(Pyjoyment.object):
    def handler(self, tx):
        tx.res.code = 200
        tx.res.body = b'Hello TestApp!'
        tx.resume()


with subtest('Minimal application'):
    ua = Pyjo.UserAgent.new()
    ua.server.app = TestApp()
    tx = ua.get('/')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'Hello TestApp!', 'right content')

with subtest('Timeouts'):
    with patch.dict(os.environ):
        os.environ.pop('PYJO_INACTIVITY_TIMEOUT', None)
        os.environ.pop('PYJO_KEEP_ALIVE_TIMEOUT', None)
        is_ok(Pyjo.Server.Daemon.new().inactivity_timeout, 30, 'right value')
        os.environ['PYJO_INACTIVITY_TIMEOUT'] = '25'
        is_ok(Pyjo.Server.Daemon.new().inactivity_timeout, 25, 'right value')
        os.environ['PYJO_INACTIVITY_TIMEOUT'] = '0'
        is_ok(Pyjo.Server.Daemon.new().inactivity_timeout, 0, 'right value')
        is_ok(Pyjo.Server.Daemon.new().keep_alive_timeout, 5, 'right value')
        os.environ['PYJO_KEEP_ALIVE_TIMEOUT'] = '25'
        is_ok(Pyjo.Server.Daemon.new().keep_alive_timeout, 25, 'right value')
        os.environ['PYJO_KEEP_ALIVE_TIMEOUT'] = '0'
        is_ok(Pyjo.Server.Daemon.new().keep_alive_timeout, 0, 'right value')

with subtest('Listen'):
    with patch.dict(os.environ):
        os.environ.pop('PYJO_LISTEN', None)
        # Not in Mojolicious: PORT, which is not set for the test
        os.environ.pop('PORT', None)
        is_deeply_ok(Pyjo.Server.Daemon.new().listen, ['http://*:3000'], 'right value')
        os.environ['PYJO_LISTEN'] = 'http://127.0.0.1:8080'
        is_deeply_ok(Pyjo.Server.Daemon.new().listen, ['http://127.0.0.1:8080'], 'right value')
        os.environ['PYJO_LISTEN'] = 'http://*:80,https://*:443'
        is_deeply_ok(Pyjo.Server.Daemon.new().listen, ['http://*:80', 'https://*:443'], 'right value')

        # Not in Mojolicious: PORT, of the platforms that tell the port to listen on, as Knative, Cloud Run and Heroku,
        # after PYJO_LISTEN
        os.environ['PORT'] = '8080'
        is_deeply_ok(Pyjo.Server.Daemon.new().listen, ['http://*:80', 'https://*:443'], 'PYJO_LISTEN first')
        os.environ.pop('PYJO_LISTEN')
        is_deeply_ok(Pyjo.Server.Daemon.new().listen, ['http://*:8080'], 'port of PORT')
        os.environ['PORT'] = ''
        is_deeply_ok(Pyjo.Server.Daemon.new().listen, ['http://*:3000'], 'empty PORT')
        os.environ['PORT'] = 'http'
        is_deeply_ok(Pyjo.Server.Daemon.new().listen, ['http://*:3000'], 'PORT that is not a port')

with subtest('Reverse proxy'):
    ok(not Pyjo.Server.Daemon.new().reverse_proxy, 'no reverse proxy')
    with patch.dict(os.environ, {'PYJO_REVERSE_PROXY': '1'}):
        ok(Pyjo.Server.Daemon.new().reverse_proxy, 'reverse proxy')

with subtest('Config'):
    app = Pyjoyment.new()
    is_ok(app.config('foo'), None, 'no value')
    is_deeply_ok(app.config(foo='bar').config(), {'foo': 'bar'}, 'right value')
    is_ok(app.config('foo'), 'bar', 'right value')
    del app.config()['foo']
    is_ok(app.config('foo'), None, 'no value')
    app.config(foo='bar', baz='yada')
    is_ok(app.config({'test': 23}).config()['test'], 23, 'right value')
    is_deeply_ok(app.config(), {'foo': 'bar', 'baz': 'yada', 'test': 23}, 'right value')

# Not in Mojolicious: the scripts and modules that Mojo has in t/mojo/lib, written into a temporary directory
tmp = tempdir()
tmp.child('myapp.py').spew(
    'import sys\n\nfrom Pyjoyment.Lite import app\n\napp.config(script=sys.argv[0])\n\napp.start()\n'
)
tmp.child('A.py').spew('class A:\n    pass\n')
tmp.child('LoaderException.py').spew('class LoaderException:\n    def new(self):\n        pass\n\n\nfoo = {\n')

with subtest('Loading'):
    daemon = Pyjo.Server.Daemon.new()
    path = tmp.child('myapp.py')
    app = daemon.load_app(path)
    is_ok(f'{type(app).__module__}.{type(app).__qualname__}', 'Pyjoyment.Lite.Pyjoyment_Lite', 'right reference')
    is_ok(daemon.app.config('script'), path.to_abs().to_str(), 'right script name')
    is_ok(type(daemon.build_app(f'{__name__}.TestApp')).__qualname__, 'TestApp', 'right reference')
    is_ok(type(daemon.app).__qualname__, 'TestApp', 'right reference')

with subtest('Load broken app'):
    throws_ok(
        lambda: Pyjo.Server.Daemon.new().load_app(tmp.child('A.py')),
        re.compile(r'did not return an application object'),
        'right error',
    )
    try:
        Pyjo.Server.Daemon.new().load_app(tmp.child('LoaderException.py'))
        err = ''
    except Exception as e:
        err = str(e)
    # Unlike Mojolicious: the message of Python for the syntax error
    like_ok(err, r"'\{' was never closed", 'right error')
    like_ok(err, r"^Can't load application", 'right error')

# Left out from Mojolicious: the subtest "Load app using module_true", a feature of Perl 5.38

with subtest('Load missing application class'):
    throws_ok(
        lambda: Pyjo.Server.Daemon.new().build_app('Pyjo.DoesNotExist'),
        re.compile(r'^Can\'t find application class "Pyjo\.DoesNotExist" in sys\.path'),
        'right error',
    )

with subtest('Invalid listen location'):
    throws_ok(
        lambda: Pyjo.Server.Daemon.new(listen=['fail']).start(),
        re.compile(r'Invalid listen location'),
        'right error',
    )

# Not in Mojolicious: a location of a Pyjo.URL object, which Mojo::URL->new takes as it stringifies a Mojo::URL
# Not in Mojolicious: a transaction as a context manager, which ends a handler with the default error after an
# exception, and keeps the connection
with subtest('Transaction as a context manager'):

    class App(Pyjo.App.object):
        def handler(self, tx):
            with tx:
                tx.res.code = 200
                tx.res.body = b'works!'
                if tx.req.url.path == '/die':
                    raise Exception('Something went wrong!')

    with Pyjo.Server.Daemon.new(app=App.new(), listen=['http://127.0.0.1'], silent=True) as daemon:
        port = daemon.start().ports()[0]
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
        tx = ua.get(f'http://127.0.0.1:{port}/')
        is_ok(tx.res.code, 200, 'right status')
        is_ok(tx.res.body, b'works!', 'right content')
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            tx = ua.get(f'http://127.0.0.1:{port}/die')
        is_ok(tx.res.code, 500, 'right status')
        is_ok(tx.res.body, b'Internal Server Error', 'right content')
        like_ok(err.getvalue(), r'^Something went wrong! at ', 'warning')
        tx = ua.get(f'http://127.0.0.1:{port}/')
        ok(tx.kept_alive, 'kept alive')
        is_ok(tx.res.body, b'works!', 'right content')

with subtest('Message of the listen location is flushed'):
    # The values of stdout when it is flushed
    class Stdout(io.StringIO):
        def __init__(self):
            super().__init__()
            self.flushed = []

        def flush(self):
            self.flushed.append(self.getvalue())

    with contextlib.redirect_stdout(Stdout()) as stdout, Pyjo.Server.Daemon.new(listen=['http://127.0.0.1']) as daemon:
        port = daemon.start().ports()[0]
    is_deeply_ok(stdout.flushed, [f'Web application available at http://127.0.0.1:{port}\n'], 'flushed')

with subtest('Listen location of a URL object'):
    url = Pyjo.URL.new().set(scheme='http', host='127.0.0.1')
    with Pyjo.Server.Daemon.new(listen=[url], silent=True) as daemon:
        port = daemon.start().ports()[0]
        is_ok(Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton).get(f'http://127.0.0.1:{port}/').res.code, 200, 'served')
    throws_ok(
        lambda: Pyjo.Server.Daemon.new(listen=[Pyjo.URL.new('fail')]).start(),
        re.compile(r'Invalid listen location "fail"'),
        'right error',
    )

with subtest('Transaction'):
    app = Pyjoyment.new()
    isa_ok(app.build_tx(), Pyjo.Transaction.HTTP.object, 'right transaction')

app = Pyjoyment.new()

ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)

with subtest('Moniker'):
    ua.server.app = app
    # Unlike Mojolicious: the moniker of Pyjoyment
    is_ok(ua.server.app.moniker, 'pyjoyment', 'right moniker')

# Silence
app.log.level = 'fatal'


@app.routes.post('/chunked')
def chunked(c):
    params = c.req.params.to_dict()
    chunks = []
    for key in sorted(params):
        chunks.append(params[key].encode())

    def cb(c):
        chunk = chunks.pop(0) if chunks else b''
        c.write_chunk(chunk, cb if chunk else None)

    cb(c)


local_address = local_port = remote_address = remote_port = None


@app.routes.post('/upload')
def upload(c):
    global local_address, local_port, remote_address, remote_port
    local_address = c.tx.local_address
    local_port = c.tx.local_port
    remote_address = c.tx.remote_address
    remote_port = c.tx.remote_port
    c.render(data=c.req.upload('file').slurp())


@app.routes.any('/port')
def port_action(c):
    c.render(text=c.req.url.to_abs().port)


@app.routes.any('/timeout')
def timeout_action(c):
    id = c.tx.connection
    c.res.headers.header('X-Connection-ID', id)
    c.render(text=f'{Pyjo.IOLoop.stream(id).timeout:g}')


@app.routes.get('/large_headers')
def large_headers(c):
    for n in range(1, 21):
        c.res.headers.header(f'X-Test-{n}', 'a' * 8000)
    c.render(text='Large!')


app.routes.any('/*whatever', {'text': 'Whatever!'})

with subtest('Normal request'):
    tx = ua.get('/normal/')
    ok(tx.keep_alive, 'will be kept alive')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'Whatever!', 'right content')

with subtest('Headers larger than a single chunk'):
    tx = ua.get('/large_headers')
    ok(tx.keep_alive, 'will be kept alive')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.headers.header('X-Test-1'), 'a' * 8000, 'right "X-Test-1" value')
    is_ok(tx.res.headers.header('X-Test-20'), 'a' * 8000, 'right "X-Test-20" value')
    is_ok(tx.res.body, b'Large!', 'right content')

with subtest('Keep-alive request'):
    tx = ua.get('/normal/')
    ok(tx.keep_alive, 'will be kept alive')
    ok(tx.kept_alive, 'was kept alive')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'Whatever!', 'right content')

with subtest('Non-keep-alive request'):
    tx = ua.get('/close/', {'Connection': 'close'})
    ok(not tx.keep_alive, 'will not be kept alive')
    ok(tx.kept_alive, 'was kept alive')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'Whatever!', 'right content')

with subtest('Second non-keep-alive request'):
    tx = ua.get('/close/', {'Connection': 'close'})
    ok(not tx.keep_alive, 'will not be kept alive')
    ok(not tx.kept_alive, 'was not kept alive')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'Whatever!', 'right content')

with subtest('HTTP/1.0 request'):
    tx = ua.build_tx('GET', '/normal/')
    tx.req.version = '1.0'
    tx = ua.start(tx)
    ok(not tx.keep_alive, 'will not be kept alive')
    is_ok(tx.res.version, '1.1', 'right version')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'Whatever!', 'right content')

with subtest('POST request'):
    tx = ua.post('/fun/', {'Expect': 'fun'}, 'foo bar baz' * 128)
    ok(tx.connection is not None, 'has connection id')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'Whatever!', 'right content')

with subtest('Concurrent requests'):
    tx = ua.post('/fun/', {'Expect': 'fun'}, 'foo bar baz' * 128)
    txs = []
    Pyjo.Promise.all(
        ua.get_p('/concurrent1/'),
        ua.post_p('/concurrent2/', {'Expect': 'fun'}, 'bar baz foo' * 128),
        ua.get_p('/concurrent3/'),
    ).then(lambda *results: txs.extend(result[0] for result in results)).wait()
    tx, tx2, tx3 = txs
    ok(tx.is_finished, 'transaction is finished')
    is_ok(tx.res.body, b'Whatever!', 'right content')
    ok(not tx.error, 'no error')
    ok(tx2.is_finished, 'transaction is finished')
    is_ok(tx2.res.body, b'Whatever!', 'right content')
    ok(not tx2.error, 'no error')
    ok(tx3.is_finished, 'transaction is finished')
    is_ok(tx3.res.body, b'Whatever!', 'right content')
    ok(not tx3.error, 'no error')

with subtest('Form with chunked response'):
    params = {}
    for i in range(1, 11):
        params[f'test{i}'] = i
    result = ''
    for key in sorted(params):
        result += str(params[key])
    tx = ua.post('/chunked', form=params)
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, result.encode(), 'right content')

with subtest('Upload'):
    result = ''
    tx = ua.post('/upload', form={'file': {'content': result}})
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, result.encode(), 'right content')
    ok(tx.local_address, 'has local address')
    ok(tx.local_port > 0, 'has local port')
    ok(tx.original_remote_address, 'has original remote address')
    ok(tx.remote_address, 'has remote address')
    ok(tx.remote_port > 0, 'has remote port')
    ok(local_address, 'has local address')
    ok(local_port > 0, 'has local port')
    ok(remote_address, 'has remote address')
    ok(remote_port > 0, 'has remote port')

with subtest('Timeout'):
    tx = ua.get('/timeout')
    ok(tx.keep_alive, 'will be kept alive')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'30', 'inactivity timeout was used for the request')
    is_ok(
        Pyjo.IOLoop.stream(tx.res.headers.header('X-Connection-ID')).timeout,
        5,
        'keep-alive timeout was assigned after the request',
    )

with subtest('Pipelined'):
    daemon = Pyjo.Server.Daemon.new(listen=['http://127.0.0.1'], silent=True)
    port = daemon.start().ports()[0]
    # Unlike Mojolicious: the moniker of Pyjo.HelloWorld
    is_ok(daemon.app.moniker, 'pyjo-hello_world', 'right moniker')
    buffer = b''

    @Pyjo.IOLoop.client(port=port)
    def id(loop, err, stream):
        @stream.on('read')
        def read(stream, chunk):
            global buffer
            buffer += chunk
            buffer, count = re.subn(rb' is working!.*is working!$', b'', buffer, flags=re.S)
            if count:
                Pyjo.IOLoop.remove(id)
                Pyjo.IOLoop.stop()

        stream.write(
            b'GET /pipeline1/ HTTP/1.1\x0d\x0a'
            b'Content-Length: 0\x0d\x0a\x0d\x0a'
            b'GET /pipeline2/ HTTP/1.1\x0d\x0a'
            b'Content-Length: 0\x0d\x0a\x0d\x0a'
        )

    Pyjo.IOLoop.start()
    # Unlike Mojolicious: Pyjo.HelloWorld answers "Your Pyjo is working!"
    like_ok(buffer, rb'Pyjo$', 'transactions were pipelined')

# Not in Mojolicious: the end of the connection in the response, and a body that would become a request
with subtest('Pipelined with more than the leftover limit'):
    evil = b'\x0d\x0a' * 4500 + b'GET /evil HTTP/1.1\x0d\x0a\x0d\x0a'
    one = b'POST /one HTTP/1.1\x0d\x0aContent-Length: %d\x0d\x0a\x0d\x0a' % len(evil) + evil
    daemon = Pyjo.Server.Daemon.new(listen=['http://127.0.0.1'], silent=True)
    port = daemon.start().ports()[0]
    paths = []

    @daemon.unsubscribe('request').on('request')
    def pipelined(daemon, tx):
        paths.append(str(tx.req.url.path))
        tx.res.code = 200
        tx.res.body = b'ok'
        # The first response waits for the rest of the requests
        Pyjo.IOLoop.timer(0.5 if len(paths) == 1 else 0, lambda loop: tx.resume())

    received = []

    @Pyjo.IOLoop.client(port=port)
    def gap(loop, err, stream):
        stream.on('read', lambda stream, chunk: received.append(chunk))
        stream.on('close', lambda stream: Pyjo.IOLoop.stop())
        stream.write(b'GET /slow HTTP/1.1\x0d\x0a\x0d\x0a')
        # The rest comes in two parts, with the data between them dropped
        Pyjo.IOLoop.timer(0.1, lambda loop: stream.write(one * 60))

    guard = Pyjo.IOLoop.timer(10, lambda loop: loop.stop())
    Pyjo.IOLoop.start()
    Pyjo.IOLoop.remove(guard)
    is_deeply_ok(paths, ['/slow'], 'no request after the gap')
    is_ok(b''.join(received).count(b'HTTP/1.1 200 OK'), 1, 'first request answered')
    like_ok(b''.join(received), rb'Connection: close', 'connection has been closed')

with subtest('Pipelined with invalid header'):
    daemon = Pyjo.Server.Daemon.new(listen=['http://127.0.0.1'], silent=True)
    port = daemon.start().ports()[0]
    buffer = b''

    @Pyjo.IOLoop.client(port=port)
    def invalid_header_client(loop, err, stream):
        @stream.on('read')
        def read(stream, chunk):
            global buffer
            buffer += chunk

        stream.on('close', lambda stream: Pyjo.IOLoop.stop())
        stream.write(b'GET /pipeline1/ HTTP/1.1\x0d\x0a \x0d\x0aGET /pipeline2/ HTTP/1.1\x0d\x0a\x0d\x0a')

    Pyjo.IOLoop.start()
    is_ok(len(re.findall(rb'HTTP/1\.1 \d+', buffer)), 1, 'one response')
    like_ok(buffer, rb'Connection: close', 'connection has been closed')

with subtest('Pipelined with chunked HTTP/1.0 request'):
    daemon = Pyjo.Server.Daemon.new(listen=['http://127.0.0.1'], silent=True)
    port = daemon.start().ports()[0]
    requests = []
    daemon.on('request', lambda daemon, tx: requests.append([str(tx.req.url.path), tx.req.body]))
    closed = []

    @Pyjo.IOLoop.client(port=port)
    def chunked_client(loop, err, stream):
        @stream.on('close')
        def close(stream):
            closed.append(True)
            Pyjo.IOLoop.stop()

        stream.write(
            b'POST /pipeline1/ HTTP/1.0\x0d\x0aConnection: keep-alive\x0d\x0aTransfer-Encoding: chunked\x0d\x0a\x0d\x0a'
            b'3\x0d\x0aabc\x0d\x0a0\x0d\x0a\x0d\x0aGET /pipeline2/ HTTP/1.1\x0d\x0a\x0d\x0a'
        )

    timer = Pyjo.IOLoop.timer(3, lambda loop: Pyjo.IOLoop.stop())
    Pyjo.IOLoop.start()
    Pyjo.IOLoop.remove(timer)
    is_deeply_ok(requests, [['/pipeline1/', b'abc']], 'one request')
    ok(closed, 'connection has been closed')

with subtest('Too much pipelined data'):
    os.environ['PYJO_MAX_LEFTOVER_SIZE'] = '1024'
    daemon = Pyjo.Server.Daemon.new(listen=['http://127.0.0.1'], silent=True).unsubscribe('request')
    port = daemon.start().ports()[0]

    def write(data):
        got = {'buffer': b'', 'closed': 0}

        @Pyjo.IOLoop.client(port=port)
        def client(loop, err, stream):
            @stream.on('read')
            def read(stream, chunk):
                got['buffer'] += chunk

            @stream.on('close')
            def close(stream):
                got['closed'] += 1
                Pyjo.IOLoop.stop()

            stream.write(data)

        timer = Pyjo.IOLoop.timer(3, lambda loop: Pyjo.IOLoop.stop())
        Pyjo.IOLoop.start()
        Pyjo.IOLoop.remove(timer)
        return got['buffer'], got['closed']

    with subtest('HTTP'):
        data = b'GET /pipeline1/ HTTP/1.1\x0d\x0a\x0d\x0a' + b'GET /pipeline2/ HTTP/1.1\x0d\x0a\x0d\x0a' * 7000
        requests = []

        @daemon.on('request')
        def pipelined_http(daemon, tx):
            requests.append(tx.req.url.path.to_str())
            tx.res.code = 200
            tx.res.body = b'Works!'
            if len(requests) > 1:
                return tx.resume()

            # Everything has to arrive before the response is sent
            stream = Pyjo.IOLoop.stream(tx.connection)
            stream.on('read', lambda stream, chunk: tx.resume() if stream.bytes_read == len(data) else None)

        buffer, closed = write(data)
        daemon.unsubscribe('request')
        is_deeply_ok(requests, ['/pipeline1/'], 'one request')
        like_ok(buffer, rb'(?s)^HTTP/1\.1 200 OK.*Works!$', 'right response')
        ok(closed, 'connection has been closed')

    with subtest('WebSocket'):
        data = (
            b'GET / HTTP/1.1\x0d\x0a'
            b'Connection: Upgrade\x0d\x0a'
            b'Upgrade: websocket\x0d\x0a'
            b'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\x0d\x0a'
            b'Sec-WebSocket-Version: 13\x0d\x0a\x0d\x0a' + build_frame(1, 1, 0, 0, 0, WS_TEXT, b'test') * 20000
        )
        messages, finish = [], []

        @daemon.on('request')
        def pipelined_websocket(daemon, ws):
            ws.on('message', lambda ws, msg: messages.append(msg))
            ws.on('finish', lambda ws, code, reason: finish.append(code))
            ws.handshake.res.code = 101

            # Everything has to arrive before the response is sent
            stream = Pyjo.IOLoop.stream(ws.connection)
            stream.on('read', lambda stream, chunk: ws.handshake.resume() if stream.bytes_read == len(data) else None)

        buffer, closed = write(data)
        like_ok(buffer, rb'^HTTP/1\.1 101 Switching Protocols', 'right response')
        is_ok(len(messages), 0, 'no messages')
        is_deeply_ok(finish, [1006], 'WebSocket has been closed')
        ok(closed, 'connection has been closed')

    del os.environ['PYJO_MAX_LEFTOVER_SIZE']

with subtest('Chunked HTTP/1.0 response'):
    tx = Pyjo.Transaction.HTTP.new()
    tx.res.parse(b'HTTP/1.0 200 OK\x0d\x0aConnection: keep-alive\x0d\x0aContent-Length: 3\x0d\x0a\x0d\x0aabc')
    ok(tx.keep_alive, 'will be kept alive')

    tx = Pyjo.Transaction.HTTP.new()
    tx.res.parse(b'HTTP/1.0 200 OK\x0d\x0aConnection: keep-alive\x0d\x0aTransfer-Encoding: chunked\x0d\x0a\x0d\x0a')
    ok(not tx.keep_alive, 'will not be kept alive')
    tx.res.parse(b'3\x0d\x0aabc\x0d\x0a0\x0d\x0a\x0d\x0a')
    ok(tx.res.is_finished, 'response is finished')
    is_ok(tx.res.body, b'abc', 'right content')
    ok(not tx.keep_alive, 'will not be kept alive')

with subtest('Empty lines between requests'):
    daemon = Pyjo.Server.Daemon.new(listen=['http://127.0.0.1'], silent=True)
    port = daemon.start().ports()[0]
    buffer = b''

    @Pyjo.IOLoop.client(port=port)
    def empty_lines_client(loop, err, stream):
        @stream.on('read')
        def read(stream, chunk):
            global buffer
            buffer += chunk

        stream.on('close', lambda stream: Pyjo.IOLoop.stop())
        stream.write(b'GET /1 HTTP/1.1\x0d\x0a\x0d\x0a')
        Pyjo.IOLoop.timer(0.25, lambda loop: stream.write(b'\x0d\x0a'))
        Pyjo.IOLoop.timer(0.5, lambda loop: stream.write(b'GET /2 HTTP/1.1\x0d\x0aConnection: close\x0d\x0a\x0d\x0a'))

    Pyjo.IOLoop.start()
    is_deeply_ok(re.findall(rb'HTTP/1\.1 \d+', buffer), [b'HTTP/1.1 200', b'HTTP/1.1 200'], 'two successful responses')

with subtest('Bad requests'):
    # Unlike Mojolicious: Pyjo.HelloWorld, the default application, has no hooks
    daemon = Pyjo.Server.Daemon.new(app=Pyjoyment.HelloWorld.new(), listen=['http://127.0.0.1'], silent=True)
    daemon.app.log.level = 'fatal'
    daemon.app.max_request_size = 1024
    port = daemon.start().ports()[0]
    requests = []
    daemon.on('request', lambda daemon, tx: requests.append(str(tx.req.url.path)))

    def bad_request(data):
        buffer = []

        @Pyjo.IOLoop.client(port=port)
        def client(loop, err, stream):
            stream.on('read', lambda stream, chunk: buffer.append(chunk))
            stream.on('close', lambda stream: Pyjo.IOLoop.stop())
            stream.write(data)

        Pyjo.IOLoop.start()
        return b''.join(buffer)

    with subtest('Too many headers'):
        buffer = bad_request(b'GET /headers HTTP/1.1\x0d\x0a' + b'X-Test: 1\x0d\x0a' * 100 + b'\x0d\x0a')
        like_ok(buffer, rb'^HTTP/1\.1 400 Bad Request', 'right status')
        like_ok(buffer, rb'Connection: close', 'connection has been closed')
        is_deeply_ok(requests, [], 'application has not been reached')

    with subtest('Invalid header'):
        buffer = bad_request(b'GET /invalid HTTP/1.1\x0d\x0a \x0d\x0a')
        like_ok(buffer, rb'^HTTP/1\.1 400 Bad Request', 'right status')
        like_ok(buffer, rb'Connection: close', 'connection has been closed')
        is_deeply_ok(requests, [], 'application has not been reached')

    with subtest('Ambiguous framing'):
        buffer = bad_request(
            b'POST /framing HTTP/1.1\x0d\x0aContent-Length: 1\x0d\x0aContent-Length: 2\x0d\x0a\x0d\x0aab'
        )
        like_ok(buffer, rb'^HTTP/1\.1 400 Bad Request', 'right status')
        like_ok(buffer, rb'Connection: close', 'connection has been closed')
        is_deeply_ok(requests, [], 'application has not been reached')

    with subtest('Invalid start-line'):
        buffer = bad_request(b'GET /start-line\x0d\x0a\x0d\x0a')
        like_ok(buffer, rb'^HTTP/1\.1 400 Bad Request', 'right status')
        like_ok(buffer, rb'Connection: close', 'connection has been closed')
        is_deeply_ok(requests, [], 'application has not been reached')

    with subtest('Start-line too long'):
        # Unlike Mojolicious: the limit of a line is 64KiB, where Mojo has 8KiB
        buffer = bad_request(b'GET /' + b'a' * 65536 + b' HTTP/1.1\x0d\x0a\x0d\x0a')
        like_ok(buffer, rb'^HTTP/1\.1 400 Bad Request', 'right status')
        like_ok(buffer, rb'Connection: close', 'connection has been closed')
        is_deeply_ok(requests, [], 'application has not been reached')

    with subtest('Body too large with invalid header'):
        buffer = bad_request(
            b'POST /invalid HTTP/1.1\x0d\x0a \x0d\x0aContent-Length: 2048\x0d\x0a\x0d\x0a' + b'a' * 2048
        )
        like_ok(buffer, rb'^HTTP/1\.1 400 Bad Request', 'right status')
        like_ok(buffer, rb'Connection: close', 'connection has been closed')
        is_deeply_ok(requests, [], 'application has not been reached')

    with subtest('Body too large with ambiguous framing'):
        head = b'POST /framing HTTP/1.1\x0d\x0aContent-Length: 2048\x0d\x0aTransfer-Encoding: chunked\x0d\x0a\x0d\x0a'
        buffer = bad_request(head + b'800\x0d\x0a' + b'a' * 2048)
        like_ok(buffer, rb'^HTTP/1\.1 400 Bad Request', 'right status')
        like_ok(buffer, rb'Connection: close', 'connection has been closed')
        is_deeply_ok(requests, [], 'application has not been reached')

    with subtest('Custom error'):

        @daemon.app.hook('after_build_tx')
        def custom_error(tx, app):
            tx.req.content.on('body', lambda content: setattr(tx.req, 'error', {'message': 'Custom error'}))

        buffer = bad_request(b'GET /custom HTTP/1.1\x0d\x0a\x0d\x0a')
        like_ok(buffer, rb'^HTTP/1\.1 200 OK', 'right status')
        like_ok(buffer, rb'Connection: close', 'connection has been closed')
        is_deeply_ok(requests, ['/custom'], 'application has been reached')
        requests.clear()

    with subtest('Body too large'):
        buffer = bad_request(b'POST /body HTTP/1.1\x0d\x0aContent-Length: 2048\x0d\x0a\x0d\x0a' + b'a' * 2048)
        like_ok(buffer, rb'^HTTP/1\.1 200 OK', 'right status')
        like_ok(buffer, rb'Connection: close', 'connection has been closed')
        is_deeply_ok(requests, ['/body'], 'application has been reached')

with subtest('Headers built before the body has been received'):
    # Unlike Mojolicious: Pyjo.HelloWorld, the default application, has no hooks
    daemon = Pyjo.Server.Daemon.new(app=Pyjoyment.HelloWorld.new(), listen=['http://127.0.0.1'], silent=True)

    @daemon.app.hook('after_build_tx')
    def build_headers(tx, app):
        tx.req.content.on('body', lambda content: tx.req.build_headers())

    port = daemon.start().ports()[0]
    requests = []
    daemon.on('request', lambda daemon, tx: requests.append(tx.req.url.path.to_str()))
    body = b'GET /body HTTP/1.1\x0d\x0a\x0d\x0a'
    head = b'POST /upload HTTP/1.1\x0d\x0aContent-Length: %d\x0d\x0a\x0d\x0a' % len(body)
    next_ = b'GET /next HTTP/1.1\x0d\x0aConnection: close\x0d\x0a\x0d\x0a'

    @Pyjo.IOLoop.client(port=port)
    def pipelined_client(loop, err, stream):
        stream.on('close', lambda stream: Pyjo.IOLoop.stop())
        stream.write(head + body + next_)

    Pyjo.IOLoop.start()
    is_deeply_ok(requests, ['/upload', '/next'], 'body has not been handled as another request')

with subtest('Body does not match "Content-Length"'):
    dir = tempdir()
    file = dir.child('body.txt')
    app_ = Pyjoyment.new()
    app_.log.level = 'fatal'
    change = None

    @app_.routes.get('/file')
    def reply_file(c):
        c.helpers.reply.file(file.spew(b'a' * 300000))
        c.res.on('progress', lambda res, state, offset: change() if state == 'body' and offset == 131072 else None)

    @app_.routes.get('/dynamic')
    def reply_dynamic(c):
        c.res.headers.content_length = 5
        c.write(c.param('body').encode(), lambda c: c.finish())

    daemon = Pyjo.Server.Daemon.new(app=app_, listen=['http://127.0.0.1'], silent=True).start()
    port = daemon.ports()[0]

    def get_next(path):
        buffer = []

        @Pyjo.IOLoop.client(port=port)
        def client(loop, err, stream):
            stream.on('read', lambda stream, chunk: buffer.append(chunk))
            stream.on('close', lambda stream: Pyjo.IOLoop.stop())
            stream.write(
                b'GET ' + path + b' HTTP/1.1\x0d\x0a\x0d\x0aGET /next HTTP/1.1\x0d\x0aConnection: close\x0d\x0a\x0d\x0a'
            )

        Pyjo.IOLoop.start()
        response = b''.join(buffer)
        body = re.search(rb'\x0d\x0a\x0d\x0a(.*?)(?=HTTP/|\Z)', response, re.S)[1]
        return [body, b'404 Not Found' in response]

    with subtest('File is growing'):

        def change():
            file.spew(b'a' * 300000 + b'b' * 100)

        body, next_ok = get_next(b'/file')
        ok(body == b'a' * 300000, 'right content')
        ok(next_ok, 'connection has been kept alive')

    with subtest('File is shrinking'):

        def change():
            os.truncate(str(file), 200000)

        body, next_ok = get_next(b'/file')
        ok(body == b'a' * 200000, 'right content')
        ok(not next_ok, 'connection has been closed')

    with subtest('Dynamic content'):
        is_deeply_ok(
            get_next(b'/dynamic?body=Hello'), [b'Hello', True], 'right content and connection has been kept alive'
        )
        is_deeply_ok(
            get_next(b'/dynamic?body=Hello!'), [b'Hello', True], 'right content and connection has been kept alive'
        )
        is_deeply_ok(get_next(b'/dynamic?body=Hell'), [b'Hell', False], 'right content and connection has been closed')

with subtest('Throttling'):
    daemon = Pyjo.Server.Daemon.new(app=app, listen=['http://127.0.0.1'], max_clients=23, silent=True)
    is_ok(len(daemon.acceptors), 0, 'no active acceptors')
    is_ok(len(daemon.start().start().acceptors), 1, 'one active acceptor')
    is_ok(daemon.ioloop.max_connections, 23, 'right value')
    id = daemon.acceptors[0]
    ok(Pyjo.IOLoop.acceptor(id), 'acceptor has been added')
    is_ok(len(daemon.stop().acceptors), 0, 'no active acceptors')
    ok(not Pyjo.IOLoop.acceptor(id), 'acceptor has been removed')
    is_ok(len(daemon.start().acceptors), 1, 'one active acceptor')
    id = daemon.acceptors[0]
    ok(Pyjo.IOLoop.acceptor(id), 'acceptor has been added')
    del daemon
    # Not in Mojolicious: PyPy frees the daemon when its garbage collector runs
    gc.collect()
    ok(not Pyjo.IOLoop.acceptor(id), 'acceptor has been removed')

with subtest('Single-accept and connection limit'):
    loop = Pyjo.IOLoop.new()
    daemon = Pyjo.Server.Daemon.new(
        app=app, ioloop=loop, listen=['http://127.0.0.1?single_accept=1'], max_clients=2, silent=True
    ).start()
    acceptor = loop.acceptor(daemon.acceptors[0])
    accepting = []

    @acceptor.on('accept')
    def accept(acceptor, handle):
        def tick(loop):
            accepting.append(acceptor.is_accepting)
            if len(accepting) == 2:
                loop.stop()

        loop.next_tick(tick)

    for _ in range(2):
        loop.client(lambda loop, err, stream: None, port=acceptor.port)
    loop.start()
    ok(accepting[0], 'accepting connections')
    ok(not accepting[1], 'connection limit reached')

with subtest('Destroy daemon while writing'):
    loop = Pyjo.IOLoop.new()
    app_ = Pyjoyment.new()
    app_.log.level = 'fatal'
    got = {}
    finished = []
    app_.hook('after_build_tx', lambda tx, app: tx.on('finish', lambda tx: finished.append(True)))

    @app_.routes.get('/')
    def destroy(c):
        c.render(text='x' * 1_000_000)
        got.pop('daemon')

    got['daemon'] = Pyjo.Server.Daemon.new(app=app_, ioloop=loop, listen=['http://127.0.0.1'], silent=True).start()
    port = loop.acceptor(got['daemon'].acceptors[0]).port

    # Unlike Mojolicious: the errors of the reactor, which Mojo warns of
    errors = []
    loop.reactor.on('error', lambda reactor, err: errors.append(str(err)))
    closed, timeout = [], []

    @loop.client(port=port)
    def client(loop, err, stream):
        @stream.on('close')
        def close(stream):
            closed.append(True)
            loop.stop()

        stream.on('read', lambda stream, chunk: None)
        stream.write(b'GET / HTTP/1.1\x0d\x0aConnection: close\x0d\x0a\x0d\x0a')

    loop.timer(5, lambda loop: (timeout.append(True), loop.stop()))
    loop.start()
    ok(closed, 'connection has been closed')
    ok(not timeout, 'no timeout')
    ok(finished, 'transaction has been finished')
    is_deeply_ok([e for e in errors if 'I/O watcher failed' in e], [], 'no exceptions')

with subtest('Connection closed before WebSocket handshake response'):
    loop = Pyjo.IOLoop.new()
    app_ = Pyjoyment.new()
    app_.log.level = 'fatal'
    finish = []

    @app_.routes.websocket('/')
    def closed_websocket(c):
        c.render_later()

        @c.tx.on('finish')
        def finished_ws(ws, code, reason):
            finish.append(code)
            loop.stop()

    daemon = Pyjo.Server.Daemon.new(app=app_, ioloop=loop, listen=['http://127.0.0.1'], silent=True)
    port = loop.acceptor(daemon.start().acceptors[0]).port

    @loop.client(port=port)
    def websocket_client(loop, err, stream):
        stream.write(
            b'GET / HTTP/1.1\x0d\x0a'
            b'Connection: Upgrade\x0d\x0a'
            b'Upgrade: websocket\x0d\x0a'
            b'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\x0d\x0a'
            b'Sec-WebSocket-Version: 13\x0d\x0a\x0d\x0a',
            lambda stream: stream.close(),
        )

    loop.timer(5, lambda loop: loop.stop())
    loop.start()
    is_deeply_ok(finish, [1006], 'WebSocket has been closed')

# Not in Mojolicious: the rest of a request that has its response already, which the server reads before it closes the
# connection, so that the client gets the response
with subtest('Response before the end of the request'):
    loop = Pyjo.IOLoop.new()
    app_ = Pyjoyment.new()
    app_.log.level = 'fatal'
    app_.max_request_size = 10
    app_.routes.post('/').to(cb=lambda c: c.render(text='Too big' if c.req.is_limit_exceeded else 'Fine'))
    daemon = Pyjo.Server.Daemon.new(
        app=app_, ioloop=loop, listen=['http://127.0.0.1'], lingering_timeout=0.5, silent=True
    ).start()
    port = loop.acceptor(daemon.acceptors[0]).port

    def run(seconds):
        loop.timer(seconds, lambda loop: loop.stop())
        loop.start()

    def send(client, data):
        try:
            client.sendall(data)
            run(0.1)
            client.sendall(data)
            return None
        except OSError as e:
            return e

    with socket.create_connection(('127.0.0.1', port)) as client:
        client.sendall(b'POST / HTTP/1.1\r\nHost: x\r\nContent-Length: 100\r\n\r\n' + b'a' * 50)
        run(0.2)
        client.settimeout(5)
        response = b''
        while chunk := client.recv(4096):
            response += chunk
        like_ok(response, rb'(?s)^HTTP/1\.1 200 OK\r\n.*\r\n\r\nToo big$', 'response and end of the response')
        is_ok(send(client, b'a' * 25), None, 'rest of the request has been read')
        run(0.5)
        isa_ok(send(client, b'a' * 25), OSError, 'connection closed after the lingering timeout')

# Not in Mojolicious: the frames of the client after the close frame of the server, which the server reads until the close
# frame of the client, so that the client gets the code
with subtest('WebSocket closed by the server while the client sends'):
    loop = Pyjo.IOLoop.new()
    finish = []
    app_ = Pyjoyment.new()
    app_.log.level = 'fatal'

    def closing(c):
        c.tx.max_websocket_size = 1000
        c.on('finish', lambda c, code, reason: finish.append(code))
        c.on('message', lambda c, msg: c.finish(1013, 'Later'))

    app_.routes.websocket('/').to(cb=closing)
    daemon = Pyjo.Server.Daemon.new(
        app=app_, ioloop=loop, listen=['http://127.0.0.1'], lingering_timeout=1, silent=True
    ).start()
    port = loop.acceptor(daemon.acceptors[0]).port

    def tick(seconds):
        loop.timer(seconds, lambda loop: loop.stop())
        loop.start()

    def is_open(client):
        client.setblocking(False)
        try:
            return client.recv(4096) != b''
        except BlockingIOError:
            return True
        except OSError:
            return False
        finally:
            client.settimeout(5)

    def connect():
        client = socket.create_connection(('127.0.0.1', port))
        client.settimeout(5)
        client.sendall(
            b'GET / HTTP/1.1\r\nHost: x\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n'
            b'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n'
        )
        tick(0.1)
        like_ok(client.recv(4096), rb'^HTTP/1\.1 101', 'handshake')
        return client

    def frame(op, payload):
        return Pyjo.WebSocket.build_frame(True, 1, 0, 0, 0, op, payload)

    later = b'\x88\x07\x03\xf5Later'
    text, close = frame(1, b'a' * 500), frame(8, b'\x03\xf5')

    with connect() as client:
        # The payload of the second frame has bytes of a close frame, and comes in parts, as its header and the close do
        second = frame(2, b'\x88\x00' * 40000)
        client.sendall(text + second[:1])
        tick(0.1)
        is_ok(client.recv(4096), later, 'close frame of the server')
        is_deeply_ok(finish, [1013], 'finish event has been emitted')
        for part in (second[1:5], second[5:30000], second[30000:] + text + close[:1]):
            client.sendall(part)
            tick(0.05)
            ok(is_open(client), 'still open')
        client.sendall(close[1:])
        tick(0.1)
        is_ok(client.recv(4096), b'', 'connection closed after the close frame of the client')

    # All at once
    with connect() as client:
        client.sendall(text + text + close)
        tick(0.1)
        is_ok(client.recv(4096), later, 'close frame of the server')
        is_ok(client.recv(4096), b'', 'connection closed')

    # A frame that is too big
    with connect() as client:
        big = frame(1, b'a' * 70000)
        client.sendall(big[:5000])
        tick(0.1)
        is_ok(client.recv(4096), b'\x88\x02\x03\xf1', 'close frame of the server')
        client.sendall(big[5000:])
        tick(0.05)
        ok(is_open(client), 'still open')
        client.sendall(close)
        tick(0.1)
        is_ok(client.recv(4096), b'', 'connection closed after the close frame of the client')

    # A client that does not answer
    with connect() as client:
        client.sendall(text)
        tick(0.1)
        is_ok(client.recv(4096), later, 'close frame of the server')
        ok(is_open(client), 'still open')
        tick(1.2)
        ok(not is_open(client), 'connection closed after the lingering timeout')

    # A close that the client starts
    with connect() as client:
        client.sendall(close)
        tick(0.1)
        is_ok(client.recv(4096), b'\x88\x02\x03\xf5', 'close frame of the server')
        is_ok(client.recv(4096), b'', 'connection closed')
    is_deeply_ok(finish, [1013, 1013, 1009, 1013, 1013], 'right codes')
    daemon.stop()

with subtest('Request limit'):
    daemon = Pyjo.Server.Daemon.new(app=app, listen=['http://127.0.0.1'], silent=True).start()
    port = daemon.ports()[0]
    # Unlike Mojolicious: unset, for the defaults of HTTP/1.1 and of HTTP/2, where Mojo has 100
    is_ok(daemon.max_requests, None, 'right value')
    daemon.max_requests = 2
    is_ok(daemon.max_requests, 2, 'right value')
    tx = ua.get(f'http://127.0.0.1:{port}/keep_alive/1')
    ok(tx.keep_alive, 'will be kept alive')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'Whatever!', 'right content')
    tx = ua.get(f'http://127.0.0.1:{port}/keep_alive/1')
    ok(not tx.keep_alive, 'will not be kept alive')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'Whatever!', 'right content')

# Unlike Mojolicious: a client of HTTP/1.0 is told that its connection is kept alive, and gets the chunks without their
# sizes, until the end of the connection
with subtest('Response to a client of HTTP/1.0'):
    app_ = Pyjoyment.new()
    app_.log.level = 'fatal'
    routes = app_.routes
    routes.any('/whole').to(cb=lambda c: c.render(text='Whole'))
    routes.any('/none').to(cb=lambda c: c.rendered(204))

    @routes.any('/close')
    def close(c):
        c.res.headers.connection = 'close'
        c.render(text='Close')

    @routes.any('/length')
    def length(c):
        c.res.headers.content_length = 6
        c.write(b'Len', lambda c: c.write(b'gth'))

    @routes.any('/write')
    def write(c):
        c.write(b'Wri', lambda c: c.write(b'te', lambda c: c.finish()))

    # A chunk whose sizes are pieces of their own, one that comes later, and the last one of finish
    @routes.any('/chunks')
    def chunks(c):
        def later(loop):
            c.write_chunk(b'un', lambda c: c.finish(b'ks'))

        c.write_chunk(b'C', lambda c: c.write_chunk(b'h', lambda c: Pyjo.IOLoop.timer(0.05, later)))

    # Chunks that the application frames itself, with a length that does not count
    @routes.any('/framed')
    def framed(c):
        c.res.headers.transfer_encoding = 'chunked'
        c.res.headers.content_length = 23
        c.res.content.write(b'3\r\nFra')
        c.res.content.once('drain', lambda content, offset: content.write(b'\r'))
        c.rendered()
        steps = [b'\n', b'3\r\nmed', b'\r\n0\r\n\r\n', b'']

        def step(content, offset):
            if steps:
                content.write(steps.pop(0), step if steps else None)

        Pyjo.IOLoop.timer(0.05, lambda loop: (c.res.content.write(None, step), c.tx.resume()))

    daemon = Pyjo.Server.Daemon.new(app=app_, listen=['http://127.0.0.1'], silent=True).start()
    port = daemon.ports()[0]

    # The first request, and one after it on the same connection, which answers only if the connection is kept alive, and
    # ends it
    def responses(path, connection='Connection: Keep-Alive\r\n', method='GET', version='1.0'):
        buffer = []
        promise = Pyjo.Promise.new()

        @Pyjo.IOLoop.client(port=port)
        def connected(loop, err, stream):
            stream.on('read', lambda stream, chunk: buffer.append(chunk))
            stream.on('close', lambda stream: promise.resolve())
            stream.write(
                f'{method} {path} HTTP/{version}\r\n{connection}Host: x\r\n\r\n'
                f'GET /close HTTP/1.1\r\nHost: x\r\n\r\n'.encode()
            )

        Pyjo.Promise.race(promise, Pyjo.Promise.timeout(5, 'connection has not been closed')).wait()
        first, end, second = b''.join(buffer).partition(b'HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 5')
        if not len(first):
            first, second = end + second, b''
        head, _, body = first.partition(b'\r\n\r\n')
        headers = dict(line.split(': ', 1) for line in head.decode().split('\r\n')[1:])
        names = ('Connection', 'Content-Length', 'Transfer-Encoding')
        return *(headers.get(name) for name in names), body, second.endswith(b'\r\n\r\nClose')

    is_deeply_ok(responses('/whole'), ('keep-alive', '5', None, b'Whole', True), 'kept alive')
    is_deeply_ok(responses('/whole', method='HEAD'), ('keep-alive', '5', None, b'', True), 'kept alive without content')
    is_deeply_ok(responses('/length'), ('keep-alive', '6', None, b'Length', True), 'kept alive with the length')
    is_deeply_ok(responses('/none')[0::4], ('keep-alive', True), 'kept alive without a body')
    is_deeply_ok(responses('/whole', ''), (None, '5', None, b'Whole', False), 'not kept alive without the header')
    is_deeply_ok(responses('/close'), ('close', '5', None, b'Close', False), 'closed by the application')
    is_deeply_ok(responses('/write'), ('close', None, None, b'Write', False), 'closed at the end of the body')
    is_deeply_ok(responses('/chunks'), ('close', None, None, b'Chunks', False), 'chunks without their sizes')
    is_deeply_ok(responses('/chunks', ''), ('close', None, None, b'Chunks', False), 'chunks without the header')
    is_deeply_ok(responses('/chunks', method='HEAD'), ('close', None, None, b'', False), 'chunks without content')
    is_deeply_ok(responses('/framed'), ('close', None, None, b'Framed', False), 'chunks of the application')

    # The last request of the connection
    daemon.max_requests = 1
    is_deeply_ok(responses('/whole'), ('close', '5', None, b'Whole', False), 'closed after the last request')
    daemon.max_requests = None

    # HTTP/1.1 as it was
    is_deeply_ok(responses('/whole', '', version='1.1'), (None, '5', None, b'Whole', True), 'whole in HTTP/1.1')
    chunked = b'1\r\nC\r\n1\r\nh\r\n2\r\nun\r\n2\r\nks\r\n0\r\n\r\n'
    is_deeply_ok(responses('/chunks', '', version='1.1'), (None, None, 'chunked', chunked, True), 'chunks in HTTP/1.1')
    daemon.stop()

with subtest('File descriptor'):
    listen = socket.socket()
    listen.bind(('127.0.0.1', 0))
    listen.listen(5)
    fd = listen.fileno()
    daemon = Pyjo.Server.Daemon.new(app=app, listen=[f'http://127.0.0.1?fd={fd}'], silent=True).start()
    port = listen.getsockname()[1]
    is_ok(daemon.ports()[0], port, 'same port')
    tx = ua.get(f'http://127.0.0.1:{port}/port')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, str(port).encode(), 'right content')
    # The daemon owns the file descriptor
    listen.detach()

# Not in Mojolicious: a listen socket of management, where the routes of the application do not answer, over HTTP/1.1 and
# HTTP/2, and the same routes on a server without one
with subtest('Management port'):
    managed = Pyjoyment.new()
    managed.log.level = 'fatal'
    managed.routes.get('/', lambda c: c.render(text=f'application {c.tx.management}'))
    managed.routes.get('/metrics').requires(management=True).to(
        cb=lambda c: c.render(text=f'metrics {c.tx.management}')
    )
    managed.routes.get('/only').requires(management='only').to(cb=lambda c: c.render(text='only'))
    listen = ['http://127.0.0.1', 'http://127.0.0.1?management=1', 'h2c://127.0.0.1?management=1']
    with Pyjo.Server.Daemon.new(app=managed, listen=listen, silent=True) as daemon:
        application, management, h2c = daemon.start().ports()

        def get(url):
            tx = ua.get(url)
            return tx.res.code, tx.res.text

        is_ok(get(f'http://127.0.0.1:{application}/'), (200, 'application False'), 'application')
        is_ok(get(f'http://127.0.0.1:{application}/metrics')[0], 404, 'no metrics on the port of the application')
        is_ok(get(f'http://127.0.0.1:{management}/metrics'), (200, 'metrics True'), 'metrics on the management port')
        is_ok(get(f'http://127.0.0.1:{management}/only'), (200, 'only'), 'only on the management port')
        is_ok(get(f'http://127.0.0.1:{management}/')[0], 404, 'no application on the management port')
        is_ok(get(f'h2c://127.0.0.1:{h2c}/metrics'), (200, 'metrics True'), 'metrics over HTTP/2')
        is_ok(get(f'h2c://127.0.0.1:{h2c}/')[0], 404, 'no application over HTTP/2')

    with Pyjo.Server.Daemon.new(app=managed, listen=['http://127.0.0.1'], silent=True) as daemon:
        port = daemon.start().ports()[0]
        is_ok(get(f'http://127.0.0.1:{port}/'), (200, 'application None'), 'application without a management port')
        is_ok(get(f'http://127.0.0.1:{port}/metrics'), (200, 'metrics None'), 'metrics without a management port')
        is_ok(get(f'http://127.0.0.1:{port}/only')[0], 404, 'only without a management port')
        ok(managed.routes.cache.get('0:3:GET:/metrics'), 'route of management cached')

    # The routes that the server without a management port has cached, on one with it
    with Pyjo.Server.Daemon.new(app=managed, listen=listen[:2], silent=True) as daemon:
        application, management = daemon.start().ports()
        is_ok(get(f'http://127.0.0.1:{application}/metrics')[0], 404, 'no metrics on the port of the application')
        is_ok(get(f'http://127.0.0.1:{management}/metrics'), (200, 'metrics True'), 'metrics on the management port')
        is_ok(get(f'http://127.0.0.1:{management}/')[0], 404, 'no application on the management port')

    # The routing cache of an application without routes of management, which a route of the application that it keeps
    # does not answer on the management port from
    plain = Pyjoyment.new()
    plain.log.level = 'fatal'
    plain.routes.get('/', lambda c: c.render(text='application'))
    with Pyjo.Server.Daemon.new(app=plain, listen=listen[:2], silent=True) as daemon:
        application, management = daemon.start().ports()
        is_ok(get(f'http://127.0.0.1:{application}/'), (200, 'application'), 'application')
        ok(plain.routes.cache.get('application:0:3:GET:/'), 'route cached')
        is_ok(get(f'http://127.0.0.1:{management}/')[0], 404, 'not from the cache on the management port')

with subtest('No TLS support'):
    # Unlike Mojolicious: the message of Pyjo.IOLoop.Server, where Mojo names IO::Socket::SSL
    throws_ok(
        lambda: Pyjo.Server.Daemon.new(listen=['https://127.0.0.1'], silent=True).start(),
        re.compile(r'TLS support is disabled'),
        'right error',
    )

with subtest('Abstract methods'):
    throws_ok(
        lambda: Pyjo.Server.new().run(),
        re.compile(r'Method "run" not implemented by subclass'),
        'right error',
    )


# Not in Mojolicious: INT and TERM stop the server gracefully, a second INT immediately, a second TERM does not, QUIT
# immediately, and HUP is ignored
with subtest('Signals'):
    import signal
    import sys
    import time

    restored, refused = [], []

    def run(*signals, connect=False, poll=False, refuse=False):
        # An event loop of its own, which the connections of the other subtests do not keep from stopping gracefully
        finished, connections = [], []
        with (
            Pyjo.IOLoop.new() as loop,
            Pyjo.Server.Daemon.new(ioloop=loop, listen=['http://127.0.0.1'], silent=True) as daemon,
            Pyjo.UserAgent.new(ioloop=loop) as ua,
        ):
            daemon.start()
            loop.once('finish', lambda loop: finished.append(True))
            if connect:
                connections.append(socket.create_connection(('127.0.0.1', daemon.ports()[0])))
            # A client that requests every 0.1 seconds, on a connection that it keeps alive
            if poll:
                url = f'http://127.0.0.1:{daemon.ports()[0]}/'
                loop.recurring(0.1, lambda loop: ua.get(url, lambda ua, tx: None))
            for i, signum in enumerate(signals):
                loop.timer(0.2 * (i + 1), lambda loop, signum=signum: os.kill(os.getpid(), signum))
            # A new connection while the server stops gracefully, which the closed listen socket refuses
            if refuse:
                port = daemon.ports()[0]

                def new(loop):
                    try:
                        socket.create_connection(('127.0.0.1', port), timeout=1).close()
                        refused.append(False)
                    # A connection that comes while the socket closes is reset, as a refused one is
                    except (ConnectionRefusedError, ConnectionResetError):
                        refused.append(True)

                loop.timer(0.6, new)
            loop.timer(5, lambda loop: loop.stop())
            daemon.stop()
            daemon.run()
            for connection in connections:
                connection.close()
            restored.append(daemon.max_requests)
        return bool(finished)

    if sys.platform == 'win32':
        skip('no signals of POSIX', 12)
    else:
        ok(run(signal.SIGTERM), 'TERM stops gracefully')
        ok(run(signal.SIGINT), 'INT stops gracefully')
        ok(not run(signal.SIGQUIT), 'QUIT stops immediately')
        ok(run(signal.SIGHUP, signal.SIGTERM), 'HUP is ignored')
        started = time.monotonic()
        ok(run(signal.SIGINT, signal.SIGINT, connect=True), 'graceful stop before the second INT')
        ok(
            time.monotonic() - started < 2,
            'second INT stops immediately, with a connection that keeps it from stopping',
        )
        started = time.monotonic()
        ok(run(signal.SIGTERM, signal.SIGTERM, connect=True, refuse=True), 'graceful stop before the second TERM')
        ok(time.monotonic() - started > 4, 'second TERM does nothing')
        is_deeply_ok(refused, [True], 'a new connection is refused while it stops gracefully')
        started = time.monotonic()
        ok(run(signal.SIGTERM, poll=True), 'TERM stops gracefully, with a client that keeps requesting')
        ok(time.monotonic() - started < 2, 'a connection kept alive closes after its next response')
        is_ok(restored[-1], None, 'max_requests is set back, unset')

# Not in Mojolicious: the delay of a graceful stop, while the server serves as before and readiness fails, and a new
# connection is refused after it
with subtest('Shutdown delay'):
    import signal
    import sys
    import time

    # The singleton, as the one of every server, whose is_stopping readiness tells, and which the application uses
    def delayed(*signals):
        results = {}
        with (
            Pyjo.IOLoop.singleton as loop,
            Pyjo.Server.Daemon.new(listen=['http://127.0.0.1'], shutdown_delay=1, silent=True) as daemon,
            Pyjo.UserAgent.new(ioloop=loop) as ua,
        ):
            app = daemon.app = Pyjoyment.new()
            app.log.level = 'fatal'
            app.plugin('Health')
            port = daemon.start().ports()[0]
            started = time.monotonic()
            loop.once('finish', lambda loop: results.update(finish=time.monotonic() - started))
            # A connection that keeps the server from stopping, until the end
            connection = socket.create_connection(('127.0.0.1', port))
            for i, signum in enumerate(signals):
                loop.timer(0.2 * (i + 1), lambda loop, signum=signum: os.kill(os.getpid(), signum))

            def during(loop):
                results['stopping'] = loop.is_stopping
                for path in ('livez', 'readyz'):
                    ua.get(
                        f'http://127.0.0.1:{port}/{path}',
                        {'Connection': 'close'},
                        lambda ua, tx, path=path: results.update({path: tx.res.code}),
                    )

            def after(loop):
                try:
                    socket.create_connection(('127.0.0.1', port), timeout=1).close()
                    results['refused'] = False
                # A connection that comes while the socket closes is reset, as a refused one is
                except (ConnectionRefusedError, ConnectionResetError):
                    results['refused'] = True

            loop.timer(0.6, during)
            loop.timer(1.6, after)
            loop.timer(2, lambda loop: loop.stop())
            daemon.run()
            connection.close()
        results['elapsed'] = time.monotonic() - started
        return results

    if sys.platform == 'win32':
        skip('no signals of POSIX', 8)
    else:
        results = delayed(signal.SIGTERM)
        ok(results.get('stopping'), 'stopping during the delay')
        is_ok(results.get('livez'), 200, 'served during the delay')
        is_ok(results.get('readyz'), 503, 'not ready during the delay')
        ok(1 <= results.get('finish', 0) < 1.6, 'graceful stop after the delay')
        ok(results.get('refused'), 'a new connection is refused after the delay')
        results = delayed(signal.SIGINT, signal.SIGINT)
        ok('finish' not in results, 'second INT during the delay stops immediately')
        ok(results['elapsed'] < 1, 'without waiting for the delay')
        is_ok(Pyjo.Server.Daemon.new().shutdown_delay, 0, 'no delay by default')

# Not in Mojolicious: the end of the server, which the application learns once the event loop has stopped, and whose
# cleanup the server waits for, unless it stops immediately
with subtest('End of the server'):

    def end(stop):
        events = []
        with (
            Pyjo.IOLoop.new() as loop,
            Pyjo.Server.Daemon.new(ioloop=loop, listen=['http://127.0.0.1'], silent=True) as daemon,
        ):
            app = daemon.app = Pyjoyment.new()
            app.log.level = 'fatal'
            app.hook('before_server_start', lambda server, app: events.append('started'))

            def after_server_stop(server, app):
                events.append('running' if loop.is_running else 'stopped')
                promise = Pyjo.Promise.new()
                promise.ioloop = loop
                loop.timer(0.05, lambda loop: (events.append('cleaned up'), promise.resolve()))
                return promise

            app.hook('after_server_stop', after_server_stop)
            loop.timer(0.1, stop)
            daemon.run()
        return events

    is_deeply_ok(end(lambda loop: loop.stop_gracefully()), ['started', 'stopped', 'cleaned up'], 'graceful stop')
    is_deeply_ok(end(lambda loop: loop.stop()), ['started', 'stopped', 'cleaned up'], 'stop')
    if sys.platform == 'win32':
        skip('no signals of POSIX', 1)
    else:
        is_deeply_ok(end(lambda loop: os.kill(os.getpid(), signal.SIGQUIT)), ['started'], 'immediate stop')

    # A connection of the cleanup, as the one of the last export of the metrics, does not stop the event loop as it ends
    def requests():
        events = []
        with (
            Pyjo.IOLoop.new() as loop,
            Pyjo.Server.Daemon.new(ioloop=loop, listen=['http://127.0.0.1'], silent=True) as daemon,
            socket.create_server(('127.0.0.1', 0)) as listener,
        ):
            app = daemon.app = Pyjoyment.new()
            app.log.level = 'fatal'

            def after_server_stop(server, app):
                promise = Pyjo.Promise.new()
                promise.ioloop = loop

                def connected(loop, err, stream):
                    stream.on('close', lambda stream: events.append('closed'))
                    loop.next_tick(lambda loop: stream.close())

                loop.client(connected, address='127.0.0.1', port=listener.getsockname()[1])
                loop.timer(0.2, lambda loop: (events.append('cleaned up'), promise.resolve()))
                return promise

            app.hook('after_server_stop', after_server_stop)
            loop.timer(0.1, lambda loop: loop.stop_gracefully())
            daemon.run()
        return events

    is_deeply_ok(requests(), ['closed', 'cleaned up'], 'a connection that ends before the cleanup')

done_testing()
