import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Reactor.Asyncio
import Pyjo.Reactor.Poll
import Pyjo.Util

from Pyjo.File import tempdir
from Pyjo.Test import *

import os
import signal
import subprocess
import sys
import textwrap
import threading
import warnings


# A reactor of another distribution that waits in an event loop of its own leaves the INT to it
if not Pyjo.IOLoop.singleton.reactor._interruptible():
    plan(skip_all='the reactor leaves INT to its event loop')

# The handler of a program that has none of its own, which the harness may have left ignored
signal.signal(signal.SIGINT, signal.default_int_handler)


def interrupt(*args):
    signal.raise_signal(signal.SIGINT)


def interrupted(cb):
    try:
        cb()
    except KeyboardInterrupt:
        return True
    return False


# What a script prints, and its exit status
def run(script, *args):
    file = tempdir().child('script.py').spew(textwrap.dedent(script))
    path = os.pathsep.join(p for p in (os.getcwd(), os.environ.get('PYTHONPATH')) if p)
    process = subprocess.run(
        [sys.executable, str(file), *args],
        env={**os.environ, 'PYTHONPATH': path},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=60,
    )
    return process.stdout, process.returncode


with subtest('The event loop stops after the callback, and can be started again'):
    events = []

    def callback(loop):
        interrupt()
        events.append('end of callback')

    Pyjo.IOLoop.timer(0, callback)
    id = Pyjo.IOLoop.timer(60, lambda loop: None)
    ok(interrupted(Pyjo.IOLoop.start), 'KeyboardInterrupt')
    is_deeply_ok(events, ['end of callback'], 'callback has ended')
    ok(not Pyjo.IOLoop.is_running(), 'not running')
    ok(signal.getsignal(signal.SIGINT) is signal.default_int_handler, 'handler of before')
    Pyjo.IOLoop.remove(id)

    Pyjo.IOLoop.timer(0.01, lambda loop: events.append('again'))
    Pyjo.IOLoop.timer(0.02, lambda loop: loop.stop())
    Pyjo.IOLoop.start()
    is_ok(events[-1], 'again', 'runs until it is stopped')

with subtest('The event loop waits'):
    id = Pyjo.IOLoop.timer(60, lambda loop: None)
    if sys.platform == 'win32':
        skip('no signal for a thread on Windows', 1)
    else:
        main = threading.main_thread().ident
        thread = threading.Timer(0.2, lambda: signal.pthread_kill(main, signal.SIGINT))
        start = Pyjo.Util.steady_time()
        thread.start()
        interrupted(Pyjo.IOLoop.start)
        thread.join()
        ok(Pyjo.Util.steady_time() - start < 10, 'wakes up')
    Pyjo.IOLoop.remove(id)

with subtest('One tick'):
    Pyjo.IOLoop.timer(0, interrupt)
    ok(interrupted(Pyjo.IOLoop.one_tick), 'KeyboardInterrupt')
    ok(signal.getsignal(signal.SIGINT) is signal.default_int_handler, 'handler of before')

with subtest('In a finalizer'):

    class Finalizer:
        def __del__(self):
            interrupt()

    def callback(loop):
        Finalizer()

    if sys.implementation.name == 'pypy':
        skip('PyPy calls a finalizer later', 1)
    else:
        Pyjo.IOLoop.timer(0, callback)
        id = Pyjo.IOLoop.timer(5, lambda loop: loop.stop())
        ok(interrupted(Pyjo.IOLoop.start), 'KeyboardInterrupt')
        Pyjo.IOLoop.remove(id)

with subtest('A second one interrupts a callback'):
    events = []

    def callback(loop):
        interrupt()
        events.append('first')
        interrupt()
        events.append('second')

    Pyjo.IOLoop.timer(0, callback)
    ok(interrupted(Pyjo.IOLoop.start), 'KeyboardInterrupt')
    is_deeply_ok(events, ['first'], 'callback interrupted')
    ok(signal.getsignal(signal.SIGINT) is signal.default_int_handler, 'handler of before')

with subtest('A promise'):

    async def forever():
        interrupt()
        await Pyjo.Promise.timer(60)

    with warnings.catch_warnings(record=True) as warn:
        warnings.simplefilter('always')
        promise = Pyjo.Promise.timer(0).then(lambda: forever())
        ok(interrupted(promise.wait), 'KeyboardInterrupt')
        promise.cancel()
        promise.catch(lambda *reason: None).wait()
        del promise
        is_deeply_ok([str(w.message) for w in warn], [], 'no warnings')
    ok(signal.getsignal(signal.SIGINT) is signal.default_int_handler, 'handler of before')

