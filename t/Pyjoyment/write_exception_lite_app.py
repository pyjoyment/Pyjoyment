import Pyjo.Content.Single
import Pyjo.IOLoop
import Pyjo.Message.Response
import Pyjo.Promise
import Pyjo.Reactor.Asyncio
import Pyjo.Server.ASGI
import Pyjo.Server.CGI
import Pyjo.Server.Daemon
import Pyjo.Server.Lambda
import Pyjo.Server.WSGI
import Pyjo.Transaction.HTTP
import Pyjo.UserAgent

from Pyjo.Test import *
from Pyjoyment.Lite import app, get

import importlib
import io
import os
import re
import sys

from unittest.mock import patch


sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lib'))
ASGIClient = importlib.import_module('ASGIClient')


# Not in Mojolicious: an action that raises an exception after it has written a part of its response, which Mojolicious
# sends with the status of the exception and does not end until the inactivity timeout of the connection

# Silence
app.log.level = 'fatal'
app.mode = 'production'
app.exception_format = 'txt'


@get('/chunk')
def chunk(c):
    c.write_chunk(b'one')
    raise ValueError('after a chunk')


@get('/write')
def write(c):
    c.res.headers.content_length = 6
    c.res.headers.content_type = 'image/png'
    c.write(b'one')
    raise ValueError('after a part with Content-Length')


@get('/sse')
def sse(c):
    c.write_sse({'text': 'one'})
    raise ValueError('after an event')


@get('/later')
async def later(c):
    c.write_chunk(b'one')
    await Pyjo.Promise.timer(0.1)
    raise ValueError('after the start of the response')


@get('/ended')
async def ended(c):
    c.write_chunk(b'one')
    c.write_chunk(b'')
    raise ValueError('after the end of the content')


@get('/abort')
def abort_(c):
    c.render_later().tx.abort()


PAGE = b'Internal Server Error'
REPLACED = ('/chunk', '/write', '/sse')
ABORTED = re.compile(r'Transaction aborted')


# A request in the event loop of the server, whose response that does not end fails the test before the inactivity timeout
# of the server
def fetch(url):
    ua = Pyjo.UserAgent.new(request_timeout=5)
    tx = ua.build_tx('GET', url)
    ua.start_p(tx).catch(lambda e: None).wait()
    return tx


with subtest('State of a response'):
    tx = Pyjo.Transaction.HTTP.new()
    ok(not tx.res.is_fixed, 'headers can change')
    tx.res.fix_headers()
    ok(tx.res.is_fixed, 'headers are fixed')
    ok(not tx.is_aborted, 'not aborted')
    ok(tx.abort().is_aborted, 'aborted')
    tx = Pyjo.Transaction.HTTP.new()
    tx.closed()
    ok(not tx.abort().is_aborted, 'finished before')
    content = Pyjo.Content.Single.new()
    ok(not content.write_chunk(b'one').is_ended, 'content goes on')
    ok(content.write_chunk(b'').is_ended, 'content has ended')

with subtest('Daemon'), Pyjo.Server.Daemon.new(app=app, listen=['http://127.0.0.1'], silent=True) as daemon:
    port = daemon.start().ports()[0]
    for path in REPLACED:
        res = fetch(f'http://127.0.0.1:{port}{path}').res
        is_ok((res.code, res.body), (500, PAGE), f'{path}: page of the exception')
        is_ok(res.headers.content_type, 'text/plain;charset=UTF-8', f'{path}: its content type')
        is_ok(res.headers.content_length, str(len(PAGE)), f'{path}: its length')
        is_ok(res.headers.transfer_encoding, None, f'{path}: no chunks')
    tx = fetch(f'http://127.0.0.1:{port}/later')
    is_ok((tx.res.code, tx.res.body), (200, b'one'), 'part that has been sent')
    is_deeply_ok(tx.error, {'message': 'Premature connection close'}, 'connection closed')
    tx = fetch(f'http://127.0.0.1:{port}/ended')
    is_ok((tx.res.code, tx.res.body, tx.error), (200, b'one', None), 'whole response')

with subtest('HTTP/2'), Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1'], silent=True) as daemon:
    port = daemon.start().ports()[0]
    # The stream writes each part at once
    for path in ('/chunk', '/later'):
        tx = fetch(f'h2c://127.0.0.1:{port}{path}')
        is_ok((tx.res.code, tx.res.body), (200, b'one'), f'{path}: part that has been sent')
        is_deeply_ok(tx.error, {'message': 'HTTP/2 stream reset with CANCEL'}, f'{path}: stream reset')
    tx = fetch(f'h2c://127.0.0.1:{port}/ended')
    is_ok((tx.res.code, tx.res.body, tx.error), (200, b'one', None), 'whole response')

