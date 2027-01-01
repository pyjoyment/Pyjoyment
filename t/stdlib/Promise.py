import Pyjo.EventEmitter
import Pyjo.Exception
import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Reactor
import Pyjo.Reactor.Asyncio
import Pyjo.Reactor.Poll

from Pyjo.Test import *

import asyncio
import concurrent.futures
import gc
import os
import subprocess
import sys
import time
import warnings


# The tests of asyncio need the reactor of asyncio, whatever PYJO_REACTOR says
Pyjo.IOLoop.singleton.reactor = Pyjo.Reactor.Asyncio.new()

with subtest('await in an asyncio task'):

    async def main():
        got = [
            await Pyjo.Promise.resolve('one'),
            await Pyjo.Promise.resolve('a', 'b'),
            await Pyjo.Promise.resolve(),
            await Pyjo.Promise.timer(0.01, 'timer'),
        ]
        try:
            await Pyjo.Promise.reject(KeyError('key'))
        except KeyError as e:
            got.append(type(e).__name__)
        try:
            await Pyjo.Promise.reject('reason', 'more')
        except Pyjo.Exception.object as e:
            got.append(e.message)
        return got

    # A SelectorEventLoop, as the ProactorEventLoop that asyncio.run makes on Windows cannot watch handles
    is_deeply_ok(
        asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop),
        ['one', ('a', 'b'), None, 'timer', 'KeyError', 'reason'],
        'values, tuple, None, and exceptions',
    )

with subtest('asyncio.gather'):

    async def gather():
        return await asyncio.gather(Pyjo.Promise.timer(0.01, 'promise'), asyncio.sleep(0, 'coroutine'))

    is_deeply_ok(
        asyncio.run(gather(), loop_factory=asyncio.SelectorEventLoop),
        ['promise', 'coroutine'],
        'promises and coroutines together',
    )

with subtest('A coroutine with asyncio in a promise'):

    @Pyjo.Promise.coroutine
    async def slow(value):
        await asyncio.sleep(0.01)
        return await Pyjo.Promise.timer(0.01, value)

    got = []
    slow('done').then(got.append).wait()
    is_deeply_ok(got, ['done'], 'wait runs the loop until the task is done')

    @Pyjo.Promise.coroutine
    async def nothing():
        await asyncio.sleep(0)

    got = []
    nothing().then(lambda *values: got.append(values)).wait()
    is_deeply_ok(got, [()], 'None is no value')

    @Pyjo.Promise.coroutine
    async def fails():
        await asyncio.sleep(0)
        raise ValueError('Oops')

    got = []
    fails().catch(got.append).wait()
    isa_ok(got[0], ValueError, 'rejected with the exception')

with subtest('A coroutine without asyncio'):
    code = """
import asyncio, Pyjo.Promise

@Pyjo.Promise.coroutine
async def twice(value):
    first = await Pyjo.Promise.timer(0.01, value)
    return first * 2

@Pyjo.Promise.coroutine
async def foreign():
    await asyncio.sleep(0)

got = []
twice(21).then(got.append).wait()
foreign().catch(lambda e: got.append(type(e).__name__)).wait()
print(got)
"""
    env = dict(os.environ, PYJO_REACTOR='Pyjo.Reactor.Poll')
    result = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True)
    is_ok(result.stdout, "[42, 'TypeError']\n", 'promises of Pyjoyment only')

with subtest('wait and for of Pyjo.Iterator inside asyncio.run'):
    code = """
import asyncio, Pyjo.IOLoop, Pyjo.Iterator, Pyjo.Promise

async def main():
    got = [Pyjo.IOLoop.is_running()]
    promise = Pyjo.Promise.timer(0.01, 'timer')
    promise.wait()
    got.append('wait returned')
    try:
        promise.result()
    except RuntimeError as e:
        got.append(str(e))
    got.append(await promise)
    got.append(promise.result())
    try:
        list(Pyjo.Iterator.new([1]).map(lambda e: Pyjo.Promise.timer(0.01, e)))
    except RuntimeError as e:
        got.append(str(e))
    return got

print(asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop))
"""
    # A process of its own with a timeout, as a wait that starts the loop again and again would never return
    env = dict(os.environ, PYJO_REACTOR='Pyjo.Reactor.Asyncio')
    try:
        result = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True, timeout=60)
        output = result.stdout + result.stderr
    except subprocess.TimeoutExpired:
        output = 'timeout'
    error = 'A promise cannot be waited for in a running event loop, await it instead'
    is_ok(
        output,
        f'{[True, "wait returned", error, "timer", "timer", error]}\n',
        'the event loop of asyncio runs, wait returns at once, result of a pending promise and for fail',
    )


