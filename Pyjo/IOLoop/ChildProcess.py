"""
Pyjo.IOLoop.ChildProcess - Non-blocking child process
======================================================
::

    from Pyjo.IOLoop.ChildProcess import ChildProcess

    child = ChildProcess()
    child.spawn(['ls', '-l'])

    # Or import the module, as in Google Python Style Guide

    import Pyjo.IOLoop.ChildProcess

    # Run a program, with its output and its exit status
    child = Pyjo.IOLoop.ChildProcess.new()
    child.on('spawn', lambda child: child.stdout.on('read', lambda stream, chunk: print(chunk)))
    child.on('close', lambda child, code, signal: print(f'Exited with {code}'))
    child.on('error', lambda child, err: print(f"Can't run: {err}"))
    child.spawn(['ls', '-l'])

    # Write to its standard input, and end it
    child = Pyjo.IOLoop.ChildProcess.new().spawn(['sort'])
    child.stdout.on('read', lambda stream, chunk: print(chunk))
    child.stdin.write(b'b\\na\\n')
    child.stdin.close_gracefully()

    # Its output as a promise, also in a coroutine
    child = Pyjo.IOLoop.ChildProcess.new()
    child.run_p(['ls', '-l']).then(lambda code, out, err: print(out))

    # Start reactor if necessary
    if not child.reactor.is_running:
        child.reactor.start()

:mod:`Pyjo.IOLoop.ChildProcess` runs a program in a process of its own, as
``CGI`` programs and command line tools are, with its standard input, output
and error as pipes that the reactor watches, as
:mod:`Pyjo.IOLoop.Stream` objects, without blocking the event loop. It runs
the program, not a function of Python, as :mod:`Pyjo.IOLoop.Subprocess` does
in a fork of the process.

The process is reaped by the reactor, which checks for its end with a timer,
and at once when its output and its error have ended, as most programs end
them when they exit. The end of the interpreter kills and reaps the processes
that are left, and closes their pipes.

The child of a fork leaves the processes of its parent to it: it closes its
copies of their pipes, and neither reaps them nor emits their events, which
the parent does.

The reactors of Windows watch sockets only, as :func:`select.select` of
Windows does, so a thread copies each pipe of a process there to a socket
pair, whose other end is the stream that the reactor reads or writes. A
process of Windows has no signals of POSIX: :meth:`~Pyjo_IOLoop_ChildProcess.kill`
terminates it, with the exit code ``1``.

Events
------

:mod:`Pyjo.IOLoop.ChildProcess` inherits all events from
:mod:`Pyjo.EventEmitter` and can emit the following new ones.

close
~~~~~
::

    child.on('close', lambda child, code, signal: ...)

Emitted once the process has exited and its output and its error have ended,
with its exit code, or the signal that terminated it, after the event
``exit``. ::

    child.on('close', lambda child, code, signal: print(f'Process {child.pid} closed with {code}'))

error
~~~~~
::

    child.on('error', lambda child, err: ...)

Emitted if the program could not be run, as one that does not exist. ::

    child.on('error', lambda child, err: print(f'Error: {err}'))

exit
~~~~
::

    child.on('exit', lambda child, code, signal: ...)

Emitted once the process has exited, with its exit code, or ``None`` and the
signal that terminated it. Its output and its error may not have ended yet.
::

    child.on('exit', lambda child, code, signal: print(f'Process {child.pid} exited with {code}'))

spawn
~~~~~
::

    child.on('spawn', lambda child: ...)

Emitted once the process has been spawned, before its output and its error
are read, so that the subscribers of this event get all of them. ::

    child.on('spawn', lambda child: print(f'Running process {child.pid}'))

See also
--------

:mod:`Pyjoyment`, https://mojolicious.org.

Inspired by `child_process <https://nodejs.org/api/child_process.html>`_ of
Node.js, as Mojolicious runs no programs in its event loop.

Classes
-------
"""

import Pyjo.EventEmitter
import Pyjo.Exception
import Pyjo.IOLoop
import Pyjo.IOLoop.Stream
import Pyjo.Reactor

import atexit
import builtins
import os
import signal as signals
import socket
import subprocess
import sys
import threading
import weakref

