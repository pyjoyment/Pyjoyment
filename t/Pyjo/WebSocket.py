import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Transaction.WebSocket

from Pyjo.String.Unicode import u
from Pyjo.Test import *
from Pyjo.WebSocket import build_frame, challenge, server_handshake
from Pyjoyment.Lite import app, get, websocket

import contextlib
import os
import re
import socket
import time


# Left out from Mojolicious: MOJO_REACTOR, as the tests run on the reactor of Pyjo.Reactor.detect()


# Not in Mojolicious: local of the environment
@contextlib.contextmanager
def local(**env):
    saved = {name: os.environ.get(name) for name in env}
    for name, value in env.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


# Max WebSocket size
with local(PYJO_MAX_WEBSOCKET_SIZE='1024'):
    is_ok(Pyjo.Transaction.WebSocket.new().max_websocket_size, 1024, 'right value')

# Silence
app.log.level = 'trace'
app.log.unsubscribe('message')

# Avoid exception template
app.renderer.paths[0] = app.home.child('public').to_str()


@get('/link')
def link(c):
    c.render(text=c.url_for('index').to_abs())


@websocket('/', 'index')
def index(c):
    @c.on('finish')
    def finish(c, *args):
        c.stash()['finished'] = c.stash().get('finished', 0) + 1

    @c.on('message')
    def message(c, msg):
        url = c.url_for().to_abs()
        c.send(f'{msg}test2{url}')


@get('/something/else')
def something_else(c):
    timeout = Pyjo.IOLoop.singleton.stream(c.tx.connection).timeout
    # Not in Mojolicious: the number as Perl prints it, without a fraction of nothing
    c.render(text=f'{timeout:g}failed!')


@websocket('/early_start')
def early_start(c):
    c.send('test' + ('1' if c.tx.established else '0'))

    @c.on('message')
    def message(c, msg):
        c.send(f'{msg}test' + ('1' if c.tx.established else '0'))
        c.finish(1000, 'I ♥ Mojolicious!')


@websocket('/early_finish')
def early_finish(c):
    Pyjo.IOLoop.next_tick(lambda loop: c.rendered(101).finish(4000, 'kaboom'))


@websocket('/denied')
def denied(c):
    @c.tx.handshake.on('finish')
    def handshake(tx):
        c.stash()['handshake'] = c.stash().get('handshake', 0) + 1

    @c.on('finish')
    def finish(c, *args):
        c.stash()['finished'] = c.stash().get('finished', 0) + 1

    c.render(text='denied', status=403)


@websocket('/subreq')
def subreq(c):
    @c.ua().websocket('/echo')
    def echo(ua, tx):
        @tx.on('message')
        def message(tx, msg):
            c.send(msg)
            tx.finish()
            c.finish()

        tx.send('test1')

    c.send('test0')

    @c.on('finish')
    def finish(c, *args):
        c.stash()['finished'] = c.stash().get('finished', 0) + 1


@websocket('/echo')
def echo(c):
    c.on('message', lambda c, msg: c.send(msg))


@websocket('/double_echo')
def double_echo(c):
    @c.on('message')
    def message(c, msg):
        c.send(msg, lambda c: c.send(msg))


large = {'messages': [], 'finished': 0}


@websocket('/large')
def large_(c):
    c.tx.with_compression()
    c.on('message', lambda c, msg: large['messages'].append(msg[:3]))

    @c.on('finish')
    def finish(c, *args):
        large['finished'] += 1


@get('/large_progress')
def large_progress(c):
    c.render(text=str(len(large['messages'])))


@websocket('/large_send')
def large_send(c):
    c.tx.with_compression()

    @c.on('message')
    def message(c, msg):
        for i in range(100, 300):
            c.send(str(i) + 'a' * 200000)
        c.finish()


large_promises = {'finished': 0, 'messages': []}


@websocket('/large_promises')
def large_promises_(c):
    ws = c.accept(compression=True)

    def next(*args):
        def received(msg):
            if msg is None:
                large_promises['finished'] += 1
                return None
            large_promises['messages'].append(msg[:3])
            return next()

        return ws.receive_p().then(received)

    next()


get('/large_promises_progress', lambda c: c.render(text=str(len(large_promises['messages']))))


@websocket('/greetings')
def greetings(c):
    ws = c.accept()
    for i in range(1, 4):
        ws.send(str(i))


successive = {}


@websocket('/successive')
def successive_(c):
    @c.on('message')
    def message(c, msg):
        for _ in range(3):
            c.send(msg)
        successive['server'] = len(Pyjo.IOLoop.stream(c.tx.connection).subscribers('drain'))


@websocket('/trim')
def trim(c):
    c.on('message', lambda c, msg: c.send(u(msg).trim()))


