import Pyjo.EventEmitter
import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Test.Pyjo
import Pyjo.UserAgent

from Pyjo.Test import *
from Pyjo.Util import warn
from Pyjoyment.Lite import *

import contextlib
import gc
import io
import time
import warnings


# Left out from Mojolicious: plan skip_all unless TEST_ASYNC_AWAIT, as the coroutines of Python need nothing more

# Left out from Mojolicious: test_awaitable of Test::Future::AsyncAwait::Awaitable, the API of Future::AsyncAwait is
# __await__ in Python, which t/stdlib/Promise.py checks with asyncio

# Not in Mojolicious: a step of a coroutine is an event, which ends one_tick on every reactor, as a step of an async sub
# of Mojo is a callback of next_tick, first, before the event loop has anything else that would end one_tick
with subtest('One tick for each step of a coroutine'):
    steps = []

    @Pyjo.Promise.coroutine
    async def stepping():
        steps.append('first')
        await Pyjo.Promise.timer(1.5)
        steps.append('second')

    start = time.monotonic()
    promise = stepping()
    while not steps:
        Pyjo.IOLoop.one_tick()
    ok(time.monotonic() - start < 1, 'one tick for the first step, before the timer')
    promise.wait()
    is_deeply_ok(steps, ['first', 'second'], 'all steps')


# Silence
app.log.level = 'fatal'


@helper('defer_resolve_p')
def defer_resolve_p(c, msg):
    promise = Pyjo.Promise.new()
    Pyjo.IOLoop.next_tick(lambda loop: promise.resolve(msg))
    return promise


@helper('defer_reject_p')
def defer_reject_p(c, msg):
    promise = Pyjo.Promise.new()
    Pyjo.IOLoop.next_tick(lambda loop: promise.reject(msg))
    return promise


get('/one', {'text': 'works!'})

get('/two', {'text': 'also'})


@get('/three')
async def three(c):
    first = await c.defer_resolve_p('this ')
    second = await c.defer_resolve_p('works')
    third = await c.defer_resolve_p(' too!')
    c.render(text=f'{first}{second}{third}')


@get('/four')
async def four(c):
    text = await Pyjo.Promise.resolve('fail')
    try:
        await c.defer_reject_p('this went perfectly')
        err = None
    except Exception as e:
        err = e
    if err is not None:
        c.render(text=str(err), status=500)
    else:
        c.render(text=text)


@get('/five')
async def five(c):
    runaway = c.defer_reject_p('runaway too')
    await c.defer_resolve_p('fail')
    await runaway


@get('/six')
def six(c):
    @c.on('message')
    async def message(c, msg):
        first = await c.defer_resolve_p(f'One: {msg}')
        second = await c.defer_resolve_p(f'Two: {msg}')
        c.send(f'{first} {second}').finish()


finished = []


@websocket('/seven')
async def seven(c):
    ws = c.accept()
    while (msg := await ws.receive_p()) is not None:
        await ws.send_p(f'echo: {msg}')
    finished.append('seven')


# Not in Mojolicious: the messages as an asynchronous iterator, where the null of JSON is not the end
@websocket('/seven/iterator')
async def seven_iterator(c):
    ws = c.accept(json=True)
    async for msg in ws:
        await ws.send_p([msg])
    finished.append('seven iterator')


# Not in Mojolicious: an action that waits for something else when the connection is closed
@websocket('/seven/busy')
async def seven_busy(c):
    ws = c.accept()
    while await ws.receive_p() is not None:
        await Pyjo.Promise.timer(0.1)
    finished.append('seven busy')


# Unlike Mojolicious: the action is cancelled once the connection has been closed, where write_sse_p of Mojo dies with
# "Connection closed"
@get('/eight')
async def eight(c):
    i = 1
    try:
        while True:
            await c.write_sse_p({'text': str(i)})
            i += 1
    finally:
        finished.append('eight')


ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)


# Not in Mojolicious: Perl frees a promise at the end of the statement, PyPy when its garbage collector runs, which
# takes more than one run for a promise that is rejected with an exception, as its traceback refers to the promise
def collect():
    for _ in range(3):
        gc.collect()


