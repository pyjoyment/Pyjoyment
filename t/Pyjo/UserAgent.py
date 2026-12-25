import os


os.environ['PYJO_NO_NNR'] = os.environ['PYJO_NO_SOCKS'] = os.environ['PYJO_NO_TLS'] = '1'
# Left out from Mojolicious: MOJO_REACTOR, as the tests run on the reactor that Pyjo.Reactor.detect gives

import Pyjo.Cookie.Response
import Pyjo.Exception
import Pyjo.IOLoop
import Pyjo.IOLoop.Client
import Pyjo.IOLoop.Server
import Pyjo.IOLoop.TLS
import Pyjo.Message.Request
import Pyjo.Promise
import Pyjo.Server.Daemon
import Pyjo.Transaction.HTTP
import Pyjo.UserAgent
import Pyjo.UserAgent.Server
import Pyjoyment.Lite

from Pyjo.Test import *
from Pyjo.Util import gzip
from Pyjoyment.Lite import any, app, get, post

import gc
import re
import threading
import time

from unittest.mock import patch


# Silence
app.log.level = 'trace'
app.log.unsubscribe('message')

get('/', {'text': 'works!'})

get('/huge', {'text': 'x' * 262144})

timeout = None


@get('/timeout')
def timeout_action(c):
    c.inactivity_timeout(float(c.param('timeout')))

    def finish(c):
        global timeout
        timeout = 1

    c.on('finish', finish)


@get('/no_length')
def no_length(c):
    c.finish(b'works too!')
    c.rendered(200)


get('/no_content', {'text': 'fail!', 'status': 204})


@get('/echo')
def echo_get(c):
    compressed = gzip(c.req.body)
    c.res.headers.content_encoding = c.req.headers.accept_encoding
    c.render(data=compressed)


@post('/echo')
def echo_post(c):
    c.render(data=c.req.body)


any('/method', {'inline': '<%= c.req.method =%>'})


@get('/one')
def one(c):
    c.res.version = '1.0'
    if connection := c.param('connection'):
        c.res.headers.connection = connection

    c.render(text='One!')


@get('/redirect_close')
def redirect_close(c):
    c.res.headers.connection = 'close'
    c.res.headers.location = str(c.url_for('/').to_abs())
    c.rendered(302)
    c.res.fix_headers().headers.remove('Content-Length')


# Max redirects
with patch.dict(os.environ, {'PYJO_MAX_REDIRECTS': '25'}):
    is_ok(Pyjo.UserAgent.new().max_redirects, 25, 'right value')
    os.environ['PYJO_MAX_REDIRECTS'] = '0'
    is_ok(Pyjo.UserAgent.new().max_redirects, 0, 'right value')

# Timeouts
with patch.dict(os.environ):
    for name in ('PYJO_CONNECT_TIMEOUT', 'PYJO_INACTIVITY_TIMEOUT', 'PYJO_REQUEST_TIMEOUT'):
        os.environ.pop(name, None)
    is_ok(Pyjo.UserAgent.new().connect_timeout, 10, 'right value')
    os.environ['PYJO_CONNECT_TIMEOUT'] = '25'
    is_ok(Pyjo.UserAgent.new().connect_timeout, 25, 'right value')
    is_ok(Pyjo.UserAgent.new().inactivity_timeout, 40, 'right value')
    os.environ['PYJO_INACTIVITY_TIMEOUT'] = '25'
    is_ok(Pyjo.UserAgent.new().inactivity_timeout, 25, 'right value')
    os.environ['PYJO_INACTIVITY_TIMEOUT'] = '0'
    is_ok(Pyjo.UserAgent.new().inactivity_timeout, 0, 'right value')
    is_ok(Pyjo.UserAgent.new().request_timeout, 0, 'right value')
    os.environ['PYJO_REQUEST_TIMEOUT'] = '25'
    is_ok(Pyjo.UserAgent.new().request_timeout, 25, 'right value')
    os.environ['PYJO_REQUEST_TIMEOUT'] = '0'
    is_ok(Pyjo.UserAgent.new().request_timeout, 0, 'right value')

# Default application
is_ok(Pyjo.UserAgent.Server.app(), app, 'applications are equal')
is_ok(Pyjo.UserAgent.new().server.app, app, 'applications are equal')
Pyjo.UserAgent.Server.app(app)
is_ok(Pyjo.UserAgent.Server.app(), app, 'applications are equal')
dummy = Pyjoyment.Lite.new()
ua = Pyjo.UserAgent.new()
ua.server.app = dummy
isnt_ok(ua.server.app, app, 'applications are not equal')
is_ok(Pyjo.UserAgent.Server.app(), app, 'applications are still equal')
Pyjo.UserAgent.Server.app(dummy)
isnt_ok(Pyjo.UserAgent.Server.app(), app, 'applications are not equal')
is_ok(Pyjo.UserAgent.Server.app(), dummy, 'application are equal')
Pyjo.UserAgent.Server.app(app)
is_ok(Pyjo.UserAgent.Server.app(), app, 'applications are equal again')

# Clean up non-blocking requests
ua = Pyjo.UserAgent.new()
results = {}
ua.get('/', lambda ua, tx: results.update(get=tx.error))
ua.post('/', lambda ua, tx: results.update(post=tx.error))
del ua
# Not in Mojolicious: PyPy frees the user agent when its garbage collector runs
gc.collect()
is_ok(results['get']['message'], 'Premature connection close', 'right error')
is_ok(results['post']['message'], 'Premature connection close', 'right error')

