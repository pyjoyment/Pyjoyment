"""
Pyjo.Steps - Steps of a coroutine, blocking or non-blocking
===========================================================
::

    from Pyjo.Steps import Command, Request, Sleep, Steps
    from Pyjo.UserAgent import UserAgent

    ua = UserAgent()

    async def hello():
        tx = await Request(ua.build_tx('GET', 'https://mojolicious.org'))
        await Sleep(0.5)
        code, out, err = await Command(['hostname'])
        return f"{out.decode().strip()}: {tx.result.dom().at('title').text}"

    print(Steps(hello()).run(ua))
    Steps(hello()).run_p(ua).then(lambda text: print(text)).wait()

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Steps

    # The steps of another coroutine, awaited
    async def twice():
        return [await Pyjo.Steps.Steps(hello()), await Pyjo.Steps.Steps(hello())]

:mod:`Pyjo.Steps` runs a coroutine that awaits transactions of HTTP,
programs and sleeps, blocking and non-blocking, so that the code that makes
requests and runs programs is written once, for both, as a library that a
script and an action of a server share:

* a :class:`Request` gives the transaction back with its response, or raises
  the :mod:`Pyjo.Exception` of an error of the connection;
* a :class:`Command` gives the exit code, the output and the error of the
  program, or raises the :mod:`Pyjo.Exception` of a program that cannot be
  run, and with ``check=True`` of one that fails;
* a :class:`Sleep` waits for a number of seconds;
* :class:`Steps` of another coroutine give what it returns.

A blocking request of :mod:`Pyjo.UserAgent` cannot run the event loop that
is running already, as in an action of a server, and a non-blocking one
cannot be waited for there either. The same steps run with
:meth:`~Pyjo_Steps.run` in a script and with :meth:`~Pyjo_Steps.run_p` in
the event loop.

No event loop runs the coroutine, so it awaits nothing else, not a
:mod:`Pyjo.Promise` and not a future of asyncio, which is a
:exc:`TypeError`. A generator that yields the requests, the programs and the
sleeps, and takes :class:`Steps` with ``yield from``, runs as a coroutine
does.

See also
--------

:mod:`Pyjo.UserAgent`, :mod:`Pyjo.IOLoop.ChildProcess`, :mod:`Pyjo.Promise`.

Classes
-------
"""

import Pyjo.Base
import Pyjo.Exception
import Pyjo.IOLoop
import Pyjo.IOLoop.ChildProcess
import Pyjo.Promise
import Pyjo.Reactor
import Pyjo.Transaction.HTTP
import Pyjo.UserAgent

import builtins
import contextvars
import subprocess
import time

from collections.abc import Coroutine, Generator, Mapping, Sequence
from typing import Any, Self, cast


type Anything = builtins.object


class Command(Pyjo.Base.object):
    """
    A program to run, with its arguments, what it gets on its standard input,
    its environment, the one of the process by default, and the number of
    seconds that it may run, without a limit by default. With ``check``, as
    the one of :func:`subprocess.run`, a program that a signal terminates, or
    whose exit code is not ``0``, raises a
    :class:`Pyjo.IOLoop.ChildProcess.Error`. ::

        code, out, err = await Command.new(['hostname'])
        code, out, err = await Command.new(['/opt/bin/token'], env={**os.environ, 'AUDIENCE': audience}, timeout=30)
        code, out, err = await Command.new(['git', 'log', '-1'], check=True)
    """

    def __init__(
        self,
        args: Sequence[str],
        input: bytes = b'',
        *,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
        check: bool = False,
    ) -> None:
        self.args = list(args)
        self.input = input
        self.env = dict(env) if env is not None else None
        self.timeout = timeout
        self.check = check

    def __await__(self) -> Generator[Self, Any, tuple[int | None, bytes, bytes]]:
        """::

            code, out, err = await command

        Run the program and give its exit code, ``None`` for a signal, its
        standard output and its standard error, or an exception of a program
        that runs longer than its timeout, which is killed, or, with
        ``check``, of one that fails.
        """
        return (yield self)


class Request(Pyjo.Base.object):
    """
    A transaction to start, with the user agent that starts it, or the one of
    :meth:`~Pyjo_Steps.run` by default, as one whose event ``start`` adds the
    credentials of a client to it. ::

        tx = await Request.new(ua.build_tx('GET', 'https://mojolicious.org'))
        tx = await Request.new(tx, ua)
    """

    def __init__(self, tx: Pyjo.Transaction.HTTP.object, ua: Pyjo.UserAgent.object | None = None) -> None:
        self.tx = tx
        self.ua = ua

    def __await__(self) -> Generator[Self, Any, Pyjo.Transaction.HTTP.object]:
        """::

            tx = await request

        Start the transaction and give it back with its response.
        """
        return (yield self)


