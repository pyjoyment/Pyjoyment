import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Test.Pyjo

from Pyjo.JSON import encode_json, from_json
from Pyjo.Test import *
from Pyjoyment.Lite import any, get, post, under, websocket

import random
import re


# Left out from Mojolicious: MOJO_REACTOR, as the tests run on the reactor of Pyjo.Reactor.detect()


def echo(c):
    c.tx.max_websocket_size = 65538
    c.tx.with_compression()
    c.on('binary', lambda c, bytes: c.send({'binary': bytes}))

    @c.on('text')
    def text(c, bytes):
        # The bytes are characters 0-255, as Perl interpolates a string of bytes
        c.send(f'echo: {bytes.decode("latin-1")}')


websocket('/echo', echo, 'echo')

get('/echo', {'text': 'plain echo!'})


@any('/not_echo/<code:num>')
def not_echo(c):
    c.res.code = int(c.param('code'))
    c.redirect_to('echo')


@websocket('/no_compression')
def no_compression(c):
    c.on('binary', lambda c, bytes: c.send({'binary': bytes}))
    c.render(text='this should be ignored', status=101)


@websocket('/protocols')
def protocols(c):
    protocol = c.tx.with_protocols('foo', 'bar', 'baz', '0')
    c.send(protocol if protocol is not None else 'none')
    c.send(c.tx.protocol if c.tx.protocol is not None else 'none')


@websocket('/json')
def json(c):
    @c.on('json')
    def message(c, json):
        if not isinstance(json, list | dict):
            return c.send({'json': json})
        if isinstance(json, list):
            return c.send({'json': [*json, 4]})
        json['test'] = json.get('test', 0) + 1
        c.send({'json': json})


@websocket('/timeout')
def timeout(c):
    @c.on('message')
    def message(c, msg):
        if msg != 'timeout':
            c.inactivity_timeout(int(msg))
        c.send(f'{msg}: {Pyjo.IOLoop.stream(c.tx.connection).timeout}')


get('/plain', {'text': 'Nothing to see here!'})


@websocket('/push')
def push(c):
    id = Pyjo.IOLoop.recurring(0.1, lambda loop: c.send('push'))
    c.on('finish', lambda c, *args: Pyjo.IOLoop.remove(id))


@websocket('/unicode')
def unicode(c):
    c.on('message', lambda c, msg: c.send(f'♥: {msg}'))


@websocket('/bytes')
def bytes_(c):
    @c.on('frame')
    def frame(ws, frame):
        ws.send({'binary' if frame[4] == 2 else 'text': frame[5]})


@websocket('/once')
def once(c):
    c.on('message', lambda c, msg: c.send(f'ONE: {msg}'))
    c.tx.once('message', lambda tx, msg: c.send(f'TWO: {msg}'))


websocket('/close', lambda c: c.finish(1001))

websocket('/one_sided', lambda c: c.send('I ♥ Mojolicious!', lambda c: c.finish()))


received = []


@websocket('/promises/echo')
def promises_echo(c):
    ws = c.accept()

    def next(*args):
        def cb(msg):
            received.append(msg)
            return (
                ws.send_p(f'echo: {msg}' if isinstance(msg, str) else {'binary': b'echo: ' + msg}).then(next)
                if (msg is not None)
                else None
            )

        return ws.receive_p().then(cb)

    ws.send('welcome')
    Pyjo.Promise.timer(0.1).then(next)


@websocket('/promises/slow')
def promises_slow(c):
    ws = c.accept()

    def next(*args):
        def cb(msg):
            received.append(msg)
            return Pyjo.Promise.timer(0.01).then(next) if msg is not None else None

        return ws.receive_p().then(cb)

    next()


@websocket('/promises/events')
def promises_events(c):
    ws = c.accept()
    ws.on('message', lambda ws, msg: ws.send_p(msg))


