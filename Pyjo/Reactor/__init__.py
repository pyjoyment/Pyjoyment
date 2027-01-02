"""
Pyjo.Reactor - Low-level event reactor base class
=================================================
::

    from Pyjo.Reactor import Reactor

    class MyEventLoop(Reactor):
        def again(self, id, after=None): ...
        def io(self, handle, cb): ...
        @property
        def is_running(self): ...
        def next_tick(self, cb): ...
        def one_tick(self): ...
        def recurring(self, after, cb): ...
        def remove(self, remove): ...
        def reset(self): ...
        def start(self): ...
        def stop(self): ...
        def timer(self, after, cb): ...
        def watch(self, handle, read, write): ...

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Reactor

    class MyEventLoop(Pyjo.Reactor.object):
        def again(self, id, after=None): ...
        def io(self, handle, cb): ...
        @property
        def is_running(self): ...
        def next_tick(self, cb): ...
        def one_tick(self): ...
        def recurring(self, after, cb): ...
        def remove(self, remove): ...
        def reset(self): ...
        def start(self): ...
        def stop(self): ...
        def timer(self, after, cb): ...
        def watch(self, handle, read, write): ...

:mod:`Pyjo.Reactor` is an abstract base class for low-level event reactors,
like :mod:`Pyjo.Reactor.Asyncio`.

Events
------

:mod:`Pyjo.Reactor` inherits all events from :mod:`Pyjo.EventEmitter` and can
emit the following new ones.

error
~~~~~
::

    reactor.on('error', lambda reactor, err: ...)

Emitted for exceptions caught in callbacks, fatal if unhandled. Note that if
this event is unhandled or fails it might kill your program, so you need to be
careful. ::

    reactor.on('error', lambda reactor, err: print(f'Something very bad happened: {err}'))

Alternative reactors
--------------------

:mod:`Pyjo.Reactor` is a namespace that other distributions can add reactors
to, and the ``PYJO_REACTOR`` environment variable selects one for
:mod:`Pyjo.IOLoop`. A reactor on another implementation of the asyncio event
loop, like uvloop, is a subclass of :mod:`Pyjo.Reactor.Asyncio`, and one on
an event loop that is not asyncio's, like the ones of Trio or gevent,
implements the methods of :mod:`Pyjo.Reactor`.

A reactor is a module named ``Pyjo.Reactor.<Name>``, with a function ``new``
that constructs it and the class as ``object``, as the modules of Pyjoyment
have them. ::

    # Pyjo/Reactor/MyLoop.py of another distribution
    import Pyjo.Reactor.Asyncio

    import asyncio
    import selectors

    class Pyjo_Reactor_MyLoop(Pyjo.Reactor.Asyncio.object):
        def new_loop(self):
            return asyncio.SelectorEventLoop(selectors.SelectSelector())

    new = Pyjo_Reactor_MyLoop.new
    object = Pyjo_Reactor_MyLoop

The distribution contains the module and no ``__init__.py`` of ``Pyjo`` or
``Pyjo.Reactor``: those of Pyjoyment have the base class and keep the
namespace open with :func:`pkgutil.extend_path`, and another one would
replace them when both are installed in the same directory. Its package
depends on Pyjoyment and holds only the files of its own reactor::

    Pyjo/
        Reactor/
            MyLoop.py

The reactor is found when the distribution is installed next to Pyjoyment or
in another directory of :data:`sys.path`, and the environment variable
selects it::

    PYJO_REACTOR=Pyjo.Reactor.MyLoop

Context variables
-----------------

A callback of a reactor runs in the context of :mod:`contextvars` in which it
is given to :meth:`~Pyjo_Reactor.io`, :meth:`~Pyjo_Reactor.next_tick`,
:meth:`~Pyjo_Reactor.recurring` or :meth:`~Pyjo_Reactor.timer`, as a callback of
:mod:`asyncio` does, and a coroutine of :meth:`~Pyjo_Reactor.run_coroutine` in
a copy of the one that starts it, as a task. A callback that runs many times
gets a copy of its context each time, so that a variable that it sets is not
there the next time. A reactor of another distribution takes the context with
:func:`contextvars.copy_context` in these methods, and calls the callback with
its ``run``.

See also
--------

:mod:`Pyjoyment`, https://mojolicious.org.

Ported from `Mojo::Reactor <https://github.com/mojolicious/mojo/blob/v9.49/lib/Mojo/Reactor.pm>`_
of Mojolicious 9.49.
"""