@websocket('/dead')
def dead(c):
    raise Exception('i see dead processes')


@websocket('/foo')
def foo(c):
    res = c.rendered().res
    res.code = 403
    res.message = "i'm a teapot"


@websocket('/close')
def close(c):
    c.on('message', lambda c, msg: Pyjo.IOLoop.remove(c.tx.connection))


@websocket('/timeout')
def timeout(c):
    @c.inactivity_timeout(0.25).on('finish')
    def finish(c, *args):
        c.stash()['finished'] = c.stash().get('finished', 0) + 1


flooded = {'frames': 0, 'waiting': 0}


@websocket('/flood')
def flood(c):
    stream = Pyjo.IOLoop.stream(c.tx.connection)
    stream.high_water_mark = 16384
    stream.handle.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)

    @c.on('frame')
    def frame(c, frame):
        flooded['frames'] += 1
        flooded['waiting'] = max(flooded['waiting'], stream.bytes_waiting)


# Not in Mojolicious: a handshake whose response waits, as an ASGI application waits for its websocket.accept
@websocket('/later')
def later(c):
    c.render_later().stash()['ws'] = c.tx

    @c.tx.on('finish')
    def finish(ws, code, reason):
        c.stash()['finished'] = code
        Pyjo.IOLoop.stop()


# Not in Mojolicious: a WebSocket kept alive with pings, past its inactivity timeout
@websocket('/heartbeat')
def heartbeat(c):
    c.inactivity_timeout(0.3)
    c.stash()['ws'] = c.tx.heartbeat(0.05, 0.2)
    if c.param('stop'):
        c.tx.heartbeat(None)

    @c.on('finish')
    def finish(c, code, reason):
        c.stash()['finished'] = code


ua = app.ua

with subtest('URL for WebSocket'):
    res = ua.get('/link').result
    is_ok(res.code, 200, 'right status')
    like_ok(res.text, r'ws://127\.0\.0\.1:\d+/', 'right content')

with subtest('Plain HTTP request'):
    res = ua.get('/early_start').res
    is_ok(res.code, 404, 'right status')
    like_ok(res.text, r'Page Not Found', 'right content')

with subtest('Plain WebSocket'):
    got = {}
    app.plugins.once('before_dispatch', lambda c: got.update(stash=c.stash()))

    @ua.websocket('/')
    def plain(ua, tx):
        tx.on('finish', lambda *args: Pyjo.IOLoop.stop())

        @tx.on('message')
        def message(tx, msg):
            tx.finish()
            got['result'] = msg

        tx.send('test1')

    Pyjo.IOLoop.start()
    while not got['stash'].get('finished'):
        Pyjo.IOLoop.one_tick()
    is_ok(got['stash']['finished'], 1, 'finish event has been emitted once')
    like_ok(got['result'], r'test1test2ws://127\.0\.0\.1:\d+/', 'right result')

with subtest('Failed WebSocket connection'):
    got = {}

    @ua.websocket('/something/else')
    def failed(ua, tx):
        got.update(ws=tx.is_websocket, code=tx.res.code, body=tx.res.text)
        Pyjo.IOLoop.stop()

    Pyjo.IOLoop.start()
    ok(not got['ws'], 'not a WebSocket')
    is_ok(got['code'], 200, 'right status')
    ok((m := re.match(r'^(\d+)failed!$', got['body'])) and int(m[1]) == 30, 'right content')

with subtest('Server directly sends a message'):
    got = {'result': ''}

    @ua.websocket('/early_start')
    def early(ua, tx):
        got['established'] = tx.established

        @tx.on('finish')
        def finish(tx, code, reason):
            got.update(status=code, msg=reason)
            Pyjo.IOLoop.stop()

        @tx.on('message')
        def message(tx, msg):
            got['result'] += msg
            tx.send('test2')

    Pyjo.IOLoop.start()
    ok(got['established'], 'connection established')
    is_ok(got['status'], 1000, 'right status')
    is_ok(got['msg'], 'I ♥ Mojolicious!', 'right message')
    is_ok(got['result'], 'test0test2test1', 'right result')

with subtest('WebSocket connection gets closed very fast'):
    got = {}

    @ua.websocket('/early_finish')
    def fast(ua, tx):
        @tx.on('finish')
        def finish(tx, code, reason):
            got['status'] = [code, reason]
            Pyjo.IOLoop.stop()

    Pyjo.IOLoop.start()
    is_ok(got['status'][0], 4000, 'right status')
    is_ok(got['status'][1], 'kaboom', 'right message')