# The poll reactor stops when there are no events being watched anymore
start = time.time()
Pyjo.IOLoop.start()
ok(time.time() < (start + 10), 'stopped automatically')

# Blocking and non-blocking
ua = Pyjo.UserAgent.new()
result = {}


def cb(ua, tx):
    result.update(success=not tx.error, code=tx.res.code, body=tx.res.body)
    Pyjo.IOLoop.stop()


ua.get('/', cb)
is_ok(ua.get('/').res.code, 200, 'right status')
Pyjo.IOLoop.start()
ok(result['success'], 'successful')
is_ok(result['code'], 200, 'right status')
is_ok(result['body'], b'works!', 'right content')

# Promises
results = []
p1 = ua.get_p('/')
p2 = ua.get_p('/')
Pyjo.Promise.all(p1, p2).then(lambda first, second: results.extend([first, second])).wait()
ok(not results[0][0].error, 'no error')
is_ok(results[0][0].res.code, 200, 'right status')
is_ok(results[0][0].res.body, b'works!', 'right content')
ok(not results[1][0].error, 'no error')
is_ok(results[1][0].res.code, 200, 'right status')
is_ok(results[1][0].res.body, b'works!', 'right content')

# Promises (shortcut methods)
result = None


def body(tx):
    global result
    result = tx.res.body


ua.delete_p('/method').then(body).wait()
is_ok(result, b'DELETE', 'right result')
ua.get_p('/method').then(body).wait()
is_ok(result, b'GET', 'right result')
ua.head_p('/method').then(body).wait()
is_ok(result, b'', 'no result')
ua.options_p('/method').then(body).wait()
is_ok(result, b'OPTIONS', 'right result')
ua.patch_p('/method').then(body).wait()
is_ok(result, b'PATCH', 'right result')
ua.post_p('/method').then(body).wait()
is_ok(result, b'POST', 'right result')
ua.put_p('/method').then(body).wait()
is_ok(result, b'PUT', 'right result')
ua.query_p('/method').then(body).wait()
is_ok(result, b'QUERY', 'right result')
ua.start_p(ua.build_tx('TEST', '/method')).then(body).wait()
is_ok(result, b'TEST', 'right result')

# No timeout
ua = Pyjo.UserAgent.new(inactivity_timeout=0)
tx = ua.get('/')
ok(tx.keep_alive, 'keep connection alive')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.body, b'works!', 'right content')
tx = ua.get('/')
ok(tx.kept_alive, 'kept connection alive')
ok(tx.keep_alive, 'keep connection alive')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.body, b'works!', 'right content')

# SOCKS proxy request without SOCKS support
ua = Pyjo.UserAgent.new()
tx = ua.build_tx('GET', '/')
proxy = ua.server.url()
proxy.scheme = 'socks'
tx.req.proxy = proxy
tx = ua.start(tx)
# Unlike Mojolicious: the message of Pyjo.IOLoop.Client, where Mojo names IO::Socket::Socks
like_ok(tx.error['message'], r'SOCKS support is disabled', 'right error')
ok(not Pyjo.IOLoop.Client.object.can_socks(), 'no SOCKS5 support')

# HTTPS request without TLS support
ua = Pyjo.UserAgent.new()
url = ua.server.url()
url.scheme = 'https'
tx = ua.get(url)
# Unlike Mojolicious: the message of Pyjo.IOLoop.TLS, where Mojo names IO::Socket::SSL
like_ok(tx.error['message'], r'TLS support is disabled', 'right error')
ok(not Pyjo.IOLoop.TLS.object.can_tls(), 'no TLS support')

# Promises (rejected)
error = None


def catch(err):
    global error
    error = err


url = ua.server.url()
url.scheme = 'https'
ua.get_p(url).catch(catch).wait()
like_ok(str(error), r'TLS support is disabled', 'right error')

# No non-blocking name resolution
ok(not Pyjo.IOLoop.Client.object.can_nnr(), 'no non-blocking name resolution support')

# Blocking
tx = ua.get('/')
ok(not tx.error, 'no error')
ok(not tx.kept_alive, 'kept connection not alive')
is_ok(tx.res.version, '1.1', 'right version')
is_ok(tx.res.code, 200, 'right status')
ok(not tx.res.headers.connection, 'no "Connection" value')
is_ok(tx.res.max_message_size, 2147483648, 'right value')
is_ok(tx.res.body, b'works!', 'right content')

# Again
tx = ua.get('/')
ok(not tx.error, 'no error')
ok(tx.kept_alive, 'kept connection alive')
is_ok(tx.res.version, '1.1', 'right version')
is_ok(tx.res.code, 200, 'right status')
ok(not tx.res.headers.connection, 'no "Connection" value')
is_ok(tx.res.body, b'works!', 'right content')
ua.max_response_size = 0
tx = ua.get('/')
ok(not tx.error, 'no error')
is_ok(tx.res.version, '1.1', 'right version')
is_ok(tx.res.code, 200, 'right status')
ok(not tx.res.headers.connection, 'no "Connection" value')
is_ok(tx.res.max_message_size, 0, 'right value')
is_ok(tx.res.body, b'works!', 'right content')

# Unsupported protocol
ua.request_timeout = 3600
tx = ua.get('htttp://example.com')
is_ok(tx.error['message'], 'Unsupported protocol: htttp', 'right error')
throws_ok(lambda: tx.result, re.compile(r'Unsupported protocol: htttp'), 'right error')

