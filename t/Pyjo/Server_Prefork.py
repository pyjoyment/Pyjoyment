from Pyjo.Test import *

import gc
import os
import signal
import socket
import sys
import time


# Left out from Mojolicious: TEST_PREFORK, which enables the tests, as they are quick; MOJO_REACTOR, as the tests run on
# the reactor of Pyjo.Reactor.detect()
if not hasattr(os, 'fork'):
    plan(skip_all='no os.fork')

# PyPy with its JIT on macOS: the child of a fork crashes now and then with a bus error, under load
if sys.platform == 'darwin' and getattr(sys, 'pypy_translation_info', {}).get('translation.jit'):
    plan(skip_all='PyPy with its JIT on macOS: the child of a fork crashes now and then with SIGBUS')

import Pyjo.Server.Prefork
import Pyjo.UserAgent
import Pyjoyment.HelloWorld

from Pyjo.File import curfile, path, tempdir


# Unlike Mojolicious: a server listens on a port that the system picks, which ports() gives, where the test picks one
# with generate_port, which an outgoing connection of a test that runs at the same time can take before the server
# binds it, and has a process id file of its own, where the default one, in the temporary directory of the system, is
# the one of every server that runs at the same time


with subtest('Manage and clean up PID file'):
    prefork = Pyjo.Server.Prefork.new()
    dir = tempdir()
    ok(prefork.pid_file, 'has default path')
    file = dir.child('prefork.pid')
    prefork.pid_file = file
    ok(not prefork.check_pid(), 'no process id')
    prefork.ensure_pid_file(-23)
    ok(os.path.exists(file), 'file exists')
    is_ok(path(file).slurp(), b'-23\n', 'right process id')
    ok(not prefork.check_pid(), 'no process id')
    ok(not os.path.exists(file), 'file has been cleaned up')
    prefork.ensure_pid_file(os.getpid())
    ok(os.path.exists(file), 'file exists')
    is_ok(path(file).slurp(), f'{os.getpid()}\n'.encode(), 'right process id')
    is_ok(prefork.check_pid(), os.getpid(), 'right process id')
    del prefork
    gc.collect()
    ok(not os.path.exists(file), 'file has been cleaned up')

with subtest('Bad PID file'):
    bad = curfile().sibling('does_not_exist', 'test.pid')
    prefork = Pyjo.Server.Prefork.new(pid_file=bad)
    prefork.app.log.level = 'trace'
    prefork.app.log.unsubscribe('message')
    log = ''

    def message(log_, level, *lines):
        global log
        log += lines[-1]

    cb = prefork.app.log.on('message', message)
    try:
        prefork.ensure_pid_file(os.getpid())
        err = None
    except Exception as e:
        err = str(e)
    like_ok(err, r"Can't create process id file", 'right error')
    unlike_ok(log, r'Creating process id file', 'right message')
    like_ok(log, r"Can't create process id file", 'right message')
    prefork.app.log.unsubscribe('message', cb)

# Not in Mojolicious at this name: a process id file is not created through a symbolic link that an attacker put there
with subtest('PID file is not created through a symbolic link'):
    dir = tempdir()
    target = dir.child('target')
    link = dir.child('prefork.pid')
    try:
        os.symlink(target.to_str(), link.to_str())
        symlinked = True
    except (OSError, NotImplementedError):
        symlinked = False
    if symlinked:
        prefork = Pyjo.Server.Prefork.new(pid_file=link)
        prefork.app.log.level = 'fatal'
        try:
            prefork.ensure_pid_file(os.getpid())
            err = None
        except Exception as e:
            err = str(e)
        like_ok(err, r"Can't create process id file", 'the file is not created')
        ok(not os.path.exists(target.to_str()), 'the target of the symbolic link was not created through it')
    else:
        ok(True, 'symbolic links are not available')

with subtest('PID file created by multiple processes at the same time'):
    dir = tempdir()
    prefork = Pyjo.Server.Prefork.new(cleanup=False)
    prefork.app.log.level = 'fatal'
    pids = []
    for _ in range(4):
        if pid := os.fork():
            pids.append(pid)
            continue
        status = 1
        try:
            for n in range(500):
                prefork.pid_file = dir.child(str(n + 1))
                prefork.ensure_pid_file(os.getpid())
            status = 0
        finally:
            os._exit(status)
    for pid in pids:
        is_ok(os.waitpid(pid, 0)[1], 0, 'no error')