@websocket('/promises/json')
def promises_json(c):
    ws = c.accept(json=True)

    def next(*args):
        return ws.receive_p().then(lambda data: ws.send_p([data]).then(next) if data is not None else None)

    next()


@websocket('/promises/compression')
def promises_compression(c):
    ws = c.accept(compression=True)
    ws.receive_p().then(lambda msg: ws.send_p(msg) and None)


@websocket('/promises/compression/json')
def promises_compression_json(c):
    ws = c.accept(compression=True, json=True)

    def next(*args):
        return ws.receive_p().then(lambda data: ws.send_p([data]).then(next) if data is not None else None)

    next()


@websocket('/promises/protocols')
def promises_protocols(c):
    ws = c.accept(protocols=['foo', 'bar'])
    ws.send(ws.protocol or 'none')


send_error = []


@websocket('/promises/closed')
def promises_closed(c):
    ws = c.accept()
    ws.on('finish', lambda ws, *args: ws.send_p('too late').catch(send_error.append))
    ws.finish()


@websocket('/exception/early')
def exception_early(c):
    c.send('hello')
    return Pyjo.Promise.reject('Early exception')


@websocket('/exception/late')
def exception_late(c):
    ws = c.accept()

    def late(msg):
        raise Exception('Late exception')

    return ws.receive_p().then(late)


@websocket('/exception/sync')
def exception_sync(c):
    c.send('hello')
    raise Exception('Sync exception')


under('/nested')


@websocket
def nested(c):
    echo = c.cookie('echo') or ''
    c.cookie('echo', 'again')
    c.on('message', lambda c, msg: c.send(f'nested echo: {msg}{echo}').finish(1000))


get({'text': 'plain nested!'})

post({'data': b'plain nested too!'})

t = Pyjo.Test.Pyjo.new()

# Not in Mojolicious: the same tests over HTTP/2, with the extended CONNECT of RFC 8441, which
# websocket_http2_lite_app.py runs them with
HTTP2 = globals().get('HTTP2', False)
if HTTP2:
    t.ua.server.url('h2c')
    with subtest('HTTP/2'):
        t.websocket_ok('/echo').status_is(101).header_is('Upgrade', 'websocket')
        is_ok(t.tx.handshake.res.version, '2', 'response of HTTP/2')
        t.finish_ok()

with subtest('Simple roundtrip'):
    t.websocket_ok('/echo').send_ok('hello').message_ok().message_is('echo: hello').finish_ok()

with subtest('Multiple roundtrips'):
    (
        t.websocket_ok('/echo')
        .send_ok('hello again')
        .message_ok()
        .message_is('echo: hello again')
        .send_ok('and one more time')
        .message_ok()
        .message_is('echo: and one more time')
        .finish_ok()
    )

with subtest('Simple roundtrip with redirect'):
    t.get_ok('/not_echo/308').status_is(308)
    t.ua.max_redirects = 10
    t.get_ok('/not_echo/302').status_is(200).content_is('plain echo!')
    t.websocket_ok('/not_echo/308').send_ok('hello').message_ok().message_is('echo: hello').finish_ok()
    t.websocket_ok('/not_echo/307').send_ok('hello').message_ok().message_is('echo: hello').finish_ok()
    t.websocket_ok('/not_echo/303').send_ok('hello').message_ok().message_is('echo: hello').finish_ok()
    t.websocket_ok('/not_echo/302').send_ok('hello').message_ok().message_is('echo: hello').finish_ok()
    t.websocket_ok('/not_echo/301').send_ok('hello').message_ok().message_is('echo: hello').finish_ok()