from collections.abc import Mapping, Sequence
from typing import IO, Any, Literal, Self


type Anything = builtins.object

# The child processes that have not closed yet, with the process that started them, which the end of the interpreter
# kills and reaps, with their pipes, as Python warns of a process that still runs when it frees its object. A process
# stays until it closes, also after it has been reaped, as its output and its error, which a process that it has
# started can keep open, are read until their end, and nothing else may refer to it, as an application that is done
# with its output
_running: dict['Pyjo_IOLoop_ChildProcess', int] = {}

# The delay of the next check for the end of a process, which grows to the longest one
_DELAYS = (0, 0.01, 0.02, 0.05, 0.1)

# What a standard stream of a process is, as stdio of Node.js
type Stdio = Literal['pipe', 'inherit', 'ignore']

_STDIO: dict[str, int | None] = {'pipe': subprocess.PIPE, 'inherit': None, 'ignore': subprocess.DEVNULL}


# The standard input, output and error of a process for Popen, of one value for all of them or of three
def _stdio(stdio: Stdio | Sequence[Stdio]) -> tuple[int | None, int | None, int | None]:
    values = [stdio] * 3 if isinstance(stdio, str) else list(stdio)
    if len(values) != 3 or any(value not in _STDIO for value in values):
        raise ValueError(f'stdio is pipe, inherit or ignore, or three of them, not {stdio!r}')
    stdin, stdout, stderr = (_STDIO[value] for value in values)
    return stdin, stdout, stderr


# A pipe of a process that the reactor watches itself, as on POSIX
def _nonblocking(pipe: IO[bytes]) -> IO[bytes]:
    os.set_blocking(pipe.fileno(), False)
    return pipe


# Not in Node.js: the reactors of Windows watch sockets only, as select of Windows does, so a thread copies the output or
# the error of a process to a socket pair, whose other end the reactor reads, and closes it at the end of the pipe
def _output_socket(pipe: IO[bytes]) -> socket.socket:
    ours, theirs = socket.socketpair()
    ours.setblocking(False)

    def copy() -> None:
        try:
            while data := pipe.read(65536):
                theirs.sendall(data)
        except OSError:
            pass
        finally:
            theirs.close()
            pipe.close()

    threading.Thread(target=copy, name='Pyjo.IOLoop.ChildProcess output', daemon=True).start()
    return ours


# Not in Node.js: the input of a process of Windows, which a thread copies from a socket pair, whose other end the reactor
# writes, and closes once the reactor has closed its end, or once the process has closed its own
def _input_socket(pipe: IO[bytes]) -> socket.socket:
    ours, theirs = socket.socketpair()
    ours.setblocking(False)

    def copy() -> None:
        try:
            while data := theirs.recv(65536):
                pipe.write(data)
        except OSError:
            pass
        finally:
            pipe.close()
            theirs.close()

    threading.Thread(target=copy, name='Pyjo.IOLoop.ChildProcess input', daemon=True).start()
    return ours


# Not in Node.js: Windows has no process group that a signal kills, and a job, which the processes that a process starts
# join, terminates them with it, also when it has ended before them, as a process group does elsewhere; a detached
# process starts suspended, so that a process that it starts at once joins the job too
_NEW_PROCESS_GROUP = 0x00000200
_SUSPENDED = 0x00000004

if sys.platform == 'win32':
    import ctypes

    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    _kernel32.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    _kernel32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

    # NtResumeProcess resumes the threads of a process, its one thread of a process that starts suspended, as
    # psutil.Process.resume does on Windows
    _ntdll = ctypes.WinDLL('ntdll')
    _ntdll.NtResumeProcess.argtypes = (wintypes.HANDLE,)
    _ntdll.NtResumeProcess.restype = ctypes.c_long

    # PROCESS_SET_QUOTA and PROCESS_TERMINATE, which AssignProcessToJobObject needs, and PROCESS_SUSPEND_RESUME
    _ASSIGN = 0x0100 | 0x0001
    _RESUME = 0x0800


