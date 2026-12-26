"""
Pyjo.Server.Prefork - Pre-forking non-blocking I/O HTTP and WebSocket server
============================================================================
::

    from Pyjo.Server.Prefork import Prefork

    prefork = Prefork(listen=['http://*:8080'])


    @prefork.unsubscribe('request').on('request')
    def request(prefork, tx):
        # Request
        method = tx.req.method
        path = tx.req.url.path

        # Response
        tx.res.code = 200
        tx.res.headers.content_type = 'text/plain'
        tx.res.body = f'{method} request for {path}!'.encode()

        # Resume transaction
        tx.resume()


    prefork.run()

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Server.Prefork

    prefork = Pyjo.Server.Prefork.new(listen=['http://*:8080'])


    @prefork.unsubscribe('request').on('request')
    def request(prefork, tx):
        # Request
        method = tx.req.method
        path = tx.req.url.path

        # Response
        tx.res.code = 200
        tx.res.headers.content_type = 'text/plain'
        tx.res.body = f'{method} request for {path}!'.encode()

        # Resume transaction
        tx.resume()


    prefork.run()

:mod:`Pyjo.Server.Prefork` is a full featured, UNIX optimized, pre-forking
non-blocking I/O HTTP and WebSocket server, built around the very well tested
and reliable :mod:`Pyjo.Server.Daemon`, with IPv6, TLS, SNI, UNIX domain
socket, Comet (long polling), keep-alive and multiple event loop support.
Note that the server uses signals for process management, so you should avoid
modifying signal handlers in your applications.

The workers are forks of the manager, made with :func:`os.fork`, so the
server runs where :func:`os.fork` exists, not on Windows, where
:mod:`Pyjo.Server.Prethread` has the workers in threads. Name resolution in
a thread, SOCKS5 and TLS support can be disabled with the ``PYJO_NO_NNR``,
``PYJO_NO_SOCKS`` and ``PYJO_NO_TLS`` environment variables.

The workers have metrics of their own, and a
:class:`~Pyjo.Metrics.Export.MetricReader` with
:attr:`~Pyjo.Metrics.Export.MetricReader.workers` collects the ones of all of
them, as :mod:`Pyjo.Metrics` describes in the section Workers.

Manager signals
---------------

The :mod:`Pyjo.Server.Prefork` manager process can be controlled at runtime
with the following signals.

INT, TERM
~~~~~~~~~

Shut down server gracefully. The manager and the workers close the listen
sockets, so that a new connection is refused, and the workers finish the
accepted ones, after :attr:`~Pyjo.Server.Daemon.Pyjo_Server_Daemon.shutdown_delay`,
while the workers serve as before, which the manager tells them with ``USR1``.
A second ``INT``, as of Ctrl-C pressed twice, shuts it down immediately, also
during the delay, a second ``TERM`` does nothing.

QUIT
~~~~

Shut down server immediately.

HUP
~~~

Restart the workers gracefully, or emit the event ``reload`` when it has
subscribers.

TTIN
~~~~

Increase worker pool by one.

TTOU
~~~~

Decrease worker pool by one.

Worker signals
--------------

:mod:`Pyjo.Server.Prefork` worker processes can be controlled at runtime
with the following signals.

TERM
~~~~

Stop worker gracefully, with its copies of the listen sockets closed.

USR1
~~~~

Stop worker gracefully after
:attr:`~Pyjo.Server.Daemon.Pyjo_Server_Daemon.shutdown_delay`, while it
serves as before.

QUIT
~~~~

Stop worker immediately.

The workers ignore ``INT``, which Ctrl-C sends to all the processes of the
server, and ``HUP``, as the manager stops them.

Events
------

:mod:`Pyjo.Server.Prefork` inherits all events from :mod:`Pyjo.Server.Daemon`
and can emit the following new ones.

finish
~~~~~~
::

    prefork.on('finish', lambda prefork, graceful: ...)

Emitted when the server shuts down. ::

    prefork.on('finish', lambda prefork, graceful: print('Graceful server shutdown' if graceful else 'Server shutdown'))

heartbeat
~~~~~~~~~
::

    prefork.on('heartbeat', lambda prefork, pid: ...)

Emitted when a heartbeat message has been received from a worker. ::

    prefork.on('heartbeat', lambda prefork, pid: print(f'Worker {pid} has a heartbeat'))

reap
~~~~
::

    prefork.on('reap', lambda prefork, pid: ...)

Emitted when a child process exited. ::

    prefork.on('reap', lambda prefork, pid: print(f'Worker {pid} stopped'))

ready
~~~~~
::

    prefork.on('ready', lambda prefork, pid: ...)

Emitted when a worker tells that it is ready, once the promise of
:meth:`Pyjo.App.Pyjo_App.server_started` of the application is fulfilled in
it. ::

    prefork.on('ready', lambda prefork, pid: print(f'Worker {pid} is ready'))

reload
~~~~~~
::

    prefork.on('reload', lambda prefork: ...)

Emitted when the manager gets the signal ``HUP``, in the place of the restart
of the workers. ::

    prefork.on('reload', lambda prefork: print('Reloading the configuration'))

spawn
~~~~~
::

    prefork.on('spawn', lambda prefork, pid: ...)

Emitted when a worker process is spawned. ::

    prefork.on('spawn', lambda prefork, pid: print(f'Worker {pid} started'))

wait
~~~~
::

    prefork.on('wait', lambda prefork: ...)

Emitted when the manager starts waiting for new heartbeat messages. ::

    prefork.on('wait', lambda prefork: print(f'Waiting for heartbeat messages from {prefork.workers} workers'))

See also
--------

:mod:`Pyjoyment`, https://mojolicious.org.

Ported from `Mojo::Server::Prefork <https://github.com/mojolicious/mojo/blob/v9.49/lib/Mojo/Server/Prefork.pm>`_
of Mojolicious 9.49.

Classes
-------
"""