# Not in Mojolicious: the coroutines of callbacks run as promises that nothing
# waits for, so a test waits for what they do, which another reactor or a busy
# runner does later than a fixed time
def wait_until(check, timeout=5):
    deadline = time.monotonic() + timeout
    while not check() and time.monotonic() < deadline:
        Pyjo.Promise.timer(0.01).wait()


@Pyjo.Promise.coroutine
async def await_then_return_promise(method):
    return Pyjo.Promise.resolve(await getattr(Pyjo.Promise, method)(0.01, method))


@Pyjo.Promise.coroutine
async def die_p():
    raise Exception('Died right away\n')


@Pyjo.Promise.coroutine
async def reject_p():
    await Pyjo.Promise.reject('Rejected promise')


@Pyjo.Promise.coroutine
async def test_one():
    return await ua.get_p('/one')


@Pyjo.Promise.coroutine
async def test_two(separator):
    text = ''
    two = await ua.get_p('/two')
    text += two.res.text
    one = await ua.get_p('/one')
    text += separator + one.res.text

    return text


@Pyjo.Promise.coroutine
async def test_three(ok):
    def cb(resolve, reject):
        Pyjo.IOLoop.next_tick(lambda loop: (resolve if ok else reject)('value'))

    return Pyjo.Promise.new(cb)


t = Pyjo.Test.Pyjo.new()

with subtest('Basic async/await'):
    promise = test_one()
    isa_ok(promise, Pyjo.Promise.object, 'right class')
    tx = None

    def tx_cb(value):
        global tx
        tx = value

    promise.then(tx_cb).catch(lambda *reason: warn(str(reason)))
    promise.wait()
    is_ok(tx.res.text, 'works!', 'right content')

with subtest('Multiple awaits'):
    text = None

    def text_cb(value):
        global text
        text = value

    test_two(' ').then(text_cb).catch(lambda *reason: warn(str(reason))).wait()
    is_ok(text, 'also works!', 'right content')

with subtest('Application with async/await action'):
    t.get_ok('/three').content_is('this works too!')

with subtest('Exception handling and async/await'):
    t.get_ok('/four').status_is(500).content_like(r'this went perfectly')

with subtest('Exception handling with file and line reporting'):
    error = None

    def error_cb(err):
        global error
        error = err

    reject_p().catch(error_cb).wait()
    # Unlike Mojolicious: the exception of Python keeps the file and the line in its traceback, not in its message
    like_ok(str(error), r'^Rejected promise$', 'right content')

with subtest('Exception handling without "Unhandled rejected promise" warning'):
    error = None
    with warnings.catch_warnings(record=True) as warn:
        warnings.simplefilter('always')
        reject_p().catch(error_cb).wait()
        collect()
        like_ok(str(error), r'^Rejected promise', 'right content')
        is_ok(len(warn), 0, 'no waring')
        warn.clear()
        reject_p().wait()
        collect()
        like_ok(' '.join(str(w.message) for w in warn), r'Unhandled rejected promise', 'unhandled promise')

    with subtest('Exception before the first await'):
        # Not in Mojolicious: the standard error too, where the context-aware warnings of a free-threaded build go from a
        # callback of the event loop, as below for a subscriber
        shown = io.StringIO()
        with warnings.catch_warnings(record=True) as warn, contextlib.redirect_stderr(shown):
            warnings.simplefilter('always')
            die_p()
            # Not in Mojolicious: a reactor of an event loop runs the coroutine as a task, later
            Pyjo.Promise.timer(0.1).wait()
            collect()
        like_ok(
            ' '.join([*(str(w.message) for w in warn), shown.getvalue()]),
            r'Unhandled rejected promise: Died right away',
            'unhandled promise',
        )

with subtest('Runaway exception'):
    t.get_ok('/five').status_is(500).content_like(r'runaway too')

with subtest('Async function body returning a promise'):
    text = None

    def text_cb(value):
        global text
        text = value

    test_three(True).then(text_cb).catch(lambda *reason: warn(str(reason))).wait()
    is_ok(text, 'value', 'right content')
    text = None
    test_three(False).then(lambda *values: warn(str(values))).catch(text_cb).wait()
    is_ok(text, 'value', 'right content')