def _job(pid: int) -> int | None:
    if sys.platform != 'win32' or not (job := _kernel32.CreateJobObjectW(None, None)):
        return None
    process = _kernel32.OpenProcess(_ASSIGN, False, pid)
    assigned = bool(process) and bool(_kernel32.AssignProcessToJobObject(job, process))
    if process:
        _kernel32.CloseHandle(process)
    if not assigned:
        _kernel32.CloseHandle(job)
        return None
    return job


def _resume(pid: int) -> bool:
    if sys.platform != 'win32':
        return True
    if not (process := _kernel32.OpenProcess(_RESUME, False, pid)):
        return False
    resumed = _ntdll.NtResumeProcess(process) >= 0
    _kernel32.CloseHandle(process)
    return resumed


class Error(Pyjo.Exception.object):
    """
    The exception of ``check`` of :meth:`~Pyjo_IOLoop_ChildProcess.run_p` and
    of :class:`Pyjo.Steps.Command` for a program that has not exited with
    ``0``, as :exc:`subprocess.CalledProcessError` of :mod:`subprocess`. ::

        try:
            await Pyjo.IOLoop.ChildProcess.new().run_p(['git', 'fetch'], check=True)
        except Pyjo.IOLoop.ChildProcess.Error as e:
            print(e.message, e.err.decode())

    The message has the name of the program with its exit code or its signal,
    as ``git: exit code 128`` or ``git: signal SIGTERM``, and neither its
    arguments nor its output, which can be long or confidential.
    """

    def __init__(
        self,
        message: Anything = None,
        *,
        code: int | None = None,
        signal: int | None = None,
        out: bytes = b'',
        err: bytes = b'',
    ) -> None:
        """::

            e = Pyjo.IOLoop.ChildProcess.Error.new('git: exit code 128', code=128, err=b'fatal: not a git repository')

        Construct a new :class:`Error` object.
        """
        super().__init__(message)

        self.code = code
        """::

            code = e.code

        Exit code of the process, or ``None`` if a signal terminated it.
        """

        self.signal = signal
        """::

            signal = e.signal

        Signal that terminated the process, or ``None``.
        """

        self.out = out
        """::

            out = e.out

        The whole output of the process.
        """

        self.err = err
        """::

            err = e.err

        The whole error of the process.
        """


# The exception of a program that has not exited with 0, of run_p and of Pyjo.Steps
def _failure(
    program: str | bytes | os.PathLike[str], code: int | None, signal: int | None, out: bytes, err: bytes
) -> Error:
    if signal is None:
        reason = f'exit code {code}'
    else:
        # A real-time signal has no name
        name = signals.Signals(signal).name if signal in signals.valid_signals() else ''
        reason = f'signal {name or signal}'
    return Error.new(f'{os.fsdecode(program)}: {reason}', code=code, signal=signal, out=out, err=err)