with subtest('An event loop in a callback of another'):
    inner = Pyjo.IOLoop.new()
    running = []
    Pyjo.IOLoop.timer(0, lambda loop: (running.append(inner.is_running), loop.stop()))
    Pyjo.IOLoop.start()

    # As the one of asyncio, which is running for every reactor of the thread
    if running[0]:
        skip('the reactor does not nest event loops', 2)
    else:
        inner.timer(0, interrupt)
        inner.timer(60, lambda loop: None)
        events = []

        def callback(loop):
            events.append(interrupted(inner.start))
            events.append(signal.getsignal(signal.SIGINT) is not signal.default_int_handler)
            loop.stop()

        Pyjo.IOLoop.timer(0, callback)
        Pyjo.IOLoop.start()
        is_deeply_ok(events, [True, True], 'only the inner one is interrupted')
        ok(signal.getsignal(signal.SIGINT) is signal.default_int_handler, 'handler of before')
        inner.reset()

with subtest('A handler of the application'):
    signals = []

    def handler(signum, frame):
        signals.append(signum)

    signal.signal(signal.SIGINT, handler)
    try:
        Pyjo.IOLoop.timer(0, interrupt)
        Pyjo.IOLoop.timer(0.01, lambda loop: loop.stop())
        ok(not interrupted(Pyjo.IOLoop.start), 'no KeyboardInterrupt')
        is_deeply_ok(signals, [signal.SIGINT], 'handler called')
        ok(signal.getsignal(signal.SIGINT) is handler, 'handler kept')
    finally:
        signal.signal(signal.SIGINT, signal.default_int_handler)

    # One that is set while the event loop runs
    Pyjo.IOLoop.timer(0, lambda loop: signal.signal(signal.SIGINT, handler))
    Pyjo.IOLoop.timer(0.01, lambda loop: loop.stop())
    Pyjo.IOLoop.start()
    ok(signal.getsignal(signal.SIGINT) is handler, 'handler kept')
    signal.signal(signal.SIGINT, signal.default_int_handler)

with subtest('A child of a fork'):
    if not hasattr(os, 'fork'):
        skip('no os.fork', 1)
    else:
        codes = []

        def callback(loop):
            pid = os.fork()
            if not pid:
                try:
                    interrupt()
                except KeyboardInterrupt:
                    os._exit(3)
                os._exit(0)
            codes.append(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))
            loop.stop()

        Pyjo.IOLoop.timer(0, callback)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            Pyjo.IOLoop.start()
        is_deeply_ok(codes, [3], 'KeyboardInterrupt at once')

with subtest('A thread'):
    results = []

    def main():
        Pyjo.IOLoop.timer(0, lambda loop: loop.stop())
        Pyjo.IOLoop.start()
        results.append(signal.getsignal(signal.SIGINT))
        Pyjo.IOLoop.reset()

    thread = threading.Thread(target=main)
    thread.start()
    thread.join()
    ok(results == [signal.default_int_handler], 'runs without a handler')

with subtest('A reactor that waits in an event loop of its own'):

    class Own(Pyjo.Reactor.Poll.object):
        def _interruptible(self):
            return False

    loop = Pyjo.IOLoop.new(reactor=Own())
    events = []

    def callback(loop):
        interrupt()
        events.append('end of callback')

    loop.timer(0, callback)
    ok(interrupted(loop.start), 'KeyboardInterrupt')
    is_deeply_ok(events, [], 'at once')
    loop.reset()

    class Ticking(Pyjo.Reactor.Poll.object):
        def one_tick(self):
            super().one_tick()

    ok(not Ticking()._interruptible(), 'one_tick of its own')

with subtest('No warnings at the end of the program'):
    output, code = run(
        """
        import Pyjo.Iterator

        import signal


        async def numbers():
            for number in range(3):
                if number == 1:
                    signal.raise_signal(signal.SIGINT)
                yield number


        try:
            for number in Pyjo.Iterator.new(numbers()):
                print(number)
        except KeyboardInterrupt:
            print('interrupted')
        """
    )
    is_ok(output, '0\ninterrupted\n', 'in a step of a coroutine')
    is_ok(code, 0, 'ends')

    output, code = run(
        """
        import Pyjo.Iterator

        import signal


        class Source:
            def __aiter__(self):
                return self

            def __anext__(self):
                signal.raise_signal(signal.SIGINT)
                return self.next()

            async def next(self):
                return 1


        try:
            for number in Pyjo.Iterator.new(Source()):
                print(number)
        except KeyboardInterrupt:
            print('interrupted')
        """
    )
    is_ok(output, 'interrupted\n', 'before the coroutine has its promise')
    is_ok(code, 0, 'ends')

    output, code = run(
        """
        import Pyjo.IOLoop
        import Pyjo.Promise

        import signal


        @Pyjo.Promise.coroutine
        async def main():
            try:
                await Pyjo.Promise.timer(0.01)
                signal.raise_signal(signal.SIGINT)
                await Pyjo.Promise.timer(60)
            finally:
                print('cancelled')


        promise = main()
        try:
            Pyjo.IOLoop.start()
        except KeyboardInterrupt:
            print('interrupted')
        """
    )
    like_ok(output, r'\Ainterrupted\n(cancelled\n)?\Z', 'in a coroutine that nothing waits for')
    is_ok(code, 0, 'ends')

with subtest('A promise has no finalizer, only its rejection'):
    ok(not hasattr(Pyjo.Promise.object, '__del__'), 'no finalizer')

done_testing()