with subtest('Connection denied'):
    got = {}
    app.plugins.once('before_dispatch', lambda c: got.update(stash=c.stash()))

    @ua.websocket('/denied')
    def connection_denied(ua, tx):
        got.update(ws=tx.is_websocket, code=tx.res.code)
        Pyjo.IOLoop.stop()

    Pyjo.IOLoop.start()
    while not got['stash'].get('finished'):
        Pyjo.IOLoop.one_tick()
    is_ok(got['stash']['handshake'], 1, 'finish event has been emitted once for handshake')
    is_ok(got['stash']['finished'], 1, 'finish event has been emitted once')
    ok(not got['ws'], 'not a WebSocket')
    is_ok(got['code'], 403, 'right status')

with subtest('Subrequests'):
    got = {'result': ''}
    app.plugins.once('before_dispatch', lambda c: got.update(stash=c.stash()))

    @ua.websocket('/subreq')
    def subrequests(ua, tx):
        got['code'] = tx.res.code

        @tx.on('message')
        def message(tx, msg):
            got['result'] += msg

        tx.on('finish', lambda *args: Pyjo.IOLoop.stop())

    Pyjo.IOLoop.start()
    while not got['stash'].get('finished'):
        Pyjo.IOLoop.one_tick()
    is_ok(got['stash']['finished'], 1, 'finish event has been emitted once')
    is_ok(got['code'], 101, 'right status')
    is_ok(got['result'], 'test0test1', 'right result')

with subtest('Concurrent subrequests'):
    got = {'result': '', 'result2': ''}
    promise = Pyjo.Promise.new()

    @ua.websocket('/subreq')
    def concurrent(ua, tx):
        got['code'] = tx.res.code

        @tx.on('message')
        def message(tx, msg):
            got['result'] += msg
            if msg == 'test1':
                tx.finish()

        tx.on('finish', lambda *args: promise.resolve())

    promise2 = Pyjo.Promise.new()

    @ua.websocket('/subreq')
    def concurrent2(ua, tx):
        got['code2'] = tx.res.code

        @tx.on('message')
        def message(tx, msg):
            got['result2'] += msg

        tx.on('finish', lambda *args: promise2.resolve())

    Pyjo.Promise.all(promise, promise2).wait()
    is_ok(got['code'], 101, 'right status')
    is_ok(got['result'], 'test0test1', 'right result')
    is_ok(got['code2'], 101, 'right status')
    is_ok(got['result2'], 'test0test1', 'right result')

with subtest('Client-side drain callback'):
    got = {'result': '', 'drain': 0, 'counter': 0}

    @ua.websocket('/echo')
    def client_drain(ua, tx):
        tx.on('finish', lambda *args: Pyjo.IOLoop.stop())

        @tx.on('message')
        def message(tx, msg):
            got['result'] += msg
            got['counter'] += 1
            if got['counter'] == 2:
                tx.finish()

        def drain(tx):
            tx.send('there!')
            got['drain'] += len(Pyjo.IOLoop.stream(tx.connection).subscribers('drain'))

        tx.send('hi!', drain)

    Pyjo.IOLoop.start()
    is_ok(got['result'], 'hi!there!', 'right result')
    is_ok(got['drain'], 0, 'no leaking subscribers')

with subtest('Server-side drain callback'):
    got = {'result': '', 'counter': 0}

    @ua.websocket('/double_echo')
    def server_drain(ua, tx):
        tx.on('finish', lambda *args: Pyjo.IOLoop.stop())

        @tx.on('message')
        def message(tx, msg):
            got['result'] += msg
            got['counter'] += 1
            if got['counter'] == 2:
                tx.finish()

        tx.send('hi!')

    Pyjo.IOLoop.start()
    is_ok(got['result'], 'hi!hi!', 'right result')

with subtest('Successive messages share one drain callback'):
    got = {'result': ''}

    @ua.websocket('/successive')
    def successive_client(ua, tx):
        tx.on('finish', lambda *args: Pyjo.IOLoop.stop())

        @tx.on('message')
        def message(tx, msg):
            got['result'] += msg
            if len(got['result']) == 9:
                tx.finish()

        for i in range(1, 4):
            tx.send(str(i))
        got['drain'] = len(Pyjo.IOLoop.stream(tx.connection).subscribers('drain'))

    Pyjo.IOLoop.start()
    is_ok(got['result'], '111222333', 'right result')
    is_ok(got['drain'], 1, 'one client-side callback')
    is_ok(successive['server'], 1, 'one server-side callback')

with subtest('Sending objects'):
    got = {}

    @ua.websocket('/trim')
    def objects(ua, tx):
        tx.on('finish', lambda *args: Pyjo.IOLoop.stop())

        @tx.on('message')
        def message(tx, msg):
            tx.finish()
            got['result'] = msg

        tx.send(u(' foo bar '))

    Pyjo.IOLoop.start()
    is_ok(got['result'], 'foo bar', 'right result')