import Pyjo.Exception
import Pyjo.File
import Pyjo.Metrics
import Pyjo.Metrics.Workers
import Pyjo.Server.Daemon

import os
import re
import select
import signal
import socket
import sys
import tempfile
import time
import traceback
import weakref

from typing import Any, NoReturn, TypedDict


class _Worker(TypedDict, total=False):
    channel: socket.socket
    force: bool
    graceful: float | None
    delayed: bool
    healthy: bool
    id: int
    management: bool
    name: str
    quit: int
    ready: bool
    time: float
    told: int


class Pyjo_Server_Prefork(Pyjo.Server.Daemon.object):
    """
    :mod:`Pyjo.Server.Prefork` inherits all methods from
    :mod:`Pyjo.Server.Daemon` and implements the following new ones.
    """

    # Not in Mojolicious: the workers are forks of the manager, which Pyjo.Server.Prethread changes
    _FORKS = True

    # Not in Mojolicious: the signals of the manager, as a class attribute, which Pyjo.Server.Prethread changes; Windows
    # has INT, TERM and BREAK of Ctrl-Break, which takes the place of QUIT
    if sys.platform == 'win32':
        _MANAGED: tuple[signal.Signals, ...] = (signal.SIGINT, signal.SIGTERM, signal.SIGBREAK)
    else:
        _MANAGED = (
            signal.SIGCHLD,
            signal.SIGHUP,
            signal.SIGINT,
            signal.SIGTERM,
            signal.SIGQUIT,
            signal.SIGTTIN,
            signal.SIGTTOU,
        )

    def __init__(
        self,
        *,
        accepts: int = 10000,
        cleanup: bool = True,
        graceful_timeout: float = 25,
        heartbeat_interval: float = 5,
        heartbeat_timeout: float = 50,
        pid_file: str | os.PathLike[str] | None = None,
        spare: int = 2,
        workers: int = 4,
        **kwargs: Any,
    ) -> None:
        """::

            prefork = Pyjo.Server.Prefork.new()
            prefork = Pyjo.Server.Prefork.new(listen=['http://*:8080'], workers=10)

        Construct a new :mod:`Pyjo.Server.Prefork` object.
        """
        super().__init__(**kwargs)

        self.accepts = accepts
        """::

            accepts = prefork.accepts
            prefork.accepts = 100

        Maximum number of connections a worker is allowed to accept, before
        stopping gracefully and then getting replaced with a newly started
        worker, passed along to :attr:`Pyjo.IOLoop.Pyjo_IOLoop.max_accepts`,
        defaults to ``10000``. Setting the value to ``0`` will allow workers to
        accept new connections indefinitely. Note that up to half of this value
        can be subtracted randomly to improve load balancing, and to make sure
        that not all workers restart at the same time.
        """

        self.cleanup = cleanup
        """::

            boolean = prefork.cleanup
            prefork.cleanup = False

        Delete :attr:`pid_file` automatically once it is not needed anymore,
        defaults to a true value.
        """

        # Unlike Mojolicious: 25 seconds, where Mojo has 120, below the 30 seconds that Kubernetes gives a container to
        # stop, so that the server forces its workers and stops by itself before it is killed
        self.graceful_timeout = graceful_timeout
        """::

            timeout = prefork.graceful_timeout
            prefork.graceful_timeout = 15

        Maximum amount of time in seconds stopping a worker gracefully may take
        before being forced, defaults to ``25``, less than the 30 seconds that
        Kubernetes gives a container to stop. Note that this value should
        usually be a little larger than the maximum amount of time you expect
        any one request to take.
        """

        self.heartbeat_interval = heartbeat_interval
        """::

            interval = prefork.heartbeat_interval
            prefork.heartbeat_interval = 3

        Heartbeat interval in seconds, defaults to ``5``.
        """

        self.heartbeat_timeout = heartbeat_timeout
        """::

            timeout = prefork.heartbeat_timeout
            prefork.heartbeat_timeout = 2

        Maximum amount of time in seconds before a worker without a heartbeat
        will be stopped gracefully, defaults to ``50``. Note that this value
        should usually be a little larger than the maximum amount of time you
        expect any one operation to block the event loop.
        """

        self.pid_file: str | os.PathLike[str] = (
            pid_file if pid_file is not None else os.path.join(tempfile.gettempdir(), 'prefork.pid')
        )
        """::

            file = prefork.pid_file
            prefork.pid_file = '/tmp/prefork.pid'

        Full path of process id file, defaults to ``prefork.pid`` in a
        temporary directory.
        """

        self.spare = spare
        """::

            spare = prefork.spare
            prefork.spare = 4

        Temporarily spawn up to this number of additional workers if there is a
        need, defaults to ``2``. This allows for new workers to be started while
        old ones are still shutting down gracefully, drastically reducing the
        performance cost of worker restarts.
        """

        self.workers = workers
        """::

            workers = prefork.workers
            prefork.workers = 10

        Number of worker processes, defaults to ``4``. A good rule of thumb is
        two worker processes per CPU core for applications that perform mostly
        non-blocking operations, blocking operations often require more and
        benefit from decreasing concurrency with
        :attr:`Pyjo.Server.Daemon.Pyjo_Server_Daemon.max_clients` (often as
        low as ``1``).
        A server with listen sockets of management has a worker of management
        too, which serves them alone, apart from these workers.
        """

        self._delayed: float | None = None
        self._finished = False
        self._graceful = False
        self._ids = 0
        self._metrics: Pyjo.Metrics.Workers.object | None = None
        self._pool: dict[int, _Worker] = {}
        self._reader: int | None = None
        self._received: int | None = None
        self._running = False
        self._saved: float = 0
        self._signals: list[int] = []
        # The workers that a signal has reaped, which are stopped in _manage, after their last heartbeats have been read,
        # so that one that stops before its heartbeat has been read does not empty the pool and shut the manager down
        self._reaped: list[int] = []
        self._wakee: socket.socket | None = None
        self._writer: int | None = None

    def check_pid(self) -> int | None:
        """::

            pid = prefork.check_pid()

        Get process id for running server from :attr:`pid_file` or delete it if
        server is not running. ::

            if not prefork.check_pid():
                print('Server is not running')
        """
        file = Pyjo.File.new(self.pid_file)
        if not os.access(file, os.R_OK):
            return None
        try:
            pid = int((file.slurp() or b'').strip())
        except ValueError:
            pid = 0

        # Running
        if pid and _alive(pid):
            return pid

        # Not running
        file.remove()
        return None

    def ensure_pid_file(self, pid: int) -> None:
        """::

            prefork.ensure_pid_file(pid)

        Ensure :attr:`pid_file` exists.
        """
        # Check if PID file already exists
        file = Pyjo.File.new(self.pid_file)
        if os.path.exists(file):
            return

        # Create PID file (without following symbolic links): O_EXCL fails when the path exists, a symbolic link included,
        # O_NOFOLLOW adds to it where the system has it, and O_BINARY, on Windows, keeps os.write from translating the line
        # feed
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)
        try:
            fd = os.open(os.fspath(file), flags, 0o644)
            try:
                os.write(fd, f'{pid}\n'.encode())
                # Not on Windows, which has no fchmod and ignores the mode of a file anyway; os.open set it elsewhere
                if hasattr(os, 'fchmod'):
                    os.fchmod(fd, 0o644)
            finally:
                os.close(fd)
        except Exception as e:
            # Unlike Mojolicious: a file that another process has created since the check is there, as during a hot
            # deployment, where the old manager creates it for the new one, which would die of the error in Mojo
            if isinstance(e, FileExistsError) and not os.path.islink(file):
                return
            err = f'Can\'t create process id file "{file}": {e}'
            self.app.log.error(err)
            raise Pyjo.Exception.new(err) from e
        self.app.log.info(f'Creating process id file "{file}"')

    @property
    def healthy(self) -> int:
        """::

            healthy = prefork.healthy

        Number of currently active worker processes with a heartbeat.
        """
        return sum(1 for w in self._pool.values() if w.get('healthy'))

    # Not in Mojolicious: the workers that are ready, which the worker of management is told
    @property
    def ready(self) -> int:
        """::

            ready = prefork.ready

        Number of currently active worker processes of the application that
        are ready, once the promise of
        :meth:`Pyjo.App.Pyjo_App.server_started` of the application is
        fulfilled in them, with a heartbeat within the last two
        :attr:`heartbeat_interval`, and not stopping. The manager tells it to
        the worker of management, where :mod:`Pyjoyment.Plugin.Health` fails
        the readiness while it is ``0``.
        """
        if (received := self._received) is not None:
            return received
        now, interval = time.monotonic(), 2 * self.heartbeat_interval
        return sum(
            1
            for w in self._pool.values()
            if w.get('ready')
            and not w.get('management')
            and not w.get('graceful')
            and w.get('time', 0) + interval > now
        )

    def run(self) -> None:
        """::

            prefork.run()

        Run server and wait for the manager signals.
        """
        # Unlike Mojolicious: no fork at all, where Mojo has no fork emulation of Perl on Windows
        if self._FORKS and not hasattr(os, 'fork'):
            print('Pre-forking needs os.fork.')
            sys.exit(0)

        # Pipe for worker communication
        try:
            reader, writer = self._reader, self._writer = self._pipe()
        except OSError as e:
            raise OSError(e.errno, f"Can't create pipe: {e.strerror}") from e

        # Clean manager environment
        # Not in Mojolicious: a handler only notes the signal, which the manager handles where it waits for
        # heartbeats, as Perl defers the handlers of signals to a safe point, and a socket pair that Python writes to
        # on a signal wakes the manager up, as Python repeats a system call that a signal interrupts until its timeout
        def note(signum: int, frame: Any) -> None:
            self._signals.append(signum)

        # Not in Mojolicious: local %SIG, the handlers of the signals are set back at the end
        handlers: dict[signal.Signals, Any] = {}
        for name in self._MANAGED:
            handlers[name] = signal.signal(name, note)
        waker, self._wakee = socket.socketpair()
        waker.setblocking(False)
        self._wakee.setblocking(False)
        wakeup = signal.set_wakeup_fd(waker.fileno())

        try:
            # Preload application before starting workers
            self.start().app.log.info(f'Manager {os.getpid()} started')
            self.ioloop.max_accepts = self.accepts
            self._share()
            self._running = True
            while self._running:
                self._manage()
            self.app.log.info(f'Manager {os.getpid()} stopped')

            # Not in Mojolicious: the end of the server in the manager, which has started it, once the workers have
            # stopped, unless it has stopped immediately
            if self._graceful:
                self._server_stopped()
        finally:
            signal.set_wakeup_fd(wakeup)
            self._unshare()

            # Not in Mojolicious: the signals are blocked while the handlers are set back, so that a signal that comes
            # in between is not left to a handler that is gone, which Python reports as a race condition; Windows
            # blocks no signal
            if sys.platform == 'win32':
                for name, handler in handlers.items():
                    signal.signal(name, handler)
            else:
                signal.pthread_sigmask(signal.SIG_BLOCK, handlers)
                try:
                    for name, handler in handlers.items():
                        signal.signal(name, handler)
                finally:
                    signal.pthread_sigmask(signal.SIG_UNBLOCK, handlers)

            # Not in Mojolicious: the pipe is closed at the end, as Perl closes it with the object
            self._close_pipe(reader, writer)
            waker.close()
            self._wakee.close()
            self._reader = self._writer = self._wakee = None

    # Not in Mojolicious: the metrics of the workers, which a reader collects as the ones of one application, in files of a
    # directory of the manager, which the threads of Pyjo.Server.Prethread do not need
    def _share(self) -> None:
        metrics = getattr(self.app, 'metrics', None) or Pyjo.Metrics.singleton
        if not self._FORKS or not any(r.workers for r in metrics._readers):  # pyright: ignore[reportPrivateUsage]
            return
        try:
            self._metrics = metrics._workers = Pyjo.Metrics.Workers.new(metrics)  # pyright: ignore[reportPrivateUsage]
        except OSError as e:
            self.app.log.error(f"Can't create a directory for the metrics of the workers: {e}")
            return
        self._save()

    def _unshare(self) -> None:
        if (metrics := self._metrics) is not None:
            self._metrics = metrics.metrics._workers = None  # pyright: ignore[reportPrivateUsage]
            metrics.remove()

    # Not in Mojolicious: the manager saves its own metrics as often as a worker
    def _save(self) -> None:
        now = time.monotonic()
        if (metrics := self._metrics) is not None and self._saved + self.heartbeat_interval <= now:
            self._saved = now
            metrics.save()

    # Not in Mojolicious: the metrics of the worker, whose counters start from zero, as the ones before the fork are those
    # of the manager
    def _fork_metrics(self, worker: int, name: str) -> None:
        manager, self._metrics = self._metrics, None
        metrics = getattr(self.app, 'metrics', None) or Pyjo.Metrics.singleton
        for forked in {id(m): m for m in (metrics, Pyjo.Metrics.singleton)}.values():
            forked._forked()  # pyright: ignore[reportPrivateUsage]
        if manager is not None:
            shared = Pyjo.Metrics.Workers.new(metrics, dir=manager.dir, id=worker, name=name)
            self._metrics = metrics._workers = shared  # pyright: ignore[reportPrivateUsage]

    # Not in Mojolicious: the pipe of the heartbeats in methods of their own, which Pyjo.Server.Prethread changes
    def _pipe(self) -> tuple[int, int]:
        return os.pipe()

    def _read_pipe(self, reader: int) -> bytes:
        return os.read(reader, 4194304)

    def _close_pipe(self, reader: int, writer: int) -> None:
        os.close(reader)
        os.close(writer)

    # DESTROY: the process id file is deleted with the object, after the listen sockets of the daemon are closed
    def _cleanup(self) -> None:
        super()._cleanup()
        if self.cleanup:
            Pyjo.File.new(self.pid_file).remove()

    def _heartbeat(self, finished: bool) -> None:
        self._report(str(int(finished)))

    # Not in Mojolicious: a message of the worker to the manager, its heartbeat, or that it is ready, in a method of its
    # own, which Pyjo.Server.Prethread changes
    def _report(self, message: str) -> None:
        try:
            assert self._writer is not None
            os.write(self._writer, f'{os.getpid()}:{message}\n'.encode())
        except Exception:
            _exit(0)

    # Not in Mojolicious: the worker tells the manager that it is ready
    def _ready(self) -> None:
        super()._ready()
        self._report('ready')

    # Not in Mojolicious: the worker of management is told how many workers of the application are ready, when it changes
    def _tell(self) -> None:
        ready: int | None = None
        for w in self._pool.values():
            if (channel := w.get('channel')) is None:
                continue
            if ready is None:
                ready = self.ready
            if w.get('told') == ready:
                continue
            try:
                channel.send(f'{ready}\n'.encode())
            except OSError:
                continue
            w['told'] = ready

    # Not in Mojolicious: the worker of management keeps the last number of the workers that are ready that it is told
    def _receive(self, loop: Any, received: socket.socket) -> None:
        self._received, buffer = 0, b''
        ref = weakref.ref(self)

        def read(reactor: Any, writable: bool) -> None:
            nonlocal buffer
            try:
                chunk = received.recv(4096)
            except OSError:
                return
            if not chunk:
                reactor.remove(received)
                return
            lines = (buffer + chunk).split(b'\n')
            buffer = lines.pop()
            if lines and (server := ref()) is not None:
                server._received = int(lines[-1])

        loop.reactor.io(received, read).watch(received, True, False)

        # The workers of the application that are ready, in the metrics of the worker of management, which a scrape reads
        def observe(options: Pyjo.Metrics.CallbackOptions) -> list[Pyjo.Metrics.Observation]:
            return [Pyjo.Metrics.Observation(server.ready)] if (server := ref()) is not None else []

        metrics = getattr(self.app, 'metrics', None) or Pyjo.Metrics.singleton
        metrics.meter('Pyjo.Server.Prefork').create_observable_gauge(
            'pyjo.server.workers.ready',
            callbacks=[observe],
            unit='{worker}',
            description='Number of the workers of the application that are ready.',
        )

    def _manage(self) -> None:
        # Not in Mojolicious: the delay of a graceful shutdown, which the workers are told, also the ones that start in it
        if (delayed := self._delayed) is not None and not self._finished:
            if delayed <= time.monotonic():
                self._term(True)
            else:
                for pid, w in self._pool.items():
                    if not w.get('delayed'):
                        w['delayed'] = True
                        self._delay_worker(pid)

        # Spawn more workers if necessary and check PID file
        if not self._finished:
            # Not in Mojolicious: the worker of management, one, which serves the listen sockets of management alone, and
            # starts again while the one before stops gracefully, apart from the workers of the application
            pool = list(self._pool.values())
            if self._managing and not any(w.get('management') and not w.get('graceful') for w in pool):
                self._spawn(True)
            pool = [w for w in pool if not w.get('management')]
            graceful = sum(1 for w in pool if w.get('graceful'))
            spare = self.spare
            spare = (spare if graceful > spare else graceful) if graceful else 0
            need = (self.workers - len(pool)) + spare
            while need > 0:
                self._spawn()
                need -= 1
            self.ensure_pid_file(os.getpid())

        # Shutdown
        elif not len(self._pool):
            self._running = False
            return

        # Wait for heartbeats
        self._wait()

        # Stopped workers (after reading their last heartbeats), which can come after the select of _wait and before the
        # signal that reaps the worker
        if self._reaped:
            reaped, self._reaped = self._reaped, []
            self._heartbeats()
            for pid in reaped:
                self._stopped(pid)

        interval = self.heartbeat_interval
        ht = self.heartbeat_timeout
        gt = self.graceful_timeout
        log = self.app.log
        now = time.monotonic()

        for pid in list(self._pool):
            if (w := self._pool.get(pid)) is None:
                continue

            # No heartbeat (graceful stop)
            if not w.get('graceful') and w.get('time', now) + interval + ht <= now:
                log.error(f'Worker {pid} has no heartbeat ({_number(ht)} seconds), restarting (see FAQ for more)')
                w['graceful'] = now

            # Graceful stop with timeout
            graceful = w['graceful'] = w.get('graceful') or (now if self._graceful else None)
            if graceful:
                quit = w.get('quit', 0)
                w['quit'] = quit + 1
                if not quit:
                    log.info(f'Stopping worker {pid} gracefully ({_number(gt)} seconds)')
                    if not self._kill_worker(pid, True):
                        self._stopped(pid)
            if graceful and graceful + gt <= now:
                w['force'] = True

            # Normal stop
            if w.get('force') or (self._finished and not graceful):
                log.warn(f'Stopping worker {pid} immediately')
                if not self._kill_worker(pid, False):
                    self._stopped(pid)

        self._tell()
        self._save()

    # Not in Mojolicious: a worker is stopped in a method of its own, which Pyjo.Server.Prethread does without signals;
    # true if the worker has been told to stop
    def _kill_worker(self, pid: int, graceful: bool) -> bool:
        # Unlike Mojolicious: TERM stops a worker gracefully, where Mojo sends QUIT
        return _kill(signal.SIGTERM if graceful else signal.SIGKILL, pid)

    # Not in Mojolicious: a worker is told the delay of a graceful shutdown, in a method of its own, which
    # Pyjo.Server.Prethread does without signals
    def _delay_worker(self, pid: int) -> None:
        if sys.platform != 'win32':
            _kill(signal.SIGUSR1, pid)

    # The signals that the handlers noted, as the handlers of Mojo do them
    def _signal(self) -> None:
        while len(self._signals):
            signum = self._signals.pop(0)
            if sys.platform != 'win32' and signum == signal.SIGCHLD:
                while True:
                    try:
                        pid, _ = os.waitpid(-1, os.WNOHANG)
                    except ChildProcessError:
                        break
                    if pid <= 0:
                        break
                    self.emit('reap', pid)
                    self._reaped.append(pid)
            # Unlike Mojolicious: INT and TERM shut the server down gracefully, as Docker and Kubernetes stop it with TERM,
            # and QUIT immediately, where Mojo does it the other way round, as nginx and unicorn do; a second INT, as of
            # Ctrl-C pressed twice, shuts it down immediately, also during the delay
            elif signum in (signal.SIGINT, signal.SIGTERM):
                if not self._finished and self._delayed is None:
                    self._shutdown()
                elif signum == signal.SIGINT:
                    self._term()
            elif signum == _QUIT:
                self._term()
            # Not in Mojolicious: HUP restarts the workers gracefully, as gunicorn does, unless something else reloads;
            # Windows has no HUP, TTIN and TTOU
            elif sys.platform == 'win32':
                continue
            elif signum == signal.SIGHUP:
                self._reload()
            elif signum == signal.SIGTTIN:
                self.workers += 1
            elif signum == signal.SIGTTOU and self.workers > 0:
                self.workers -= 1
                for w in self._pool.values():
                    if not w.get('graceful'):
                        w['graceful'] = time.monotonic()
                        break

    def _reload(self) -> None:
        if self.has_subscribers('reload'):
            self.emit('reload')
            return
        self.app.log.info('Restarting workers gracefully')
        now = time.monotonic()
        for w in self._pool.values():
            w['graceful'] = w.get('graceful') or now

    # Not in Mojolicious: the graceful shutdown after its delay, while the workers serve as before
    def _shutdown(self) -> None:
        if (delay := self.shutdown_delay) <= 0:
            return self._term(True)
        self.app.log.info(f'Stopping gracefully in {_number(delay)} seconds')
        self._delayed = time.monotonic() + delay

    def _spawn(self, management: bool = False) -> None:
        # Manager
        # Not in Mojolicious: a socket pair, through which the manager tells the worker of management how many workers of
        # the application are ready
        channel, received = socket.socketpair() if management else (None, None)
        # Not in Mojolicious: the ID of the worker, and its name in the metrics, the first number that no other worker has,
        # so that the gauges of the workers have a bound
        self._ids += 1
        names = {w.get('name') for w in self._pool.values()}
        name = 'management' if management else next(str(n) for n in range(len(names) + 1) if str(n) not in names)
        # Not in Mojolicious: the buffers of the standard streams are written before, so that the worker does not write
        # them again
        _flush()
        # Unlike Mojolicious: TERM and QUIT are blocked while the manager forks, until the worker has its handlers, where
        # the worker of Mojo takes them with the handlers of the manager and serves on, and Python clears a signal that
        # comes during the fork
        signal.pthread_sigmask(signal.SIG_BLOCK, _WORKER)
        try:
            pid = os.fork()
        except OSError as e:
            signal.pthread_sigmask(signal.SIG_UNBLOCK, _WORKER)
            if channel is not None and received is not None:
                channel.close()
                received.close()
            raise OSError(e.errno, f"Can't fork: {e.strerror}") from e
        if pid:
            signal.pthread_sigmask(signal.SIG_UNBLOCK, _WORKER)
            w: _Worker = {'id': self._ids, 'management': management, 'name': name, 'time': time.monotonic()}
            if channel is not None and received is not None:
                received.close()
                channel.setblocking(False)
                w['channel'] = channel
            self.emit('spawn', pid)._pool[pid] = w
            return

        if channel is not None:
            channel.close()
        self._worker(self._ids, name, received)

    def _stopped(self, pid: int) -> None:
        if (w := self._pool.pop(pid, None)) is None:
            return
        if (channel := w.get('channel')) is not None:
            channel.close()
        if (metrics := self._metrics) is not None and (id := w.get('id')) is not None:
            metrics.stopped(id)

        log = self.app.log
        log.info(f'Worker {pid} stopped')
        if not w.get('healthy'):
            log.error(f'Worker {pid} stopped too early, shutting down')
            self._term()

    def _term(self, graceful: bool = False) -> None:
        self.emit('finish', graceful)
        self._finished, self._graceful = True, graceful
        # Not in Mojolicious: the delay of a graceful shutdown is over, so that the manager waits as before
        self._delayed = None

        # Unlike Mojolicious: the copies of the listen sockets of the manager are closed, as it starts no more workers, so
        # that a new connection is refused once the workers have closed theirs, where the manager of Mojo keeps them until
        # it ends; the new manager of a hot deployment has copies of its own
        self._close_listen()

        # Not in Mojolicious: the workers that are stopping gracefully stop immediately too, after a graceful shutdown
        if not graceful:
            for w in self._pool.values():
                w['force'] = True

    def _wait(self) -> None:
        # Poll for heartbeats
        reader, wakee = self.emit('wait')._reader, self._wakee
        assert reader is not None and wakee is not None
        # Not in Mojolicious: the end of the delay of a graceful shutdown is not waited for longer
        timeout = 1 if (delayed := self._delayed) is None else min(1, max(0, delayed - time.monotonic()))
        readable = select.select([reader, wakee], [], [], timeout)[0]
        if wakee in readable:
            try:
                wakee.recv(4096)
            except OSError:
                pass
        self._signal()
        if reader in readable:
            self._heartbeats()

    # Not in Mojolicious: the heartbeats that the pipe has, without waiting for any, in a method of its own
    def _heartbeats(self) -> None:
        if (reader := self._reader) is None or not select.select([reader], [], [], 0)[0]:
            return
        try:
            chunk = self._read_pipe(reader)
        except OSError:
            return
        if not chunk:
            return

        # Update heartbeats (and stop gracefully if necessary)
        now = time.monotonic()
        for m in re.finditer(rb'(\d+):(\d|ready)\n', chunk):
            if (w := self._pool.get(int(m[1]))) is None:
                continue
            # Not in Mojolicious: a worker is ready once the application has started in it
            if m[2] == b'ready':
                w['ready'] = True
                self.emit('ready', int(m[1]))
                continue
            w['healthy'], w['time'] = True, now
            self.emit('heartbeat', int(m[1]))
            if m[2] != b'0':
                w['graceful'] = w.get('graceful') or now
                w['quit'] = w.get('quit', 0) + 1

    # The worker, a fork of the manager, which runs the event loop until it stops, and exits
    def _worker(self, worker: int, place: str, received: socket.socket | None = None) -> NoReturn:
        code, management = 0, place == 'management'
        try:
            self._fork_metrics(worker, place)

            # Heartbeat messages
            self.cleanup = False
            loop = self.ioloop
            finished = False

            def finish(loop: Any) -> None:
                nonlocal finished
                finished = True

            loop.on('finish', finish)
            ref = weakref.ref(self)

            def heartbeat(loop: Any) -> None:
                if (prefork := ref()) is not None:
                    prefork._heartbeat(finished)
                    if (metrics := prefork._metrics) is not None:
                        metrics.save()

            loop.next_tick(heartbeat)
            loop.recurring(self.heartbeat_interval, heartbeat)

            # Not in Mojolicious: the delay of the event loop of the worker
            self._delay(loop)

            # Not in Mojolicious: the connections of a worker of the application, not those of the worker of management
            if not management:
                self._serving(loop)

            # Clean worker environment
            for name in (signal.SIGCHLD, signal.SIGTTIN, signal.SIGTTOU):
                signal.signal(name, signal.SIG_DFL)
            # Unlike Mojolicious: the workers ignore INT, which Ctrl-C sends to all the processes of the server, and HUP,
            # as the manager stops them
            for name in (signal.SIGHUP, signal.SIGINT):
                signal.signal(name, signal.SIG_IGN)
            # Not in Mojolicious: the handlers of TERM and QUIT only note the signal, which the event loop handles, as
            # Perl defers the handlers of signals to a safe point, and a socket pair that Python writes to on a signal
            # wakes the event loop up, as Python repeats a system call that a signal interrupts until its timeout
            noted: list[int] = []
            immediate = False

            def note(signum: int, frame: Any) -> None:
                noted.append(signum)

            for name in _WORKER:
                signal.signal(name, note)
            waker, wakee = socket.socketpair()
            waker.setblocking(False)
            wakee.setblocking(False)
            signal.set_wakeup_fd(waker.fileno())

            def wake(reactor: Any, writable: bool) -> None:
                try:
                    wakee.recv(4096)
                except OSError:
                    pass
                # Unlike Mojolicious: TERM stops the worker gracefully, and QUIT immediately, where Mojo has QUIT for a
                # graceful stop
                nonlocal immediate
                while noted:
                    if (signum := noted.pop(0)) == signal.SIGQUIT:
                        immediate = True
                        loop.stop()
                    # Not in Mojolicious: USR1 stops the worker gracefully after the delay of the graceful shutdown
                    elif signum == signal.SIGUSR1:
                        if (prefork := ref()) is not None:
                            loop.stop_gracefully(prefork.shutdown_delay)
                    else:
                        loop.stop_gracefully()

            loop.reactor.io(wakee, wake).watch(wakee, True, False)

            # Not in Mojolicious: TERM and QUIT, which the manager blocks while it forks, come now that the worker has its
            # handlers
            signal.pthread_sigmask(signal.SIG_UNBLOCK, _WORKER)

            # Unlike Mojolicious: the worker closes its copies of the listen sockets, as the daemon does
            def max_requests(loop: Any) -> None:
                if (prefork := ref()) is not None:
                    prefork._close_listen()
                    prefork.max_requests = 1

            loop.on('finish', max_requests)
            if (reader := self._reader) is not None:
                self._reader = None
                os.close(reader)
            # Not in Mojolicious: the worker of management serves the listen sockets of management alone, and the other
            # workers the other ones, as each closes its copies of the listen sockets of the others
            if managing := self._managing:
                for id in list(self.acceptors):
                    if (id in managing) != management:
                        loop.remove(id)
                        self.acceptors.remove(id)

            # Left out from Mojolicious: srand, as random seeds itself again in the child of a fork

            # Not in Mojolicious: the worker closes its copies of the socket pairs of the workers of management, and the
            # worker of management reads its own, which tells it how many workers of the application are ready
            for w in self._pool.values():
                if (channel := w.pop('channel', None)) is not None:
                    channel.close()
            if received is not None:
                self._receive(loop, received)

            # Not in Mojolicious: the start of the server in the worker, once its event loop runs
            def started(loop: Any) -> None:
                if (prefork := ref()) is not None:
                    prefork._server_started()

            loop.next_tick(started)

            self.app.log.info(f'Worker {os.getpid()} {"of management " if management else ""}started')
            loop.start()

            # Not in Mojolicious: the end of the server in the worker, unless it has stopped immediately, with its last
            # metrics, whose callbacks are called before the application closes what they observe
            if (metrics := self._metrics) is not None:
                metrics.save()
            if not immediate:
                self._server_stopped()
                if metrics is not None:
                    metrics.save(observe=False)

        # Not in Mojolicious: sys.exit() is the exit of the worker, as exit is in Perl
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 0 if e.code is None else 1
        except BaseException:
            traceback.print_exc()
            code = 255
        _exit(code)