# Not in Mojolicious: the same, without depending on the time of the processes
with subtest('PID file created by another process at the same time'):
    file = tempdir().child('prefork.pid')
    prefork = Pyjo.Server.Prefork.new(pid_file=file)
    prefork.app.log.level = 'fatal'
    exists = os.path.exists

    def created_after(path):
        result = exists(path)
        file.spew(b'4242\n')
        return result

    os.path.exists = created_after
    try:
        prefork.ensure_pid_file(os.getpid())
        err = None
    except Exception as e:
        err = str(e)
    finally:
        os.path.exists = exists
    is_ok(err, None, 'no error')
    is_ok(file.slurp(), b'4242\n', 'file of the other process')

# Not in Mojolicious: the last heartbeat of a worker comes after the manager has waited for heartbeats, and before it reaps
# the worker
with subtest('Worker that stops right after its first heartbeat'):

    class Manager(Pyjo.Server.Prefork.object):
        def _signal(self):
            os.write(self._writer, b'4242:0\n')
            self._reaped.append(4242)

        def _spawn(self, management=False):
            pass

    prefork = Manager(pid_file=tempdir().child('prefork.pid'), workers=1)
    prefork.app.log.level = 'fatal'
    prefork._reader, prefork._writer = os.pipe()
    prefork._wakee, waker = socket.socketpair()
    waker.send(b'x')
    prefork._pool[4242] = {'time': time.monotonic()}
    events = []
    prefork.on('heartbeat', lambda prefork, pid: events.append(('heartbeat', pid)))
    prefork.on('finish', lambda prefork, graceful: events.append(('finish', graceful)))
    prefork._manage()
    is_deeply_ok(events, [('heartbeat', 4242)], 'heartbeat has been read, and the manager does not shut down')
    is_deeply_ok(prefork._pool, {}, 'worker has stopped')
    os.close(prefork._reader)
    os.close(prefork._writer)
    prefork._wakee.close()
    waker.close()