# Shortcuts for common request methods
is_ok(ua.delete('/method').res.body, b'DELETE', 'right content')
is_ok(ua.get('/method').res.body, b'GET', 'right content')
is_ok(ua.head('/method').res.body, b'', 'no content')
is_ok(ua.options('/method').res.body, b'OPTIONS', 'right method')
is_ok(ua.patch('/method').res.body, b'PATCH', 'right method')
is_ok(ua.post('/method').res.body, b'POST', 'right method')
is_ok(ua.put('/method').res.body, b'PUT', 'right method')
is_ok(ua.query('/method').res.body, b'QUERY', 'right method')

# No keep-alive
tx = ua.get('/one?connection=test')
ok(not tx.error, 'no error')
ok(not tx.keep_alive, 'connection will not be kept alive')
is_ok(tx.res.version, '1.0', 'right version')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.headers.connection, 'test', 'right "Connection" value')
is_ok(tx.res.body, b'One!', 'right content')
tx = ua.get('/one?connection=test')
ok(not tx.error, 'no error')
ok(not tx.kept_alive, 'kept connection not alive')
ok(not tx.keep_alive, 'connection will not be kept alive')
is_ok(tx.res.version, '1.0', 'right version')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.headers.connection, 'test', 'right "Connection" value')
is_ok(tx.res.body, b'One!', 'right content')
tx = ua.get('/one')
ok(not tx.error, 'no error')
ok(not tx.kept_alive, 'kept connection not alive')
ok(not tx.keep_alive, 'connection will not be kept alive')
is_ok(tx.res.version, '1.0', 'right version')
is_ok(tx.res.code, 200, 'right status')
ok(not tx.res.headers.connection, 'no "Connection" value')
is_ok(tx.res.body, b'One!', 'right content')

# Error in callback
Pyjo.IOLoop.singleton.reactor.unsubscribe('error')
err = ''


@Pyjo.IOLoop.singleton.reactor.once('error')
def reactor_error(reactor, e):
    global err
    err += str(e)
    Pyjo.IOLoop.stop()


def die(ua, tx):
    raise Pyjo.Exception.new('error event works')


app.ua.get('/', die)
Pyjo.IOLoop.start()
like_ok(err, r'error event works', 'right error')

# Events
finished = {'req': 0, 'tx': 0, 'res': 0}


def count(name):
    def cb(*args):
        finished[name] += 1

    return cb


tx = ua.build_tx('GET', '/does_not_exist')
ok(not tx.is_finished, 'transaction is not finished')


@ua.once('prepare')
def prepare(ua, tx):
    tx.req.url.path = '/'


@ua.once('start')
def start_events(ua, tx):
    tx.req.on('finish', count('req'))
    tx.on('finish', count('tx'))
    tx.res.on('finish', count('res'))


tx = ua.start(tx)
ok(not tx.error, 'no error')
is_ok(finished['req'], 1, 'finish event has been emitted once')
is_ok(finished['tx'], 1, 'finish event has been emitted once')
is_ok(finished['res'], 1, 'finish event has been emitted once')
ok(tx.req.is_finished, 'request is finished')
ok(tx.is_finished, 'transaction is finished')
ok(tx.res.is_finished, 'response is finished')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.body, b'works!', 'right content')

# Missing Content-Length header
finished = {'req': 0, 'tx': 0, 'res': 0}
tx = ua.build_tx('GET', '/no_length')
ok(not tx.is_finished, 'transaction is not finished')
ua.once('start', start_events)
tx = ua.start(tx)
ok(not tx.error, 'no error')
is_ok(finished['req'], 1, 'finish event has been emitted once')
is_ok(finished['tx'], 1, 'finish event has been emitted once')
is_ok(finished['res'], 1, 'finish event has been emitted once')
ok(tx.req.is_finished, 'request is finished')
ok(tx.is_finished, 'transaction is finished')
ok(tx.res.is_finished, 'response is finished')
ok(not tx.error, 'no error')
ok(tx.kept_alive, 'kept connection alive')
ok(not tx.keep_alive, 'keep connection not alive')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.body, b'works too!', 'right content')

# 204 No Content
tx = ua.get('/no_content')
ok(not tx.error, 'no error')
ok(not tx.kept_alive, 'kept connection not alive')
ok(tx.keep_alive, 'keep connection alive')
is_ok(tx.res.code, 204, 'right status')
ok(tx.is_empty, 'transaction is empty')
is_ok(tx.res.body, b'', 'no content')

# Connection was kept alive
tx = ua.head('/huge')
ok(not tx.error, 'no error')
ok(tx.kept_alive, 'kept connection alive')
is_ok(tx.res.code, 200, 'right status')
ok(tx.res.headers.content_length, 'has "Content-Length" value')
ok(tx.is_empty, 'transaction is empty')
is_ok(tx.res.body, b'', 'no content')
tx = ua.get('/huge')
ok(not tx.error, 'no error')
ok(tx.kept_alive, 'kept connection alive')
is_ok(tx.res.code, 200, 'right status')
ok(tx.res.headers.content_length, 'has "Content-Length" value')
ok(not tx.is_empty, 'transaction is not empty')
is_ok(tx.res.body, b'x' * 262144, 'right content')

# Non-blocking form
result = {}
ua.post('/echo', cb, form={'hello': 'world'})
Pyjo.IOLoop.start()
ok(result['success'], 'successful')
is_ok(result['code'], 200, 'right status')
is_ok(result['body'], b'hello=world', 'right content')

# Non-blocking JSON
result = {}
ua.post('/echo', cb, json={'hello': 'world'})
Pyjo.IOLoop.start()
ok(result['success'], 'successful')
is_ok(result['code'], 200, 'right status')
is_ok(result['body'], b'{"hello":"world"}', 'right content')

