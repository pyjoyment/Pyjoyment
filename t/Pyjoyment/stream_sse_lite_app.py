import os


os.environ['PYJO_MODE'] = 'development'

import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Server.Daemon
import Pyjo.Test.Pyjo

from Pyjo.Test import *
from Pyjoyment.Lite import app, get, post

import socket
import time


# Not in Mojolicious: stream_sse, the events of an iterator in one call


# A reactor whose run_coroutine cannot cancel a coroutine returns None, and leaves such an iteration running
async def probe():
    pass


CANCELS = Pyjo.IOLoop.singleton.reactor.run_coroutine(probe(), lambda value: None, lambda e: None) is not None

app.log.level = 'fatal'

events = []


async def model(name, count, delay=0.01):
    # A source that says when it is closed, and which elements it has given
    try:
        for n in range(1, count + 1):
            await Pyjo.Promise.timer(delay)
            events.append(f'{name} {n}')
            yield f'{name} {n}'
    finally:
        events.append(f'{name} closed')


# A source that is silent after its first element for longer than the test waits
async def stuck(name):
    try:
        yield f'{name} 1'
        await Pyjo.Promise.timer(30)
        events.append(f'{name} 2')
    finally:
        events.append(f'{name} closed')


@get('/text')
async def text(c):
    await c.stream_sse(model('text', 3))
    events.append('action goes on')


@get('/events')
async def dicts(c):
    async def source():
        yield {'id': 23, 'type': 'greeting', 'text': 'Hello'}
        yield {'comment': 'still there'}
        yield 'two\nlines'
        yield {'type': 'done', 'text': 'stop'}

    await c.stream_sse(source())


# The promise of an action that is a plain function, which nothing awaits
@get('/plain')
def plain(c):
    c.stream_sse(['one', 'two'])


@get('/returned')
def returned(c):
    return c.stream_sse(c.stash('source') or model('returned', 2))


@get('/iterator')
async def iterator(c):
    import Pyjo.Iterator

    await c.stream_sse(Pyjo.Iterator.new([1, 2, 3]).grep(lambda n: n > 1).map(lambda n: f'number {n}'))


@post('/empty')
async def empty(c):
    await c.stream_sse(())


@get('/broken')
async def broken(c):
    async def source():
        yield 'one'
        raise ValueError('Model failed')

    await c.stream_sse(source())


@get('/broken_plain')
def broken_plain(c):
    async def source():
        yield 'one'
        raise ValueError('Model failed plainly')

    return c.stream_sse(source())


@get('/element')
async def element(c):
    await c.stream_sse(['one', 2])


@get('/type/:name')
async def wrong_type(c):
    async def later():
        return []

    sources = {'str': 'one', 'dict': {'text': 'one'}, 'int': 5, 'function': model, 'coroutine': later()}
    try:
        await c.stream_sse(sources[c.param('name')])
    finally:
        sources['coroutine'].close()


@get('/awaited')
async def awaited(c):
    await c.stream_sse(stuck('awaited'))


@get('/awaited_plain')
def awaited_plain(c):
    c.stream_sse(stuck('plain'))


@get('/returned_plain')
def returned_plain(c):
    return c.stream_sse(stuck('back'))


# A source that is silent before its only element and after it, as a model that thinks, with the comments of the heartbeat
@get('/silent', {'heartbeat': 0.05})
async def silent(c):
    async def source():
        await Pyjo.Promise.timer(0.3)
        yield 'one'
        await Pyjo.Promise.timer(0.3)

    await c.stream_sse(source())


# More than the buffers of a client that does not read
@get('/large')
async def large(c):
    async def source():
        for n in range(1000):
            events.append(n)
            yield 'x' * 100_000

    await c.stream_sse(source())


def wait_until(check, timeout=5):
    deadline = time.monotonic() + timeout
    while not check() and time.monotonic() < deadline:
        Pyjo.Promise.timer(0.01).wait()


t = Pyjo.Test.Pyjo.new()

with subtest('Text of an async generator'):
    events.clear()
    t.get_sse_ok('/text').status_is(200).content_type_is('text/event-stream')
    for n in range(1, 4):
        t.sse_ok().sse_type_is('message').sse_text_is(f'text {n}')
    t.sse_finished_ok()
    is_deeply_ok(events, ['text 1', 'text 2', 'text 3', 'text closed', 'action goes on'], 'closed, and action goes on')