import Pyjo.EventEmitter

from Pyjo.Loader import load_class

import builtins
import collections
import concurrent.futures
import contextvars
import os
import signal
import sys
import threading
import types
import weakref

from collections.abc import Awaitable, Callable, Coroutine, Generator
from pkgutil import extend_path
from typing import Any, Protocol, Self


type Anything = builtins.object


class HasFileno(Protocol):
    def fileno(self) -> int: ...


# A handle to watch: an object with a fileno() method, or a file descriptor
type Handle = HasFileno | int

# A callback of an I/O watcher gets the reactor and whether the handle is writable
type IOCallback = Callable[[Any, bool], Anything]

# A callback of a timer gets the reactor
type TimerCallback = Callable[[Any], Anything]


# Not in Mojolicious: what the futures of concurrent.futures and asyncio have in common
class Future[T](Protocol):
    def add_done_callback(self, fn: Callable[[Any], Anything], /) -> None: ...

    def cancel(self) -> bool: ...

    def cancelled(self) -> bool: ...

    def done(self) -> bool: ...

    def exception(self) -> BaseException | None: ...

    def result(self) -> T: ...

    def set_exception(self, exception: BaseException, /) -> None: ...

    def set_result(self, result: T, /) -> None: ...


_DETECTED: dict[str, str] = {}

# Not in Mojolicious: a namespace that other distributions can add reactors to
__path__ = extend_path(__path__, __name__)


# Not in Mojolicious: Perl has no cancellation of an async sub, whose promise waits on
class CancelledError(BaseException):
    """
    Exception raised in a coroutine that :meth:`Pyjo_Reactor.run_coroutine` of
    the base class runs, where it waits, when it is cancelled, as
    :class:`asyncio.CancelledError` is raised in a task of :mod:`asyncio`, so
    that ``except Exception`` does not catch it, and its ``finally`` blocks
    run.
    """