# Built-in web server times out
ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
with app.log.capture('trace') as logs:
    tx = ua.get('/timeout?timeout=0.25')
is_ok(tx.error['message'], 'Premature connection close', 'right error')
is_ok(timeout, 1, 'finish event has been emitted')
like_ok(str(logs), r'Inactivity timeout', 'right log message')
throws_ok(lambda: tx.result, re.compile(r'Premature connection close'), 'right error')


# Client times out
@ua.once('start')
def client_timeout(ua, tx):
    @tx.on('connection')
    def connection(tx, connection):
        Pyjo.IOLoop.stream(connection).timeout = 0.25


tx = ua.get('/timeout?timeout=5')
is_ok(tx.error['message'], 'Inactivity timeout', 'right error')
throws_ok(lambda: tx.result, re.compile(r'Inactivity timeout'), 'right error')

# Keep alive connection times out
id = None


def keep_alive(ua, tx):
    global id
    Pyjo.IOLoop.timer(0.5, lambda loop: Pyjo.IOLoop.stop())
    id = tx.connection
    Pyjo.IOLoop.stream(id).timeout = 0.25


ua.get('/', keep_alive)
Pyjo.IOLoop.start()
ok(not Pyjo.IOLoop.stream(id), 'connection timed out')

# Request timeout with keep-alive
ua.request_timeout = 3600
ok(not ua.get('/').error, 'priming the keep-alive connection')
ua.request_timeout = 0.01
tx = ua.get('/timeout?timeout=5')
is_ok(tx.error['message'], 'Request timeout', 'right error message')
is_ok(tx.error.get('code'), None, 'no status')
ua.request_timeout = 0


# Response exceeding message size limit
@ua.once('start')
def message_size(ua, tx):
    tx.res.max_message_size = 12


tx = ua.get('/echo', 'Hello World!')
is_ok(tx.error['message'], 'Maximum message size exceeded', 'right error')
is_ok(tx.error.get('code'), None, 'no status')
ok(tx.res.is_limit_exceeded, 'limit is exceeded')

# 404 response
tx = ua.get('/does_not_exist')
ok(tx.result, 'has a result')
is_ok(tx.result.code, 404, 'right status')
ok(not tx.kept_alive, 'kept connection not alive')
ok(tx.keep_alive, 'keep connection alive')
is_ok(tx.error['message'], 'Not Found', 'right error')
is_ok(tx.error['code'], 404, 'right status')
tx = ua.get('/does_not_exist')
ok(tx.kept_alive, 'kept connection alive')
ok(tx.keep_alive, 'keep connection alive')
is_ok(tx.error['message'], 'Not Found', 'right error')
is_ok(tx.error['code'], 404, 'right status')

# Redirect with connection close
ua.max_redirects = 3
tx = ua.get('/redirect_close')
ok(not tx.error, 'no error')
ok(not tx.kept_alive, 'kept connection not alive')
is_ok(tx.res.version, '1.1', 'right version')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.body, b'works!', 'right content')
ua.max_redirects = 0

# Compressed response
tx = ua.build_tx('GET', '/echo', 'Hello GZip!')
tx = ua.start(ua.build_tx('GET', '/echo', 'Hello GZip!'))
ok(not tx.error, 'no error')
ok(tx.result, 'has a result')
is_ok(tx.result.code, 200, 'right status')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.headers.content_encoding, None, 'no "Content-Encoding" value')
is_ok(tx.res.body, b'Hello GZip!', 'right content')
tx = ua.build_tx('GET', '/echo', 'Hello GZip!')
tx.res.content.auto_decompress = False
tx = ua.start(tx)
ok(not tx.error, 'no error')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.headers.content_encoding, 'gzip', 'right "Content-Encoding" value')
isnt_ok(tx.res.body, b'Hello GZip!', 'different content')

# Keep-alive timeout in between requests
daemon = Pyjo.Server.Daemon.new(
    app=app, ioloop=ua.ioloop, keep_alive_timeout=0.5, listen=['http://127.0.0.1'], silent=True
)
port = daemon.start().ports()[0]
tx = ua.get(f'http://127.0.0.1:{port}')
ok(tx.keep_alive, 'keep connection alive')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.body, b'works!', 'right content')
promise = Pyjo.Promise.new()
promise.ioloop = ua.ioloop
promise.timer(1).wait()
tx = ua.get(f'http://127.0.0.1:{port}')
ok(not tx.kept_alive, 'kept connection not alive')
ok(tx.keep_alive, 'keep connection alive')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.body, b'works!', 'right content')

with subtest('Fork-safety'):
    tx = ua.get('/')
    ok(tx.keep_alive, 'keep connection alive')
    is_ok(tx.res.body, b'works!', 'right content')
    last = tx.connection
    port = ua.server.url().port
    tx = ua.get('/')
    is_ok(tx.res.body, b'works!', 'right content')
    is_ok(tx.connection, last, 'same connection')
    is_ok(ua.server.url().port, port, 'same port')
    with patch('os.getpid', return_value=-23):
        tx = ua.get('/')
        ok(not tx.kept_alive, 'kept connection not alive')
        ok(tx.keep_alive, 'keep connection alive')
        is_ok(tx.res.body, b'works!', 'right content')
        isnt_ok(tx.connection, last, 'new connection')
        isnt_ok(ua.server.url().port, port, 'new port')
        port2 = ua.server.url().port
        last2 = tx.connection
        with patch('os.getpid', return_value=-24):
            tx = ua.get('/')
            ok(not tx.kept_alive, 'kept connection not alive')
            ok(tx.keep_alive, 'keep connection alive')
            is_ok(tx.res.body, b'works!', 'right content')
            isnt_ok(tx.connection, last, 'new connection')
            isnt_ok(tx.connection, last2, 'new connection')
            isnt_ok(ua.server.url().port, port, 'new port')
            isnt_ok(ua.server.url().port, port2, 'new port')