with subtest('Custom headers and protocols'):
    headers = {'DNT': 1, 'Sec-WebSocket-Key': 'NTA2MDAyMDU1NjMzNjkwMg=='}
    (
        t.websocket_ok('/echo', headers, ['foo', 'bar', 'baz'])
        .header_is('Sec-WebSocket-Accept', 'I+x5C3/LJxrmDrWw42nMP4pCSes=')
        .header_is('Sec-WebSocket-Protocol', None)
        .send_ok('hello')
        .message_ok()
        .message_is('echo: hello')
        .finish_ok()
    )
    is_ok(t.tx.req.headers.dnt, '1', 'right "DNT" value')
    is_ok(t.tx.req.headers.sec_websocket_protocol, 'foo, bar, baz', 'right "Sec-WebSocket-Protocol" value')

with subtest('Bytes'):
    (
        t.websocket_ok('/echo')
        .send_ok({'binary': b'bytes!'})
        .message_ok()
        .message_is({'binary': b'bytes!'})
        .send_ok({'binary': b'bytes!'})
        .message_ok()
        .message_isnt({'text': b'bytes!'})
        .finish_ok()
    )

with subtest('Bytes in multiple frames'):
    (
        t.websocket_ok('/echo')
        .send_ok([0, 0, 0, 0, 2, b'a'])
        .send_ok([0, 0, 0, 0, 0, b'b'])
        .send_ok([1, 0, 0, 0, 0, b'c'])
        .message_ok()
        .message_is({'binary': b'abc'})
        .finish_ok()
    )

with subtest('Zero'):
    (
        t.websocket_ok('/echo')
        .send_ok('0')
        .message_ok()
        .message_is('echo: 0')
        .send_ok('0')
        .message_ok()
        .message_like({'text': r'0'})
        .finish_ok(1000)
        .finished_ok(1000)
    )

with subtest('64-bit binary message'):
    t.request_ok(t.ua.build_websocket_tx('/echo'))
    is_ok(t.tx.max_websocket_size, 262144, 'right size')
    t.tx.max_websocket_size = 65538
    (
        t.send_ok({'binary': b'a' * 65538})
        .message_ok()
        .message_is({'binary': b'a' * 65538})
        .finish_ok()
        .finished_ok(1005)
    )

with subtest('64-bit binary message (too large for server)'):
    t.websocket_ok('/echo').send_ok({'binary': b'b' * 65539}).finished_ok(1009)

with subtest('64-bit binary message (too large for client)'):
    t.websocket_ok('/echo')
    t.tx.max_websocket_size = 65536
    t.send_ok({'binary': b'c' * 65537}).finished_ok(1009)

with subtest('Binary message in two frames without FIN bit (too large for server)'):
    (
        t.websocket_ok('/echo')
        .send_ok([0, 0, 0, 0, 2, b'd' * 30000])
        .send_ok([0, 0, 0, 0, 0, b'd' * 35539])
        .finished_ok(1009)
    )

with subtest('Plain alternative'):
    t.get_ok('/echo').status_is(200).content_is('plain echo!')

with subtest('Compression denied by the server'):
    t.websocket_ok('/no_compression', {'Sec-WebSocket-Extensions': 'permessage-deflate'})
    is_ok(t.tx.req.headers.sec_websocket_extensions, 'permessage-deflate', 'right "Sec-WebSocket-Extensions" value')
    ok(not t.tx.compressed, 'WebSocket has no compression')
    t.send_ok({'binary': b'a' * 500}).message_ok().message_is({'binary': b'a' * 500}).finish_ok()

with subtest('Compressed message ("permessage-deflate")'):
    t.websocket_ok('/echo', {'Sec-WebSocket-Extensions': 'permessage-deflate'})
    ok(t.tx.compressed, 'WebSocket has compression')
    t.send_ok({'binary': b'a' * 10000}).header_is('Sec-WebSocket-Extensions', 'permessage-deflate')
    is_ok(t.tx.req.headers.sec_websocket_extensions, 'permessage-deflate', 'right "Sec-WebSocket-Extensions" value')
    payload = None

    @t.tx.once('frame')
    def frame(tx, frame):
        global payload
        payload = frame[5]

    t.message_ok().message_is({'binary': b'a' * 10000})
    ok(len(payload) < 10000, 'message has been compressed')
    t.finish_ok().finished_ok(1005)