with subtest('Multiple workers and graceful shutdown'):
    dir = tempdir()
    file = dir.child('prefork.pid')
    # Unlike Mojolicious: the default application of Pyjo.Server is Pyjo.HelloWorld, which has no hooks, so the test
    # passes Pyjoyment.HelloWorld, the Mojo::HelloWorld of Mojo
    prefork = Pyjo.Server.Prefork.new(
        app=Pyjoyment.HelloWorld.new(), heartbeat_interval=0.5, listen=['http://*'], pid_file=file
    )
    prefork.unsubscribe('request')

    @prefork.on('request')
    def request(prefork, tx):
        tx.res.code = 200
        tx.res.body = b'just works!'
        tx.resume()

    is_ok(prefork.workers, 4, 'start with four workers')
    spawn, reap = [], []
    worker = tx = graceful = None
    prefork.on('spawn', lambda prefork, pid: spawn.append(pid))

    @prefork.on('heartbeat')
    def heartbeat(prefork, pid):
        global worker, tx
        worker = pid
        # A heartbeat that the manager reads after it has handled TERM comes when its listen sockets are closed
        if prefork.healthy < 4 or tx is not None:
            return
        # The user agent closes its connection, as PyPy frees it only when its garbage collector runs, which
        # the workers of a later server, forked with it, may do
        ua = Pyjo.UserAgent.new()
        tx = ua.get(f'http://127.0.0.1:{prefork.ports()[0]}')
        ua.ioloop.reset()
        # Unlike Mojolicious: TERM shuts the server down gracefully, where Mojo has QUIT
        os.kill(os.getpid(), signal.SIGTERM)

    prefork.on('reap', lambda prefork, pid: reap.append(pid))

    def finish(prefork, graceful_):
        global graceful
        graceful = graceful_

    prefork.on('finish', finish)
    prefork.app.log.level = 'trace'
    prefork.app.log.unsubscribe('message')
    log = ''
    cb = prefork.app.log.on('message', message)
    is_ok(prefork.healthy, 0, 'no healthy workers')
    server = []

    def before_server_start(server_, app):
        server.extend([server_.workers, app.mode])

    prefork.app.hook('before_server_start', before_server_start)

    # Not in Mojolicious: the end of the server, in each worker and in the manager, which writes its process id
    stopped = dir.child('stopped')

    def after_server_stop(server_, app):
        with open(stopped.to_str(), 'a') as file:
            file.write(f'{os.getpid()}\n')

    prefork.app.hook('after_server_stop', after_server_stop)
    prefork.run()
    is_deeply_ok(server, [4, 'development'], 'hook has been emitted once')
    is_deeply_ok(
        sorted(int(pid) for pid in stopped.slurp().split()),
        sorted([*spawn, os.getpid()]),
        'end in the workers and the manager',
    )
    is_ok(len(spawn), 4, 'four workers spawned')
    is_ok(len(reap), 4, 'four workers reaped')
    ok(worker in spawn, 'worker has a heartbeat')
    ok(graceful, 'server has been stopped gracefully')
    is_deeply_ok(sorted(spawn), sorted(reap), 'same process ids')
    is_ok(tx.error, None, 'no error')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'just works!', 'right content')
    like_ok(log, r'Listening at', 'right message')
    like_ok(log, rf'Manager {os.getpid()} started', 'right message')
    like_ok(log, r'Creating process id file', 'right message')
    # Unlike Mojolicious: the graceful timeout defaults to 25 seconds, where Mojo has 120
    like_ok(log, rf'Stopping worker {spawn[0]} gracefully \(25 seconds\)', 'right message')
    like_ok(log, rf'Worker {spawn[0]} stopped', 'right message')
    like_ok(log, rf'Manager {os.getpid()} stopped', 'right message')
    prefork.app.log.unsubscribe('message', cb)

    is_ok(prefork.check_pid(), os.getpid(), 'right process id')
    pid = prefork.pid_file
    ok(os.path.exists(pid), 'process id file has been created')
    del prefork
    gc.collect()
    ok(not os.path.exists(pid), 'process id file has been removed')

# Not in Mojolicious: the same on Pyjo.HelloWorld, the application of pure Pyjo, whose handler answers the request of a
# worker, and whose server method the manager calls once before it starts, as Pyjoyment.HelloWorld emits its hook
with subtest('Multiple workers and graceful shutdown (Pyjo.HelloWorld)'):
    import Pyjo.HelloWorld

    server = []

    class HelloWorld(Pyjo.HelloWorld.object):
        def server(self, server_):
            server.append(server_.workers)

    dir = tempdir()
    file = dir.child('prefork.pid')
    prefork = Pyjo.Server.Prefork.new(app=HelloWorld.new(), heartbeat_interval=0.5, listen=['http://*'], pid_file=file)
    spawn, reap = [], []
    worker = tx = graceful = None
    prefork.on('spawn', lambda prefork, pid: spawn.append(pid))

    @prefork.on('heartbeat')
    def heartbeat(prefork, pid):
        global worker, tx
        worker = pid
        if prefork.healthy < 4 or tx is not None:
            return
        ua = Pyjo.UserAgent.new()
        tx = ua.get(f'http://127.0.0.1:{prefork.ports()[0]}')
        ua.ioloop.reset()
        # Unlike Mojolicious: TERM shuts the server down gracefully, where Mojo has QUIT
        os.kill(os.getpid(), signal.SIGTERM)

    prefork.on('reap', lambda prefork, pid: reap.append(pid))
    prefork.on('finish', finish)
    prefork.run()
    is_deeply_ok(server, [4], 'server method has been called once')
    is_ok(len(spawn), 4, 'four workers spawned')
    is_ok(len(reap), 4, 'four workers reaped')
    ok(worker in spawn, 'worker has a heartbeat')
    ok(graceful, 'server has been stopped gracefully')
    is_deeply_ok(sorted(spawn), sorted(reap), 'same process ids')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'Your Pyjo is working!', 'right content of the application')
    del prefork
    gc.collect()


