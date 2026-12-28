"""
__DATA__
@@ render.html.ep
<%= msg %>\\
"""

import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Test.Pyjo
import Pyjoyment.Controller

from Pyjo.Test import *
from Pyjoyment.Lite import app, get

import functools
import gc
import sys


# Left out from Mojolicious: MOJO_REACTOR, as the tests run on the reactor of Pyjo.Reactor.detect()

# Not in Mojolicious: the templates of the DATA section are in the docstring, as the requests come before the end of the
# script

# Unlike Mojolicious: the session cookie is "pyjoyment", as Pyjoyment.Sessions names it


class MyTestApp_Controller(Pyjoyment.Controller.object):
    def __del__(self):
        try:
            if sys.is_finalizing():
                return
            self.stash()['destroyed'] = 1
        except Exception:
            pass


app.controller_class = MyTestApp_Controller


# Not in Mojolicious: PyPy frees the controller only when its garbage collector runs, CPython when the last reference
# goes, as Perl does
def collect():
    if sys.implementation.name == 'pypy':
        gc.collect()


@get('/write')
def write(c):
    c.res.headers.connection = 'close'
    c.on('finish', lambda c: c.stash().__setitem__('finished', c.stash().get('finished', 0) + 1))
    c.res.code = 200
    c.res.headers.content_type = 'text/plain'
    c.finish(b'this was short.')


@get('/write/length')
def write_length(c):
    c.res.code = 200
    c.res.headers.content_type = 'text/plain'
    c.res.headers.content_length = 25
    c.write(b'this was short and plain.')


@get('/write/nolength')
def write_nolength(c):
    c.res.code = 200
    c.res.headers.content_type = 'text/plain'
    c.write(b'this was short and had no length.')
    c.write(b'')


@get('/longpoll/chunked')
def longpoll_chunked(c):
    c.res.code = 200
    c.res.headers.content_type = 'text/plain'
    c.write_chunk(b'hi ')

    @Pyjo.IOLoop.timer(0.25)
    def id(loop):
        c.write_chunk(b'there,', lambda c: c.write_chunk(b' whats up?', lambda c: c.finish()))

    @c.on('finish')
    def finish(c):
        c.stash()['finished'] = c.stash().get('finished', 0) + 1
        Pyjo.IOLoop.remove(id)


@get('/longpoll/length')
def longpoll_length(c):
    c.res.code = 200
    c.res.headers.content_type = 'text/plain'
    c.res.headers.content_length = 25
    c.write(b'hi ')

    @Pyjo.IOLoop.timer(0.25)
    def timer(loop):
        c.on('finish', lambda c: c.stash().__setitem__('finished', c.stash().get('finished', 0) + 1))
        c.write(
            b'there plain,',
            lambda c: c.write(b' whats up?', lambda c: c.stash().__setitem__('drain', c.stash().get('drain', 0) + 1)),
        )


@get('/longpoll/nolength')
def longpoll_nolength(c):
    c.res.code = 200
    c.res.headers.content_type = 'text/plain'
    c.write(b'hi ')

    @Pyjo.IOLoop.timer(0.25)
    def timer(loop):
        c.write(b'there,', lambda c2: c2.write(b' what length?', lambda c3: c.finish()))


@get('/longpoll/order')
def longpoll_order(c):
    def first(c):
        c.stash()['order'] -= 1
        c.write_chunk(b'second, ', lambda c: c.finish(b'third!'))

    c.write_chunk(b'First, ', first)
    c.stash()['order'] = 2


@get('/longpoll/static')
def longpoll_static(c):
    c.cookie('bar', 'baz')
    c.session(foo='bar')
    Pyjo.IOLoop.timer(0.25, lambda loop: c.reply.static('hello.txt'))


@get('/longpoll/dynamic')
def longpoll_dynamic(c):
    @Pyjo.IOLoop.timer(0.25)
    def timer(loop):
        c.res.code = 201
        c.cookie('baz', 'yada')
        c.res.body = b'Dynamic!'
        c.rendered()


@get('/stream')
def stream(c):
    i = 0

    def drain(c):
        nonlocal i
        if i >= 10:
            return c.finish()
        c.write_chunk(str(i).encode(), drain)
        i += 1
        stash = c.stash()
        stash['subscribers'] = stash.get('subscribers', 0) + len(
            Pyjo.IOLoop.stream(c.tx.connection).subscribers('drain')
        )

    drain(c)