with subtest('Timeout'):
    # Not in Mojolicious: the inactivity timeout of a WebSocket of HTTP/2 is the one of its stream, as its connection has none
    # while it has streams
    if HTTP2:
        plan(skip_all='the inactivity timeout of a stream of HTTP/2, which t/Pyjo/UserAgent_HTTP2.py tests')
    (
        t.websocket_ok('/timeout')
        .send_ok('timeout')
        .message_ok()
        .message_is('timeout: 30')
        .send_ok('0')
        .message_ok()
        .message_is('0: 0')
        .send_ok('120')
        .message_ok()
        .message_is('120: 120')
        .finish_ok()
    )

with subtest('Compressed message exceeding the limit when decompressed'):
    (
        t.websocket_ok('/echo', {'Sec-WebSocket-Extensions': 'permessage-deflate'})
        .header_is('Sec-WebSocket-Extensions', 'permessage-deflate')
        .send_ok({'binary': b'a' * 1000000})
        .finished_ok(1009)
    )

with subtest("Huge message that doesn't compress very well"):
    huge = ''.join(str(random.randrange(9)) for _ in range(65538)).encode()
    (
        t.websocket_ok('/echo', {'Sec-WebSocket-Extensions': 'permessage-deflate'})
        .send_ok({'binary': huge})
        .message_ok()
        .message_is({'binary': huge})
        .finish_ok()
    )

with subtest('Protocol negotiation'):
    t.websocket_ok('/protocols', ['bar']).message_ok().message_is('bar').message_ok().message_is('bar').finish_ok()
    is_ok(t.tx.protocol, 'bar', 'right protocol')
    is_ok(t.tx.res.headers.sec_websocket_protocol, 'bar', 'right "Sec-WebSocket-Protocol" value')
    (
        t.websocket_ok('/protocols', ['baz', 'bar', 'foo'])
        .message_ok()
        .message_is('foo')
        .message_ok()
        .message_is('foo')
        .finish_ok()
    )
    is_ok(t.tx.protocol, 'foo', 'right protocol')
    is_ok(t.tx.res.headers.sec_websocket_protocol, 'foo', 'right "Sec-WebSocket-Protocol" value')
    t.websocket_ok('/protocols', ['0']).message_ok().message_is('0').message_ok().message_is('0').finish_ok()
    is_ok(t.tx.protocol, '0', 'right protocol')
    is_ok(t.tx.res.headers.sec_websocket_protocol, '0', 'right "Sec-WebSocket-Protocol" value')
    t.websocket_ok('/protocols', ['']).message_ok().message_is('none').message_ok().message_is('none').finish_ok()
    is_ok(t.tx.protocol, None, 'no protocol')
    (
        t.websocket_ok('/protocols', ['', '', ''])
        .message_ok()
        .message_is('none')
        .message_ok()
        .message_is('none')
        .finish_ok()
    )
    is_ok(t.tx.protocol, None, 'no protocol')
    t.websocket_ok('/protocols').message_ok().message_is('none').message_ok().message_is('none').finish_ok()
    is_ok(t.tx.protocol, None, 'no protocol')