class Pyjo_Reactor(Pyjo.EventEmitter.object):
    """
    :mod:`Pyjo.Reactor` inherits all methods from :mod:`Pyjo.EventEmitter` and
    implements the following new ones.
    """

    # Not in Mojolicious: the cancellation of a coroutine, whose promise is not reported when nothing handles it
    cancellations: tuple[type[BaseException], ...] = (CancelledError,)
    """::

        classes = reactor.cancellations

    The exceptions that a coroutine gets when it is cancelled, also by the
    reactor at its close. A promise that is rejected with one of them is not
    reported as an unhandled rejected promise, as nothing has failed, the way
    :mod:`asyncio` reports no task that is cancelled. Defaults to
    :class:`CancelledError`. ::

        class Pyjo_Reactor_MyLoop(Pyjo.Reactor.Poll.object):
            cancellations = (Pyjo.Reactor.CancelledError, myloop.Cancelled)
    """

    # Not in Mojolicious: the frames of an event loop, below which a finalizer defers its cleanup
    event_loop_modules: tuple[str, ...] = ()
    """::

        modules = reactor.event_loop_modules

    The names of the modules of the event loop that the reactor runs on, as
    ``('trio',)``, whose code a finalizer of the garbage collector may
    interrupt. The cleanup of a stream, a server or a user agent that is freed
    in a frame of such a module, or of a module of a class of the reactor,
    waits for the next tick of the reactor, so that it does not change the
    structures that the event loop is changing. Defaults to ``()``. ::

        class Pyjo_Reactor_MyLoop(Pyjo.Reactor.Poll.object):
            event_loop_modules = ('myloop',)
    """

    def __init__(self) -> None:
        super().__init__()
        # Not in Mojolicious: the thread that made the reactor, where it runs
        self._thread = threading.get_ident()

        # Not in Mojolicious: the coroutines that run_coroutine runs, which wait for promises, and the steps that run_p of
        # Pyjo.Steps runs, which only these promises refer to otherwise, through the objects that they wait for, which
        # the reactor refers to weakly, in a cycle that the garbage collector would free, as the reactor of asyncio keeps
        # its tasks
        self._coroutines: set[Coroutine[Any, Any, Any] | Generator[Any, Any, Any]] = set()
        _ALL.add(self)

    def again(self, id: str, after: float | None = None) -> None:
        """::

            reactor.again(id)
            reactor.again(id, 0.5)

        Restart timer and optionally change the invocation time. Meant to be
        overloaded in a subclass. Note that this method requires an active
        timer.
        """
        raise NotImplementedError('Method "again" not implemented by subclass')

    # Not in Mojolicious: what awaiting a promise of Pyjoyment waits on
    def awaitable(self, promise: Any) -> Awaitable[None]:
        """::

            awaitable = reactor.awaitable(promise)

        Return what ``await promise`` waits on, which completes when the
        promise is fulfilled or rejected. The base class gives one that
        :meth:`run_coroutine` drives, without asyncio, and a reactor of an event
        loop gives one of its loop, so that a promise can be awaited in the
        tasks of that loop.
        """
        return _Awaitable(promise)

    # Not in Mojolicious: Perl has no event loop that its libraries could find running; _get_running_loop and
    # _set_running_loop are in __all__ of asyncio.events, for the implementations of event loops, and asyncio is not
    # imported for a reactor without it, as no loop of asyncio runs before it is
    def blocking[**P, R](self, cb: Callable[P, R], *args: P.args, **kwargs: P.kwargs) -> R:
        """::

            result = reactor.blocking(cb, *args, **kwargs)

        Call blocking code and return what it returns, as an application of
        ``WSGI`` or a query of a database, which holds the event loop until it
        returns, with no running loop of :mod:`asyncio` in the thread while it
        runs, and the one before after it, also when it raises an exception,
        so that a library that refuses to block in a running event loop of
        :mod:`asyncio`, as the ORM of Django, which raises
        ``SynchronousOnlyOperation``, or a blocking request of
        :mod:`Pyjo.UserAgent`, runs. It is the loop of
        :mod:`Pyjo.Reactor.Asyncio`, or another one that runs in the thread,
        as of a reactor of Twisted on :mod:`asyncio`.
        """
        if (asyncio := sys.modules.get('asyncio')) is None or (loop := asyncio.events._get_running_loop()) is None:
            return cb(*args, **kwargs)
        asyncio.events._set_running_loop(None)
        try:
            return cb(*args, **kwargs)
        finally:
            asyncio.events._set_running_loop(loop)

    # Not in Mojolicious: Perl has no event loop of the language that its libraries could need
    def coroutine_error(self, error: BaseException, hint: str | None = None) -> BaseException:
        """::

            error = reactor.coroutine_error(error)
            error = reactor.coroutine_error(error, 'let it await trio.sleep in place of asyncio.sleep')

        The exception to reject a coroutine with that raised ``error``: a
        :class:`RuntimeError` that names the module of the reactor, as
        ``PYJO_REACTOR`` takes it, with ``error`` as its cause, for the error of
        :mod:`asyncio`, or of anyio, that no event loop of asyncio runs, and
        any other ``error`` as it is. The hint says what to do instead, and
        points to :mod:`Pyjo.Reactor.Asyncio` and the promises of Pyjoyment by
        default. :meth:`run_coroutine` of the base class calls it, and so does
        a reactor of another event loop than the one of asyncio that overrides
        it, with a hint that names what a coroutine awaits there.
        """
        # The error of a coroutine that awaits another one has the hint already
        if '_asyncio_hint' in vars(error) or not _needs_asyncio(error):
            return error
        # The frames of the error of asyncio, as Pyjo.Exception takes those of the exception itself
        wrapped = RuntimeError(
            f'{type(self).__module__} runs no event loop of asyncio, which the coroutine needs ({error}): '
            + (_ASYNCIO_HINT if hint is None else hint)
        ).with_traceback(error.__traceback__)
        wrapped.__cause__ = error
        vars(wrapped)['_asyncio_hint'] = True
        return wrapped

    # Not in Mojolicious: how a coroutine runs as a promise, as Mojo's async sub
    def run_coroutine(
        self, coro: Coroutine[Any, Any, Any], resolve: Callable[[Any], Anything], reject: Callable[[Any], Anything]
    ) -> Callable[[], None] | None:
        """::

            cancel = reactor.run_coroutine(coro, resolve, reject)

        Run a coroutine and call ``resolve`` with what it returns or
        ``reject`` with the exception it raises. The base class runs it at
        once, until it waits for a promise, as Mojo runs an ``async sub``,
        and continues it when the promise is fulfilled or rejected, so that it
        can await the promises of Pyjoyment without asyncio, and keeps it
        until it ends, as the reactor of asyncio keeps its tasks. A reactor of an
        event loop runs it as a task of its loop, where it can await anything
        of that loop.

        A coroutine that the base class runs and that needs the event loop of
        :mod:`asyncio`, as one that calls :func:`asyncio.sleep` or
        :func:`asyncio.create_task`, or an application of Starlette that runs a
        synchronous endpoint with anyio, is rejected with a
        :class:`RuntimeError`, or a :class:`TypeError` for what it waits for,
        that names the module of the reactor, as ``PYJO_REACTOR`` takes it,
        and points to :mod:`Pyjo.Reactor.Asyncio`, with the error of asyncio
        as its cause. ::

            # Pyjo.Reactor.Poll runs no event loop of asyncio, which the coroutine needs (no running event loop): ...
            async def main():
                await asyncio.sleep(0.01)

            Pyjo.Reactor.Poll.new().run_coroutine(main(), print, print)

        It returns a function that cancels the coroutine, which gets the
        exception of the cancellation of the reactor where it waits, as
        :class:`CancelledError` of the base class, and cancels the promise
        that it waits for, as with :meth:`Pyjo.Promise.Pyjo_Promise.cancel`,
        or ``None`` for a reactor that cannot cancel it. ::

            # Cancel the coroutine, whose finally blocks run
            cancel = reactor.run_coroutine(main(), resolve, reject)
            cancel()
        """

        runner = _Runner(self, self._coroutines, coro, resolve, reject)
        runner.step()
        return runner.cancel

    # Not in Mojolicious: the coroutine of a subscriber, which Mojo runs as an async sub, at once
    def run_subscriber(
        self, coro: Coroutine[Any, Any, Any], resolve: Callable[[Any], Anything], reject: Callable[[Any], Anything]
    ) -> Callable[[], None] | None:
        """::

            cancel = reactor.run_subscriber(coro, resolve, reject)

        Same as :meth:`run_coroutine`, for the coroutine of a subscriber of an
        event or of a hook, which runs at once until it first waits, as Mojo
        runs an ``async sub``, so that it reads what the event gives it while
        it is there, as a hook of ``after_dispatch`` the transaction, which the
        server destroys once the hook returns. The base class and
        :mod:`Pyjo.Reactor.Asyncio` run every coroutine so, and a reactor of
        an event loop that starts a task later runs the first step of such a
        coroutine itself.
        """
        return self.run_coroutine(coro, resolve, reject)

    @classmethod
    def detect(cls) -> str:
        """::

            name = Pyjo.Reactor.detect()

        Detect and load the best reactor implementation available, will try
        the value of the ``PYJO_REACTOR`` environment variable or
        :mod:`Pyjo.Reactor.Asyncio`, and return the name of its module. ::

            # Instantiate best reactor implementation available
            reactor = sys.modules[Pyjo.Reactor.detect()].new()
        """
        # Left out from Mojolicious: Mojo::Reactor::EV, as asyncio is the event loop
        default = 'Pyjo.Reactor.Asyncio'
        tried = os.environ.get('PYJO_REACTOR') or default
        # Not in Mojolicious: the error of the default reactor, which may not load, as asyncio without SYSTEMROOT on
        # Windows, where Mojo::Reactor::Poll always does; the first one, as a module that failed is not imported again
        if tried not in _DETECTED:
            _DETECTED[tried] = default if (e := load_class(tried)) else tried
            if tried == default and isinstance(e, Exception):
                raise e
        if isinstance(e := load_class(_DETECTED[tried]), Exception):
            raise e
        return _DETECTED[tried]

    # Not in Mojolicious: a future that a promise turns into
    def future(self) -> Future[Any]:
        """::

            future = reactor.future()

        Return a new future, which :meth:`Pyjo.Promise.Pyjo_Promise.to_future`
        turns a promise into. The base class gives a
        :class:`concurrent.futures.Future`, which needs no event loop and
        can be waited for in another thread, and a reactor of an event loop
        gives one of its loop, so that it can be awaited in the tasks of that
        loop.
        """
        return concurrent.futures.Future()

    def io(self, handle: Handle, cb: IOCallback) -> Self:
        """::

            reactor = reactor.io(handle, cb)

        Watch handle for I/O events, invoking the callback whenever handle
        becomes readable or writable. Meant to be overloaded in a subclass. ::

            # Callback will be executed twice if handle becomes readable and writable
            reactor.io(handle, lambda reactor, writable: print('Handle is writable' if writable else 'Handle is readable'))
        """
        raise NotImplementedError('Method "io" not implemented by subclass')

    @property
    def is_running(self) -> bool:
        """::

            boolean = reactor.is_running

        Check if reactor is running. Meant to be overloaded in a subclass.
        """
        raise NotImplementedError('Method "is_running" not implemented by subclass')

    def next_tick(self, cb: TimerCallback) -> None:
        """::

            none = reactor.next_tick(cb)

        Execute callback as soon as possible, but not before returning or other
        callbacks that have been registered with this method, always returns
        ``None``. Meant to be overloaded in a subclass.
        """
        raise NotImplementedError('Method "next_tick" not implemented by subclass')

    def one_tick(self) -> None:
        """::

            reactor.one_tick()

        Run reactor until an event occurs. Note that this method can recurse
        back into the reactor, so you need to be careful. Meant to be
        overloaded in a subclass. ::

            # Don't block longer than 0.5 seconds
            id = reactor.timer(0.5, lambda reactor: None)
            reactor.one_tick()
            reactor.remove(id)
        """
        raise NotImplementedError('Method "one_tick" not implemented by subclass')

    def recurring(self, after: float, cb: TimerCallback) -> str:
        """::

            id = reactor.recurring(0.25, cb)

        Create a new recurring timer, invoking the callback repeatedly after a
        given amount of time in seconds. Meant to be overloaded in a subclass.
        """
        raise NotImplementedError('Method "recurring" not implemented by subclass')

    def remove(self, remove: Handle | str) -> bool:
        """::

            boolean = reactor.remove(handle)
            boolean = reactor.remove(id)

        Remove handle or timer. Meant to be overloaded in a subclass.
        """
        raise NotImplementedError('Method "remove" not implemented by subclass')

    def reset(self) -> None:
        """::

            reactor.reset()

        Remove all handles and timers. Meant to be overloaded in a subclass.
        """
        raise NotImplementedError('Method "reset" not implemented by subclass')

    def start(self) -> None:
        """::

            reactor.start()

        Start watching for I/O and timer events, this will block until
        :meth:`stop` is called. Note that some reactors stop automatically if
        there are no events being watched anymore. Meant to be overloaded in a
        subclass. ::

            # Start reactor only if it is not running already
            if not reactor.is_running:
                reactor.start()
        """
        raise NotImplementedError('Method "start" not implemented by subclass')

    def stop(self) -> None:
        """::

            reactor.stop()

        Stop watching for I/O and timer events. Meant to be overloaded in a
        subclass.
        """
        raise NotImplementedError('Method "stop" not implemented by subclass')

    def timer(self, after: float, cb: TimerCallback) -> str:
        """::

            id = reactor.timer(0.5, cb)

        Create a new timer, invoking the callback after a given amount of time
        in seconds. Meant to be overloaded in a subclass.
        """
        raise NotImplementedError('Method "timer" not implemented by subclass')

    def watch(self, handle: Handle, read: bool, write: bool) -> Self:
        """::

            reactor = reactor.watch(handle, readable, writable)

        Change I/O events to watch handle for with true and false values.
        Meant to be overloaded in a subclass. Note that this method requires an
        active I/O watcher. ::

            # Watch only for readable events
            reactor.watch(handle, True, False)

            # Watch only for writable events
            reactor.watch(handle, False, True)

            # Watch for readable and writable events
            reactor.watch(handle, True, True)

            # Pause watching for events
            reactor.watch(handle, False, False)
        """
        raise NotImplementedError('Method "watch" not implemented by subclass')

    # Not in Mojolicious: run the cleanups that finalizers deferred at the next tick, in a way that is safe in the middle
    # of what the reactor does, as the garbage collector runs a finalizer there
    def _wake(self) -> None:
        pass

    # Not in Mojolicious: whether the reactor can stop for an INT where it is safe, which a reactor of another event loop
    # leaves to it
    def _interruptible(self) -> bool:
        return False

    # Not in Mojolicious: an INT that came while the reactor runs, from the handler of the signal, so in the middle of
    # anything; true when the reactor will stop for it, false where KeyboardInterrupt can be raised at once
    def _interrupt(self) -> bool:
        return False

    # The attribute that _interrupt sets, for the reactors that do not call the constructor of this class
    _interrupted = False