with subtest('Promises'):
    got = {}

    def then(tx):
        promise = Pyjo.Promise.new()
        tx.on('finish', lambda *args: promise.resolve())

        @tx.on('message')
        def message(tx, msg):
            tx.finish()
            got['result'] = msg

        tx.send(' also works! ')
        return promise

    ua.websocket_p('/trim').then(then).wait()
    is_ok(got['result'], 'also works!', 'right result')
    got['result'] = None
    ua.websocket_p('/foo').then(lambda tx: got.update(result='test failed')).catch(
        lambda err: got.update(result=err)
    ).wait()
    is_ok(got['result'], 'WebSocket handshake failed', 'right result')
    got['result'] = None
    ua.websocket_p(ua.server.url().to_abs().set(scheme='wsss')).then(lambda tx: got.update(result='test failed')).catch(
        lambda err: got.update(result=err)
    ).wait()
    is_ok(got['result'], 'Unsupported protocol: wsss', 'right result')

with subtest('Dies'):
    got = {}

    @ua.websocket('/dead')
    def dies(ua, tx):
        got.update(finished=tx.is_finished, ws=tx.is_websocket, code=tx.res.code, msg=tx.res.message)
        Pyjo.IOLoop.stop()

    Pyjo.IOLoop.start()
    ok(got['finished'], 'transaction is finished')
    ok(not got['ws'], 'not a websocket')
    is_ok(got['code'], 500, 'right status')
    is_ok(got['msg'], 'Internal Server Error', 'right message')

with subtest('Forbidden'):
    got = {}

    @ua.websocket('/foo')
    def forbidden(ua, tx):
        got.update(ws=tx.is_websocket, code=tx.res.code, msg=tx.res.message)
        Pyjo.IOLoop.stop()

    Pyjo.IOLoop.start()
    ok(not got['ws'], 'not a websocket')
    is_ok(got['code'], 403, 'right status')
    is_ok(got['msg'], "i'm a teapot", 'right message')

with subtest('Connection close'):
    got = {}

    @ua.websocket('/close')
    def connection_close(ua, tx):
        @tx.on('finish')
        def finish(tx, code, reason):
            got['status'] = code
            Pyjo.IOLoop.stop()

        tx.send('test1')

    Pyjo.IOLoop.start()
    is_ok(got['status'], 1006, 'right status')

with subtest('Unsupported protocol'):
    got = {}

    @ua.websocket('wsss://example.com')
    def unsupported(ua, tx):
        got['error'] = tx.error
        Pyjo.IOLoop.stop()

    Pyjo.IOLoop.start()
    is_ok(got['error']['message'], 'Unsupported protocol: wsss', 'right error')

with subtest('16-bit length'):
    got = {}

    @ua.websocket('/echo')
    def length(ua, tx):
        tx.on('finish', lambda *args: Pyjo.IOLoop.stop())

        @tx.on('message')
        def message(tx, msg):
            tx.finish()
            got['result'] = msg

        tx.send('hi!' * 100)

    Pyjo.IOLoop.start()
    is_ok(got['result'], 'hi!' * 100, 'right result')

with subtest('Timeout'):
    got = {}
    with app.log.capture('trace') as logs:
        app.plugins.once('before_dispatch', lambda c: got.update(stash=c.stash()))

        @ua.websocket('/timeout')
        def timeout_ws(ua, tx):
            tx.on('finish', lambda *args: Pyjo.IOLoop.stop())

        Pyjo.IOLoop.start()
        while not got['stash'].get('finished'):
            Pyjo.IOLoop.one_tick()
    is_ok(got['stash']['finished'], 1, 'finish event has been emitted once')
    like_ok(str(logs), r'Inactivity timeout', 'right log message')
    del logs

with subtest('Frame sent together with handshake'):
    got = {'buffer': b''}
    app.plugins.once('before_dispatch', lambda c: got.update(stash=c.stash()))

    @Pyjo.IOLoop.client(address='127.0.0.1', port=ua.server.nb_url().port)
    def frame_handshake(loop, err, stream):
        @stream.on('read')
        def read(stream, chunk):
            got['buffer'] += chunk
            if b'test1test2ws:' in got['buffer']:
                stream.close()

        stream.write(
            b'GET / HTTP/1.1\x0d\x0a'
            b'Connection: Upgrade\x0d\x0a'
            b'Upgrade: websocket\x0d\x0a'
            b'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\x0d\x0a'
            b'Sec-WebSocket-Version: 13\x0d\x0a\x0d\x0a' + build_frame(1, 1, 0, 0, 0, 1, b'test1')
        )

    while not got.get('stash', {}).get('finished'):
        Pyjo.IOLoop.one_tick()
    like_ok(got['buffer'], rb'(?s)101 Switching Protocols.*test1test2ws:', 'right response')
    is_ok(got['stash']['finished'], 1, 'finish event has been emitted once')

