import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Server.Daemon
import Pyjo.Server.Lambda
import Pyjo.Test.Pyjo
import Pyjo.URL
import Pyjo.UserAgent
import Pyjoyment

from Pyjo.Test import *
from Pyjoyment.Lite import app as proxy
from Pyjoyment.Lite import get, patch

import re


# Left out from Mojolicious: MOJO_REACTOR, as the tests run on the reactor of Pyjo.Reactor.detect()

# Unlike Mojolicious: the bodies that the actions write are bytes

# Test server with various response variants
app = Pyjoyment.new()
daemon = Pyjo.Server.Daemon.new(listen=['http://127.0.0.1'], silent=True, app=app)
port = daemon.start().ports()[0]
url = Pyjo.URL.new(f'http://127.0.0.1:{port}')
r = app.routes


@r.get('/size/:code/:length', {'code': 204, 'length': 0})
def size(c):
    code = c.param('code')
    length = c.param('length')
    c.res.headers.header('X-Mojo-App', 'Size')
    c.render(data=b'x' * int(length), status=int(code))


size.name = 'size'


@r.get('/redirect/:code1/:code2/:length', {'code1': 302, 'code2': 204, 'length': 0})
def redirect(c):
    code1 = c.param('code1')
    code2 = c.param('code2')
    length = c.param('length')
    c.res.headers.header('X-Mojo-App', 'Redirect')
    c.res.code = int(code1)
    c.redirect_to(c.url_for('size', {'code': code2, 'length': length}).to_abs())


redirect.name = 'redirect'


@r.get('/res1')
def res1(c):
    c.res.headers.header('X-Mojo-App', 'One')
    c.render(data=b'One!')


@r.get('/res2')
def res2(c):
    c.res.headers.header('X-Mojo-App', 'Two')
    c.write(b'Tw')
    c.write(b'o!')
    c.write(b'')


@r.any('/res3')
def res3(c):
    c.res.headers.header('X-Mojo-App', 'Three')
    c.res.headers.header('X-Mojo-Method', c.req.method)
    c.res.headers.header('X-Mojo-More', c.req.headers.header('X-Mojo-More') or '')
    c.res.headers.header('X-Mojo-Body', len(c.req.body))
    c.write_chunk(b'Th')
    c.write_chunk(b'ree!')
    c.write_chunk(b'')


# Not in Mojolicious: a stream of events, whose events the proxy passes on
@r.get('/events')
def events(c):
    c.res.headers.content_type = c.param('type')
    write = c.write_chunk if c.param('chunked') else c.write
    write(b'data: one\n\n', lambda c: write(b'data: two\n\n', lambda c: c.finish()))


@r.get('/res4')
def res4(c):
    c.res.headers.header('X-Mojo-App', 'Four')
    c.render(data=b'', status=204)


@r.get('/res5')
def res5(c):
    Pyjo.IOLoop.stream(c.tx.connection).close()


@r.get('/res6')
def res6(c):
    c.res.headers.content_length = 4
    c.write()
    Pyjo.IOLoop.timer(0.1, lambda loop: c.write(b'Six!'))


@r.get('/cookie')
def cookie(c):
    before = c.cookie('test') or 'none'
    c.cookie('test', 'works').render(text=before)


# Not in Mojolicious: responses whose connection is closed in the middle, or after their headers
@r.get('/broken/:type')
def broken(c):
    if c.stash('type') == 'length':
        c.res.headers.content_length = 6
    write = c.write_chunk if c.stash('type') == 'chunked' else c.write
    write(None if c.stash('type') == 'headers' else b'one')
    Pyjo.IOLoop.timer(0.1, lambda loop: c.tx.abort())


# Test server with unusual responses
raw = b''


def raw_server(loop, stream, id):
    stream.on('read', lambda stream, chunk: stream.write(raw))


raw_id = Pyjo.IOLoop.server(raw_server, address='127.0.0.1')
raw_port = Pyjo.IOLoop.acceptor(raw_id).port

# Test server with full control over the connection
backend = None
backend_id = Pyjo.IOLoop.server(lambda loop, stream, id: backend(stream), address='127.0.0.1')
backend_port = Pyjo.IOLoop.acceptor(backend_id).port

client_stream = before = None


@get('/backend')
def backend_action(c):
    global client_stream
    client_stream = Pyjo.IOLoop.stream(c.tx.connection)
    if before is not None:
        before(c)
    c.proxy.get_p(f'http://127.0.0.1:{backend_port}')