with subtest('One worker and immediate shutdown'):
    prefork = Pyjo.Server.Prefork.new(
        accepts=500, heartbeat_interval=0.5, listen=['http://*'], pid_file=tempdir().child('prefork.pid'), workers=1
    )
    spawn, reap = [], []
    tx = graceful = None
    prefork.unsubscribe('request')

    @prefork.on('request')
    def request(prefork, tx):
        tx.res.code = 200
        tx.res.body = b'works too!'
        tx.resume()

    prefork.on('spawn', lambda prefork, pid: spawn.append(pid))

    @prefork.once('heartbeat')
    def heartbeat(prefork, pid):
        global tx
        ua = Pyjo.UserAgent.new()
        tx = ua.get(f'http://127.0.0.1:{prefork.ports()[0]}')
        ua.ioloop.reset()
        # Unlike Mojolicious: QUIT shuts the server down immediately, where Mojo has TERM
        os.kill(os.getpid(), signal.SIGQUIT)

    prefork.on('reap', lambda prefork, pid: reap.append(pid))
    prefork.on('finish', finish)
    prefork.run()
    is_ok(prefork.ioloop.max_accepts, 500, 'right value')
    is_ok(len(spawn), 1, 'one worker spawned')
    is_ok(len(reap), 1, 'one worker reaped')
    ok(not graceful, 'server has been stopped immediately')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'works too!', 'right content')

# Not in Mojolicious: a worker that gets TERM before it has its handler stops, where Mojo's serves on
with subtest('TERM right after the fork'):
    prefork = Pyjo.Server.Prefork.new(
        heartbeat_interval=0.5, listen=['http://127.0.0.1'], pid_file=tempdir().child('prefork.pid'), workers=1
    )
    spawn, reap, heartbeats = [], [], []

    @prefork.on('spawn')
    def quit(prefork, pid):
        if not len(spawn):
            os.kill(pid, signal.SIGTERM)
        spawn.append(pid)

    @prefork.on('heartbeat')
    def count(prefork, pid):
        heartbeats.append(pid)
        if len(heartbeats) > 4:
            os.kill(os.getpid(), signal.SIGINT)

    prefork.on('reap', lambda prefork, pid: reap.append(pid))
    prefork.run()
    ok(heartbeats.count(spawn[0]) < 5, 'first worker has stopped')
    is_ok(reap[0], spawn[0], 'first worker reaped')


# Not in Mojolicious: a second INT, as of Ctrl-C pressed twice, shuts the server down immediately after a graceful
# shutdown, and a second TERM does not
with subtest('Second INT and TERM'):

    def second_signal(second):
        prefork = Pyjo.Server.Prefork.new(
            heartbeat_interval=0.5, listen=['http://127.0.0.1'], pid_file=tempdir().child('prefork.pid'), workers=1
        )
        prefork.unsubscribe('request')

        # A request that keeps the worker from stopping gracefully
        @prefork.on('request')
        def request(prefork, tx):
            pass

        finished, connections, signalled = [], [], []
        prefork.on('finish', lambda prefork, graceful: finished.append(graceful))

        @prefork.once('heartbeat')
        def heartbeat(prefork, pid):
            connections.append(connection := socket.create_connection(('127.0.0.1', prefork.ports()[0])))
            connection.sendall(b'GET / HTTP/1.1\r\nHost: x\r\n\r\n')
            signalled.append(time.monotonic())
            os.kill(os.getpid(), signal.SIGINT)

            # The second signal once the manager has handled the first, as Python handles two of the same signal that
            # come before its handler runs once
            @prefork.once('finish')
            def again(prefork, graceful):
                os.kill(os.getpid(), second)

        prefork.graceful_timeout = 2
        prefork.run()
        for connection in connections:
            connection.close()
        # The time since the first signal, without the start of the workers
        return finished, time.monotonic() - signalled[0]

    finished, elapsed = second_signal(signal.SIGTERM)
    is_deeply_ok(finished, [True], 'a second TERM does nothing')
    finished, elapsed = second_signal(signal.SIGINT)
    is_deeply_ok(finished, [True, False], 'a second INT shuts the server down immediately')
    ok(elapsed < 2, 'stopped before the graceful timeout')