with subtest('Promises'):

    def test_promises(base):
        with subtest('Receive messages'):
            got = {'messages': []}

            def receive_messages(tx):
                tx.on('finish', lambda tx, code, reason: got.update(code=code))

                def next(*args):
                    def received(msg):
                        if msg is None:
                            return None
                        got['messages'].append(msg[:3])
                        return next()

                    return tx.receive_p().then(received)

                return tx.send_p('start').then(next)

            ua.websocket_p(f'{base}/large_send', {'Sec-WebSocket-Extensions': 'permessage-deflate'}).then(
                receive_messages
            ).wait()
            is_deeply_ok(got['messages'], [str(i) for i in range(100, 300)], 'all messages in the right order')
            is_ok(got['code'], 1005, 'right status')

        with subtest('Finish with messages that have not been received'):
            got = {}
            timeout, ua.inactivity_timeout = ua.inactivity_timeout, 5

            def finish_early(tx):
                promise = Pyjo.Promise.new()

                @tx.on('finish')
                def finish(tx, code, reason):
                    got.update(code=code, error=tx.error)
                    promise.resolve()

                def received(msg):
                    got['msg'] = msg
                    return Pyjo.Promise.timer(0.1)

                tx.receive_p().then(received).then(lambda *args: got.update(finish=tx.finish(1000)))
                return promise

            ua.websocket_p(f'{base}/greetings').then(finish_early).wait()
            ua.inactivity_timeout = timeout
            is_ok(got['msg'], '1', 'right message')
            is_ok(got['code'], 1000, 'right status')
            is_ok(got['error'], None, 'no error')

        with subtest('Subscriber added after messages have arrived'):
            msgs = []
            timeout, ua.inactivity_timeout = ua.inactivity_timeout, 5

            def subscribe_later(tx):
                promise = Pyjo.Promise.new()
                tx.on('finish', lambda *args: promise.resolve())

                def received(msg):
                    msgs.append(msg)

                    @tx.on('message')
                    def message(tx, msg):
                        msgs.append(msg)
                        if len(msgs) == 3:
                            tx.finish()

                tx.receive_p().then(received)
                return promise

            ua.websocket_p(f'{base}/greetings').then(subscribe_later).wait()
            ua.inactivity_timeout = timeout
            is_deeply_ok(msgs, ['1', '2', '3'], 'right messages')

    test_promises('')

    # Not in Mojolicious: HTTP/2
    with subtest('HTTP/2'):
        daemon = Pyjo.Server.Daemon.new(app=app, ioloop=Pyjo.IOLoop.singleton, listen=['h2c://127.0.0.1'], silent=True)
        daemon.start()
        test_promises(f'h2c://127.0.0.1:{daemon.ports()[0]}')
        daemon.stop()

    with subtest('Messages waiting to be received'):
        ws = Pyjo.Transaction.WebSocket.new().accept()
        ok(not ws.has_message, 'no message')
        ws.server_read(build_frame(0, 1, 0, 0, 0, 1, b'one') + build_frame(0, 1, 0, 0, 0, 1, b'two'))
        ok(ws.has_message, 'first message')
        ws.receive_p()
        ok(ws.has_message, 'second message')
        ws.receive_p()
        ok(not ws.has_message, 'no more messages')

    with subtest('Messages sent together with handshake'):

        @Pyjo.IOLoop.server(address='127.0.0.1')
        def id(loop, stream, id):
            buffer = bytearray()

            @stream.on('read')
            def read(stream, chunk):
                buffer.extend(chunk)
                if not buffer.endswith(b'\x0d\x0a\x0d\x0a'):
                    return
                ws = Pyjo.Transaction.WebSocket.new()
                ws.handshake.req.parse(bytes(buffer))
                server_handshake(ws)
                stream.write(
                    b'HTTP/1.1 101 Switching Protocols\x0d\x0a'
                    b'Connection: Upgrade\x0d\x0a'
                    b'Upgrade: websocket\x0d\x0a'
                    b'Sec-WebSocket-Accept: %s\x0d\x0a\x0d\x0a'
                    % ws.res.headers.sec_websocket_accept.encode()
                    + build_frame(0, 1, 0, 0, 0, 1, b'one')
                    + build_frame(0, 1, 0, 0, 0, 1, b'two')
                )

        url = f'ws://127.0.0.1:{Pyjo.IOLoop.acceptor(id).port}'

        messages = []

        def handshake_events(tx):
            promise = Pyjo.Promise.new()

            @tx.on('message')
            def message(tx, msg):
                messages.append(msg)
                if len(messages) == 2:
                    promise.resolve()

            return Pyjo.Promise.race(promise, Pyjo.Promise.timer(5)).then(lambda *args: tx.finish())

        ua.websocket_p(url).then(handshake_events).wait()
        is_deeply_ok(messages, ['one', 'two'], 'right messages with events')

        messages = []

        def handshake_promises(tx):
            def second(msg):
                messages.append(msg)
                return tx.receive_p()

            def last(msg):
                messages.append(msg)
                tx.finish()

            return tx.receive_p().then(second).then(last)

        ua.websocket_p(url).then(handshake_promises).wait()
        is_deeply_ok(messages, ['one', 'two'], 'right messages with promises')

        # Not in Mojolicious: a coroutine, which asyncio goes on with later than the callback of a promise
        messages = []

        async def handshake_await():
            await handshake_events(await ua.websocket_p(url))

        Pyjo.Promise.new(handshake_await()).wait()
        is_deeply_ok(messages, ['one', 'two'], 'right messages with events after await')
        Pyjo.IOLoop.remove(id)

    # Not in Mojolicious: the first messages of a WebSocket of HTTP/2, which arrive with the response of its handshake too
    with subtest('Messages sent together with handshake over HTTP/2'):
        daemon = Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1'], silent=True).start()
        url = f'h2c://127.0.0.1:{daemon.ports()[0]}/greetings'
        messages = []
        Pyjo.Promise.new(handshake_await()).wait()
        is_deeply_ok(messages[:2], ['1', '2'], 'right messages with events after await')
        daemon.stop()