class Pyjo_IOLoop_ChildProcess(Pyjo.EventEmitter.object):
    """
    :mod:`Pyjo.IOLoop.ChildProcess` inherits all methods from
    :mod:`Pyjo.EventEmitter` and implements the following new ones.
    """

    def __init__(self, *, ioloop: Pyjo.IOLoop.object | None = None) -> None:
        """::

            child = Pyjo.IOLoop.ChildProcess.new()
            child = Pyjo.IOLoop.ChildProcess.new(ioloop=loop)

        Construct a new :mod:`Pyjo.IOLoop.ChildProcess` object.
        """
        super().__init__()

        self._check = 0
        self._detached = False
        self._ended = 0
        self._job: int | None = None
        self._outputs = 0
        self._exit_code: int | None = None
        self._ioloop: weakref.ref[Pyjo.IOLoop.object] | None = None
        self._process: subprocess.Popen[bytes] | None = None
        self._signal_code: int | None = None
        self._stderr: Pyjo.IOLoop.Stream.object | None = None
        self._stdin: Pyjo.IOLoop.Stream.object | None = None
        self._stdout: Pyjo.IOLoop.Stream.object | None = None
        self._timer: str | None = None
        if ioloop is not None:
            self.ioloop = ioloop

    @property
    def exit_code(self) -> int | None:
        """::

            code = child.exit_code

        Exit code of the process, or ``None`` if it is still running or a
        signal terminated it.
        """
        return self._exit_code

    @property
    def ioloop(self) -> Pyjo.IOLoop.object:
        """::

            loop = child.ioloop
            child.ioloop = Pyjo.IOLoop.new()

        Event loop object of the process, whose reactor watches its pipes and
        reaps it, and which the promise of :meth:`run_p` belongs to, defaults
        to the global :mod:`Pyjo.IOLoop` singleton, as
        :attr:`Pyjo.IOLoop.Subprocess.Pyjo_IOLoop_Subprocess.ioloop` does.
        Note that this attribute is weakened.
        """
        if self._ioloop is None:
            self._ioloop = weakref.ref(Pyjo.IOLoop.singleton)
        if (loop := self._ioloop()) is None:
            raise ReferenceError('weakly-referenced object no longer exists')
        return loop

    @ioloop.setter
    def ioloop(self, value: Pyjo.IOLoop.object) -> None:
        self._ioloop = weakref.ref(value)

    @property
    def pid(self) -> int | None:
        """::

            pid = child.pid

        Process id of the spawned process if available.
        """
        return self._process.pid if self._process is not None else None

    @property
    def reactor(self) -> Pyjo.Reactor.object:
        """::

            reactor = child.reactor

        Low-level event reactor, the ``reactor`` attribute value of
        :attr:`ioloop`, which a process of another reactor takes from an event
        loop of its own. ::

            # A process on a reactor of its own
            loop = Pyjo.IOLoop.new(reactor=Pyjo.Reactor.Poll.new())
            child = Pyjo.IOLoop.ChildProcess.new(ioloop=loop)
        """
        return self.ioloop.reactor

    @property
    def signal_code(self) -> int | None:
        """::

            signal = child.signal_code

        Signal that terminated the process, or ``None``.
        """
        return self._signal_code

    @property
    def stderr(self) -> Pyjo.IOLoop.Stream.object | None:
        """::

            stream = child.stderr

        :mod:`Pyjo.IOLoop.Stream` object of the standard error of the process,
        which the reactor reads without an inactivity timeout, or ``None``
        when it is not a pipe of ``stdio`` of :meth:`spawn`.
        """
        return self._stderr

    @property
    def stdin(self) -> Pyjo.IOLoop.Stream.object | None:
        """::

            stream = child.stdin

        :mod:`Pyjo.IOLoop.Stream` object of the standard input of the process,
        which the reactor writes without an inactivity timeout, and which ends
        with :meth:`~Pyjo.IOLoop.Stream.Pyjo_IOLoop_Stream.close_gracefully`.
        It closes once the process closes its end, so that a write that fails
        is no error. ``None`` when it is not a pipe of ``stdio`` of
        :meth:`spawn`.
        """
        return self._stdin

    @property
    def stdout(self) -> Pyjo.IOLoop.Stream.object | None:
        """::

            stream = child.stdout

        :mod:`Pyjo.IOLoop.Stream` object of the standard output of the
        process, which the reactor reads without an inactivity timeout, or
        ``None`` when it is not a pipe of ``stdio`` of :meth:`spawn`. ::

            # Kill a process that has been quiet for 60 seconds
            child.stdout.timeout = 60
            child.stdout.on('timeout', lambda stream: child.kill())
        """
        return self._stdout

    def kill(self, signal: int = signals.SIGTERM) -> bool:
        """::

            boolean = child.kill()
            boolean = child.kill(signal.SIGKILL)

        Send a signal to the process, ``SIGTERM`` by default, if it is still
        running, or to the processes of its group, which it may have started,
        when it has been spawned ``detached``, while any of them runs. On
        Windows, it terminates the process, or the processes of its job when
        it has been spawned ``detached``, whatever the signal.
        """
        if (process := self._process) is None:
            return False
        # Not in Node.js: the job of a process of Windows, which TerminateJobObject terminates with the processes that it
        # has started
        if sys.platform == 'win32':
            if self._job is not None and _kernel32.TerminateJobObject(self._job, 1):
                return True
            if process.poll() is not None:
                return False
            process.kill()
            return True
        if self._detached:
            try:
                os.killpg(process.pid, signal)

            # No process of the group, or only the process that has exited and has not been reaped yet, for which macOS
            # gives EPERM
            except (ProcessLookupError, PermissionError):
                return False
            return True
        if process.poll() is not None:
            return False
        process.send_signal(signal)
        return True

    def run_p(
        self,
        args: Sequence[str | bytes | os.PathLike[str]],
        *,
        input: bytes = b'',
        check: bool = False,
        **options: Any,
    ) -> Any:
        """::

            promise = child.run_p(['ls', '-l'])
            promise = child.run_p(['sort'], input=b'b\\na\\n', cwd='/tmp')
            promise = child.run_p(['git', 'fetch'], check=True)

        Same as :meth:`spawn`, with the options of :meth:`spawn`, but writes
        ``input`` to the standard input of the process and ends it, and
        returns a :mod:`Pyjo.Promise` object of the event loop of :attr:`ioloop`,
        which is fulfilled with the exit code, ``None`` for a signal, and the
        whole output and error of the process as :mod:`Pyjo.String.Bytes`
        objects once it closes, or rejected if the program could not be run. Its
        :meth:`Pyjo.Promise.Pyjo_Promise.cancel` kills the process. ::

            # The output of a program in a coroutine
            code, out, err = await Pyjo.IOLoop.ChildProcess.new().run_p(['git', 'log', '-1'])

        With ``check``, as the one of :func:`subprocess.run`, the promise is
        rejected with an :class:`Error` if a signal terminated the process or
        its exit code is not ``0``, so that a failure is not taken for an
        output. ::

            # "git: exit code 128"
            code, out, err = await Pyjo.IOLoop.ChildProcess.new().run_p(['git', 'log', '-1'], check=True)
        """
        # Imported here, as Pyjo.Promise uses Pyjo.IOLoop
        import Pyjo.Promise
        import Pyjo.String.Bytes

        # The cancellation kills the process, whose close settles the promise
        p = Pyjo.Promise.new(cancel=self.kill)
        p.ioloop = self.ioloop
        out: list[bytes] = []
        err: list[bytes] = []

        def close(child: Pyjo_IOLoop_ChildProcess, code: int | None, signal: int | None) -> None:
            result = Pyjo.String.Bytes.new(b''.join(out)), Pyjo.String.Bytes.new(b''.join(err))
            if check and code != 0:
                p.reject(_failure(args[0], code, signal, *result))
            else:
                p.resolve(code, *result)

        def error(child: Pyjo_IOLoop_ChildProcess, e: BaseException) -> None:
            p.reject(e)

        def output(stream: Any, chunk: bytes) -> None:
            out.append(chunk)

        def errors(stream: Any, chunk: bytes) -> None:
            err.append(chunk)

        self.once('close', close)
        self.once('error', error)
        self.spawn(args, **options)
        if (stdout := self._stdout) is not None:
            stdout.on('read', output)
        if (stderr := self._stderr) is not None:
            stderr.on('read', errors)
        if (stdin := self._stdin) is not None:
            stdin.write(input).close_gracefully()
        return p

    def spawn(
        self,
        args: Sequence[str | bytes | os.PathLike[str]],
        *,
        cwd: str | bytes | os.PathLike[str] | None = None,
        detached: bool = False,
        env: Mapping[str, str] | Mapping[bytes, bytes] | None = None,
        stdio: Stdio | Sequence[Stdio] = 'pipe',
    ) -> Self:
        """::

            child = child.spawn(['ls', '-l'])
            child = child.spawn(['php-cgi', 'index.php'], cwd='/var/www', env={'REDIRECT_STATUS': '200'})
            child = child.spawn(['make', 'all'], detached=True)
            child = child.spawn(['python', 't/test.py'], stdio=['inherit', 'pipe', 'inherit'])

        Run a program, the first of ``args``, with the others as its
        arguments, in the directory ``cwd`` and with the environment ``env``,
        the ones of this process by default. With ``detached``, the process
        runs in a session of its own, as the leader of a process group, as
        ``detached`` of Node.js, so that :meth:`kill` signals the processes
        that it starts too, and a signal of the terminal of this process, as
        of Ctrl-C, does not reach it. The events ``spawn`` or ``error`` are
        emitted in the next tick of the reactor, so that the ones that are
        subscribed after the call get them too, and the output and the error
        are read from the event ``spawn`` on.

        ``stdio``, as ``stdio`` of Node.js, is what the standard input, output
        and error of the process are, one for all of them or a sequence of
        three: ``'pipe'``, a pipe of :attr:`stdin`, :attr:`stdout` or
        :attr:`stderr`, by default, ``'inherit'``, the one of this process, as
        a terminal, and ``'ignore'``, ``os.devnull``. The process closes once
        it has exited and the ones of its output and its error that are pipes
        have ended.
        """
        reactor = self.reactor
        stdin_, stdout_, stderr_ = _stdio(stdio)
        windows = sys.platform == 'win32'
        # Not in Node.js: a process of Windows that is detached starts suspended in a process group of its own, which
        # Ctrl-C of the console does not reach, and joins a job before it runs, so that a process that it starts at once
        # joins the job too; Windows has no sessions
        try:
            self._process = process = subprocess.Popen(
                args,
                bufsize=0,
                cwd=cwd,
                env=env,
                start_new_session=detached and not windows,
                creationflags=_NEW_PROCESS_GROUP | _SUSPENDED if windows and detached else 0,
                stdin=stdin_,
                stdout=stdout_,
                stderr=stderr_,
            )
        except OSError as e:
            return self._later('error', e)
        if windows and detached:
            self._job = _job(process.pid)
            if not _resume(process.pid):
                self.kill()
        self._detached = detached
        _running[self] = os.getpid()
        _register()

        # The output and the error that are pipes, until their end, which the end of the process usually is, read from
        # the event spawn on
        self._outputs = 0
        for name, handle in (('_stdout', process.stdout), ('_stderr', process.stderr)):
            if handle is None:
                continue
            stream = _Output(_output_socket(handle) if windows else _nonblocking(handle))
            stream.reactor = reactor
            stream.timeout = 0
            stream.on('close', self._closed)
            setattr(self, name, stream)
            self._outputs += 1

        # The input, which the reactor writes without reading
        if process.stdin is not None:
            self._stdin = stdin = _Input(_input_socket(process.stdin) if windows else _nonblocking(process.stdin))
            stdin.reactor = reactor
            stdin.timeout = 0
            stdin.start()

        self._wait(_DELAYS[-1])
        ref = weakref.ref(self)

        # The output and the error are read once the subscribers of the event spawn can read them, as a reactor may
        # read before the next tick
        def spawned(reactor: Any) -> None:
            if (child := ref()) is None or child._process is None:
                return
            for stream in (child._stdout, child._stderr):
                if isinstance(stream, _Output):
                    stream.begin()
            child.emit('spawn')

        reactor.next_tick(spawned)
        return self

    # The output or the error of the process has ended, so that it has likely exited
    def _closed(self, stream: Any) -> None:
        if (process := self._process) is None:
            return
        self._ended += 1
        if self._ended < self._outputs:
            return
        if process.returncode is not None:
            return self._emit_close()
        self._check = 0
        self._wait(_DELAYS[0])

    # The process of the parent of a fork, whose pipes the child closes, without the events of its end, as Popen.poll
    # gives the exit code 0 for a process that is not a child of the process that calls it
    def _leave(self) -> None:
        # The poll of a process that is not a child gives it the exit code 0, so that Popen does not warn that it still
        # runs when it is freed
        if (process := self._process) is not None:
            self._process = None
            process.poll()
        if (timer := self._timer) is not None:
            self._timer = None
            # An event loop that is gone has no timer to remove, and the pipes are closed all the same
            if self._ioloop is not None and (loop := self._ioloop()) is not None:
                loop.reactor.remove(timer)
        for stream in (self._stdin, self._stdout, self._stderr):
            if stream is not None:
                stream.close()

    def _emit_close(self) -> None:
        _running.pop(self, None)
        self._close_job()
        self.emit('close', self._exit_code, self._signal_code)

    def _close_job(self) -> None:
        if sys.platform == 'win32' and (job := self._job) is not None:
            self._job = None
            _kernel32.CloseHandle(job)

    def _later(self, name: str, *args: Any) -> Self:
        ref = weakref.ref(self)

        def emit(reactor: Any) -> None:
            if (child := ref()) is not None:
                child.emit(name, *args)

        self.reactor.next_tick(emit)
        return self

    # The end of the process
    def _poll(self, reactor: Any) -> None:
        self._timer = None
        if (process := self._process) is None:
            return
        if (code := process.poll()) is None:
            self._check = min(self._check + 1, len(_DELAYS) - 1)
            return self._wait(_DELAYS[self._check])

        # The input that the process can read no more
        if (stdin := self._stdin) is not None:
            stdin.close()
        if code < 0:
            self._signal_code = -code
        else:
            self._exit_code = code
        self.emit('exit', self._exit_code, self._signal_code)
        if self._ended >= self._outputs:
            self._emit_close()

    def _wait(self, after: float) -> None:
        reactor = self.reactor
        if self._timer is not None:
            reactor.remove(self._timer)
        self._timer = reactor.timer(after, self._poll)