raw_headers = {}
raw_finished = Pyjo.Promise.new()


@get('/raw')
def raw_action(c):
    global raw_finished
    finished = raw_finished = Pyjo.Promise.new()

    @c.tx.on('finish')
    def finish(tx):
        global raw_headers
        raw_headers = tx.res.headers.to_dict()
        finished.resolve()

    c.proxy.get_p(f'http://127.0.0.1:{raw_port}')


@get('/proxy1/*target')
def proxy1(c):
    target = c.stash('target')

    @c.proxy.get_p(url.clone().set(path=target)).catch
    def catch(err):
        c.render(text=f'Error: {err}', status=400)


@patch('/proxy2/*target')
def proxy2(c):
    target = c.stash('target')
    c.proxy.post_p(url.set(path=target), {'X-Mojo-More': 'Less'}, 'Hello!')


@get('/proxy3/:method/*target')
def proxy3(c):
    method = c.stash('method')
    target = c.stash('target')

    tx = c.ua().build_tx(method, url.set(path=target))
    c.proxy.start_p(tx)

    @tx.res.content.once('body')
    def body(content):
        c.res.headers.remove('X-Mojo-App')
        c.res.headers.header('X-Mojo-Proxy1', 'just')
        c.res.headers.header('X-Mojo-Proxy2', 'works!')


@get('/proxy4')
def proxy4(c):
    c.proxy.get_p(url.clone().set(path='/events', query=c.req.url.query.clone()))


t = Pyjo.Test.Pyjo.new()

with subtest('Various response variants'):
    (
        t.get_ok('/proxy1/size/200/2')
        .status_is(200)
        .header_is('X-Mojo-App', 'Size')
        .header_is('Content-Length', '2')
        .content_is('xx')
    )
    (
        t.get_ok('/proxy1/size/200/1')
        .status_is(200)
        .header_is('X-Mojo-App', 'Size')
        .header_is('Content-Length', '1')
        .content_is('x')
    )
    (
        t.get_ok('/proxy1/size/200/0')
        .status_is(200)
        .header_is('X-Mojo-App', 'Size')
        .header_is('Content-Length', '0')
        .content_is('')
    )
    (
        t.get_ok('/proxy1/size/204/0')
        .status_is(204)
        .header_is('X-Mojo-App', 'Size')
        .header_is('Content-Length', None)
        .content_is('')
    )
    (
        t.get_ok('/proxy1/redirect/304/200/1')
        .status_is(304)
        .header_is('X-Mojo-App', 'Redirect')
        .header_is('Content-Length', None)
        .content_is('')
    )
    (
        t.get_ok('/proxy1/redirect/302/200/1')
        .status_is(302)
        .header_is('X-Mojo-App', 'Redirect')
        .header_is('Content-Length', '0')
        .content_is('')
    )
    (
        t.get_ok('/proxy1/redirect/301/200/1')
        .status_is(301)
        .header_is('X-Mojo-App', 'Redirect')
        .header_is('Content-Length', '0')
        .content_is('')
    )
    (
        t.get_ok('/proxy1/redirect/304/200/0')
        .status_is(304)
        .header_is('X-Mojo-App', 'Redirect')
        .header_is('Content-Length', None)
        .content_is('')
    )
    (
        t.get_ok('/proxy1/redirect/302/200/0')
        .status_is(302)
        .header_is('X-Mojo-App', 'Redirect')
        .header_is('Content-Length', '0')
        .content_is('')
    )
    (
        t.get_ok('/proxy1/redirect/301/200/0')
        .status_is(301)
        .header_is('X-Mojo-App', 'Redirect')
        .header_is('Content-Length', '0')
        .content_is('')
    )
    (
        t.get_ok('/proxy1/redirect/304/204/0')
        .status_is(304)
        .header_is('X-Mojo-App', 'Redirect')
        .header_is('Content-Length', None)
        .content_is('')
    )
    (
        t.get_ok('/proxy1/redirect/302/204/0')
        .status_is(302)
        .header_is('X-Mojo-App', 'Redirect')
        .header_is('Content-Length', '0')
        .content_is('')
    )
    (
        t.get_ok('/proxy1/redirect/301/204/0')
        .status_is(301)
        .header_is('X-Mojo-App', 'Redirect')
        .header_is('Content-Length', '0')
        .content_is('')
    )
    t.get_ok('/proxy1/res1').status_is(200).header_is('X-Mojo-App', 'One').content_is('One!')
    t.get_ok('/proxy1/res2').status_is(200).header_is('X-Mojo-App', 'Two').content_is('Two!')
    (
        t.get_ok('/proxy1/res3')
        .status_is(200)
        .header_is('X-Mojo-App', 'Three')
        .header_is('X-Mojo-Method', 'GET')
        .header_is('X-Mojo-More', '')
        .header_is('X-Mojo-Body', '0')
        .content_is('Three!')
    )
    t.get_ok('/proxy1/res4').status_is(204).header_is('X-Mojo-App', 'Four').content_is('')
    t.get_ok('/proxy1/res5').status_is(400).content_like(r'Error: ')
    t.get_ok('/proxy1/res6').status_is(200).content_is('Six!')