with subtest('Many large compressed messages at once'):
    extensions = {'Sec-WebSocket-Extensions': 'permessage-deflate'}

    with subtest('Server'):
        ws = Pyjo.Transaction.WebSocket.new(compressed=True)
        frames = b''.join(
            build_frame(1, *ws.build_message({'text': str(i).encode() + b'a' * 200000})) for i in range(100, 500)
        )
        got = {}

        @Pyjo.IOLoop.client(address='127.0.0.1', port=ua.server.nb_url().port)
        def large_client(loop, err, stream):
            @stream.on('read')
            def read(stream, chunk):
                stream.write(frames, lambda stream: stream.close())
                ua.get('/large_progress', lambda ua, tx: got.update(progress=int(tx.res.body)))

            stream.write(
                b'GET /large HTTP/1.1\x0d\x0a'
                b'Connection: Upgrade\x0d\x0a'
                b'Upgrade: websocket\x0d\x0a'
                b'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\x0d\x0a'
                b'Sec-WebSocket-Extensions: permessage-deflate\x0d\x0a'
                b'Sec-WebSocket-Version: 13\x0d\x0a\x0d\x0a'
            )

        while not large['finished'] or 'progress' not in got:
            Pyjo.IOLoop.one_tick()
        is_deeply_ok(large['messages'], [str(i) for i in range(100, 500)], 'all messages in the right order')
        ok(got['progress'] < 400, 'other requests are handled between messages')
        is_ok(large['finished'], 1, 'finish event has been emitted once')

    with subtest('Server with promises'):
        ws = Pyjo.Transaction.WebSocket.new(compressed=True)
        frames = b''.join(
            build_frame(1, *ws.build_message({'text': str(i).encode() + b'a' * 200000})) for i in range(100, 500)
        )
        got = {}

        @Pyjo.IOLoop.client(address='127.0.0.1', port=ua.server.nb_url().port)
        def large_promises_client(loop, err, stream):
            @stream.on('read')
            def read(stream, chunk):
                stream.write(frames, lambda stream: stream.close())
                ua.get('/large_promises_progress', lambda ua, tx: got.update(progress=int(tx.res.body)))

            stream.write(
                b'GET /large_promises HTTP/1.1\x0d\x0a'
                b'Connection: Upgrade\x0d\x0a'
                b'Upgrade: websocket\x0d\x0a'
                b'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\x0d\x0a'
                b'Sec-WebSocket-Extensions: permessage-deflate\x0d\x0a'
                b'Sec-WebSocket-Version: 13\x0d\x0a\x0d\x0a'
            )

        while not (large_promises['finished'] and 'progress' in got):
            Pyjo.IOLoop.one_tick()
        is_deeply_ok(large_promises['messages'], [str(i) for i in range(100, 500)], 'all messages in the right order')
        ok(got['progress'] < 400, 'other requests are handled between messages')
        is_ok(large_promises['finished'], 1, 'loop has ended once')

    with subtest('User agent'):
        got = {'messages': []}

        @ua.websocket('/large_send', extensions)
        def large_ua(ua, tx):
            @tx.on('message')
            def message(tx, msg):
                got['messages'].append(msg[:3])
                Pyjo.IOLoop.timer(0, lambda loop: got.setdefault('progress', len(got['messages'])))

            @tx.on('finish')
            def finish(tx, code, reason):
                got['code'] = code
                Pyjo.IOLoop.stop()

            tx.send('start')

        Pyjo.IOLoop.start()
        is_deeply_ok(got['messages'], [str(i) for i in range(100, 300)], 'all messages in the right order')
        ok(got['progress'] < 10, 'event loop is not blocked')
        is_ok(got['code'], 1005, 'right status')

    with subtest('Connection closed between messages'):
        got = {'num': 0, 'finished': 0}

        @ua.websocket('/large_send', extensions)
        def large_closed(ua, tx):
            @tx.on('message')
            def message(tx, msg):
                got['num'] += 1
                if got['num'] == 3:
                    Pyjo.IOLoop.remove(tx.connection)

            @tx.on('finish')
            def finish(tx, *args):
                got['finished'] += 1

            tx.send('start')

        while not got['finished']:
            Pyjo.IOLoop.one_tick()
        Pyjo.IOLoop.timer(0.1, lambda loop: Pyjo.IOLoop.stop())
        Pyjo.IOLoop.start()
        ok(got['num'] < 10, 'no more messages')
        is_ok(got['finished'], 1, 'finish event has been emitted once')

