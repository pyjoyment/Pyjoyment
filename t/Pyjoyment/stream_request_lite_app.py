import Pyjo.IOLoop
import Pyjo.Test.Pyjo

from Pyjo.Test import *
from Pyjoyment.Lite import app, group, post, under

import socket
import time


# Not in Mojolicious: the action of a route with the value stream_request of the stash, which runs once the headers of
# the request are complete, and reads its body as it arrives, on HTTP/1.1

app.log.level = 'fatal'
app.max_request_size = 1000

events = []


@post('/echo', {'stream_request': True})
async def echo(c):
    events.append('started')
    chunks = []
    async for chunk in c.req.content:
        events.append(chunk)
        chunks.append(chunk)
    events.append('ended')
    c.render(json={'body': b''.join(chunks).decode(), 'kept': c.req.body.decode(), 'url': c.req.url.to_abs().to_str()})


@post('/early', {'stream_request': True})
def early(c):
    c.render(text='Too early', status=413)


@post('/plain')
def plain(c):
    events.append('plain')
    if c.req.is_limit_exceeded:
        return c.render(text='Too large', status=413)
    c.render(text=c.req.body.decode())


with group():
    under('/group', {'stream_request': True})

    @post('/')
    async def grouped(c):
        size = 0
        async for chunk in c.req.content:
            size += len(chunk)
        c.render(text=str(size))


t = Pyjo.Test.Pyjo.new()


def wait(done, timeout=5):
    start = time.monotonic()
    while not done() and time.monotonic() - start < timeout:
        Pyjo.IOLoop.one_tick()
    return done()


with subtest('A chunked body as it arrives'):
    events.clear()
    tx = t.ua.build_tx('POST', '/echo')
    tx.req.content.write_chunk(b'one ')
    finished = []
    t.ua.start(tx, lambda ua, tx: finished.append(tx))
    ok(wait(lambda: events == ['started', b'one ']), 'action started with the first chunk')
    ok(not finished, 'before the end of the request')
    tx.req.content.write_chunk(b'two', lambda content, *args: content.write_chunk(b''))
    tx.resume()
    ok(wait(lambda: finished), 'response')
    is_deeply_ok(events, ['started', b'one ', b'two', 'ended'], 'chunks')
    is_ok(tx.res.code, 200, 'status')
    is_deeply_ok(
        tx.res.json(),
        {'body': 'one two', 'kept': '', 'url': f'http://127.0.0.1:{t.ua.server.url().port}/echo'},
        'body to the iterator only, and the URL of the request',
    )

with subtest('A body with Content-Length as it arrives, without the limit of its size'):
    events.clear()
    port = t.ua.server.url().port
    client = socket.create_connection(('127.0.0.1', port))
    client.sendall(
        b'POST /echo HTTP/1.1\x0d\x0aHost: 127.0.0.1\x0d\x0aContent-Length: 2000\x0d\x0a\x0d\x0a' + b'a' * 500
    )
    ok(wait(lambda: events[:1] == ['started'] and 'ended' not in events), 'action started before the end')
    client.sendall(b'b' * 1500)
    ok(wait(lambda: 'ended' in events), 'action ended')
    response = b''
    client.settimeout(5)
    while b'}' not in response:
        Pyjo.IOLoop.one_tick()
        try:
            client.setblocking(False)
            response += client.recv(65536)
        except BlockingIOError:
            pass
    client.close()
    like_ok(response, rb'^HTTP/1\.1 200 OK', 'status')
    like_ok(response, rb'"body":"a{500}b{1500}"', 'whole body of 2000 octets, over max_request_size of 1000')

with subtest('A response before the end of the request'):
    port = t.ua.server.url().port
    client = socket.create_connection(('127.0.0.1', port))
    client.sendall(
        b'POST /early HTTP/1.1\x0d\x0aHost: 127.0.0.1\x0d\x0aContent-Length: 100000\x0d\x0a\x0d\x0a' + b'a' * 100
    )
    response = b''
    client.setblocking(False)
    start = time.monotonic()
    while b'Too early' not in response and time.monotonic() - start < 5:
        Pyjo.IOLoop.one_tick()
        try:
            response += client.recv(65536)
        except BlockingIOError:
            pass
    client.close()
    like_ok(response, rb'^HTTP/1\.1 413 Request Entity Too Large', 'status')
    like_ok(response, rb'Too early$', 'body')

with subtest('A route without the value'):
    events.clear()
    t.post_ok('/plain', b'Hello').status_is(200).content_is('Hello')
    t.post_ok('/plain', b'a' * 2000).status_is(413)
    is_deeply_ok(events, ['plain', 'plain'], 'action at the end of the request')

with subtest('The value of under for its routes'):
    tx = t.ua.build_tx('POST', '/group')
    for chunk in (b'a' * 600, b'b' * 600, b''):
        tx.req.content.write_chunk(chunk)
    t.request_ok(tx).status_is(200).content_is('1200')

with subtest('A request without a body'):
    events.clear()
    t.post_ok('/echo').status_is(200).json_is('/body', '')
    is_deeply_ok(events, ['started', 'ended'], 'no chunks')

done_testing()