# The output or the error of a process, which the reactor reads from the event spawn on, and which keeps whether it is
# paused until then
class _Output(Pyjo.IOLoop.Stream.object):
    _begun = False

    def begin(self) -> None:
        self._begun = True
        paused, self._paused = self._paused, False
        super().start()
        if paused:
            super().stop()

    def start(self) -> None:
        if self._begun:
            return super().start()
        self._paused = False

    def stop(self) -> None:
        if self._begun:
            return super().stop()
        self._paused = True


# The standard input of a process, which the reactor writes and does not read, so that it closes when a write fails,
# where a stream finds an error when it reads
class _Input(Pyjo.IOLoop.Stream.object):
    def start(self) -> None:
        super().start()
        self.stop()

    # A hang-up or an error of the pipe, which a reactor of poll reports also when it watches for nothing, as the
    # process has closed its end
    def _read_handle(self) -> None:
        self.close()

    def _write(self) -> None:
        handle = self._handle
        if len(self._buffer):
            try:
                written = (
                    handle.send(self._buffer) if hasattr(handle, 'send') else os.write(handle.fileno(), self._buffer)
                )
            except (BlockingIOError, InterruptedError):
                return

            # The process has closed its end
            except OSError:
                return self.close()
            self._written += written
            chunk = bytes(self._buffer[:written])
            del self._buffer[:written]
            self.emit('write', chunk)._again()

        if not len(self._buffer):
            self.emit('drain')
        if self.is_writing:
            return
        if self._graceful:
            return self.close()
        if self._handle is not None:
            self.reactor.watch(self._handle, False, False)