with subtest('Ping/pong'):
    got = {}

    @ua.websocket('/echo')
    def ping(ua, tx):
        @tx.on('frame')
        def frame(tx, frame):
            if frame[4] != 10:
                return
            got['pong'] = frame[5]
            tx.finish()

        tx.on('finish', lambda *args: Pyjo.IOLoop.stop())
        tx.send([1, 0, 0, 0, 9, b'test'])

    Pyjo.IOLoop.start()
    # Unlike Mojolicious: the payload of a frame is bytes
    is_ok(got['pong'], b'test', 'received pong with payload')

with subtest('Ping with payload that is too large'):
    got = {}

    @ua.websocket('/echo')
    def large_ping(ua, tx):
        tx.on('frame', lambda tx, frame: got.update(pong=1) if frame[4] == 10 else None)

        @tx.on('finish')
        def finish(tx, code, reason):
            got['code'] = code
            Pyjo.IOLoop.stop()

        tx.send([1, 0, 0, 0, 9, b'x' * 126])

    Pyjo.IOLoop.start()
    is_ok(got['code'], 1002, 'right status')
    ok('pong' not in got, 'no pong received')

with subtest('Ping flood without reading pongs'):
    ping_frame = build_frame(1, 1, 0, 0, 0, 9, b'x' * 125)

    @Pyjo.IOLoop.client(address='127.0.0.1', port=ua.server.nb_url().port)
    def flood_client(loop, err, stream):
        stream.stop()
        stream.handle.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        stream.write(
            b'GET /flood HTTP/1.1\x0d\x0a'
            b'Connection: Upgrade\x0d\x0a'
            b'Upgrade: websocket\x0d\x0a'
            b'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\x0d\x0a'
            b'Sec-WebSocket-Version: 13\x0d\x0a\x0d\x0a'
        )
        stream.write(ping_frame * 80000)

        def stop(loop):
            stream.close()
            Pyjo.IOLoop.stop()

        Pyjo.IOLoop.timer(1, stop)

    Pyjo.IOLoop.start()
    ok(flooded['frames'] > 0, 'frames have been received')
    ok(flooded['waiting'] < 1048576, 'pong responses do not pile up')

# Not in Mojolicious: the extensions of the challenge, which the tests of Mojo do not have
with subtest('Extensions that have not been requested'):
    for offered, given, valid in (
        (None, 'permessage-deflate', False),
        ('permessage-deflate', 'permessage-deflate', True),
        ('permessage-deflate; client_max_window_bits', 'permessage-deflate; server_no_context_takeover', True),
        ('permessage-deflate', 'x-permessage-deflate', False),
        ('permessage-deflate', 'permessage-deflate, x-other', False),
        ('permessage-deflate', None, True),
    ):
        ws = Pyjo.Transaction.WebSocket.new()
        ws.req.headers.sec_websocket_key = 'dGhlIHNhbXBsZSBub25jZQ=='
        ws.res.headers.sec_websocket_accept = 's3pPLMBiTxaQ9kYGzzhZRbK+xOo='
        if offered is not None:
            ws.req.headers.sec_websocket_extensions = offered
        if given is not None:
            ws.res.headers.sec_websocket_extensions = given
        is_ok(challenge(ws), valid, f'{given} for {offered}')
        is_ok(bool(ws.compressed), valid and given is not None, 'compressed')