with subtest('JSON roundtrips (with a lot of different tests)'):
    (
        t.websocket_ok('/json')
        .send_ok({'json': {'test': 23, 'snowman': '☃'}})
        .message_ok()
        .json_message_is('', {'test': 24, 'snowman': '☃'})
        .json_message_is('', {'test': 24, 'snowman': '☃'})
        .json_message_has('/test')
        .json_message_hasnt('/test/2')
        .send_ok({'binary': encode_json([1, 2, 3])}, 'with description')
        .message_ok('with description')
        .message_is('[1,2,3,4]')
        .message_is('[1,2,3,4]', 'with description')
        .message_isnt('[1,2,3]')
        .message_isnt('[1,2,3]', 'with description')
        .message_like(r'3')
        .message_like(r'3', 'with description')
        .message_unlike(r'5')
        .message_unlike(r'5', 'with description')
        .json_message_is([1, 2, 3, 4])
        .json_message_is([1, 2, 3, 4])
        .send_ok({'binary': encode_json([1, 2, 3])})
        .message_ok()
        .json_message_has('/2')
        .json_message_has('/2', 'with description')
        .json_message_hasnt('/5')
        .json_message_hasnt('/5', 'with description')
        .json_message_is('/2', 3)
        .json_message_is('/2', 3, 'with description')
        .send_ok({'json': {'☃': [1, 2, 3]}})
        .message_ok()
        .json_message_is('/☃', [1, 2, 3])
        .json_message_like('/☃/1', r'\d')
        .json_message_like('/☃/2', r'3', 'with description')
        .json_message_unlike('/☃/1', r'[a-z]')
        .json_message_unlike('/☃/2', r'2', 'with description')
        .send_ok({'json': 'works'})
        .message_ok()
        .json_message_is('works')
        .send_ok({'json': None})
        .message_ok()
        .json_message_is(None)
        .finish_ok()
    )

with subtest('Plain request'):
    t.get_ok('/plain').status_is(200).content_is('Nothing to see here!')

with subtest('Server push'):
    (
        t.websocket_ok('/push')
        .message_ok()
        .message_is('push')
        .message_ok()
        .message_is('push')
        .message_ok()
        .message_is('push')
        .finish_ok()
    )
    (
        t.websocket_ok('/push')
        .message_ok()
        .message_unlike(r'shift')
        .message_ok()
        .message_isnt('shift')
        .message_ok()
        .message_like(r'us')
        .message_ok()
        .message_unlike({'binary': r'push'})
        .finish_ok()
    )

with subtest('Another plain request'):
    t.get_ok('/plain').status_is(200).content_is('Nothing to see here!')

with subtest('Multiple roundtrips'):
    t.websocket_ok('/echo').send_ok('hello').message_ok().message_is('echo: hello').finish_ok()
    (
        t.websocket_ok('/echo')
        .send_ok('this')
        .send_ok('just')
        .send_ok('works')
        .message_ok()
        .message_is('echo: this')
        .message_ok()
        .message_is('echo: just')
        .message_ok()
        .message_is('echo: works')
        .message_like(r'orks')
        .finish_ok()
    )

with subtest('Another plain request'):
    t.get_ok('/plain').status_is(200).content_is('Nothing to see here!')

with subtest('Unicode roundtrips'):
    t.websocket_ok('/unicode').send_ok('hello').message_ok().message_is('♥: hello').finish_ok()
    (
        t.websocket_ok('/unicode')
        .send_ok('hello again')
        .message_ok()
        .message_is('♥: hello again')
        .send_ok('and one ☃ more time')
        .message_ok()
        .message_is('♥: and one ☃ more time')
        .finish_ok()
    )

with subtest('Binary frame and events'):
    bytes = 'I ♥ Mojolicious'.encode('UTF-16LE')
    t.websocket_ok('/bytes')
    binary = None

    @t.tx.on('frame')
    def binary_frame(ws, frame):
        global binary
        if frame[4] == 2:
            binary = (binary or 0) + 1

    close = None

    @t.tx.on('finish')
    def finish(ws, *args):
        global close
        close = list(args)

    t.send_ok({'binary': bytes}).message_ok().message_is(bytes)
    ok(binary, 'received binary frame')
    binary = None
    # The text message is characters, which Perl compares with the bytes as the same string
    t.send_ok({'text': bytes}).message_ok().message_is(bytes.decode())
    ok(not binary, 'received text frame')
    t.finish_ok(1000, 'Have a nice day!')
    is_deeply_ok(close, [1000, 'Have a nice day!'], 'right status and message')