# Introspect
req = res = b''
num = []


def introspect(ua, tx):
    @tx.on('connection')
    def connection(tx, connection):
        stream = Pyjo.IOLoop.stream(connection)
        num.extend([stream.bytes_read, stream.bytes_written])

        def on_read(stream, chunk):
            global res
            res += chunk

        def on_write(stream, chunk):
            global req
            req += chunk

        read = stream.on('read', on_read)
        write = stream.on('write', on_write)

        @tx.on('finish')
        def finish(tx):
            num.extend([stream.bytes_read, stream.bytes_written])
            stream.unsubscribe('read', read)
            stream.unsubscribe('write', write)


start_cb = ua.on('start', introspect)
tx = ua.get('/', 'whatever')
ok(not tx.error, 'no error')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.body, b'works!', 'right content')
is_ok(len(Pyjo.IOLoop.stream(tx.connection).subscribers('write')), 0, 'unsubscribed successfully')
is_ok(len(Pyjo.IOLoop.stream(tx.connection).subscribers('read')), 1, 'unsubscribed successfully')
like_ok(req, rb'(?s)^GET / .*whatever$', 'right request')
like_ok(res, rb'(?s)^HTTP/.*200 OK.*works!$', 'right response')
is_deeply_ok(num, [0, 0, len(res), len(req)], 'right structure')
ua.unsubscribe('start', start_cb)
ok(not ua.has_subscribers('start'), 'unsubscribed successfully')

# Stream with drain callback and compressed response
tx = ua.build_tx('GET', '/echo')
i = 0
stream = 0


def drain(content, *args):
    global i, stream
    if i >= 10:

        def last(loop):
            global stream
            content.write_chunk(b'')
            tx.resume()
            stream += len(Pyjo.IOLoop.stream(tx.connection).subscribers('drain'))

        return ua.ioloop.timer(0.25, last)
    content.write_chunk(str(i).encode(), drain)
    i += 1
    tx.resume()
    if not (id := tx.connection):
        return
    stream += len(Pyjo.IOLoop.stream(id).subscribers('drain'))


drain(tx.req.content)
ua.start(tx)
ok(not tx.error, 'no error')
ok(tx.kept_alive, 'kept connection alive')
ok(tx.keep_alive, 'keep connection alive')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.body, b'0123456789', 'right content')
is_ok(stream, 1, 'no leaking subscribers')

# Upload progress
ua = Pyjo.UserAgent.new()
progress = {}


@ua.on('start')
def upload_progress(ua, tx):
    tx.req.on('progress', lambda req, state, offset: progress.update({state: 1}))
    tx.req.on('finish', lambda req: progress.update(finish=1))


tx = ua.post('/echo', 'Hello Mojo!')
ok(not tx.error, 'no error')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.body, b'Hello Mojo!', 'right content')
is_deeply_ok(progress, {'start_line': 1, 'headers': 1, 'body': 1, 'finish': 1}, 'right structure')

# Mixed blocking and non-blocking requests, with custom URL
ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
tx = ua.get(ua.server.url())
ok(not tx.error, 'no error')
ok(not tx.kept_alive, 'kept connection not alive')
ok(tx.keep_alive, 'keep connection alive')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.body, b'works!', 'right content')
kept_alive = []


def first(ua, tx):
    kept_alive.append(tx.kept_alive)

    def second(ua, tx):
        kept_alive.append(tx.kept_alive)

        def third(ua, tx):
            kept_alive.append(tx.kept_alive)
            Pyjo.IOLoop.stop()

        ua.get(ua.server.nb_url(), third)

    ua.get('/', second)


ua.get(ua.server.nb_url(), first)
Pyjo.IOLoop.start()
is_deeply_ok(kept_alive, [None, True, True], 'connections kept alive')
tx = ua.get(ua.server.url())
ok(not tx.error, 'no error')
ok(tx.kept_alive, 'kept connection alive')
ok(tx.keep_alive, 'keep connection alive')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.body, b'works!', 'right content')

# Simple nested non-blocking requests with timers
kept_alive = []


def nested(ua, tx):
    kept_alive.append(tx.kept_alive)

    def again(loop):
        def done(ua, tx):
            kept_alive.append(tx.kept_alive)
            Pyjo.IOLoop.next_tick(lambda loop: Pyjo.IOLoop.stop())

        ua.get('/', done)

    Pyjo.IOLoop.next_tick(again)


ua.get('/', nested)
Pyjo.IOLoop.start()
is_deeply_ok(kept_alive, [True, True], 'connections kept alive')

# Unexpected 1xx responses
req = Pyjo.Message.Request.new()


@Pyjo.IOLoop.server(address='127.0.0.1')
def id(loop, stream, id):
    @stream.on('read')
    def read(stream, chunk):
        if req.parse(chunk).is_finished:
            stream.write(
                b'HTTP/1.1 100 Continue\x0d\x0a'
                b'X-Foo: Bar\x0d\x0a\x0d\x0a'
                b'HTTP/1.1 101 Switching Protocols\x0d\x0a\x0d\x0a'
                b'HTTP/1.1 200 OK\x0d\x0a'
                b'Content-Length: 3\x0d\x0a\x0d\x0a' + b'Hi!'
            )