with subtest('Custom request'):
    (
        t.patch_ok('/proxy2/res3')
        .status_is(200)
        .header_is('X-Mojo-App', 'Three')
        .header_is('X-Mojo-Method', 'POST')
        .header_is('X-Mojo-More', 'Less')
        .header_is('X-Mojo-Body', '6')
        .content_is('Three!')
    )

with subtest('Response modification'):
    (
        t.get_ok('/proxy3/GET/res1')
        .status_is(200)
        .header_exists_not('X-Mojo-App')
        .header_is('X-Mojo-Proxy1', 'just')
        .header_is('X-Mojo-Proxy2', 'works!')
        .content_is('One!')
    )
    (
        t.get_ok('/proxy3/POST/res3')
        .status_is(200)
        .header_is('X-Mojo-Method', 'POST')
        .header_exists_not('X-Mojo-App')
        .header_is('X-Mojo-Proxy1', 'just')
        .header_is('X-Mojo-Proxy2', 'works!')
        .content_is('Three!')
    )

with subtest('Cookies are not shared'):
    t.reset_session()
    (t.get_ok('/proxy1/cookie').status_is(200).header_like('Set-Cookie', re.compile(r'test=works')).content_is('none'))
    is_deeply_ok(t.app.ua.cookie_jar.all(), [], 'no cookies')
    t.get_ok('/proxy1/cookie').status_is(200).content_is('none')

with subtest('Unexpected 1xx response'):
    raw = (
        b'HTTP/1.1 103 Early Hints\x0d\x0aLink: </foo>\x0d\x0a\x0d\x0a'
        b'HTTP/1.1 200 OK\x0d\x0aContent-Length: 5\x0d\x0a\x0d\x0aHello'
    )
    t.get_ok('/raw').status_is(200).header_exists_not('Link').content_is('Hello')

with subtest('Chunked response with "Content-Length" header'):
    raw = (
        b'HTTP/1.1 200 OK\x0d\x0aContent-Length: 3\x0d\x0aTransfer-Encoding: chunked\x0d\x0a\x0d\x0a'
        b'5\x0d\x0aHello\x0d\x0a0\x0d\x0a\x0d\x0a'
    )
    t.get_ok('/raw').status_is(200).content_is('Hello')

    # Not in Mojolicious: the client can have the whole response before the server finishes the transaction, which depends
    # on the order in which a reactor handles its events
    raw_finished.timeout(5, 'Timeout').wait()
    is_ok(raw_headers.get('Transfer-Encoding'), 'chunked', 'right "Transfer-Encoding" value')
    is_ok(raw_headers.get('Content-Length'), None, 'no "Content-Length" value')