# The child of a fork leaves the processes of its parent, before its event loop reads their pipes. The handler is
# registered when a process is spawned, after the one of the reactor, which os.register_at_fork calls first, so that the
# reactor has left the loop of the parent, as a loop of epoll shares its state with the parent
_registered = False


def _register() -> None:
    global _registered
    if not _registered and hasattr(os, 'register_at_fork'):
        _registered = True
        os.register_at_fork(after_in_child=_after_fork_in_child)


def _after_fork_in_child() -> None:
    pid = os.getpid()
    for child, owner in list(_running.items()):
        if owner != pid:
            del _running[child]
            try:
                child._leave()  # pyright: ignore[reportPrivateUsage]
            except Exception:
                pass


# The processes that are left, killed and reaped, of this process, not of the one that forked it
@atexit.register
def _kill() -> None:
    pid = os.getpid()
    for child, owner in list(_running.items()):
        if owner != pid or (process := child._process) is None:  # pyright: ignore[reportPrivateUsage]
            continue
        if process.poll() is None:
            # Windows has no SIGKILL, and kill terminates the process all the same
            child.kill() if sys.platform == 'win32' else child.kill(signals.SIGKILL)
        process.wait()
        child._close_job()  # pyright: ignore[reportPrivateUsage]
        for stream in (child.stdin, child.stdout, child.stderr):
            if stream is not None:
                stream.close()
    _running.clear()


new = Pyjo_IOLoop_ChildProcess.new
object = Pyjo_IOLoop_ChildProcess
ChildProcess = Pyjo_IOLoop_ChildProcess