# The value of a promise, its exception, and the event loop that runs already
def value(loop):
    def promise(cb=None):
        promise = Pyjo.Promise.new()
        promise.ioloop = loop
        if cb is not None:
            loop.timer(0.01, lambda loop: cb(promise))
        return promise

    def reason(promise):
        try:
            promise.result()
        except Exception as e:
            return e

    is_ok(promise(lambda promise: promise.resolve('one')).result(), 'one', 'value')
    is_deeply_ok(promise(lambda promise: promise.resolve('one', 2)).result(), ('one', 2), 'several values')
    is_ok(promise(lambda promise: promise.resolve()).result(), None, 'no value')
    settled = promise().resolve('settled')
    is_deeply_ok([settled.result(), settled.result()], ['settled', 'settled'], 'settled, as many times as asked')

    with warnings.catch_warnings(record=True) as warn:
        warnings.simplefilter('always')
        error = ValueError('no')
        ok(reason(promise(lambda promise: promise.reject(error))) is error, 'exception')
        ok(reason(promise().reject(error)) is error, 'exception of a promise that is rejected already')
        err = reason(promise(lambda promise: promise.reject('Oops', 2)))
        isa_ok(err, Pyjo.Exception.object, 'exception of a reason')
        is_ok(err.message, 'Oops', 'right message')
        err = reason(promise().timeout(0.01))
        is_ok(err.message, 'Promise timeout', 'timeout')
        gc.collect()
        is_deeply_ok([str(w.message) for w in warn], [], 'handled, no warnings')

    # In a callback of the event loop
    pending = promise()
    got = []
    loop.next_tick(lambda loop: got.append(reason(pending)))
    promise(lambda promise: promise.resolve()).wait()
    like_ok(str(got[0]), r'cannot be waited for in a running event loop', 'pending while the event loop runs')
    pending.resolve()
    loop.reset()


for name, reactor in {'Asyncio': Pyjo.Reactor.Asyncio, 'Poll': Pyjo.Reactor.Poll}.items():
    with subtest(f'The value of a promise without a coroutine on {name}'):
        value(Pyjo.IOLoop.new(reactor=reactor.new()))

with subtest('Promise of a future or a task of asyncio'):

    async def futures():
        loop = asyncio.get_running_loop()
        got = [await Pyjo.Promise.new(loop.run_in_executor(None, lambda: 'executor'))]
        got.append(await Pyjo.Promise.new(asyncio.ensure_future(asyncio.sleep(0.01, 'task'))))
        future = loop.create_future()
        loop.call_later(0.01, future.set_result, ('a', 'b'))
        got.append(await Pyjo.Promise.new(future))
        failed = loop.create_future()
        failed.set_exception(KeyError('key'))
        try:
            await Pyjo.Promise.new(failed)
        except KeyError as e:
            got.append(type(e).__name__)
        cancelled = loop.create_future()
        cancelled.cancel()
        try:
            await Pyjo.Promise.new(cancelled)
        except asyncio.CancelledError as e:
            got.append(type(e).__name__)
        return got

    is_deeply_ok(
        asyncio.run(futures(), loop_factory=asyncio.SelectorEventLoop),
        ['executor', 'task', ('a', 'b'), 'KeyError', 'CancelledError'],
        'value, tuple as one value, exception and cancellation',
    )

    got = []
    Pyjo.Promise.new(Pyjo.Promise.timer(0.01, 'promise')).then(got.append).wait()
    is_deeply_ok(got, ['promise'], 'promise of a promise')