port = Pyjo.IOLoop.acceptor(id).port
tx = ua.build_tx('GET', f'http://127.0.0.1:{port}/')
unexpected = []
tx.on('unexpected', lambda tx, res: unexpected.append(res))
tx = ua.start(tx)
is_ok(unexpected[0].code, 100, 'right status')
is_ok(unexpected[0].headers.header('X-Foo'), 'Bar', 'right "X-Foo" value')
is_ok(unexpected[1].code, 101, 'right status')
ok(not tx.error, 'no error')
is_ok(tx.res.code, 200, 'right status')
is_ok(tx.res.body, b'Hi!', 'right content')

with subtest('Premature connection close after start-line'):
    response, close = [None], [True]

    @Pyjo.IOLoop.server(address='127.0.0.1')
    def premature(loop, stream, id):
        req = Pyjo.Message.Request.new()

        @stream.on('read')
        def read(stream, chunk):
            if req.parse(chunk).is_finished:
                stream.write(response[0], lambda stream: stream.close_gracefully() if close[0] else None)

    port = Pyjo.IOLoop.acceptor(premature).port

    with subtest('Content-Length not reached'):
        response[0] = b'HTTP/1.1 200 OK\x0d\x0aContent-Length: 10\x0d\x0a\x0d\x0aHi!'
        tx = ua.build_tx('GET', f'http://127.0.0.1:{port}/')
        tx_error, res_error = [], []
        tx.on('finish', lambda tx: tx_error.append(tx.error))
        tx.res.on('finish', lambda res: res_error.append(res.error))
        tx = ua.start(tx)
        is_ok(tx.error['message'], 'Premature connection close', 'right error')
        is_ok(tx_error[0]['message'], 'Premature connection close', 'error is visible in transaction finish event')
        is_ok(res_error[0]['message'], 'Premature connection close', 'error is visible in response finish event')
        is_ok(tx.res.code, 200, 'right status')
        is_ok(tx.res.body, b'Hi!', 'right content')

    with subtest('Chunked without last chunk'):
        response[0] = b'HTTP/1.1 200 OK\x0d\x0aTransfer-Encoding: chunked\x0d\x0a\x0d\x0a3\x0d\x0aHi!\x0d\x0a'
        tx = ua.get(f'http://127.0.0.1:{port}/')
        is_ok(tx.error['message'], 'Premature connection close', 'right error')
        is_ok(tx.res.code, 200, 'right status')
        is_ok(tx.res.body, b'Hi!', 'right content')

    with subtest('Incomplete headers'):
        response[0] = b'HTTP/1.1 200 OK\x0d\x0aContent-Le'
        tx = ua.get(f'http://127.0.0.1:{port}/')
        is_ok(tx.error['message'], 'Premature connection close', 'right error')
        is_ok(tx.res.code, 200, 'right status')
        is_ok(tx.res.body, b'', 'no content')

    with subtest('Body delimited by connection close'):
        response[0] = b'HTTP/1.1 200 OK\x0d\x0aConnection: close\x0d\x0a\x0d\x0aHi!'
        tx = ua.get(f'http://127.0.0.1:{port}/')
        ok(not tx.error, 'no error')
        is_ok(tx.res.code, 200, 'right status')
        is_ok(tx.res.body, b'Hi!', 'right content')

    with subtest('User agent destroyed during body delimited by connection close'):
        response[0] = b'HTTP/1.1 200 OK\x0d\x0aConnection: close\x0d\x0a\x0d\x0aHi!'
        close[0] = False
        destroyed = Pyjo.UserAgent.new()
        tx = destroyed.build_tx('GET', f'http://127.0.0.1:{port}/')
        # close() releases the connections, as Perl does in DESTROY of the user agent
        tx.res.content.once('read', lambda content, chunk: Pyjo.IOLoop.next_tick(lambda loop: destroyed.close()))
        error = []

        def destroyed_cb(ua, tx):
            error.append(tx.error)
            Pyjo.IOLoop.stop()

        destroyed.start(tx, destroyed_cb)
        Pyjo.IOLoop.start()
        close[0] = True
        is_ok(error[0]['message'], 'Premature connection close', 'right error')
        is_ok(tx.res.body, b'Hi!', 'right content')

    # Not in Mojolicious: the server of the subtest, which the rest of the test does not need
    Pyjo.IOLoop.remove(premature)