# Not in Mojolicious: the manager and the workers close their copies of the listen sockets when the server stops
# gracefully, so that a new connection is refused, while a request in progress keeps the worker
with subtest('A new connection while it stops gracefully'):
    prefork = Pyjo.Server.Prefork.new(
        heartbeat_interval=0.5, listen=['http://127.0.0.1'], pid_file=tempdir().child('prefork.pid'), workers=1
    )
    prefork.graceful_timeout = 5
    prefork.unsubscribe('request')

    # A request that keeps the worker from stopping gracefully
    @prefork.on('request')
    def request(prefork, tx):
        pass

    connections, refused, finished = [], [], []

    @prefork.once('heartbeat')
    def heartbeat(prefork, pid):
        port = prefork.ports()[0]
        connections.append(connection := socket.create_connection(('127.0.0.1', port)))
        connection.sendall(b'GET / HTTP/1.1\r\nHost: x\r\n\r\n')
        os.kill(os.getpid(), signal.SIGTERM)

        # A new connection each time the manager waits, until one is refused
        @prefork.on('wait')
        def wait(prefork):
            if refused:
                return
            try:
                socket.create_connection(('127.0.0.1', port), timeout=1).close()
            # A connection that comes while the socket closes is reset, as a refused one is
            except (ConnectionRefusedError, ConnectionResetError):
                refused.append(time.monotonic())

    prefork.on('finish', lambda prefork, graceful: finished.append(time.monotonic()))
    prefork.run()
    for connection in connections:
        connection.close()
    ok(refused, 'a new connection is refused')
    ok(refused and refused[0] - finished[0] < 3, 'refused before the graceful timeout')

# Not in Mojolicious: the delay of a graceful shutdown, which the manager tells the workers with USR1, while they
# serve as before and readiness fails, and the listen sockets are closed after it
with subtest('Shutdown delay'):
    import Pyjoyment

    import http.client

    app = Pyjoyment.new()
    app.log.level = 'fatal'
    app.plugin('Health')
    app.routes.get('/wait').to(cb=lambda c: c.render_later())
    prefork = Pyjo.Server.Prefork.new(
        app=app,
        heartbeat_interval=0.5,
        listen=['http://127.0.0.1'],
        pid_file=tempdir().child('prefork.pid'),
        shutdown_delay=1,
        workers=1,
    )
    prefork.graceful_timeout = 2

    def get(port, path):
        connection = http.client.HTTPConnection('127.0.0.1', port, timeout=2)
        try:
            connection.request('GET', path)
            return connection.getresponse().status
        finally:
            connection.close()

    connections, codes, refused, finished, started = [], {'livez': [], 'readyz': []}, [], [], []
    waits = []

    @prefork.once('heartbeat')
    def heartbeat(prefork, id):
        port = prefork.ports()[0]
        # A request that keeps the worker from stopping gracefully
        connections.append(connection := socket.create_connection(('127.0.0.1', port)))
        connection.sendall(b'GET /wait HTTP/1.1\r\nHost: x\r\n\r\n')
        started.append(time.monotonic())
        os.kill(os.getpid(), signal.SIGTERM)

        # The probes during the delay, and a new connection after it, each time the manager waits
        @prefork.on('wait')
        def wait(prefork):
            elapsed = time.monotonic() - started[0]
            if elapsed < 0.8:
                for probe in codes:
                    codes[probe].append(get(port, f'/{probe}'))
            elif elapsed > 1.2:
                waits.append(elapsed)
                if refused:
                    return
                try:
                    socket.create_connection(('127.0.0.1', port), timeout=1).close()
                # A connection that comes while the socket closes is reset, as a refused one is
                except (ConnectionRefusedError, ConnectionResetError):
                    refused.append(elapsed)

    prefork.on('finish', lambda prefork, graceful: finished.append(time.monotonic()))
    prefork.run()
    for connection in connections:
        connection.close()
    ok(codes['livez'] and set(codes['livez']) == {200}, 'served during the delay')
    ok(503 in codes['readyz'], 'not ready during the delay')
    ok(finished and finished[0] - started[0] >= 1, 'graceful shutdown after the delay')
    ok(len(waits) < 50, f'the manager waits as before after the delay ({len(waits)} times)')
    ok(refused, 'a new connection is refused after the delay')