# Not in Mojolicious: the INT of Ctrl-C while an event loop runs. The default handler of Python raises KeyboardInterrupt
# between any two instructions: in a finalizer, Python ignores it and the signal is lost, in a step of a coroutine it goes
# into its task, which reports it as never retrieved, and inside asyncio it leaves a task that nothing runs anymore, which
# the end of the program waits for. So as asyncio.Runner does, a handler of its own remembers the signal, and the
# reactor stops for it before KeyboardInterrupt is raised here, where nothing else runs; a second INT raises it at once,
# for a callback that blocks. Only the default handler is replaced, as the one of an application or a server knows
# better, and only in the main thread, where Python runs the handlers. With hold, an INT waits for the end of the block
# also before and after the event loop runs in it, while a promise and its coroutine are made and freed
class _Interrupts:
    # The blocks that run, one in another, as of a blocking request with a loop of its own in a callback
    _running: 'list[_Interrupts]' = []

    def __init__(self, reactor: Pyjo_Reactor, hold: bool = False) -> None:
        self._reactor = reactor
        self._hold = self._holding = hold
        self._active = self._pending = False
        # A child of a fork in a callback has the handler too, but does not run the event loop
        self._pid = os.getpid()

    def __enter__(self) -> None:
        if threading.current_thread() is not threading.main_thread() or not self._reactor._interruptible():  # pyright: ignore[reportPrivateUsage]
            return
        handler = signal.getsignal(signal.SIGINT)
        if handler is not _interrupted and handler is not signal.default_int_handler:
            return
        if self._hold and self._reactor.is_running:
            return
        self._active = self._holding = True
        self._running.append(self)
        if handler is not _interrupted:
            try:
                signal.signal(signal.SIGINT, _interrupted)
            except ValueError:
                # An interpreter of its own, as of concurrent.interpreters, has no signals
                self._active = False
                self._running.remove(self)
                return

        # An INT that came before the event loop runs, which would not stop for it
        self._holding = self._hold
        if any(block._holding and block._pending for block in self._running) or self._pending:
            self._leave()
            raise KeyboardInterrupt

    def __exit__(
        self, type: type[BaseException] | None, value: BaseException | None, traceback: types.TracebackType | None
    ) -> None:
        if not self._active:
            return
        self._leave()
        if self._pending and not isinstance(value, KeyboardInterrupt):
            raise KeyboardInterrupt

    def _interrupt(self, signum: int, frame: types.FrameType | None) -> None:
        if not self._pending and self._pid == os.getpid():
            self._pending = self._reactor._interrupt() or self._holding  # pyright: ignore[reportPrivateUsage]
            if self._pending:
                return
        signal.default_int_handler(signum, frame)

    def _leave(self) -> None:
        self._holding = True
        self._running.remove(self)
        if not self._hold:
            self._reactor._interrupted = False  # pyright: ignore[reportPrivateUsage]

        # The handler that a callback has set stays
        if not self._running and signal.getsignal(signal.SIGINT) is _interrupted:
            signal.signal(signal.SIGINT, signal.default_int_handler)