with subtest('Async nested function returning a promise'):
    res = None

    def res_cb(value):
        global res
        res = value

    await_then_return_promise('timer').then(res_cb).catch(res_cb).wait()
    is_ok(res, 'timer', 'right content')
    await_then_return_promise('timeout').then(res_cb).catch(res_cb).wait()
    # Unlike Mojolicious: the exception of Python keeps the file and the line in its traceback, not in its message
    like_ok(str(res), r'^timeout', 'right content')

with subtest('Async WebSocket'):
    t.websocket_ok('/six').send_ok('test').message_ok().message_is('One: test Two: test').finish_ok()

with subtest('Async WebSocket receiving messages in a loop'):
    finished.clear()
    (
        t.websocket_ok('/seven')
        .send_ok('one')
        .message_ok()
        .message_is('echo: one')
        .send_ok('two')
        .message_ok()
        .message_is('echo: two')
        .finish_ok()
    )
    wait_until(lambda: finished)
    is_deeply_ok(finished, ['seven'], 'loop has ended')

    # Not in Mojolicious: Perl has no asynchronous iterators
    finished.clear()
    (
        t.websocket_ok('/seven/iterator')
        .send_ok({'json': None})
        .message_ok()
        .json_message_is([None])
        .send_ok({'json': {'a': 1}})
        .message_ok()
        .json_message_is([{'a': 1}])
        .finish_ok()
    )
    wait_until(lambda: finished)
    is_deeply_ok(finished, ['seven iterator'], 'iterator has ended')

    # Not in Mojolicious: the action is not cancelled, so that the code after its loop always runs
    finished.clear()
    t.websocket_ok('/seven/busy').send_ok('one').finish_ok()
    wait_until(lambda: finished)
    is_deeply_ok(finished, ['seven busy'], 'loop has ended after the timer')

with subtest('Async Server-Sent Events in a loop'):
    finished.clear()
    t.get_sse_ok('/eight').sse_ok().sse_text_is('1').sse_ok().sse_text_is('2').sse_finish_ok()
    wait_until(lambda: finished)
    is_deeply_ok(finished, ['eight'], 'loop has ended')


# Not in Mojolicious: a coroutine function as any callback, which runs as a promise, as an async sub of Mojo, which is a
# function that returns a promise, is any callback there
with subtest('Coroutine function as a callback of a promise'):

    async def double(value):
        await Pyjo.Promise.timer(0.01)
        return value * 2

    async def fail(value):
        await Pyjo.Promise.timer(0.01)
        raise ValueError(f'failed {value}')

    async def recover(err):
        await Pyjo.Promise.timer(0.01)
        return f'recovered {err}'

    async def cleanup():
        await Pyjo.Promise.timer(0.01)
        results.append('cleanup')

    results = []
    Pyjo.Promise.resolve(21).then(double).then(results.append).wait()
    Pyjo.Promise.resolve(1).then(fail).catch(recover).then(results.append).wait()
    Pyjo.Promise.resolve('value').finally_(cleanup).then(results.append).wait()
    is_deeply_ok(results, [42, 'recovered failed 1', 'cleanup', 'value'], 'the promises of the coroutines are adopted')

# Not in Mojolicious: the coroutine of a callback runs at once until it first waits, as an async sub of Mojo, so that it
# reads what the event gives it while it is there, as a hook of after_dispatch the transaction, in the event loop of
# every reactor
with subtest('First step of a coroutine function as a subscriber at once'):
    e = Pyjo.EventEmitter.new()
    steps = []

    @e.on('foo')
    async def first(e):
        steps.append('first')
        await Pyjo.Promise.timer(0.01)
        steps.append('second')

    def emit(loop):
        e.emit('foo')
        steps.append('emitted')

    Pyjo.IOLoop.next_tick(emit)
    wait_until(lambda: 'second' in steps)
    is_deeply_ok(steps, ['first', 'emitted', 'second'], 'first step before emit returns')