# Not in Mojolicious: HUP restarts the workers gracefully, or emits the event "reload"
with subtest('HUP'):
    prefork = Pyjo.Server.Prefork.new(
        heartbeat_interval=0.5, listen=['http://127.0.0.1'], pid_file=tempdir().child('prefork.pid'), workers=1
    )
    spawn, reap = [], []
    prefork.on('spawn', lambda prefork, pid: spawn.append(pid))

    @prefork.on('reap')
    def reaped(prefork, pid):
        reap.append(pid)
        os.kill(os.getpid(), signal.SIGTERM)

    prefork.once('heartbeat', lambda prefork, pid: os.kill(os.getpid(), signal.SIGHUP))
    prefork.run()
    ok(len(spawn) >= 2, 'worker restarted')
    is_ok(reap[0], spawn[0], 'first worker stopped')

    prefork = Pyjo.Server.Prefork.new(
        heartbeat_interval=0.5, listen=['http://127.0.0.1'], pid_file=tempdir().child('prefork.pid'), workers=1
    )
    reloads = []

    @prefork.on('reload')
    def reload(prefork):
        reloads.append(True)
        os.kill(os.getpid(), signal.SIGTERM)

    prefork.once('heartbeat', lambda prefork, pid: os.kill(os.getpid(), signal.SIGHUP))
    prefork.run()
    is_deeply_ok(reloads, [True], 'event emitted')

# Not in Mojolicious: a worker of management, which serves the listen sockets of management alone, apart from the workers
# of the application, and starts again when it stops
with subtest('Worker of management'):
    import Pyjoyment

    app = Pyjoyment.new()
    app.routes.get('/', lambda c: c.render(text=str(os.getpid())))
    app.routes.get('/metrics').requires(management=True).to(cb=lambda c: c.render(text=str(os.getpid())))
    listen = ['http://127.0.0.1', 'http://127.0.0.1?management=1']
    prefork = Pyjo.Server.Prefork.new(
        app=app, heartbeat_interval=0.5, listen=listen, pid_file=tempdir().child('prefork.pid'), workers=2
    )
    prefork.app.log.level = 'fatal'
    spawn, reap, got = [], [], {}
    prefork.on('spawn', lambda prefork, pid: spawn.append(pid))
    prefork.on('reap', lambda prefork, pid: reap.append(pid))

    @prefork.on('heartbeat')
    def heartbeat(prefork, pid):
        if prefork.healthy < 3 or 'second' in got:
            return
        application, management = prefork.ports()
        ua = Pyjo.UserAgent.new()
        try:
            tx = ua.get(f'http://127.0.0.1:{management}/metrics')
            if (error := tx.error) is not None:
                got.setdefault('errors', []).append(error)
                return
            metrics = int(tx.res.text)
            if 'first' not in got:
                got['first'] = {int(ua.get(f'http://127.0.0.1:{management}/metrics').res.text) for _ in range(4)}
                got['application'] = {int(ua.get(f'http://127.0.0.1:{application}/').res.text) for _ in range(4)}
                got['codes'] = [
                    ua.get(f'http://127.0.0.1:{management}/').res.code,
                    ua.get(f'http://127.0.0.1:{application}/metrics').res.code,
                ]
                os.kill(metrics, signal.SIGTERM)
            elif metrics not in got['first']:
                got['second'] = metrics
                os.kill(os.getpid(), signal.SIGTERM)
        finally:
            ua.ioloop.reset()

    prefork.run()
    is_deeply_ok(got.get('errors', []), [], 'no error')
    is_ok(len(got['first']), 1, 'one worker of management')
    ok(not got['first'] & got['application'], 'apart from the workers of the application')
    ok(got['first'] < set(spawn), 'a worker of the server')
    is_deeply_ok(got['codes'], [404, 404], 'each route on its own port')
    ok(got['second'] in spawn, 'started again')
    is_ok(len(spawn), 4, 'two workers of the application and two of management')
    is_deeply_ok(sorted(spawn), sorted(reap), 'all reaped')