def _interrupted(signum: int, frame: types.FrameType | None) -> None:
    if len(running := _Interrupts._running):  # pyright: ignore[reportPrivateUsage]
        running[-1]._interrupt(signum, frame)  # pyright: ignore[reportPrivateUsage]
    else:
        signal.default_int_handler(signum, frame)


# Not in Mojolicious: the cleanups of the finalizers that the garbage collector ran in the middle of what an event loop
# does, as a socket that an object closes there, or an acceptor that it removes, changes the structures that the event
# loop or asyncio are changing; Perl runs a finalizer where the last reference goes, at the end of a statement. Each
# thread has its own, which the reactors of the thread run
_DEFERRED: dict[int | None, collections.deque[Callable[[], Anything]]] = {}

# The reactors that run the deferred cleanups
_ALL: 'weakref.WeakSet[Pyjo_Reactor]' = weakref.WeakSet()


# The reactor is the one of the object, none for an object without one
def _finalize(  # pyright: ignore[reportUnusedFunction]
    cb: Callable[[], Anything], reactor: Pyjo_Reactor | None = None
) -> None:
    # The cleanup runs at once, as Mojo's DESTROY runs, unless the garbage collector interrupted the code of an event
    # loop, in a frame of Pyjo.IOLoop, of a reactor or of its event loop, below the finalizer that calls it, or
    # ran in another thread than the one of the reactor of the object, the main one for an object without a reactor, as
    # a thread of name resolution, while that thread may be in the middle of what its event loop does, which the frames
    # of this thread do not show
    thread = threading.main_thread().ident if reactor is None else reactor._thread  # pyright: ignore[reportPrivateUsage]
    if threading.get_ident() == thread:
        prefixes = _prefixes()
        # The frame below the finalizer, none when the interpreter frees the object outside of any code
        frame = sys._getframe(1).f_back  # pyright: ignore[reportPrivateUsage]
        while frame is not None and not frame.f_code.co_filename.startswith(prefixes):
            frame = frame.f_back
        if frame is None:
            cb()
            return
    _DEFERRED.setdefault(thread, collections.deque()).append(cb)
    for reactor in list(_ALL):
        if reactor._thread == thread:  # pyright: ignore[reportPrivateUsage]
            reactor._wake()  # pyright: ignore[reportPrivateUsage]


