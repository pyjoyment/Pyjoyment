import Pyjo.IOLoop
import Pyjo.Test.Pyjo

from Pyjo.Test import *
from Pyjoyment.Lite import get, post

import time
import warnings


# Left out from Mojolicious: MOJO_REACTOR, as the tests run on the reactor of Pyjo.Reactor.detect()


@get('/events')
def events(c):
    c.write_sse({'text': 'One', 'id': 24})
    c.write_sse({'text': 'Two'})
    c.finish()


@post('/delayed')
def delayed(c):
    c.write_sse({'type': 'test', 'text': 'One'})

    @Pyjo.IOLoop.timer(1)
    def timer(loop):
        c.write_sse({'type': 'test', 'text': 'Two'}, lambda c: c.finish())


@get('/infinite')
def infinite(c):
    c.write_sse()
    id = Pyjo.IOLoop.recurring(0.1, lambda loop: c.write_sse({'type': 'time', 'text': int(time.time())}))
    c.tx.on('finish', lambda tx: Pyjo.IOLoop.remove(id))


@get('/redirect')
def redirect(c):
    c.redirect_to('/infinite')


@get('/chunked')
def chunked(c):
    c.res.headers.content_type = 'text/event-stream'
    c.write_chunk(b'data: One\n\nda', lambda c: c.write_chunk(b'ta: Two\n\n', lambda c: c.write_chunk(b'')))


@get('/compressed')
def compressed(c):
    c.res.headers.content_type = 'text/event-stream'
    c.render(data=b''.join(b'data: %d\n\n' % i for i in range(1, 4)))


@get('/silent')
def silent(c):
    c.helpers.inactivity_timeout(0)
    c.write_sse({'text': 'One'})


@get('/promises/invalid')
def promises_invalid(c):
    try:
        c.write_sse_p({'type': 'in\nvalid', 'text': 'One'})
        text = 'No exception'
    except Exception:
        text = 'Exception'
    c.render(text=text)


@get('/promises')
def promises(c):
    (
        c.write_sse_p()
        .then(lambda *args: c.write_sse_p({'text': 'One'}))
        .then(lambda *args: c.write_sse_p({'text': 'Two'}))
        .then(lambda *args: c.finish() and None)
    )


t = Pyjo.Test.Pyjo.new()
t.ua.max_redirects = 10

with subtest('Basic SSE connection'):
    (
        t.get_sse_ok('/events')
        .status_is(200)
        .content_type_is('text/event-stream')
        .sse_ok()
        .sse_type_is('message')
        .sse_text_is('One')
        .sse_text_isnt('Two')
        .sse_id_is('24')
        .sse_id_isnt('25')
        .sse_ok()
        .sse_type_is('message')
        .sse_type_isnt('foo')
        .sse_text_is('Two')
        .sse_finished_ok()
    )
    (
        t.get_sse_ok('/events')
        .status_is(200)
        .sse_ok()
        .sse_type_is('message')
        .sse_text_is('One')
        .sse_ok()
        .sse_type_is('message')
        .sse_text_is('Two')
        .sse_finished_ok()
    )

with subtest('Delayed events'):
    (
        t.post_sse_ok('/delayed')
        .status_is(200)
        .sse_ok()
        .sse_type_is('test')
        .sse_text_is('One')
        .sse_ok()
        .sse_type_is('test')
        .sse_text_is('Two')
        .sse_finished_ok()
    )

with subtest('Infinite stream of events'):
    (
        t.get_sse_ok('/infinite')
        .status_is(200)
        .sse_ok()
        .sse_type_is('time')
        .sse_text_like(r'\d+')
        .sse_text_unlike(r'test')
        .sse_ok()
        .sse_type_is('time')
        .sse_text_like(r'\d+')
        .sse_ok()
        .sse_type_is('time')
        .sse_text_like(r'\d+')
        .sse_finish_ok()
    )

with subtest('Early finish'):
    t.get_sse_ok('/events').status_is(200).sse_ok().sse_type_is('message').sse_text_is('One').sse_finish_ok()

with subtest('Early finish without more events'):
    timeout = t.ua.inactivity_timeout
    t.ua.inactivity_timeout = 5
    # Not in Mojolicious: sse_finish_ok closes the stream at once
    started = time.monotonic()
    t.get_sse_ok('/silent').status_is(200).sse_ok().sse_text_is('One').sse_finish_ok()
    ok(time.monotonic() - started < 4, 'closed at once')
    # Renamed from Mojolicious: Test::Mojo is Pyjo.Test.Pyjo
    is_ok(t.tx.error['message'], 'Interrupted by Pyjo.Test.Pyjo', 'right error')
    t.ua.inactivity_timeout = timeout

with subtest('Follow redirect'):
    (
        t.get_sse_ok('/redirect')
        .status_is(200)
        .sse_ok()
        .sse_type_is('time')
        .sse_text_like(r'\d+')
        .sse_ok()
        .sse_type_is('time')
        .sse_text_like(r'\d+')
        .sse_finish_ok()
    )

with subtest('Chunked stream of events'):
    t.get_sse_ok('/chunked').status_is(200).sse_ok().sse_text_is('One').sse_ok().sse_text_is('Two').sse_finished_ok()

with subtest('Promises'):
    (
        t.get_sse_ok('/promises')
        .status_is(200)
        .content_type_is('text/event-stream')
        .sse_ok()
        .sse_text_is('One')
        .sse_ok()
        .sse_text_is('Two')
        .sse_finished_ok()
    )

    with subtest('Invalid event'), warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        t.get_ok('/promises/invalid').status_is(200).content_is('Exception')
        is_deeply_ok(caught, [], 'no warnings')

with subtest('Compressed stream of events'):
    size = t.app.renderer.min_compress_size
    t.app.renderer.min_compress_size = 1
    (
        t.get_sse_ok('/compressed')
        .status_is(200)
        .header_is('Vary', 'Accept-Encoding')
        .sse_ok()
        .sse_text_is('1')
        .sse_ok()
        .sse_text_is('2')
        .sse_ok()
        .sse_text_is('3')
        .sse_finished_ok()
    )
    t.app.renderer.min_compress_size = size

done_testing()