with subtest('Workers that are ready'):
    import Pyjo.Metrics
    import Pyjo.Metrics.Export
    import Pyjo.Promise
    import Pyjoyment

    import threading

    # The workers are ready once a file exists, and a route of management tells how many the worker of management knows
    gate, local = tempdir().child('gate'), threading.local()
    app = Pyjoyment.new()

    @app.hook('after_server_start')
    def after_server_start(server, app):
        local.server = server
        promise = Pyjo.Promise.new()
        timer = promise.ioloop.recurring(0.05, lambda loop: os.path.exists(gate) and promise.resolve())
        return promise.then(lambda *args: promise.ioloop.remove(timer))

    app.routes.get('/ready').requires(management=True).to(cb=lambda c: c.render(text=str(local.server.ready)))

    # The gauge of the workers that are ready, in the metrics of the worker of management
    reader = Pyjo.Metrics.Export.MetricReader.new()
    app.metrics = Pyjo.Metrics.new().add_reader(reader)

    def gauge(c):
        points = [
            p.value
            for rm in reader.collect().resource_metrics
            for sm in rm.scope_metrics
            for m in sm.metrics
            if m.name == 'pyjo.server.workers.ready'
            for p in m.data.data_points
        ]
        c.render(text=str(points))

    app.routes.get('/gauge').requires(management=True).to(cb=gauge)
    listen = ['http://127.0.0.1', 'http://127.0.0.1?management=1']
    prefork = Pyjo.Server.Prefork.new(
        app=app, heartbeat_interval=0.5, listen=listen, pid_file=tempdir().child('prefork.pid'), workers=2
    )
    prefork.app.log.level = 'fatal'
    ready, got = [], {}
    prefork.on('ready', lambda prefork, pid: ready.append(pid))

    @prefork.on('heartbeat')
    def heartbeat(prefork, pid):
        if prefork.healthy < 3:
            return
        management = prefork.ports()[1]
        ua = Pyjo.UserAgent.new()
        try:
            told = ua.get(f'http://127.0.0.1:{management}/ready').res.text
            if 'before' not in got:
                got['before'] = (told, prefork.ready)
                gate.touch()
            elif told == '2':
                got['after'] = (told, prefork.ready)
                got['gauge'] = ua.get(f'http://127.0.0.1:{management}/gauge').res.text
                os.kill(os.getpid(), signal.SIGTERM)
        finally:
            ua.ioloop.reset()

    prefork.run()
    is_deeply_ok(got['before'], ('0', 0), 'no worker is ready')
    is_deeply_ok(got['after'], ('2', 2), 'the workers of the application are ready')
    is_ok(got['gauge'], '[2]', 'in the metrics of the worker of management')
    is_ok(len(ready), 3, 'each worker has told that it is ready')