with subtest('Binary roundtrips'):
    bytes = 'I ♥ Mojolicious'.encode('UTF-16LE')
    (
        t.request_ok(t.ua.build_websocket_tx('/bytes'))
        .send_ok({'binary': bytes})
        .message_ok()
        .message_is(bytes)
        .send_ok({'binary': bytes})
        .message_ok()
        .message_is(bytes)
        .finish_ok()
    )

with subtest('Two responses'):
    (
        t.websocket_ok('/once')
        .send_ok('hello')
        .message_ok()
        .message_is('ONE: hello')
        .message_ok()
        .message_is('TWO: hello')
        .send_ok('hello')
        .message_ok()
        .message_is('ONE: hello')
        .send_ok('hello')
        .message_ok()
        .message_is('ONE: hello')
        .finish_ok()
    )

with subtest('WebSocket connection gets closed right away'):
    t.websocket_ok('/close').finished_ok(1001)

with subtest('WebSocket connection gets closed after one message'):
    t.websocket_ok('/one_sided').message_ok().message_is('I ♥ Mojolicious!').finished_ok(1005)

with subtest('Promises'):

    def wait_until(cb):
        while not cb():
            Pyjo.IOLoop.one_tick()

    with subtest('Send and receive'):
        received.clear()
        (
            t.websocket_ok('/promises/echo')
            .send_ok('one')
            .message_ok()
            .message_is('welcome')
            .message_ok()
            .message_is('echo: one')
            .send_ok('I ♥ Mojolicious')
            .message_ok()
            .message_is('echo: I ♥ Mojolicious')
            .send_ok({'binary': b'\xff\x00'})
            .message_ok()
            .message_is(b'echo: \xff\x00')
            .finish_ok()
        )
        wait_until(lambda: len(received) == 4)
        is_deeply_ok(received, ['one', 'I ♥ Mojolicious', b'\xff\x00', None], 'right messages')

    with subtest('Connection closed before all messages have been received'):
        received.clear()
        t.websocket_ok('/promises/slow')
        for i in range(1, 6):
            t.tx.send(str(i))
        t.finish_ok()
        wait_until(lambda: len(received) == 6)
        is_deeply_ok(received, ['1', '2', '3', '4', '5', None], 'right messages')

    with subtest('Invalid UTF-8'):
        received.clear()
        t.websocket_ok('/promises/slow').send_ok({'text': b'\xff'}).finished_ok(1007)
        wait_until(lambda: received)
        is_deeply_ok(received, [None], 'no messages')

    with subtest('Mixed with events'):
        (
            t.websocket_ok('/promises/events')
            .send_ok('one')
            .message_ok()
            .message_is('one')
            .send_ok('two')
            .message_ok()
            .message_is('two')
            .send_ok('three')
            .message_ok()
            .message_is('three')
            .finish_ok()
        )

    with subtest('JSON mode'):
        (
            t.websocket_ok('/promises/json')
            .send_ok({'json': {'test': '♥'}})
            .message_ok()
            .json_message_is([{'test': '♥'}])
            .send_ok({'json': [1, 0, 0, 0, 1, 'test']})
            .message_ok()
            .json_message_is([[1, 0, 0, 0, 1, 'test']])
            .send_ok({'binary': encode_json([23])})
            .message_ok()
            .json_message_is([[23]])
            .send_ok('0')
            .message_ok()
            .json_message_is([0])
            .send_ok([1, 0, 0, 0, 9, b'ping'])
            .send_ok('"pong"')
            .message_ok()
            .json_message_is(['pong'])
            .finish_ok()
        )

        t.websocket_ok('/promises/json').send_ok('{invalid').finished_ok(1007)

    with subtest('Compression'):
        msg = 'a' * 50000
        t.websocket_ok('/promises/compression', {'Sec-WebSocket-Extensions': 'permessage-deflate'})
        ok(t.tx.compressed, 'WebSocket has compression')
        payloads = []
        t.tx.on('frame', lambda ws, frame: payloads.append(frame[5]))
        t.send_ok(msg).message_ok().message_is(msg).finish_ok()
        ok(len(payloads[0]) < 1000, 'message has been compressed')

        t.websocket_ok('/promises/compression')
        ok(not t.tx.compressed, 'WebSocket has no compression')
        t.send_ok(msg).message_ok().message_is(msg).finish_ok()

    with subtest('Compression and JSON mode'):
        data = {'test': '♥' * 50000}
        got = {}
        payloads, results = [], []

        def compression_json(tx):
            got['tx'] = tx
            tx.on('frame', lambda ws, frame: payloads.append(frame[5]))

            def first(msg):
                results.append(from_json(msg))
                return tx.send_p({'json': [1, 2, 3]})

            def second(msg):
                results.append(from_json(msg))
                tx.finish()

            return (
                tx.send_p({'json': data})
                .then(lambda *args: tx.receive_p())
                .then(first)
                .then(lambda *args: tx.receive_p())
                .then(second)
            )

        t.ua.websocket_p('/promises/compression/json', {'Sec-WebSocket-Extensions': 'permessage-deflate'}).then(
            compression_json
        ).wait()
        ok(got['tx'].compressed, 'WebSocket has compression')
        ok(len(payloads[0]) < 1000, 'message has been compressed')
        is_deeply_ok(results, [[data], [[1, 2, 3]]], 'right results')

    with subtest('Protocols'):
        t.websocket_ok('/promises/protocols', ['bar', 'foo']).message_ok().message_is('foo')
        is_ok(t.tx.protocol, 'foo', 'right protocol')
        t.finish_ok()
        t.websocket_ok('/promises/protocols', ['baz']).message_ok().message_is('none').finish_ok()

    with subtest('No WebSocket handshake'):
        c = t.app.build_controller()
        throws_ok(lambda: c.accept(), re.compile(r'No WebSocket handshake to accept'), 'right error')

    with subtest('Connection already closed'):
        t.websocket_ok('/promises/closed').finished_ok(1005)
        wait_until(lambda: send_error)
        like_ok(str(send_error[0]), r'^Connection closed', 'right error')