def _drain(every: bool = False) -> None:  # pyright: ignore[reportUnusedFunction]
    # The cleanups of the thread, or of every thread, as at the end of the interpreter; they fail as a finalizer fails,
    # without an exception
    queues = list(_DEFERRED.values()) if every else [_DEFERRED.get(threading.get_ident())]
    for queue in queues:
        while queue:
            try:
                cb = queue.popleft()
            except IndexError:
                break
            try:
                cb()
            except Exception:
                pass


def _prefixes() -> tuple[str, ...]:
    # The directories of Pyjo.IOLoop and of the reactors of Pyjoyment, the modules of the classes of the reactors, also
    # of other distributions, which are not there when one of them is installed editable, and the modules of their
    # event loops that are loaded, a package as its directory
    pyjo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    prefixes = {os.path.join(pyjo, 'IOLoop') + os.sep, os.path.join(pyjo, 'Reactor') + os.sep}
    for cls in {type(reactor) for reactor in list(_ALL)}:
        for base in cls.__mro__:
            if issubclass(base, Pyjo_Reactor) and (file := _file(sys.modules.get(base.__module__))):
                prefixes.add(file)
        for name in cls.event_loop_modules:
            if (module := sys.modules.get(name)) is not None and (file := _file(module)):
                prefixes.add(os.path.dirname(file) + os.sep if hasattr(module, '__path__') else file)
    return tuple(prefixes)