with subtest('Connection problems'):

    def request(method, cb=None):
        promise = Pyjo.Promise.new()
        buffer = bytearray()

        def connected(loop, err, stream):
            def read(stream, chunk):
                buffer.extend(chunk)
                if cb is not None:
                    cb(stream)

            stream.on('read', read)
            stream.on('close', lambda stream: promise.resolve(bytes(buffer)))
            stream.write(f'{method} /backend HTTP/1.1\x0d\x0a\x0d\x0a'.encode())

        Pyjo.IOLoop.client(connected, port=t.ua.server.nb_url().port)
        return promise.timeout(5, 'Timeout')

    # Very large response
    def large(closed, start=None):
        def connected(stream):
            stream.on('close', lambda stream: closed.resolve(stream.bytes_written))

            def write(stream):
                stream.write(b'a' * 100000, write)

            def read(stream, chunk):
                if start is not None:
                    start()
                stream.write(b'HTTP/1.1 200 OK\x0d\x0aContent-Length: 100000000\x0d\x0a\x0d\x0a', write)

            stream.on('read', read)

        return connected

    def wait(promise):
        results = []
        promise.then(results.append, results.append).wait()
        return results[0]

    with subtest('HEAD request'):
        closed = Pyjo.Promise.new()
        backend = large(closed)
        t.head_ok('/backend').status_is(200).header_is('Content-Length', '100000000').content_is('')
        cmp_ok(wait(closed.timeout(5, 1e9)), '<', 50000000, 'backend connection has been closed early')
        t.get_ok('/proxy1/res1').status_is(200).content_is('One!')
        ok(t.tx.kept_alive, 'client connection has been kept alive')

    with subtest('Client disconnects before the response'):
        closed = Pyjo.Promise.new()
        backend = large(closed, lambda: client_stream.close())
        request('GET')
        cmp_ok(wait(closed.timeout(5, 1e9)), '<', 50000000, 'backend connection has been closed early')

    with subtest('Client disconnects during the response'):
        closed = Pyjo.Promise.new()
        backend = large(closed)
        request('GET', lambda stream: stream.close())
        cmp_ok(wait(closed.timeout(5, 1e9)), '<', 50000000, 'backend connection has been closed early')

    with subtest('Slow client'):
        first = client = None
        finished = Pyjo.Promise.new()

        def backend(stream):
            def read(stream, chunk):
                global first
                if first is not None:
                    head = b'HTTP/1.1 200 OK\x0d\x0aConnection: close\x0d\x0aContent-Length: 2\x0d\x0a\x0d\x0a'
                    stream.write(head + b'Ok')
                    return
                first = stream
                stream.write(b'HTTP/1.1 200 OK\x0d\x0aContent-Length: 5000001\x0d\x0a\x0d\x0a' + b'a' * 5000000)

            stream.on('read', read)

        # Backpressure rises with the last byte of the response
        def ready(c):
            client_stream.high_water_mark = 10000000

            def check(loop):
                if client_stream.bytes_waiting <= 1000000:
                    return
                loop.remove(id)
                client_stream.high_water_mark = 1
                loop.timer(0.25, lambda loop: first.write(b'a'))
                loop.timer(0.5, lambda loop: finished.resolve(True))

            id = Pyjo.IOLoop.recurring(0.05, check)

        before = ready

        def stop(stream):
            global client
            client = stream
            stream.stop()

        slow = request('GET', stop)
        slow.catch(lambda err: None)
        wait(finished.timeout(5))
        before = None
        body = t.app.ua.get_p(f'http://127.0.0.1:{backend_port}').then(lambda tx: tx.res.body)
        is_ok(wait(body.timeout(2, 'Timeout')), b'Ok', 'backend connection is usable')
        for stream in client, first:
            stream.close()

    with subtest('Backend disconnects during the response'):

        def backend(stream):
            stream.on('read', lambda stream, chunk: stream.write(response, lambda stream: stream.close()))

        response = b'HTTP/1.1 200 OK\x0d\x0aContent-Length: 10\x0d\x0a\x0d\x0aHello'
        like_ok(
            wait(request('GET')),
            re.compile(rb'\x0d\x0a\x0d\x0aHello$'),
            'connection closed after incomplete response',
        )
        response = b'HTTP/1.1 200 OK\x0d\x0aTransfer-Encoding: chunked\x0d\x0a\x0d\x0a5\x0d\x0aHello\x0d\x0a'
        like_ok(
            wait(request('GET')),
            re.compile(rb'\x0d\x0a\x0d\x0a5\x0d\x0aHello$'),
            'connection closed without last chunk',
        )

# Unlike Mojolicious: Mojo loses the events
with subtest('Streams of events'):
    for type in 'text/event-stream', 'text/event-stream; charset=utf-8':
        for chunked in '', '1':
            path = Pyjo.URL.new('/proxy4').set(query={'type': type, 'chunked': chunked})
            t.get_ok(path).status_is(200).content_type_is(type).content_is('data: one\n\ndata: two\n\n')
            t.get_sse_ok(path).sse_ok().sse_text_is('one').sse_ok().sse_text_is('two').sse_finish_ok()