with subtest('Future of asyncio'):

    async def futures():
        future = Pyjo.Promise.timer(0.01, 'one').to_future()
        got = [isinstance(future, asyncio.Future), future.get_loop() is asyncio.get_running_loop()]
        got.append(await future)
        got.append(await asyncio.wait_for(Pyjo.Promise.timer(0.01, 'a', 'b').to_future(), 5))
        got.append(await Pyjo.Promise.resolve().to_future())
        got.append(await asyncio.gather(Pyjo.Promise.timer(0.01, 'g').to_future(), asyncio.sleep(0, 's')))
        try:
            await Pyjo.Promise.reject(KeyError('key')).to_future()
        except KeyError as e:
            got.append(type(e).__name__)
        try:
            await Pyjo.Promise.reject('reason').to_future()
        except Pyjo.Exception.object as e:
            got.append(e.message)
        done = []
        future = Pyjo.Promise.timer(0.01, 'callback').to_future()
        future.add_done_callback(lambda future: done.append(future.result()))
        await asyncio.sleep(0.05)
        got.append(done)
        return got

    is_deeply_ok(
        asyncio.run(futures(), loop_factory=asyncio.SelectorEventLoop),
        [True, True, 'one', ('a', 'b'), None, ['g', 's'], 'KeyError', 'reason', ['callback']],
        'future of the loop, values and exceptions',
    )

    with warnings.catch_warnings(record=True) as warn:
        warnings.simplefilter('always')
        promise = Pyjo.Promise.new()
        future = promise.to_future()
        future.cancel()
        promise.reject('Too late')
        Pyjo.Promise.timer(0.01).wait()
        del promise
        gc.collect()
        ok(future.cancelled(), 'cancelled future')
        is_ok(len(warn), 0, 'rejection handled by the future')

with subtest('Future of concurrent.futures without asyncio'):
    code = """
import asyncio, concurrent.futures, threading, Pyjo.Promise

future = Pyjo.Promise.timer(0.05, 'thread').to_future()
got = [type(future).__module__ + '.' + type(future).__name__]
thread = threading.Thread(target=lambda: got.append(future.result(timeout=60)))
thread.start()
Pyjo.Promise.timer(0.1).wait()
thread.join()

futures = [Pyjo.Promise.timer(0.01, 'a').to_future(), Pyjo.Promise.reject('b').to_future()]
Pyjo.Promise.timer(0.05).wait()
done, pending = concurrent.futures.wait(futures, timeout=0)
got.append((len(done), len(pending), futures[0].result(), str(futures[1].exception()).strip()))

loop = asyncio.new_event_loop()
Pyjo.Promise.new(loop.create_future()).catch(lambda e: got.append(type(e).__name__)).wait()
loop.close()

with concurrent.futures.ThreadPoolExecutor() as executor:
    Pyjo.Promise.new(executor.submit(lambda: 'pool')).then(got.append).wait()
print(got)
"""
    env = dict(os.environ, PYJO_REACTOR='Pyjo.Reactor.Poll')
    result = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True)
    is_ok(
        result.stdout,
        "['concurrent.futures._base.Future', 'thread', (2, 0, 'a', 'b'), 'TypeError', 'pool']\n",
        'waited for in another thread and with concurrent.futures, no future of asyncio, a promise of a pool',
    )

with subtest('Promise of a future of concurrent.futures'):
    got = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        Pyjo.Promise.new(executor.submit(lambda: (time.sleep(0.05), 'thread')[1])).then(got.append).wait()
        Pyjo.Promise.new(executor.submit(lambda: ('a', 'b'))).then(got.append).wait()
        Pyjo.Promise.new(executor.submit(lambda: None)).then(lambda *values: got.append(values)).wait()
        Pyjo.Promise.new(executor.submit(lambda: 1 / 0)).catch(lambda e: got.append(type(e).__name__)).wait()
        busy = executor.submit(time.sleep, 0.05)
        later = executor.submit(lambda: 'never')
        later.cancel()
        Pyjo.Promise.new(later).catch(lambda e: got.append(type(e).__name__)).wait()
    done = concurrent.futures.Future()
    done.set_result('done')
    Pyjo.Promise.new(done).then(got.append).wait()
    is_deeply_ok(
        got,
        ['thread', ('a', 'b'), (), 'ZeroDivisionError', 'CancelledError', 'done'],
        'value, tuple as one value, none, exception, cancellation and a future that is done',
    )

    async def futures():
        with concurrent.futures.ThreadPoolExecutor() as executor:
            return await Pyjo.Promise.new(executor.submit(lambda: 'awaited'))

    is_ok(asyncio.run(futures(), loop_factory=asyncio.SelectorEventLoop), 'awaited', 'awaited in a task of asyncio')