@get('/promises/write')
def promises_write(c):
    c.res.headers.content_length = 6
    c.write_p(b'Hel').then(lambda *args: c.write_p(b'lo!'))


# Not a closure that refers to itself, which would keep the controller in a cycle until the garbage collector runs, where
# Mojo has __SUB__
def write_next(c, i, *args):
    c.stash()['subscribers'] = len(c.tx.subscribers('finish'))
    if i >= 10:
        c.finish()
        return None
    return c.write_chunk_p(str(i).encode()).then(functools.partial(write_next, c, i + 1))


@get('/promises/write_chunk')
def promises_write_chunk(c):
    c.on('finish', lambda c: None)
    write_next(c, 0)


@get('/promises/closed')
def promises_closed(c):
    stash = c.stash()
    c.write_chunk_p(b'Hello').catch(lambda err: stash.update(error=err))
    Pyjo.IOLoop.stream(c.tx.connection).close()


@get('/promises/unhandled')
def promises_unhandled(c):
    promise = c.write_chunk_p(b'Hello')
    Pyjo.IOLoop.stream(c.tx.connection).close()
    return promise


@get('/promises/exception')
def promises_exception(c):
    promise = Pyjo.Promise.new()
    c.on('finish', lambda c: Pyjo.IOLoop.timer(0, lambda loop: promise.reject('Too late')))
    c.write_chunk(b'hello')
    return promise


@get('/interrupted')
def interrupted(c):
    c.write_chunk(b'Hello')
    raise Exception('Interrupted right away')


@get('/promises/interrupted')
def promises_interrupted(c):
    def interrupted(*args):
        raise Exception('Interrupted')

    return c.write_chunk_p(b'Hello').then(interrupted)


@get('/render')
def render(c):
    stream = Pyjo.IOLoop.stream(c.tx.connection)
    c.on('finish', lambda c: c.stash().__setitem__('writing', stream.is_writing))
    c.render_later()
    Pyjo.IOLoop.next_tick(lambda loop: c.render(msg='Finish!'))


@get('/too_long')
def too_long(c):
    c.res.code = 200
    c.res.headers.content_type = 'text/plain'
    c.res.headers.content_length = 17
    c.write(b'Waiting forever!')


# Not in Mojolicious: trailing headers after the last chunk
@get('/trailers')
def trailers(c):
    def end(c):
        c.res.trailers.header('Grpc-Status', '0')
        c.write_chunk(b'')

    c.res.headers.trailer = 'Grpc-Status'
    c.write_chunk(b'one ', lambda c: c.write_chunk(b'two', end))


t = Pyjo.Test.Pyjo.new()

with subtest('Stream without delay and finish'):
    with t.app.log.capture('trace') as logs:
        stash = None

        @t.app.plugins.once('before_dispatch')
        def before_dispatch(c):
            global stash
            stash = c.stash()

        (
            t.get_ok('/write')
            .status_is(200)
            .header_is('Server', 'Pyjoyment (Python)')
            .content_type_is('text/plain')
            .content_is('this was short.')
        )
        while not stash.get('finished'):
            Pyjo.IOLoop.one_tick()
        ok(not t.tx.kept_alive, 'connection was not kept alive')
        ok(not t.tx.keep_alive, 'connection will not be kept alive')
        is_ok(stash['finished'], 1, 'finish event has been emitted once')
        collect()
        ok(stash.get('destroyed'), 'controller has been destroyed')
        unlike_ok(str(logs), r'Nothing has been rendered, expecting delayed response', 'right message')

with subtest('Stream without delay and content length'):
    (
        t.get_ok('/write/length')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .content_type_is('text/plain')
        .content_is('this was short and plain.')
    )
    ok(not t.tx.kept_alive, 'connection was not kept alive')
    ok(t.tx.keep_alive, 'connection will be kept alive')

with subtest('Stream without delay and empty write'):
    (
        t.get_ok('/write/nolength')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Content-Length', None)
        .content_type_is('text/plain')
        .content_is('this was short and had no length.')
    )
    ok(t.tx.kept_alive, 'connection was kept alive')
    ok(not t.tx.keep_alive, 'connection will not be kept alive')