# Not in Mojolicious: requests that share a connection of HTTP/2 to the backend
with subtest('Backend with HTTP/2'):
    finished = []

    @r.get('/endless')
    def endless(c):
        c.tx.on('finish', lambda tx: finished.append(c.req.query_params.param('id')))

        def write(c):
            c.write_chunk(b'a' * 100000, write)

        write(c)

    h2 = Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1'], silent=True).start()
    connections = set()

    @get('/h2/*target')
    def h2_action(c):
        path = c.stash('target')
        tx = c.ua().build_tx('GET', f'h2c://127.0.0.1:{h2.ports()[0]}/{path}?id={c.param("id")}')
        tx.res.content.once('body', lambda content: connections.add(tx.connection))
        c.proxy.start_p(tx)

    front = Pyjo.Server.Daemon.new(app=proxy, listen=['http://127.0.0.1'], silent=True).start()
    ua = Pyjo.UserAgent.new(max_connections=0)

    def fetch(path):
        return ua.get_p(f'http://127.0.0.1:{front.ports()[0]}{path}').then(lambda tx: tx.res.body)

    # A client that does not read its response, and one that goes away, which connect in any order
    clients = {}

    def client(id, cb):
        def connected(loop, err, stream):
            clients[id] = stream
            stream.on('read', lambda stream, chunk: cb(stream))
            stream.write(f'GET /h2/endless?id={id} HTTP/1.1\x0d\x0a\x0d\x0a'.encode())

        Pyjo.IOLoop.client(connected, port=front.ports()[0])

    client('slow', lambda stream: stream.stop())
    client('gone', lambda stream: stream.close())
    Pyjo.Promise.timer(1).wait()
    is_deeply_ok(finished, ['gone'], 'only the request of the client that is gone has been cancelled')
    is_ok(wait(fetch('/h2/res1').timeout(5, 'Timeout')), b'One!', 'the slow client does not stop the others')
    is_ok(len(connections), 1, 'one connection')
    clients['slow'].close()
    for _ in range(500):
        if len(finished) > 1:
            break
        Pyjo.Promise.timer(0.01).wait()
    is_deeply_ok(finished, ['gone', 'slow'], 'cancelled')
    is_ok(wait(fetch('/h2/res1').timeout(5, 'Timeout')), b'One!', 'the connection is usable')
    is_ok(len(connections), 1, 'the same connection')
    front.stop()
    h2.stop()

# Not in Mojolicious: HTTP/2, where only the stream of the response is reset
with subtest('Source that breaks in the middle of its response'):
    front = Pyjo.Server.Daemon.new(app=proxy, listen=['http://127.0.0.1', 'h2c://127.0.0.1'], silent=True).start()
    ports = dict(zip(('http', 'h2c'), front.ports(), strict=True))
    errors = {'http': 'Premature connection close', 'h2c': 'HTTP/2 stream reset with CANCEL'}

    def fetch(scheme, path):
        ua = Pyjo.UserAgent.new(request_timeout=5)
        tx = ua.build_tx('GET', f'{scheme}://127.0.0.1:{ports[scheme]}{path}')
        ua.start_p(tx).catch(lambda e: None).wait()
        return tx

    for scheme, error in errors.items():
        for type in 'chunked', 'length':
            tx = fetch(scheme, f'/proxy1/broken/{type}')
            is_ok((tx.res.code, tx.res.body), (200, b'one'), f'{scheme}, {type}: part of the response')
            is_deeply_ok(tx.error, {'message': error}, f'{scheme}, {type}: response not whole')
    front.stop()

# Unlike Mojolicious: Mojo never ends the response on a server without connections
with subtest('Server without connections'):

    def invoke(path):
        event = {'version': '2.0', 'rawPath': path, 'requestContext': {'http': {'method': 'GET'}}, 'headers': {}}
        return Pyjo.Server.Lambda.new(app=proxy).run(event)

    for path, content in ('/res1', 'One!'), ('/res3', 'VGhyZWUh'), ('/res6', 'U2l4IQ=='):
        response = invoke(f'/proxy1{path}')
        is_ok((response['statusCode'], response['body']), (200, content), f'{path}: whole response')
    response = invoke('/proxy1/res4')
    is_ok((response['statusCode'], response['body']), (204, ''), 'response without a body')
    throws_ok(lambda: invoke('/proxy1/broken/chunked'), re.compile(r'Transaction aborted'), 'source that breaks')
    # Larger than the high water mark
    app.renderer.compress = False
    is_ok(len(invoke('/proxy1/size/200/5000000')['body']), 5000000, 'large response')

done_testing()