# Not in Mojolicious: Windows has no QUIT, of Ctrl-\ in a terminal, and BREAK of Ctrl-Break takes its place in a console
_QUIT = signal.SIGBREAK if sys.platform == 'win32' else signal.SIGQUIT

# Not in Mojolicious: the signals that the workers handle, which the manager blocks while it forks
_WORKER = {signal.SIGTERM, _QUIT} if sys.platform == 'win32' else {signal.SIGTERM, _QUIT, signal.SIGUSR1}


# Not in Mojolicious: os._exit, as the worker leaves what the manager does at its end, with the buffers of the standard
# streams written before, which os._exit leaves
def _exit(code: int) -> NoReturn:
    _flush()
    os._exit(code)


def _flush() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass


# Perl's kill 0, true if the process runs. On Windows, os.kill with 0 is not a check: 0 is CTRL_C_EVENT there, which
# goes to every process of the console, and another signal is TerminateProcess, so the process is opened and asked for
# its exit code instead
if sys.platform == 'win32':
    import ctypes

    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    _kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

    # PROCESS_QUERY_LIMITED_INFORMATION, ERROR_ACCESS_DENIED of a process that runs as someone else, and STILL_ACTIVE
    _QUERY, _DENIED, _ACTIVE = 0x1000, 5, 259


def _alive(pid: int) -> bool:
    if sys.platform != 'win32':
        return _kill(0, pid)
    if not (handle := _kernel32.OpenProcess(_QUERY, False, pid)):
        return ctypes.get_last_error() == _DENIED
    try:
        code = wintypes.DWORD()
        return bool(_kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == _ACTIVE
    finally:
        _kernel32.CloseHandle(handle)


# Perl's kill, true if the signal was sent
def _kill(sig: int, pid: int) -> bool:
    try:
        os.kill(pid, sig)
        return True
    except OSError:
        return False


# A number of seconds as Perl prints it, without ".0"
def _number(value: float) -> str:
    return str(int(value)) if value == int(value) else str(value)


new = Pyjo_Server_Prefork.new
object = Pyjo_Server_Prefork
Prefork = Pyjo_Server_Prefork