with subtest('Unexpected 1xx responses'):
    response = [b'']

    @Pyjo.IOLoop.server(address='127.0.0.1')
    def informational(loop, stream, id):
        req = [Pyjo.Message.Request.new()]

        @stream.on('read')
        def read(stream, chunk):
            if req[0].parse(chunk).is_finished:
                req[0] = Pyjo.Message.Request.new()
                stream.write(response[0])

    port = Pyjo.IOLoop.acceptor(informational).port
    hints = b'HTTP/1.1 103 Early Hints\x0d\x0aLink: </foo>\x0d\x0a\x0d\x0a'
    final = b'HTTP/1.1 200 OK\x0d\x0aContent-Length: 5\x0d\x0a\x0d\x0aHello'

    with subtest('Subscribers are preserved'):
        response[0] = hints + final
        tx = ua.build_tx('GET', f'http://127.0.0.1:{port}/')
        body, finish, content, unexpected = [], [], [], []
        tx.on('unexpected', lambda tx, res: unexpected.append(res.headers.link))
        tx.res.on('finish', lambda res: finish.append(1))
        tx.res.content.on('body', lambda content: body.append(1))
        tx.res.content.unsubscribe('read').on('read', lambda c, chunk: content.append(chunk))
        tx = ua.start(tx)
        is_ok(tx.error, None, 'no error')
        is_deeply_ok(unexpected, ['</foo>'], 'right "Link" values')
        is_ok(tx.res.code, 200, 'right status')
        is_ok(len(body), 1, 'one body event')
        is_ok(len(finish), 1, 'one finish event')
        is_ok(b''.join(content), b'Hello', 'right content')

    with subtest('Response size limit is preserved'):
        limited = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton, max_response_size=50)
        response[0] = hints + b'HTTP/1.1 200 OK\x0d\x0aContent-Length: 100\x0d\x0a\x0d\x0a' + b'a' * 100
        tx = limited.get(f'http://127.0.0.1:{port}/')
        is_ok(tx.error['message'], 'Maximum message size exceeded', 'right error')

    with subtest('Error in 1xx response'):
        # Unlike Mojolicious: a line longer than the limit of 64 KiB, where the one of Mojolicious is 8 KiB
        response[0] = b'HTTP/1.1 103 Early Hints\x0d\x0aLink: ' + b'a' * 70000 + b'\x0d\x0a\x0d\x0a' + final
        tx = ua.get(f'http://127.0.0.1:{port}/')
        is_ok(tx.error['message'], 'Maximum header size exceeded', 'right error')

    with subtest('Many responses'):
        tx = Pyjo.Transaction.HTTP.new()
        num = []
        tx.on('unexpected', lambda tx, res: num.append(1))
        data = hints * 500 + final
        for i in range(0, len(data), 5000):
            tx.client_read(data[i : i + 5000])
        ok(tx.is_finished, 'transaction is finished')
        is_ok(len(num), 500, 'right number of responses')
        is_ok(tx.res.body, b'Hello', 'right content')

    with subtest('Too many responses'):
        tx = Pyjo.Transaction.HTTP.new()
        num = []
        tx.on('unexpected', lambda tx, res: num.append(1))
        tx.client_read(b'HTTP/1.1 100 Continue\x0d\x0a\x0d\x0a' * 1500)
        ok(tx.is_finished, 'transaction is finished')
        is_ok(len(num), 1000, 'right number of responses')
        is_ok(tx.res.error['message'], 'Maximum number of 1xx responses exceeded', 'right error')

    # Not in Mojolicious: the start-line in parts, and the response to an upgrade that comes after another one
    with subtest('One byte at a time'):
        tx = Pyjo.Transaction.HTTP.new()
        num = []
        tx.on('unexpected', lambda tx, res: num.append(res.code))
        for byte in hints * 2 + final:
            tx.client_read(bytes([byte]))
        ok(tx.is_finished, 'transaction is finished')
        is_deeply_ok(num, [103, 103], 'right responses')
        is_ok(tx.res.code, 200, 'right status')
        is_ok(tx.res.body, b'Hello', 'right content')

    Pyjo.IOLoop.remove(informational)

with subtest('Invalid host'):
    target = [None]
    redirecting = Pyjoyment.new()
    redirecting.log.level = 'fatal'

    @redirecting.routes.get('/')
    def redirect_action(c):
        c.res.headers.location = target[0]
        c.rendered(302)

    ua2 = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton, max_redirects=1, request_timeout=5)
    ua2.server.app = redirecting
    ua2.cookie_jar.add(Pyjo.Cookie.Response.new(domain='example.com', path='/', name='a', value='b'))
    ua2.proxy.http = f'http://127.0.0.1:{Pyjo.IOLoop.Server.object.generate_port()}'
    ua2.proxy.no = ['127.0.0.1']

    hosts = ['127.0.0.1%00.example.com', 'a%0d%0aFoo:%20bar', 'a%20b', '%FF' * 64]
    hosts += ['127.0.0.1:80x.example.com', '[::1].example.com', 'a%2Fb.example.com', 'a%40example.com']
    for host in hosts:
        tx = ua2.get(f'http://{host}/')
        is_ok(tx.error['message'], 'Invalid host', 'right error')
        target[0] = f'http://{host}/'
        tx = ua2.get('/')
        is_ok(tx.error['message'], 'Invalid host', 'right error')
        is_ok(len(tx.redirects()), 1, 'redirected once')

    target[0] = 'http://%FF.xn--%04%28%53%14%63%31%66%73%02%18%14/'
    is_ok(ua2.get('/').error['message'], 'Invalid host', 'right error')
    target[0] = 'http://%FF.xn--aaaaaaaaaaaaaaaaaa-bk/'
    is_ok(len(ua2.get('/').redirects()), 1, 'redirected once')

    for host in ('[::1]', '[fe80::1%25lo]', 'foo_bar.example.com', 'b%C3%BCcher.example.com'):
        isnt_ok(ua2.get(f'http://{host}/').error['message'], 'Invalid host', 'host is valid')