# Not in Mojolicious: the times of a WebSocket, next to the ones of its handshake
with subtest('Times'):
    got = {}

    @ua.websocket('/echo')
    def times(ua, ws):
        @ws.on('message')
        def message(ws, msg):
            Pyjo.IOLoop.timer(0.1, lambda loop: ws.finish())

        @ws.on('finish')
        def finish(ws, code, reason):
            got['ws'] = ws
            Pyjo.IOLoop.stop()

        ws.send('hi')

    Pyjo.IOLoop.start()
    ws = got['ws']
    # A timer of asyncio may be early by the step of time.monotonic, 15.6 milliseconds on Windows before Python 3.13
    tick = time.get_clock_info('monotonic').resolution
    ok(ws.times['finish'] - ws.times['start'] >= 0.09 - tick, 'from the opening to the close')
    ok(ws.handshake.times['finish'] < ws.times['finish'], 'the handshake has finished before')

# Not in Mojolicious: the WebSocket of a handshake whose connection is closed before its response, which Mojo drops
# without its event finish
with subtest('Connection closed before the response of the handshake'):
    got = {}
    app.plugins.once('before_dispatch', lambda c: got.update(stash=c.stash()))
    port = ua.server.nb_url().port

    @Pyjo.IOLoop.client(address='127.0.0.1', port=port)
    def handshake(loop, err, stream):
        stream.on('read', lambda stream, chunk: got.update(read=chunk))
        stream.write(
            b'GET /later HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n'
            b'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n',
            lambda stream: Pyjo.IOLoop.timer(0.1, lambda loop: stream.close()),
        )

    timer = Pyjo.IOLoop.timer(5, lambda loop: loop.stop())
    Pyjo.IOLoop.start()
    Pyjo.IOLoop.remove(timer)
    is_ok(got['stash'].get('finished'), 1006, 'finish event has been emitted')
    ok('read' not in got, 'no response')

# Not in Mojolicious: pings that keep a WebSocket alive, and close the connection of a client that does not answer
with subtest('Heartbeat'):
    got = {'frames': []}
    app.plugins.once('before_dispatch', lambda c: got.update(stash=c.stash()))

    @ua.websocket('/heartbeat')
    def pinged(ua, tx):
        tx.on('frame', lambda tx, frame: got['frames'].append(frame[4]))
        Pyjo.IOLoop.timer(0.6, lambda loop: tx.finish())
        tx.on('finish', lambda tx, code, reason: Pyjo.IOLoop.stop())

    Pyjo.IOLoop.start()
    ok(len(got['frames']) > 5, 'pings')
    # The close of the server may come after the end of the connection of the client
    is_deeply_ok(set(got['frames']) - {8}, {9}, 'only pings')
    while got['stash'].get('finished') is None:
        Pyjo.IOLoop.one_tick()
    is_ok(got['stash']['finished'], 1005, 'closed by the client after its inactivity timeout')

    # Stopped
    got = {'frames': []}
    app.plugins.once('before_dispatch', lambda c: got.update(stash=c.stash()))

    @ua.websocket('/heartbeat?stop=1')
    def stopped(ua, tx):
        tx.on('frame', lambda tx, frame: got['frames'].append(frame[4]))
        tx.on('finish', lambda tx, code, reason: Pyjo.IOLoop.stop())

    Pyjo.IOLoop.start()
    is_deeply_ok(got['frames'], [], 'no pings')
    is_ok(got['stash']['finished'], 1006, 'closed by the inactivity timeout')

    # A client that does not answer
    got = {'read': b''}
    app.plugins.once('before_dispatch', lambda c: got.update(stash=c.stash()))
    port = ua.server.nb_url().port

    @Pyjo.IOLoop.client(address='127.0.0.1', port=port)
    def silent(loop, err, stream):
        stream.on('read', lambda stream, chunk: got.update(read=got['read'] + chunk))
        stream.on('close', lambda stream: Pyjo.IOLoop.stop())
        stream.timeout = 0
        stream.write(
            b'GET /heartbeat HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n'
            b'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n'
        )

    timer = Pyjo.IOLoop.timer(5, lambda loop: loop.stop())
    Pyjo.IOLoop.start()
    Pyjo.IOLoop.remove(timer)
    like_ok(got['read'].decode('latin-1'), r'^HTTP/1\.1 101', 'handshake')
    ok(got['read'].endswith(b'\x89\x00'), 'ping')
    is_ok(got['stash']['finished'], 1006, 'connection closed')

done_testing()