with subtest('Chunked response with delay'):
    stash = None

    @t.app.plugins.once('before_dispatch')
    def before_dispatch(c):
        global stash
        stash = c.stash()

    (
        t.get_ok('/longpoll/chunked')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .content_type_is('text/plain')
        .content_is('hi there, whats up?')
    )
    while not stash.get('finished'):
        Pyjo.IOLoop.one_tick()
    ok(not t.tx.kept_alive, 'connection was not kept alive')
    ok(t.tx.keep_alive, 'connection will be kept alive')
    is_ok(stash['finished'], 1, 'finish event has been emitted once')
    collect()
    ok(stash.get('destroyed'), 'controller has been destroyed')

with subtest('Interrupted by closing the connection'):
    stash = None

    @t.app.plugins.once('before_dispatch')
    def before_dispatch(c):
        global stash
        stash = c.stash()

    port = t.ua.server.url().port

    @Pyjo.IOLoop.client(port=port)
    def client(loop, err, stream):
        stream.on('read', lambda stream, bytes: stream.close())
        stream.write(b'GET /longpoll/chunked HTTP/1.1\x0d\x0a\x0d\x0a')

    while not (stash and stash.get('finished')):
        Pyjo.IOLoop.one_tick()
    is_ok(stash['finished'], 1, 'finish event has been emitted once')
    collect()
    ok(stash.get('destroyed'), 'controller has been destroyed')

with subtest('Interrupted by raising an error'):
    tx = t.ua.build_tx('GET', '/longpoll/chunked')
    buffer = b''

    @tx.res.content.unsubscribe('read').on('read')
    def read(content, chunk):
        global buffer
        buffer += chunk
        if len(buffer) == 3:
            tx.res.error = {'message': 'Interrupted'}

    t.ua.start(tx)
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.error['message'], 'Interrupted', 'right error')
    is_ok(buffer, b'hi ', 'right content')

with subtest('Stream with delay and content length'):
    stash = None

    @t.app.plugins.once('before_dispatch')
    def before_dispatch(c):
        global stash
        stash = c.stash()

    (
        t.get_ok('/longpoll/length')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .content_type_is('text/plain')
        .content_is('hi there plain, whats up?')
    )
    is_ok(stash['drain'], 1, 'drain event has been emitted once')

with subtest('Stream with delay and finish'):
    (
        t.get_ok('/longpoll/nolength')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Content-Length', None)
        .content_type_is('text/plain')
        .content_is('hi there, what length?')
    )
    ok(not t.tx.keep_alive, 'connection will not be kept alive')

with subtest('The drain event should be emitted on the next reactor tick'):
    stash = None

    @t.app.plugins.once('before_dispatch')
    def before_dispatch(c):
        global stash
        stash = c.stash()

    (
        t.get_ok('/longpoll/order')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .content_is('First, second, third!')
    )
    is_ok(stash['order'], 1, 'the drain event was emitted on the next reactor tick')

with subtest('Static file with cookies and session'):
    with t.app.log.capture('trace') as logs:
        (
            t.get_ok('/longpoll/static')
            .status_is(200)
            .header_is('Server', 'Pyjoyment (Python)')
            .header_like('Set-Cookie', r'bar=baz')
            .header_like('Set-Cookie', r'pyjoyment=')
            .content_type_is('text/plain;charset=UTF-8')
            .content_is('Hello Mojo from a static file!\n')
        )
        like_ok(str(logs), r'Nothing has been rendered, expecting delayed response', 'right message')

with subtest('Custom response'):
    (
        t.get_ok('/longpoll/dynamic')
        .status_is(201)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_like('Set-Cookie', r'baz=yada')
        .content_is('Dynamic!')
    )

with subtest('Chunked response streaming with drain event'):
    stash = None

    @t.app.plugins.once('before_dispatch')
    def before_dispatch(c):
        global stash
        stash = c.stash()

    t.get_ok('/stream').status_is(200).header_is('Server', 'Pyjoyment (Python)').content_is('0123456789')
    is_ok(stash['subscribers'], 0, 'no leaking subscribers')
    collect()
    ok(stash.get('destroyed'), 'controller has been destroyed')