def _file(module: types.ModuleType | None) -> str | None:
    # As it is, as the frames of its code have it
    file = getattr(module, '__file__', None)
    return file if isinstance(file, str) else None


# Not in Mojolicious: a coroutine that run_coroutine of the base class runs, in no reference cycle once it has ended, so
# that its promise is freed with the last reference, and its rejection that nothing handles is reported then, or once the
# garbage collector runs on Python 3.12, whose traceback keeps the frames that called the coroutine
class _Runner:
    def __init__(
        self,
        reactor: Pyjo_Reactor,
        coroutines: set[Coroutine[Any, Any, Any] | Generator[Any, Any, Any]],
        coro: Coroutine[Any, Any, Any],
        resolve: Callable[[Any], Anything],
        reject: Callable[[Any], Anything],
    ) -> None:
        self.reactor = reactor
        self.coroutines = coroutines
        self.coro = coro
        self.resolve = resolve
        self.reject = reject
        # The context of contextvars of the coroutine, as of a task of asyncio
        self.context = contextvars.copy_context()
        # What the coroutine waits for, whose settling resumes it unless it was cancelled meanwhile
        self.waiting: Any = None
        coroutines.add(coro)

    def cancel(self) -> None:
        if (waiting := self.waiting) is None:
            return
        self.step(CancelledError())
        if callable(canceller := getattr(waiting, 'cancel', None)):
            canceller()

    def step(self, error: BaseException | None = None) -> None:
        coro, module = self.coro, type(self.reactor).__module__
        self.waiting = None
        try:
            waiting = self.context.run(coro.send, None) if error is None else self.context.run(coro.throw, error)
        except StopIteration as e:
            self.coroutines.discard(coro)
            self.resolve(e.value)
            return
        except (Exception, CancelledError) as e:
            self.coroutines.discard(coro)
            # The traceback starts in the coroutine, as the frame of this method refers to the promise
            self.reject(self.reactor.coroutine_error(e.with_traceback(e.__traceback__ and e.__traceback__.tb_next)))
            return
        then = getattr(waiting, 'then', None)
        if not callable(then):
            self.coroutines.discard(coro)
            coro.close()
            # None is the bare yield of asyncio.sleep(0), and a future of asyncio has _asyncio_future_blocking
            if waiting is None or hasattr(waiting, '_asyncio_future_blocking'):
                self.reject(
                    TypeError(
                        f'{module} cannot wait for {waiting!r}, as the coroutine waits in the '
                        + f'event loop of asyncio: {_ASYNCIO_HINT}'
                    )
                )
            else:
                self.reject(TypeError(f'{module} cannot wait for {waiting!r}'))
            return
        self.waiting = waiting

        def resume(*values: Any) -> None:
            if self.waiting is waiting:
                self.step()

        then(resume, resume)