with subtest('Exceptions'), t.app.log.capture('error') as logs:
    with subtest('Right after the connection has been established'):
        t.websocket_ok('/exception/early').message_ok().message_is('hello').finished_ok(1011)
        like_ok(str(logs), r'Early exception', 'right message')

    with subtest('Established connection'):
        t.websocket_ok('/exception/late').send_ok('hello').finished_ok(1011)
        like_ok(str(logs), r'Late exception', 'right message')

    with subtest('Connection not yet established'):
        # Not in Mojolicious: a server of HTTP/2 sends the response of the handshake at once, so the WebSocket is established
        if HTTP2:
            t.websocket_ok('/exception/sync').message_ok().message_is('hello').finished_ok(1011)
        else:
            tx = t.ua.build_websocket_tx('/exception/sync')
            t.ua.start_p(tx).catch(lambda err: None).wait()
            ok(not tx.is_websocket, 'no WebSocket')
            is_ok(tx.res.code, 500, 'right status')
        like_ok(str(logs), r'Sync exception', 'right message')

with subtest('Nested WebSocket'):
    t.websocket_ok('/nested').send_ok('hello').message_ok().message_is('nested echo: hello').finished_ok(1000)

with subtest('Test custom message'):
    t.message = ['binary', b'foobarbaz']
    t.message_like(r'bar').message_is({'binary': b'foobarbaz'})

with subtest('Nested WebSocket with cookie'):
    t.websocket_ok('/nested').send_ok('hello').message_ok().message_is('nested echo: helloagain').finished_ok(1000)

with subtest('Nested plain request'):
    t.get_ok('/nested').status_is(200).content_is('plain nested!')

with subtest('Another nested plain request'):
    t.post_ok('/nested').status_is(200).content_is('plain nested too!')

done_testing()