with subtest('Events'):
    t.get_sse_ok('/events').status_is(200).sse_ok().sse_type_is('greeting').sse_text_is('Hello').sse_id_is('23')
    t.sse_ok().sse_type_is('message').sse_text_is('two\nlines')
    t.sse_ok().sse_type_is('done').sse_text_is('stop').sse_finished_ok()

with subtest('Iterables, and actions that are plain functions'):
    t.get_sse_ok('/plain').sse_ok().sse_text_is('one').sse_ok().sse_text_is('two').sse_finished_ok()
    t.get_sse_ok('/returned').sse_ok().sse_text_is('returned 1').sse_ok().sse_text_is('returned 2').sse_finished_ok()
    t.get_sse_ok('/iterator').sse_ok().sse_text_is('number 2').sse_ok().sse_text_is('number 3').sse_finished_ok()
    t.post_ok('/empty').status_is(200).content_type_is('text/event-stream').content_is('')

with subtest('Stream of the events'):
    t.get_ok('/plain').status_is(200).content_is('data: one\r\n\r\ndata: two\r\n\r\n')

with subtest('HEAD'):
    events.clear()
    t.head_ok('/awaited').status_is(200).content_type_is('text/event-stream').content_is('')
    if CANCELS:
        wait_until(lambda: len(events) > 0)
        is_deeply_ok(events, ['awaited closed'], 'source closed')

with subtest('Exception of the source'):
    for path, message in (('/broken', 'Model failed'), ('/broken_plain', 'Model failed plainly')):
        with app.log.capture('error') as logs:
            t.get_ok(path).status_is(200).content_is('data: one\r\n\r\n', 'the stream ends')
            like_ok(str(logs), message, 'logged')

with subtest('Element that is no event'):
    with app.log.capture('error') as logs:
        t.get_ok('/element').status_is(200).content_is('data: one\r\n\r\n', 'the stream ends')
        like_ok(str(logs), 'An event is a string or a dict, not "int"', 'logged')

with subtest('Source that is no iterable, before the response starts'):
    for name, type in (('str', 'str'), ('dict', 'dict'), ('int', 'int'), ('function', 'function')):
        t.get_ok(f'/type/{name}').status_is(500).content_like(f'not from "{type}"', name)
    t.get_ok('/type/coroutine').status_is(500).content_like('not from "coroutine", await it first')

with subtest('Heartbeat while the source is silent'):
    beats = r'(?:: heartbeat\r\n\r\n)+'
    t.get_ok('/silent').status_is(200).content_like(rf'\A{beats}data: one\r\n\r\n{beats}\Z')

with subtest('Backpressure of a client that does not read'):
    events.clear()
    daemon = Pyjo.Server.Daemon.new(app=app, listen=['http://127.0.0.1:0'], silent=True).start()
    with socket.create_connection(('127.0.0.1', daemon.ports()[0])) as client:
        client.sendall(b'GET /large HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n')
        wait_until(lambda: len(events) > 0)
        Pyjo.Promise.timer(0.5).wait()
        count = len(events)
        ok(0 < count < 1000, 'not all of the source')
        Pyjo.Promise.timer(0.2).wait()
        is_ok(len(events), count, 'the source waits for the client')
    daemon.stop()

if not CANCELS:
    skip('the reactor cannot cancel a coroutine')
else:
    for path, name in (('/awaited', 'awaited'), ('/awaited_plain', 'plain'), ('/returned_plain', 'back')):
        with subtest(f'Connection closed while the source waits: {path}'):
            events.clear()
            with app.log.capture('error') as logs:
                t.get_sse_ok(path).sse_ok().sse_text_is(f'{name} 1').sse_finish_ok()
                wait_until(lambda: len(events) > 0)
            is_deeply_ok(events, [f'{name} closed'], 'source closed where it waits')
            is_deeply_ok(list(logs), [], 'no exception')

with subtest('HTTP/2'):
    events.clear()
    t.ua.server.url('h2c')
    t.get_sse_ok('/text').status_is(200).sse_ok().sse_text_is('text 1').sse_ok().sse_ok().sse_finished_ok()
    is_ok(t.tx.res.version, '2', 'right version')
    if CANCELS:
        events.clear()
        t.get_sse_ok('/awaited_plain').sse_ok().sse_finish_ok()
        wait_until(lambda: len(events) > 0)
        is_deeply_ok(events, ['plain closed'], 'source closed where it waits')

t.close()

done_testing()