with subtest('Promises'):

    def disconnect(path):
        got = {}
        t.app.plugins.once('before_dispatch', lambda c: got.update(stash=c.stash()))
        tx = t.ua.build_tx('GET', path)
        tx.res.content.once('read', lambda content, chunk: Pyjo.IOLoop.remove(tx.connection))
        t.ua.start_p(tx).catch(lambda err: None).wait()
        while not got['stash'].get('destroyed'):
            Pyjo.IOLoop.one_tick()
            collect()
        return got['stash']

    with subtest('Write'):
        t.get_ok('/promises/write').status_is(200).content_is('Hello!')

    with subtest('Write chunks'):
        stash = None

        def write_chunks_stash(c):
            global stash
            stash = c.stash()

        t.app.plugins.once('before_dispatch', write_chunks_stash)
        t.get_ok('/promises/write_chunk').status_is(200).content_is('0123456789')
        is_ok(stash['subscribers'], 1, 'no leaking subscribers')
        while not stash.get('destroyed'):
            Pyjo.IOLoop.one_tick()
            collect()
        ok(not stash.get('error'), 'no error')

    with subtest('Connection closed before everything has been written'):
        like_ok(str(disconnect('/promises/closed')['error']), r'^Connection closed', 'right error')

    with subtest('Exception after content has been written'):
        with t.app.log.capture('error') as logs:
            tx = t.ua.get('/promises/interrupted')
        is_ok(tx.res.body, b'Hello', 'right content')
        is_ok(tx.error['message'], 'Premature connection close', 'right error')
        like_ok(str(logs), r'Interrupted', 'exception has been logged')

    with subtest('Exception before content has been written'):
        size, t.app.renderer.min_compress_size = t.app.renderer.min_compress_size, 1
        with t.app.log.capture('error') as logs:
            tx = t.ua.get('/interrupted')
        t.app.renderer.min_compress_size = size
        is_ok(tx.res.code, 500, 'right status')
        # Unlike Mojolicious: the page of the exception, where Mojo sends the content with the status of the page, and
        # closes the connection
        is_ok(tx.error, {'message': 'Internal Server Error', 'code': 500}, 'whole response')
        like_ok(tx.res.text, r'Interrupted right away', 'right content')
        like_ok(str(logs), r'Interrupted right away', 'exception has been logged')

    with subtest('Exception after connection has been closed'):
        with t.app.log.capture('trace') as logs:
            disconnect('/promises/exception')
        like_ok(str(logs), r'\[error\].*Too late', 'exception has been logged')
        unlike_ok(str(logs), r'Rendering template', 'nothing has been rendered')

    with subtest('Closed connection is not an error'):
        with t.app.log.capture('debug') as logs:
            disconnect('/promises/unhandled')
        like_ok(str(logs), r'\[debug\].*Connection closed', 'exception has been logged')
        unlike_ok(str(logs), r'\[error\]', 'no errors')

with subtest('Rendering of template'):
    stash = None

    @t.app.plugins.once('before_dispatch')
    def before_dispatch(c):
        global stash
        stash = c.stash()

    t.get_ok('/render').status_is(200).header_is('Server', 'Pyjoyment (Python)').content_is('Finish!')
    collect()
    while not stash.get('destroyed'):
        Pyjo.IOLoop.one_tick()
        collect()
    ok(not stash.get('writing'), 'finish event timing is right')
    ok(stash.get('destroyed'), 'controller has been destroyed')

# Not in Mojolicious: trailing headers after the last chunk
with subtest('Trailing headers'):
    t.get_ok('/trailers').status_is(200).header_is('Trailer', 'Grpc-Status').content_is('one two')
    is_ok(t.tx.res.trailers.header('Grpc-Status'), '0', 'trailing header')
    is_ok(t.tx.res.headers.header('Grpc-Status'), None, 'not merged into the headers')

with subtest('Request timeout'):
    t.ua.request_timeout = 0.5
    tx = t.ua.get('/too_long')
    is_ok(tx.error['message'], 'Request timeout', 'right error')
    t.ua.request_timeout = 0

with subtest('Inactivity timeout'):
    t.ua.inactivity_timeout = 0.5
    tx = t.ua.get('/too_long')
    is_ok(tx.error['message'], 'Inactivity timeout', 'right error')
    t.ua.inactivity_timeout = 20

done_testing()