class Sleep(Pyjo.Base.object):
    """
    A number of seconds to wait, as for a file that another program writes,
    or before a request is tried again. ::

        await Sleep.new(0.5)
    """

    def __init__(self, seconds: float) -> None:
        self.seconds = seconds

    def __await__(self) -> Generator[Self, Any, None]:
        """::

            await sleep

        Wait for the seconds, with :func:`time.sleep` of
        :meth:`~Pyjo_Steps.run` and with a timer of the reactor of
        :meth:`~Pyjo_Steps.run_p`, which runs the other events meanwhile.
        """
        yield self


type Operation = Request | Command | Sleep


class Pyjo_Steps[T](Pyjo.Base.object):
    """
    :mod:`Pyjo.Steps` inherits all attributes and methods from
    :mod:`Pyjo.Base` and implements the following new ones. The steps are
    of one coroutine, which they run once.
    """

    def __init__(self, steps: Coroutine[Any, Any, T] | Generator[Operation, Any, T]) -> None:
        """::

            steps = Pyjo.Steps.new(provider.fetch())

        Construct a new :mod:`Pyjo.Steps` object of a coroutine or a
        generator.
        """
        self._steps = steps

    def __await__(self) -> Generator[Operation, Any, T]:
        """::

            value = await steps

        Wait for the steps in another coroutine and give what they return.
        """
        steps = self._steps
        if isinstance(steps, Coroutine):
            return _drive(cast(Coroutine[Operation, Any, T], steps))
        return steps

    def __iter__(self) -> Generator[Operation, Any, T]:
        """::

            value = yield from steps

        Same as :meth:`__await__`, in a generator.
        """
        return self.__await__()

    def run(self, ua: Pyjo.UserAgent.object) -> T:
        """::

            value = steps.run(ua)

        Run the steps blocking, the requests with a user agent, of
        :meth:`Pyjo.UserAgent.Pyjo_UserAgent.start`, the programs of
        :func:`subprocess.run` and the sleeps of :func:`time.sleep`, and give
        what they return.
        """
        gen = self.__await__()
        value: Any = None
        error: Exception | None = None
        while True:
            try:
                op = gen.send(value) if error is None else gen.throw(error)
            except StopIteration as e:
                return cast(T, e.value)
            if unexpected := _unexpected(gen, op):
                raise unexpected
            value, error = None, None
            try:
                value = _blocking(op, ua)
            except Exception as e:
                error = e

    def run_p(self, ua: Pyjo.UserAgent.object) -> Pyjo.Promise.object:
        """::

            promise = steps.run_p(ua)

        Same as :meth:`run`, but non-blocking, with
        :meth:`Pyjo.UserAgent.Pyjo_UserAgent.start_p`,
        :meth:`Pyjo.IOLoop.ChildProcess.Pyjo_IOLoop_ChildProcess.run_p` and
        :meth:`Pyjo.Promise.Pyjo_Promise.timer`, and returns a
        :mod:`Pyjo.Promise` object.

        :meth:`Pyjo.Promise.Pyjo_Promise.cancel` of the promise raises
        :class:`Pyjo.Reactor.CancelledError` where the steps wait, which
        ``except Exception`` does not catch, so that their ``finally`` blocks
        run, closes the connection of the request that they wait for, and
        kills the program. ::

            # An action whose client is gone cancels the promise that it awaits
            async def index(c):
                c.render(text=await steps.run_p(c.ua()))
        """
        gen = self.__await__()
        # The operation that the steps wait for, none while they run and once they have ended, and the context of
        # contextvars in which they run
        waiting: list[tuple[Pyjo.Promise.object, contextvars.Context]] = []

        # As the cancellation of a coroutine of Pyjo.Reactor: the exception first, then what it waited for
        def cancel() -> None:
            if waiting:
                started, context = waiting.pop()
                context.run(step, error=Pyjo.Reactor.CancelledError())
                started.cancel()

        promise = Pyjo.Promise.new(cancel=cancel)

        # The reactor keeps the steps until they end, as run_coroutine keeps a coroutine: only the promise of their
        # operation refers to them otherwise, in a cycle that the garbage collector would free while they wait
        running = promise.ioloop.reactor._coroutines  # pyright: ignore[reportPrivateUsage]
        running.add(gen)

        def step(value: Any = None, error: BaseException | None = None) -> None:
            try:
                op = gen.send(value) if error is None else gen.throw(error)
                if unexpected := _unexpected(gen, op):
                    raise unexpected
                started = _nonblocking_p(op, ua)
            except StopIteration as e:
                running.discard(gen)
                promise.resolve(e.value)
                return
            except (Exception, Pyjo.Reactor.CancelledError) as e:
                running.discard(gen)
                promise.reject(e)
                return
            operation = started, contextvars.copy_context()
            waiting.append(operation)

            # The end of an operation that the steps do not wait for anymore, as a request that is cancelled, is ignored
            def done(value: Any = None) -> None:
                if waiting and waiting[0] is operation:
                    waiting.clear()
                    step(value)

            def failed(reason: Anything) -> None:
                if waiting and waiting[0] is operation:
                    waiting.clear()
                    step(error=_error(op, reason))

            started.then(done, failed)

        step()
        return promise