# What the base class gives to await: it waits for the promise itself
class _Awaitable:
    def __init__(self, promise: Any) -> None:
        self.promise = promise

    def __await__(self) -> Generator[Any, Any, None]:
        yield self.promise


_ASYNCIO_HINT = (
    'run the coroutine on Pyjo.Reactor.Asyncio, the default reactor, which PYJO_REACTOR selects, or let it await '
    + 'only the promises of Pyjoyment, as Pyjo.Promise.timer in place of asyncio.sleep'
)

# The packages whose errors of a missing event loop of asyncio get the hint, as anyio, which Starlette runs a
# synchronous endpoint with, and sniffio, which anyio used before
_ASYNCIO_PACKAGES = frozenset(('asyncio', 'anyio', 'sniffio'))


def _needs_asyncio(error: BaseException) -> bool:
    # A RuntimeError of no running loop, or the AttributeError of the primitives of asyncio.locks and asyncio.Queue
    # on the loop that is None, raised in a frame of these packages while no loop of asyncio runs, so that an error of
    # the application, or asyncio.QueueEmpty, is left as it is; get_running_loop and current_task of asyncio, which
    # are of C, raise it in the frame of their caller
    if not isinstance(error, (RuntimeError, AttributeError)) or (tb := error.__traceback__) is None:
        return False
    if (asyncio := sys.modules.get('asyncio')) is not None and asyncio.events._get_running_loop() is not None:
        return False
    if type(error) is RuntimeError and str(error) == 'no running event loop':
        return True
    while tb.tb_next is not None:
        tb = tb.tb_next
    return str(tb.tb_frame.f_globals.get('__name__', '')).partition('.')[0] in _ASYNCIO_PACKAGES


detect = Pyjo_Reactor.detect
new = Pyjo_Reactor.new
object = Pyjo_Reactor
Reactor = Pyjo_Reactor