with subtest('WSGI'):
    wsgi_app = Pyjo.Server.WSGI.new(app=app).to_wsgi_app()

    def call(path):
        env = {'PATH_INFO': path, 'REQUEST_METHOD': 'GET', 'HTTP_HOST': 'localhost', 'SERVER_PROTOCOL': 'HTTP/1.1'}
        started = []
        body = wsgi_app(env, lambda status, headers, exc_info=None: started.extend([status, dict(headers)]))
        return [*started, body]

    for path in REPLACED:
        status, headers, body = call(path)
        is_ok((status, b''.join(body)), ('500 Internal Server Error', PAGE), f'{path}: page of the exception')
        is_ok(headers['Content-Length'], str(len(PAGE)), f'{path}: its length')
        body.close()
    status, headers, body = call('/later')
    is_ok((status, next(body)), ('200 OK', b'one'), 'part that has been sent')
    throws_ok(lambda: next(body), ABORTED, 'no end of the body')
    body.close()
    throws_ok(lambda: call('/abort'), ABORTED, 'no response')

with subtest('Lambda'):

    def invoke(path, mode='BUFFERED'):
        event = {'version': '2.0', 'rawPath': path, 'requestContext': {'http': {'method': 'GET'}}, 'headers': {}}
        return Pyjo.Server.Lambda.new(app=app, invoke_mode=mode).run(event)

    for path in REPLACED:
        response = invoke(path)
        is_ok((response['statusCode'], response['body']), (500, PAGE.decode()), f'{path}: page of the exception')
        prelude, separator, body = b''.join(invoke(path, 'RESPONSE_STREAM')).partition(b'\0' * 8)
        like_ok(prelude.decode(), r'"statusCode":500', f'{path}: status of the stream')
        is_ok(body, PAGE, f'{path}: page in the stream')
    throws_ok(lambda: invoke('/later'), ABORTED, 'error of the invocation')
    stream = invoke('/later', 'RESPONSE_STREAM')
    like_ok(next(stream).decode(), r'"statusCode":200', 'stream started')
    is_ok(next(stream), b'one', 'part that has been sent')
    throws_ok(lambda: next(stream), ABORTED, 'error in the stream')
    stream.close()
    throws_ok(lambda: invoke('/abort'), ABORTED, 'no response')

with subtest('CGI'):
    # The output of the script, and its exception
    def script(path):
        env = {'PATH_INFO': path, 'REQUEST_METHOD': 'GET', 'HTTP_HOST': 'localhost', 'SERVER_PROTOCOL': 'HTTP/1.1'}
        stdout, error = io.BytesIO(), None
        with (
            patch.dict(os.environ, env),
            patch.object(sys, 'stdin', io.TextIOWrapper(io.BytesIO())),
            patch.object(sys, 'stdout', io.TextIOWrapper(stdout, write_through=True)),
        ):
            try:
                Pyjo.Server.CGI.new(app=app).run()
            except Exception as e:
                error = e
            return stdout.getvalue(), error

    for path in REPLACED:
        output, error = script(path)
        res = Pyjo.Message.Response.new().parse(b'HTTP/1.1 200 OK\r\n' + output)
        is_ok(res.headers.status, '500 Internal Server Error', f'{path}: status of the exception')
        is_ok((res.body, error), (PAGE, None), f'{path}: page of the exception')
    output, error = script('/later')
    is_ok(output.partition(b'\r\n\r\n')[2], b'one', 'part that has been sent')
    like_ok(str(error), ABORTED, 'error of the script')
    output, error = script('/abort')
    is_ok(output, b'', 'no response')
    like_ok(str(error), ABORTED, 'error of the script')

# Pyjo.Reactor.Poll does not run in the loop of the ASGI server
if isinstance(Pyjo.IOLoop.singleton.reactor, Pyjo.Reactor.Asyncio.object):
    with subtest('ASGI'):
        asgi_app = Pyjo.Server.ASGI.new(app=app).to_asgi_app()

        # The messages of the response, and the exception of the application
        def messages(path):
            sent, errors = [], []

            async def wrapped(scope, receive, send):
                async def keep(message):
                    sent.append(message)
                    await send(message)

                try:
                    await asgi_app(scope, receive, keep)
                except Exception as e:
                    errors.append(str(e).strip())

            ASGIClient.run(wrapped, *ASGIClient.http('GET', path))
            return sent, errors

        for path in REPLACED:
            sent, errors = messages(path)
            status, headers, body = ASGIClient.response(sent)
            is_ok((status, body, errors), (500, PAGE, []), f'{path}: page of the exception')
        sent, errors = messages('/later')
        is_deeply_ok([m.get('body') for m in sent], [None, b'one'], 'part that has been sent')
        ok(sent[-1]['more_body'], 'no end of the body')
        is_deeply_ok(errors, ['Transaction aborted'], 'error of the application')
        sent, errors = messages('/abort')
        is_deeply_ok((sent, errors), ([], ['Transaction aborted']), 'no response')
else:
    skip('needs Pyjo.Reactor.Asyncio, which runs in the loop of the ASGI server')

done_testing()
