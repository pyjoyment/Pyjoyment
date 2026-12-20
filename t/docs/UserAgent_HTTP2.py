import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Transaction.HTTP
import Pyjo.UserAgent
import Pyjo.UserAgent.HTTP2

from Pyjo.Test import *
from Pyjoyment.Lite import app, get, websocket


app.log.level = 'fatal'


@get('/')
def index(c):
    c.render(text=f'HTTP/{c.req.version}')


@websocket('/echo')
def echo(c):
    c.on('message', lambda c, msg: c.send(f'{msg} HTTP/{c.req.version}').finish())


# The user agent of the examples, with its server of the application on h2c://, as the examples have no server
ua = Pyjo.UserAgent.new()
ua.server.app = app
url = ua.server.url('h2c')

with subtest('Synopsis'):
    ua.alpn = ['h2', 'http/1.1']
    tx = ua.get(url)
    is_ok(tx.result.version, '2', 'HTTP/2 without TLS, with prior knowledge')
    is_ok(tx.result.body, b'HTTP/2', 'body')

    # A WebSocket over HTTP/2
    message, messages = Pyjo.Promise.new(), []

    def opened(ua, tx):
        tx.on('message', lambda tx, msg: message.resolve(msg))
        tx.send('Hi!')

    ua.websocket('/echo', opened)
    message.then(messages.append).wait()
    is_deeply_ok(messages, ['Hi! HTTP/2'], 'WebSocket over HTTP/2')

h2 = next(c['h2'] for c in ua._connections.values() if c.get('h2') is not None)

with subtest('id'):
    id = h2.id
    ok(ua.ioloop.stream(id) is not None, 'connection')

with subtest('max_streams'):
    max = h2.max_streams
    is_ok(max, 100, 'SETTINGS_MAX_CONCURRENT_STREAMS of the server')

with subtest('enable_connect_protocol'):
    boolean = h2.enable_connect_protocol
    is_ok(boolean, True, 'SETTINGS_ENABLE_CONNECT_PROTOCOL of the server')

with subtest('is_available'):
    boolean = h2.is_available
    is_ok(boolean, True, 'available')

with subtest('is_idle'):
    boolean = h2.is_idle
    is_ok(boolean, True, 'idle')

with subtest('cancel'):
    boolean = h2.cancel('Request timeout', tx=Pyjo.Transaction.HTTP.new())
    is_ok(boolean, False, 'not a request of the connection')

with subtest('start'):
    tx = ua.build_tx('GET', url)
    finished = []
    h2.start(tx, lambda ua, tx: finished.append(tx))
    ok(h2.is_idle is False, 'request')
    while not finished:
        ua.ioloop.one_tick()
    is_ok(finished[0].res.body, b'HTTP/2', 'response')

with subtest('read'):
    errors = []
    tx = ua.build_tx('GET', url)
    h2.start(tx, lambda ua, tx: errors.append(tx.error))
    h2.read(b'')
    ok(not errors, 'nothing whole to read')

with subtest('closed'):
    h2.closed('Inactivity timeout')
    is_deeply_ok(errors, [{'message': 'Inactivity timeout'}], 'requests ended with the error')
    is_ok(h2.is_available, False, 'not available')

ua.close()

done_testing()