with subtest('Connection reuse'):
    response = [b'']

    @Pyjo.IOLoop.server(address='127.0.0.1')
    def reuse(loop, stream, id):
        requests = []

        @stream.on('read')
        def read(stream, chunk):
            requests.append(1)
            if len(requests) == 1:
                stream.write(response[0])
            elif chunk.startswith(b'GET /second '):
                stream.write(b'HTTP/1.1 200 OK\x0d\x0aContent-Length: 0\x0d\x0a\x0d\x0a')

    port = Pyjo.IOLoop.acceptor(reuse).port

    def reused(*args):
        ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
        ok(not ua.post(f'http://127.0.0.1:{port}/first', *args).error, 'no error')
        return ua.get(f'http://127.0.0.1:{port}/second').kept_alive

    with subtest('Complete request and response'):
        response[0] = b'HTTP/1.1 200 OK\x0d\x0aContent-Length: 3\x0d\x0a\x0d\x0aHi!'
        ok(reused('Hello'), 'connection has been reused')

    with subtest('Response before the request has been sent completely'):
        response[0] = b'HTTP/1.1 200 OK\x0d\x0aContent-Length: 3\x0d\x0a\x0d\x0aHi!'
        ok(not reused('a' * 1000000), 'connection has not been reused')

    with subtest('Ambiguous framing'):
        response[0] = b'HTTP/1.1 200 OK\x0d\x0aContent-Length: 3\x0d\x0aContent-Length: 3\x0d\x0a\x0d\x0a'
        ok(not reused('Hello'), 'connection has not been reused')

    with subtest('Invalid header'):
        response[0] = b'HTTP/1.1 200 OK\x0d\x0aX-Test : 1\x0d\x0aContent-Length: 3\x0d\x0a\x0d\x0aHi!'
        ok(not reused('Hello'), 'connection has not been reused')

    with subtest('Invalid chunk'):
        response[0] = (
            b'HTTP/1.1 200 OK\x0d\x0aTransfer-Encoding: chunked\x0d\x0a\x0d\x0a3 a\x0d\x0aHi!\x0d\x0a0\x0d\x0a\x0d\x0a'
        )
        ok(not reused('Hello'), 'connection has not been reused')

    Pyjo.IOLoop.remove(reuse)

# Connection limit
ua = Pyjo.UserAgent.new(max_connections=2)
result = None
txs = [ua.get_p('/') for _ in range(1, 6)]


def limit(*results):
    global result
    # Unlike Mojolicious: the connections that are active, not the transactions whose connection is, as each start of
    # a request runs a tick of the event loop, where a fast one, as of uvloop, finishes the first request before the
    # last one starts, which takes its connection, so the transactions count it twice
    result = {r[0].connection for r in results if Pyjo.IOLoop.stream(r[0].connection) is not None}


Pyjo.Promise.all(*txs).then(limit).wait()
is_ok(len(result), 2, 'two active connections')

# Not in Mojolicious: a blocking request used as a decorator, whose transaction is not a callback
ua = Pyjo.UserAgent.new()
try:

    @ua.get('/')
    def decorated(ua, tx):
        pass

except TypeError as e:
    err = e
like_ok(str(err), r"^'Pyjo_Transaction_HTTP' object is not callable: a request without a callback is blocking", 'hint')

with subtest('Times of the transactions'):
    # Not in Mojolicious: the moments of the transaction of the server and of the one of the user agent
    servers = []

    def after_build_tx(tx, app):
        servers.append(tx)

    app.hook('after_build_tx', after_build_tx)
    try:
        ua = Pyjo.UserAgent.new()
        tx = ua.build_tx('GET', '/')
        time.sleep(0.01)
        built = tx.times['start']
        tx = ua.start(tx)
        is_ok(tx.res.code, 200, 'right status')
        ok(tx.times['start'] > built, 'started, not built')
        ok(tx.times['start'] <= tx.times['response'] <= tx.times['finish'], 'user agent in order')
        server = servers[-1]
        ok(server.times['start'] <= server.times['response'] <= server.times['finish'], 'server in order')
        ok(tx.times['start'] <= server.times['start'], 'the request before the server')
        ok(server.times['response'] <= tx.times['response'], 'the response before the user agent')
    finally:
        app.plugins.unsubscribe('after_build_tx', after_build_tx)
        ua.close()

with subtest('Singleton'):
    # Not in Mojolicious: the user agent that the thread shares, with which the functions of the module request
    ua = Pyjo.UserAgent.singleton
    ok(ua is Pyjo.UserAgent.object.singleton(), 'same user agent')
    ok(ua is not Pyjo.UserAgent.new(), 'not a new user agent')
    is_ok(ua.max_redirects, 10, 'ten redirects')
    others = []
    thread = threading.Thread(target=lambda: others.append(Pyjo.UserAgent.singleton))
    thread.start()
    thread.join()
    ok(others[0] is not ua, 'another user agent in another thread')

    ua.server.app = app
    is_ok(Pyjo.UserAgent.get('/').result.body, b'works!', 'right content')
    for method in ('delete', 'get', 'head', 'options', 'patch', 'post', 'put', 'query'):
        tx = getattr(Pyjo.UserAgent, method)('/method')
        is_ok(tx.req.method, method.upper(), f'right method of {method}')
        is_ok(tx.res.text, '' if method == 'head' else method.upper(), f'right content of {method}')
    is_ok(Pyjo.UserAgent.post('/echo', json={'a': 'b'}).result.json(), {'a': 'b'}, 'right content')

    results = []
    Pyjo.UserAgent.get('/', lambda ua, tx: [results.append(tx.result.body), Pyjo.IOLoop.stop()])
    Pyjo.IOLoop.start()
    is_ok(results, [b'works!'], 'non-blocking request')
    ua.close()

# Not in Mojolicious: an error of the caller, instead of a request that only its timeout ends
with subtest('Invalid characters in method'):
    ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
    ua.server.app = app
    for scheme in 'http', 'h2c':
        tx = ua.build_tx('GET / HTTP/1.1\x0d\x0aX-Foo: bar\x0d\x0a\x0d\x0aGET', ua.server.url(scheme))
        throws_ok(lambda tx=tx: ua.start(tx), re.compile(r'^Invalid characters in request method'), 'right error')
    is_ok(ua.get('/').res.body, b'works!', 'right content of the next request')
    ua.close()

done_testing()
