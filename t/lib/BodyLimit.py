import Pyjo.App
import Pyjo.IOLoop
import Pyjo.Message.Response
import Pyjo.Promise
import Pyjo.Test.Pyjo
import Pyjoyment

from Pyjo.Test import *

import contextlib
import os
import socket
import time
import unittest.mock


# A request whose body is over a limit, to an adapter of an application of another framework, which has no
# is_limit_exceeded to check: the application is not called, so each response that is not 413 is one that it gave for a
# body that was cut off. The path is the one that the adapter is mounted on, and the rest of it one of the application
def check(adapter, rest=''):
    app = Pyjoyment.new()
    app.log.level = 'fatal'
    app.max_request_size = 2000

    # Too many parameters, which are over a limit once they are read, of a body that is whole
    @app.hook('before_dispatch')
    def read(c):
        if c.req.headers.header('X-Read'):
            c.req.max_params = 2
            c.stash({'read': c.req.params.to_dict()})

    app.plugin('Mount', {'/limit': adapter})
    t = Pyjo.Test.Pyjo.new(app)
    path = f'/limit{rest}'

    t.post_ok(path, b'x' * 1000).status_is(200)

    with adapter.log.capture('warn') as messages:
        t.post_ok(path, b'x' * 5000).status_is(413).content_is('Request Entity Too Large')
        t.header_is('Connection', 'close')
    like_ok(str(messages), r'Maximum message size exceeded, 413 without a call of the application', 'right message')

    # The next request has a connection of its own
    t.post_ok(path, b'x' * 1000).status_is(200)

    # Chunked, without a length
    tx = t.ua.build_tx('POST', path)
    tx.req.content.write_chunk(b'x' * 3000).write_chunk(b'x' * 2000).write_chunk(b'')
    t.request_ok(tx).status_is(413)

    # Multipart, over the size and with too many parts
    t.post_ok(path, form={'file': {'content': 'x' * 5000, 'filename': 'x.txt'}}).status_is(413)
    app.max_request_size = 0
    t.post_ok(path, b'x' * 5000).status_is(200)
    with environment(PYJO_MAX_PARTS='2'):
        form = {name: {'content': 'x', 'filename': 'x.txt'} for name in ('a', 'b', 'c', 'd')}
        with adapter.log.capture('warn') as messages:
            t.post_ok(path, form=form).status_is(413)
        like_ok(str(messages), r'Maximum number of parts exceeded', 'right message')

    # A whole body, although the flag of the request is set
    t.post_ok(path, {'X-Read': '1'}, form={'a': '1', 'b': '2', 'c': '3'}).status_is(200)

    # Without a route
    with environment(PYJO_MAX_MESSAGE_SIZE='2000'):
        t = Pyjo.Test.Pyjo.new(adapter)
        # The variable is the limit of a response too
        t.ua.max_response_size = 0
        t.post_ok(rest or '/', b'x' * 1000).status_is(200)
        t.post_ok(rest or '/', b'x' * 5000).status_is(413).content_is('Request Entity Too Large')