with subtest('Coroutine function as a subscriber of an event'):
    e = Pyjo.EventEmitter.new()
    events = []

    @e.on('foo')
    async def foo(e, value):
        events.append(f'start {value}')
        await Pyjo.Promise.timer(0.01)
        events.append(f'end {value}')

    @e.once('bar')
    async def bar(e):
        await Pyjo.Promise.timer(0.01)
        events.append('once')

    # The subscribers run at once, in no order that a reactor keeps, as Trio
    # shuffles its tasks
    e.emit('foo', 1).emit('bar').emit('bar')
    wait_until(lambda: len(events) >= 3)
    is_deeply_ok(sorted(events), ['end 1', 'once', 'start 1'], 'subscribers ran to their end')

    @e.on('baz')
    async def baz(e):
        await Pyjo.Promise.timer(0.01)
        raise ValueError('Failed subscriber')

    # The finalizer of the promise warns where it is freed, also in a callback of
    # the event loop, which runs in the context that it was scheduled in: with the
    # context-aware warnings of a free-threaded build, catch_warnings does not see
    # it there, but the warning is written to the standard error
    shown = io.StringIO()
    with warnings.catch_warnings(record=True) as caught, contextlib.redirect_stderr(shown):
        warnings.simplefilter('always')
        e.emit('baz')

        def messages():
            return ' '.join([*(str(w.message) for w in caught), shown.getvalue()])

        def warned():
            collect()
            return 'Failed subscriber' in messages()

        wait_until(warned)
    like_ok(messages(), r'Unhandled rejected promise: Failed subscriber', 'rejection of a subscriber')

with subtest('Coroutine function as a callback of the event loop'):
    ticks = []

    @Pyjo.IOLoop.next_tick
    async def next_tick(loop):
        await Pyjo.Promise.timer(0.01)
        ticks.append('next tick')

    @Pyjo.IOLoop.timer(0.02)
    async def timer(loop):
        await Pyjo.Promise.timer(0.01)
        ticks.append('timer')

    @Pyjo.IOLoop.recurring(0.01)
    async def recurring(loop):
        ticks.append('recurring')
        loop.remove(id)

    id = recurring
    wait_until(lambda: len(ticks) >= 3)
    is_deeply_ok(sorted(ticks), ['next tick', 'recurring', 'timer'], 'callbacks ran to their end')

    # The coroutine runs with the event loop of its callback
    loop = Pyjo.IOLoop.new()

    @loop.timer(0)
    async def other(loop):
        ticks.append('other loop')
        loop.stop()

    loop.timer(5, lambda loop: loop.stop())
    loop.start()
    is_deeply_ok(ticks[-1:], ['other loop'], 'event loop of the callback')


hooked = []


@app.hook('after_dispatch')
async def after_dispatch(c):
    if c.req.url.path.to_str() == '/hooked':
        await c.defer_resolve_p('fail')
        hooked.append('after_dispatch')


@helper('double_p')
async def double_p(c, value):
    return await c.defer_resolve_p(value * 2)


get('/hooked', {'text': 'hooked'})


@get('/helper/await')
async def helper_await(c):
    c.render(text=str(await c.double_p(21)))


@get('/helper/then')
def helper_then(c):
    return c.double_p(21).then(lambda value: c.render(text=str(value)))


with subtest('Coroutine function as a hook'):
    t.get_ok('/hooked').status_is(200).content_is('hooked')
    wait_until(lambda: hooked)
    is_deeply_ok(hooked, ['after_dispatch'], 'hook ran to its end')

with subtest('Coroutine function as a helper'):
    t.get_ok('/helper/await').status_is(200).content_is('42')
    t.get_ok('/helper/then').status_is(200).content_is('42')
    promise = app.build_controller().double_p(1)
    isa_ok(promise, Pyjo.Promise.object, 'right class')
    promise.then(results.append).wait()
    is_ok(results[-1], 2, 'right result')


# Top-level await
# Not in Mojolicious: Python awaits in a coroutine only, which runs as a promise
@Pyjo.Promise.coroutine
async def top_level():
    is_ok(await Pyjo.Promise.resolve('works'), 'works', 'top-level await resolved')
    is_deeply_ok(list(await Pyjo.Promise.resolve('just', 'works')), ['just', 'works'], 'top-level await resolved')
    try:
        await Pyjo.Promise.reject('works too')
    except Exception as e:
        like_ok(str(e), r'works too', 'top-level await rejected')


top_level().wait()

done_testing()