# Not in Mojolicious: the cancellation of a coroutine, on the reactor of asyncio and on the base class, of Poll
def cancellation(name: str, cancelled_error: type[BaseException]) -> None:
    with subtest(f'Cancellation of a coroutine on {name}'):
        events = []

        async def main():
            try:
                await Pyjo.Promise.timer(5)
            except Exception:
                events.append('caught as an exception')
            finally:
                events.append('finally')

        promise = Pyjo.Promise.new(main())
        Pyjo.IOLoop.timer(0.01, lambda loop: promise.cancel())
        reason = []
        promise.catch(reason.append).wait()
        is_deeply_ok(events, ['finally'], 'finally, not except Exception')
        isa_ok(reason[0], cancelled_error, 'rejected with the cancellation of the reactor')

    with subtest(f'The promise that a cancelled coroutine waits for on {name}'):
        events = []
        waiting = Pyjo.Promise.new(cancel=lambda: events.append('promise cancelled'))

        async def inner():
            try:
                # Cancelled once it waits, not after a time, which may pass before it starts
                Pyjo.IOLoop.timer(0.01, lambda loop: promise.cancel())
                await Pyjo.Promise.timer(5)
            finally:
                events.append('inner finally')

        async def outer():
            await waiting
            await Pyjo.Promise.new(inner())

        promise = Pyjo.Promise.new(outer())
        Pyjo.IOLoop.timer(0.01, lambda loop: promise.cancel())
        promise.catch(lambda e: None).wait()
        is_deeply_ok(events, ['promise cancelled'], 'cancelled')

        # A coroutine in a promise that the cancelled coroutine waits for
        events.clear()
        waiting.resolve()
        promise = Pyjo.Promise.new(outer())
        promise.catch(lambda e: None).wait()
        is_deeply_ok(events, ['inner finally'], 'cancelled too')

    with subtest(f'A coroutine that goes on after its cancellation on {name}'):

        async def main():
            try:
                await Pyjo.Promise.timer(5)
            except BaseException:
                pass
            return await Pyjo.Promise.timer(0.01, 'recovered')

        promise = Pyjo.Promise.new(main())
        Pyjo.IOLoop.timer(0.01, lambda loop: promise.cancel())
        got = []
        promise.then(got.append).wait()
        is_deeply_ok(got, ['recovered'], 'fulfilled')

    with subtest(f'Cancellation before the first step on {name}'):
        events = []

        async def main():
            events.append('started')
            await Pyjo.Promise.timer(5)

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            early = Pyjo.Promise.new(main())
            early.cancel()
            reason = []
            early.catch(reason.append).wait()
            del early
            gc.collect()
        isa_ok(reason[0], cancelled_error, 'rejected')
        is_deeply_ok([str(w.message) for w in caught], [], 'no warnings')


for reactor, cancelled_error in (
    (Pyjo.Reactor.Asyncio, asyncio.CancelledError),
    (Pyjo.Reactor.Poll, Pyjo.Reactor.CancelledError),
):
    Pyjo.IOLoop.singleton.reactor = reactor.new()
    cancellation(reactor.__name__, cancelled_error)
Pyjo.IOLoop.singleton.reactor = Pyjo.Reactor.Asyncio.new()

with subtest('warnings'):
    with warnings.catch_warnings(record=True) as warn:
        warnings.simplefilter('always')
        Pyjo.Promise.reject('Oops')
        gc.collect()
        is_ok(len(warn), 1, 'one warning')
        is_ok(warn[0].category, UserWarning, 'UserWarning')
        is_ok(str(warn[0].message), 'Unhandled rejected promise: Oops', 'message')

    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        Pyjo.Promise.reject('Ignored')
        gc.collect()
        pass_ok('warnings can be ignored')