# A route with the value stream_request, which hands the request over once its headers are complete, while its body
# arrives, to an adapter, whose application gets the whole body. The path is as above, and length takes the length of
# the body that the application got from the response, or None when it got none
def check_stream(adapter, length, rest=''):
    app = Pyjoyment.new()
    app.log.level = 'fatal'
    app.max_request_size = 2000
    calls, controllers = [], []

    # The headers are complete, the body is not
    @app.hook('before_dispatch')
    def dispatched(c):
        calls.append(c.req.is_finished)
        controllers.append(c)

    app.plugin('Mount', {'/stream': adapter}).to(stream_request=True)
    late = app.routes.under('/late', {'stream_request': True}, _later)
    late.any('/app').set(partial=True).to(app=adapter)
    timeout = app.routes.under('/timeout', {'stream_request': True, 'request_timeout': 0.2}, lambda c: True)
    timeout.any('/app').set(partial=True).to(app=adapter)

    t = Pyjo.Test.Pyjo.new(app)
    path = f'/stream{rest}'

    t.post_ok(path, b'x' * 1000).status_is(200)
    is_ok(length(t.tx.res), 1000, 'whole body')
    t.post_ok(path, form={'a': 'b' * 100}).status_is(200)
    is_ok(length(t.tx.res), 102, 'whole form')
    t.post_ok(path, form={'file': {'content': 'x' * 500, 'filename': 'x.txt'}}).status_is(200)
    ok(length(t.tx.res) > 500, 'whole multipart body')
    t.get_ok(path).status_is(200)
    ok(not length(t.tx.res), 'no body')
    t.post_ok(f'/late/app{rest}', b'x' * 1000).status_is(200)
    is_ok(length(t.tx.res), 1000, 'whole body after an asynchronous under')

    # In parts, with the headers first
    calls.clear()
    port = t.ua.server.url().port
    response = _request(port, path, 1500, [b'', b'x' * 700, b'y' * 800], calls)
    is_deeply_ok(calls, [False], 'dispatched before the end of the request')
    like_ok(response, rb'^HTTP/1\.1 200 ', 'status')
    is_ok(length(Pyjo.Message.Response.new().parse(response)), 1500, 'whole body in parts')

    # HTTP/2, whose frames have the headers and the body apart
    url = t.ua.server.url('h2c')
    t.post_ok(f'{url}{path[1:]}', b'x' * 1000).status_is(200)
    is_ok(t.tx.res.version, '2', 'HTTP/2')
    is_ok(length(t.tx.res), 1000, 'whole body')
    t.post_ok(f'{url}{path[1:]}', b'x' * 5000).status_is(413).content_is('Request Entity Too Large')
    t.ua.server.url('http')

    # Over the limit, at once, in parts and once an asynchronous under has let the request through
    with adapter.log.capture('warn') as messages:
        t.post_ok(path, b'x' * 5000).status_is(413).content_is('Request Entity Too Large')
        t.post_ok(f'/late/app{rest}', b'x' * 5000).status_is(413)
        response = _request(port, path, 5000, [b'', b'x' * 1500, b'x' * 1000], calls)
        like_ok(response, rb'^HTTP/1\.1 413 ', 'status')
    is_ok(str(messages).count('413 without a call of the application'), 3, 'right messages')

    # The response of the timeout of the request, and a client that goes away, before the end of the body
    with _calls() as started:
        response = _request(port, f'/timeout/app{rest}', 1500, [b'', b'x' * 700], calls)
        like_ok(response, rb'^HTTP/1\.1 504 ', 'status')
        calls.clear()
        _request(port, path, 1500, [b'', b'x' * 700, None], calls)
        is_deeply_ok(calls, [False], 'dispatched')

        # The rest of a request that has its response already
        tx = app.build_tx()
        tx.on('request', app.handler)
        tx.server_read(f'POST {path} HTTP/1.1\x0d\x0aContent-Length: 10\x0d\x0a\x0d\x0aHello'.encode())
        is_deeply_ok(calls, [False, False], 'dispatched')
        controllers[-1].render(text='Early')
        tx.server_read(b'World')
        ok(tx.req.is_finished, 'request finished')
        is_ok(tx.res.text, 'Early', 'response')
        is_deeply_ok(started, [], 'application not called')
    t.post_ok(path, b'x' * 1000).status_is(200)
    is_ok(length(t.tx.res), 1000, 'next request')


# The calls of the applications of the adapters
@contextlib.contextmanager
def _calls():
    calls = []
    start = Pyjo.App._start

    def counted(app, tx, c, cb):
        start(app, tx, c, lambda: calls.append(app) or cb())

    with unittest.mock.patch.object(Pyjo.App, '_start', counted):
        yield calls


async def _later(c):
    await Pyjo.Promise.timer(0.1)
    return True


# The response to a request that is sent in parts, each once the event loop has read the one before, or none when the
# client goes away, which the part None is
def _request(port, path, length, parts, calls):
    before = len(calls)
    response = b''
    with socket.create_connection(('127.0.0.1', port)) as client:
        client.sendall(
            f'POST {path} HTTP/1.1\x0d\x0aHost: 127.0.0.1\x0d\x0aContent-Length: {length}\x0d\x0a\x0d\x0a'.encode()
        )
        _wait(lambda: len(calls) > before)
        for part in parts:
            if part is None:
                break
            client.sendall(part)
            Pyjo.Promise.timer(0.05).wait()
        else:
            client.setblocking(False)

            def read():
                nonlocal response
                try:
                    response += client.recv(65536)
                except BlockingIOError:
                    return False
                return Pyjo.Message.Response.new().parse(response).is_finished

            _wait(read)
    if not response:
        Pyjo.Promise.timer(0.1).wait()
    return response


def _wait(done, timeout=10):
    start = time.monotonic()
    while not done() and time.monotonic() - start < timeout:
        Pyjo.IOLoop.one_tick()


class environment:
    def __init__(self, **values):
        self.values = values

    def __enter__(self):
        self.saved = {name: os.environ.get(name) for name in self.values}
        os.environ.update(self.values)

    def __exit__(self, *args):
        for name, value in self.saved.items():
            if value is None:
                del os.environ[name]
            else:
                os.environ[name] = value


if __name__ == '__main__':
    plan(skip_all='helper module, not a test')