# The steps of a coroutine as a generator, which gives it what is sent and thrown in, instead of its __await__: PyPy 8.1
# throws into the iterator of __await__ of a coroutine, but not into a generator, with three arguments, in the delegation
# of await and yield from, which is a DeprecationWarning, raised in the place of the error when warnings are errors;
# yield from of that iterator here would do the same
def _drive[T](coro: Coroutine[Operation, Any, T]) -> Generator[Operation, Any, T]:
    value: Any = None
    error: BaseException | None = None
    while True:
        try:
            op = coro.send(value) if error is None else coro.throw(error)
        except StopIteration as e:
            return cast(T, e.value)
        value, error = None, None
        try:
            value = yield op
        except GeneratorExit:
            coro.close()
            raise
        except BaseException as e:
            error = e


# The error of an operation, as a Pyjo.Exception with what failed, of the reason of a rejected promise too, which is a
# string of an error of a connection, or the OSError of a program that cannot be run
def _error(op: Operation, reason: Anything) -> Exception:
    if isinstance(op, Command):
        if isinstance(reason, OSError):
            reason = reason.strerror or reason
        elif isinstance(reason, Exception):
            return reason
        return Pyjo.Exception.new(f'Cannot run {op.args[0]}: {reason}')
    if isinstance(reason, Exception):
        return reason
    # The timer of a sleep is never rejected, so the reason that is not an exception is of a request
    request = cast(Request, op)
    return Pyjo.Exception.new(f'{request.tx.req.method} {request.tx.req.url.to_str()}: {reason}')


def _timeout(op: Command) -> Pyjo.Exception.object:
    return Pyjo.Exception.new(f'Cannot run {op.args[0]}: no exit in {op.timeout:g} seconds')


# What a program that has ended gives, or the exception of check
def _result(
    op: Command, code: int | None, signal: int | None, out: bytes, err: bytes
) -> tuple[int | None, bytes, bytes]:
    if op.check and code != 0:
        raise Pyjo.IOLoop.ChildProcess._failure(op.args[0], code, signal, out, err)  # pyright: ignore[reportPrivateUsage]
    return code, out, err


# What a coroutine awaits that is not an operation, as a Pyjo.Promise or a future of asyncio, which only an event loop
# knows: the coroutine is closed and the error raised, not thrown into it, where catching the errors of a connection
# would hide it
def _unexpected(steps: Generator[Operation, Any, Any], op: Anything) -> TypeError | None:
    if isinstance(op, (Request, Command, Sleep)):
        return None
    steps.close()
    return TypeError(f'Steps await {type(op).__name__}: only a Request, a Command, a Sleep and Steps')


def _blocking(op: Operation, ua: Pyjo.UserAgent.object) -> Any:
    if isinstance(op, Sleep):
        time.sleep(op.seconds)
        return None
    if isinstance(op, Command):
        try:
            done = subprocess.run(
                op.args, input=op.input, capture_output=True, check=False, env=op.env, timeout=op.timeout
            )
        except subprocess.TimeoutExpired as e:
            raise _timeout(op) from e
        except OSError as e:
            raise _error(op, e) from e
        # A signal is a negative code of subprocess, and None of run_p of Pyjo.IOLoop.ChildProcess
        code, signal = (done.returncode, None) if done.returncode >= 0 else (None, -done.returncode)
        return _result(op, code, signal, done.stdout, done.stderr)
    tx: Pyjo.Transaction.HTTP.object = (op.ua or ua).start(op.tx)
    if (err := tx.error) and not err.get('code'):
        raise _error(op, err['message'])
    return tx


def _nonblocking_p(op: Operation, ua: Pyjo.UserAgent.object) -> Pyjo.Promise.object:
    if isinstance(op, Sleep):
        # The timer of a sleep that is cancelled would keep the event loop running
        loop = Pyjo.IOLoop.singleton
        slept = Pyjo.Promise.new(cancel=lambda: loop.remove(id))
        id = loop.timer(op.seconds, lambda loop: slept.resolve())
        return slept
    if isinstance(op, Command):
        child = Pyjo.IOLoop.ChildProcess.new()
        options: dict[str, Any] = {'env': op.env} if op.env is not None else {}
        promise: Pyjo.Promise.object = child.run_p(op.args, input=op.input, **options)
        timer: list[str] = []
        if op.timeout is not None:

            def kill(reactor: Any) -> None:
                timer.clear()
                child.kill()

            timer.append(child.reactor.timer(op.timeout, kill))

        def result(code: int | None, out: bytes, err: bytes) -> tuple[int | None, bytes, bytes]:
            if op.timeout is not None and not timer:
                raise _timeout(op)
            for id in timer:
                child.reactor.remove(id)
            return _result(op, code, child.signal_code, bytes(out), bytes(err))

        return promise.then(result)
    return (op.ua or ua).start_p(op.tx)


# Any: the type of what the steps return is not known before they are given
new = Pyjo_Steps[Any].new
object = Pyjo_Steps
Steps = Pyjo_Steps