with subtest('No warnings of a cancellation'):

    async def pending(*args):
        await Pyjo.Promise.new()

    class Interrupted(BaseException):
        pass

    # The coroutines of callbacks, whose promises nobody has, that wait when the reactor closes
    def closed(callback):
        with warnings.catch_warnings(record=True) as warn:
            warnings.simplefilter('always')
            loop = Pyjo.IOLoop.new()
            loop.reactor = Pyjo.Reactor.Asyncio.new()
            emitter = Pyjo.EventEmitter.new()
            emitter.on('event', callback)
            loop.next_tick(callback)
            loop.next_tick(lambda loop: emitter.emit('event') and None)
            loop.next_tick(lambda loop: Pyjo.Promise.new().set(ioloop=loop).resolve().then(callback) and None)
            loop.timer(0.05, lambda loop: loop.stop())
            loop.start()
            loop.reactor.close()
            del loop
            gc.collect()
        return [str(w.message) for w in warn if issubclass(w.category, UserWarning)]

    is_deeply_ok(closed(pending), [], 'coroutines cancelled at the close')

    with warnings.catch_warnings(record=True) as warn:
        warnings.simplefilter('always')
        promise = Pyjo.Promise.new(pending())
        Pyjo.IOLoop.timer(0.01, lambda loop, promise=promise: promise.cancel() and None)
        then = promise.then(lambda *values: None)
        del promise
        Pyjo.Promise.timer(0.05).wait()
        del then
        gc.collect()
        is_deeply_ok([str(w.message) for w in warn], [], 'promise of then of a cancelled coroutine')

        # Another BaseException, as pytest.fail raises one, is a failure
        Pyjo.Promise.reject(Interrupted('Interrupted'))
        gc.collect()
        is_deeply_ok([str(w.message) for w in warn], ['Unhandled rejected promise: Interrupted'], 'not a cancellation')

with subtest('Cancellation of a promise of then'):
    log = []

    def pending(name):
        return Pyjo.Promise.new(cancel=lambda: log.append(name))

    root = pending('root')
    root.then(lambda *values: None).catch(lambda err: None).lastly(lambda: None).cancel()
    is_deeply_ok(log, ['root'], 'through a chain')

    # One of two promises, the other of which still waits
    log.clear()
    root = pending('root')
    first, second = root.then(log.append), root.then(log.append)
    first.cancel()
    first.cancel()
    is_deeply_ok(log, [], 'another promise waits')
    second.cancel()
    is_deeply_ok(log, ['root'], 'nothing waits')

    # A coroutine that awaits the promise too
    log.clear()
    root = pending('root')

    async def waits():
        log.append(await root)

    waiting = Pyjo.Promise.new(waits())
    Pyjo.Promise.timer(0.01).wait()
    root.then(lambda value: None).cancel()
    is_deeply_ok(log, [], 'a coroutine waits')
    root.resolve('value')
    waiting.wait()
    is_deeply_ok(log, ['value'], 'value')

    # The promise that a handler returns, before it is called and after
    log.clear()
    promise = Pyjo.Promise.resolve().then(lambda: pending('early'))
    promise.cancel()
    Pyjo.Promise.timer(0.01).wait()
    is_deeply_ok(log, ['early'], 'cancelled before its handler')
    log.clear()
    late = pending('late')
    promise = Pyjo.Promise.resolve().then(lambda: late)
    Pyjo.Promise.timer(0.01).wait()
    is_deeply_ok(log, [], 'waits')
    promise.cancel()
    is_deeply_ok(log, ['late'], 'cancelled after its handler')

    # Settled, or without anything to cancel
    root = Pyjo.Promise.new()
    promise = root.then(lambda value: value + 1)
    promise.cancel()
    root.resolve(1)
    values = []
    promise.then(values.append).wait()
    is_deeply_ok(values, [2], 'nothing to cancel')

done_testing()