with subtest('Metrics of the workers'):
    import Pyjo.Metrics.Runtime

    import gc
    import json
    import tempfile

    from unittest import mock

    app = Pyjoyment.new()
    reader = Pyjo.Metrics.Export.MetricReader.new(workers=True)
    own = Pyjo.Metrics.Export.MetricReader.new()
    app.metrics = Pyjo.Metrics.new().add_reader(reader).add_reader(own)
    meter = app.metrics.meter('test')
    hits, info = meter.create_counter('hits'), meter.create_gauge('info')
    hits.add(100)
    info.set(1)

    # The collections of the manager, which a fork inherits, are not those of its workers
    Pyjo.Metrics.Runtime.new(app.metrics)
    for _ in range(300):
        gc.collect(1)

    def hit(c):
        hits.add(1)
        c.render(text=str(os.getpid()))

    names = ('hits', 'info', 'stopped', 'process.uptime', 'cpython.gc.collections', 'pyjo.server.workers.ready')
    names += ('pyjo.server.connection.count', 'pyjo.server.connection.max')

    def collected(reader):
        return {
            m.name: sorted([p.attributes.get('pyjo.server.worker', ''), p.value] for p in m.data.data_points)
            for rm in reader.collect().resource_metrics
            for sm in rm.scope_metrics
            for m in sm.metrics
            if m.name in names
        }

    # What a worker records at its end is in its last metrics
    @app.hook('after_server_stop')
    def after_server_stop(server, app):
        meter.create_counter('stopped').add(1)

    app.routes.get('/').to(cb=hit)
    app.routes.get('/all').requires(management=True).to(cb=lambda c: c.render(json=collected(reader)))
    app.routes.get('/own').requires(management=True).to(cb=lambda c: c.render(json=collected(own)))
    listen = ['http://127.0.0.1', 'http://127.0.0.1?management=1']
    prefork = Pyjo.Server.Prefork.new(
        app=app,
        heartbeat_interval=0.5,
        listen=listen,
        max_clients=7,
        pid_file=tempdir().child('prefork.pid'),
        workers=2,
    )
    prefork.app.log.level = 'fatal'
    reap, got = [], {}
    prefork.on('reap', lambda prefork, pid: reap.append(pid))

    @prefork.on('heartbeat')
    def heartbeat(prefork, pid):
        # A heartbeat that comes with the last one finds no listen sockets
        if 'after' in got or prefork.healthy < 3 or prefork.ready < 2:
            return
        application, management = prefork.ports()
        ua = Pyjo.UserAgent.new()

        def get(name):
            return json.loads(ua.get(f'http://127.0.0.1:{management}/{name}').res.text)

        try:
            if 'pid' not in got:
                got['dir'] = prefork._metrics.dir
                got['pid'] = [int(ua.get(f'http://127.0.0.1:{application}/').res.text) for _ in range(5)][0]
                got['open'] = [socket.create_connection(('127.0.0.1', application)) for _ in range(3)]
            elif 'before' not in got:
                metrics = get('all')
                opened = metrics.get('pyjo.server.connection.count') == [['', 3]]
                if metrics['hits'] == [['', 105]] and len(metrics['info']) == 3 and opened:
                    for connection in got['open']:
                        connection.close()
                    got['before'], got['own'] = metrics, get('own')
                    os.kill(got['pid'], signal.SIGTERM)
            elif reap and len((metrics := get('all'))['info']) == 3:
                got['after'] = metrics
                os.kill(os.getpid(), signal.SIGTERM)
        finally:
            ua.ioloop.reset()

    with tempdir() as dir, mock.patch.object(tempfile, 'tempdir', str(dir)):
        prefork.run()
        is_deeply_ok(os.listdir(dir), [], 'the directory of the metrics is removed')
    is_ok(os.path.dirname(got['dir']), str(dir), 'in the temporary directory')
    series = [['0', 1], ['1', 1], ['management', 1]]
    is_deeply_ok(got['before']['hits'], [['', 105]], 'the manager once and the workers')
    is_deeply_ok(got['before']['info'], series, 'a gauge for each worker')
    is_deeply_ok(got['before']['pyjo.server.connection.count'], [['', 3]], 'the connections of the workers')
    is_deeply_ok(got['before']['pyjo.server.connection.max'], [['', 14]], 'the limits of the workers')
    ok('pyjo.server.connection.max' not in got['own'], 'not those of the worker of management')
    is_deeply_ok(got['after']['pyjo.server.connection.max'], [['', 14]], 'without the worker that has stopped')
    is_deeply_ok(got['before']['pyjo.server.workers.ready'], [['management', 2]], 'of the worker of management')
    is_deeply_ok(
        [worker for worker, _ in got['before']['process.uptime']], ['0', '1', 'management'], 'an uptime for each'
    )
    if 'cpython.gc.collections' in got['before']:
        collections = max(value for _, value in got['before']['cpython.gc.collections'])
        cmp_ok(collections, '<', 300, 'the garbage collector of the workers without the one of the manager')
    ok('hits' not in got['own'], 'the worker of management alone has none')
    is_deeply_ok(got['own']['info'], [['', 1]], 'a gauge without a worker')
    is_deeply_ok(got['after']['hits'], [['', 105]], 'the counter of the worker that has stopped')
    is_deeply_ok(got['after']['stopped'], [['', 1]], 'recorded at the end of the worker')
    is_deeply_ok(got['after']['info'], series, 'a new worker in the place of the one that has stopped')
    is_ok(app.metrics._workers, None, 'the metrics are not shared any more')
    is_deeply_ok(collected(reader)['hits'], [['', 100]], 'the manager alone')

done_testing()
