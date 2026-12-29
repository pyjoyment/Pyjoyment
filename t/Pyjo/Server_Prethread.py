import Pyjo.IOLoop
import Pyjo.Server.Prethread
import Pyjo.UserAgent
import Pyjoyment.HelloWorld

from Pyjo.File import curfile, path, tempdir
from Pyjo.Test import *

import gc
import logging
import os
import re
import signal
import socket
import sys
import threading
import time


# The tests of Pyjo.Server.Prefork for the threads of Pyjo.Server.Prethread, with the ids of the threads for the process
# ids of the workers, and the tests of what threads do otherwise; a server listens on a port that the system picks,
# which ports() gives, and has a process id file of its own


# The manager and the workers log from their threads, which run at the same time on the free-threaded build, where +=
# of the string loses the line of a thread that another thread writes in between
lock = threading.Lock()


def message(log_, level, *lines):
    global log
    with lock:
        log += lines[-1]


def finish(prethread, graceful_):
    global graceful
    graceful = graceful_


# BREAK of Ctrl-Break takes the place of QUIT on Windows
QUIT = signal.SIGBREAK if sys.platform == 'win32' else signal.SIGQUIT


with subtest('Manage and clean up PID file'):
    prethread = Pyjo.Server.Prethread.new()
    dir = tempdir()
    like_ok(str(prethread.pid_file), r'prethread\.pid$', 'has default path')
    file = dir.child('prethread.pid')
    prethread.pid_file = file
    ok(not prethread.check_pid(), 'no process id')
    prethread.ensure_pid_file(os.getpid())
    ok(os.path.exists(file), 'file exists')
    is_ok(path(file).slurp(), f'{os.getpid()}\n'.encode(), 'right process id')
    is_ok(prethread.check_pid(), os.getpid(), 'right process id')
    del prethread
    gc.collect()
    ok(not os.path.exists(file), 'file has been cleaned up')

with subtest('Bad PID file'):
    bad = curfile().sibling('does_not_exist', 'test.pid')
    prethread = Pyjo.Server.Prethread.new(pid_file=bad)
    prethread.app.log.level = 'trace'
    prethread.app.log.unsubscribe('message')
    log = ''
    cb = prethread.app.log.on('message', message)
    throws_ok(
        lambda: prethread.ensure_pid_file(os.getpid()), re.compile(r"Can't create process id file"), 'right error'
    )
    like_ok(log, r"Can't create process id file", 'right message')
    prethread.app.log.unsubscribe('message', cb)

with subtest('Multiple workers and graceful shutdown'):
    dir = tempdir()
    file = dir.child('prethread.pid')
    prethread = Pyjo.Server.Prethread.new(
        app=Pyjoyment.HelloWorld.new(), heartbeat_interval=0.5, listen=['http://*'], pid_file=file
    )
    prethread.unsubscribe('request')
    served = []

    @prethread.on('request')
    def request(prethread, tx):
        # The event loop of the thread of the worker
        served.append((threading.get_native_id(), Pyjo.IOLoop.singleton is not prethread_loop))
        tx.res.code = 200
        tx.res.body = b'just works!'
        tx.resume()

    prethread_loop = prethread.ioloop
    is_ok(prethread.workers, 4, 'start with four workers')
    spawn, reap = [], []
    worker = tx = graceful = None
    prethread.on('spawn', lambda prethread, id: spawn.append(id))

    @prethread.on('heartbeat')
    def heartbeat(prethread, id):
        global worker, tx
        worker = id
        # One request, as the heartbeats that come in one read are emitted before the manager handles TERM
        if prethread.healthy < 4 or tx is not None:
            return
        with Pyjo.UserAgent.new() as ua:
            tx = ua.get(f'http://127.0.0.1:{prethread.ports()[0]}')
        signal.raise_signal(signal.SIGTERM)

    prethread.on('reap', lambda prethread, id: reap.append(id))
    prethread.on('finish', finish)
    prethread.app.log.level = 'trace'
    prethread.app.log.unsubscribe('message')
    log = ''
    cb = prethread.app.log.on('message', message)
    is_ok(prethread.healthy, 0, 'no healthy workers')
    server = []

    def before_server_start(server_, app):
        server.extend([server_.workers, app.mode])

    prethread.app.hook('before_server_start', before_server_start)

    # Not in Mojolicious: the end of the server, in each worker and in the manager
    stopped = []

    def after_server_stop(server_, app):
        stopped.append(threading.get_native_id())

    prethread.app.hook('after_server_stop', after_server_stop)
    prethread.run()
    is_deeply_ok(server, [4, 'development'], 'hook has been emitted once')
    is_deeply_ok(sorted(stopped), sorted([*spawn, threading.get_native_id()]), 'end in the workers and the manager')
    is_ok(len(spawn), 4, 'four workers spawned')
    is_ok(len(reap), 4, 'four workers reaped')
    ok(worker in spawn, 'worker has a heartbeat')
    ok(os.getpid() not in spawn, 'workers are threads')
    ok(graceful, 'server has been stopped gracefully')
    is_deeply_ok(sorted(spawn), sorted(reap), 'same thread ids')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'just works!', 'right content')
    is_ok(len(served), 1, 'one request')
    ok(served[0][0] in spawn, 'served by a worker')
    ok(served[0][1], 'on the event loop of the thread')
    like_ok(log, r'Listening at', 'right message')
    like_ok(log, rf'Manager {os.getpid()} started', 'right message')
    like_ok(log, r'Creating process id file', 'right message')
    like_ok(log, rf'Worker {spawn[0]} started', 'right message')
    like_ok(log, rf'Stopping worker {spawn[0]} gracefully \(25 seconds\)', 'right message')
    like_ok(log, rf'Worker {spawn[0]} stopped', 'right message')
    like_ok(log, rf'Manager {os.getpid()} stopped', 'right message')
    prethread.app.log.unsubscribe('message', cb)
    is_deeply_ok(
        [t.name for t in threading.enumerate() if t.name.startswith('Pyjo.Server.Prethread')], [], 'no threads left'
    )

    is_ok(prethread.check_pid(), os.getpid(), 'right process id')
    pid = prethread.pid_file
    ok(os.path.exists(pid), 'process id file has been created')
    del prethread
    gc.collect()
    ok(not os.path.exists(pid), 'process id file has been removed')

with subtest('Multiple workers and graceful shutdown (Pyjo.HelloWorld)'):
    import Pyjo.HelloWorld

    server = []

    class HelloWorld(Pyjo.HelloWorld.object):
        def server(self, server_):
            server.append(server_.workers)

    prethread = Pyjo.Server.Prethread.new(
        app=HelloWorld.new(), heartbeat_interval=0.5, listen=['http://*'], pid_file=tempdir().child('prethread.pid')
    )
    spawn, reap = [], []
    tx = None

    @prethread.on('heartbeat')
    def heartbeat(prethread, id):
        global tx
        if prethread.healthy < 4 or tx is not None:
            return
        with Pyjo.UserAgent.new() as ua:
            tx = ua.get(f'http://127.0.0.1:{prethread.ports()[0]}')
        signal.raise_signal(signal.SIGTERM)

    prethread.on('spawn', lambda prethread, id: spawn.append(id))
    prethread.on('reap', lambda prethread, id: reap.append(id))
    prethread.run()
    is_deeply_ok(server, [4], 'server method has been called once')
    is_deeply_ok(sorted(spawn), sorted(reap), 'four workers spawned and reaped')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'Your Pyjo is working!', 'right content of the application')

with subtest('One worker and immediate shutdown'):
    prethread = Pyjo.Server.Prethread.new(
        accepts=500,
        heartbeat_interval=0.5,
        listen=['http://*'],
        pid_file=tempdir().child('prethread.pid'),
        workers=1,
    )
    spawn, reap, accepts = [], [], []
    tx = graceful = None
    prethread.unsubscribe('request')

    @prethread.on('request')
    def request(prethread, tx):
        accepts.append(Pyjo.IOLoop.singleton.max_accepts)
        tx.res.code = 200
        tx.res.body = b'works too!'
        tx.resume()

    prethread.on('spawn', lambda prethread, id: spawn.append(id))

    @prethread.once('heartbeat')
    def heartbeat(prethread, id):
        global tx
        with Pyjo.UserAgent.new() as ua:
            tx = ua.get(f'http://127.0.0.1:{prethread.ports()[0]}')
        signal.raise_signal(QUIT)

    prethread.on('reap', lambda prethread, id: reap.append(id))
    prethread.on('finish', finish)
    prethread.run()
    is_deeply_ok(accepts, [500], 'right value')
    is_ok(len(spawn), 1, 'one worker spawned')
    is_ok(len(reap), 1, 'one worker reaped')
    ok(not graceful, 'server has been stopped immediately')
    is_ok(tx.res.code, 200, 'right status')
    is_ok(tx.res.body, b'works too!', 'right content')

with subtest('UNIX domain socket'):
    if not hasattr(socket, 'AF_UNIX'):
        skip('no UNIX domain sockets', 2)
    else:
        dir = tempdir()
        sock = dir.child('prethread.sock').to_str()
        prethread = Pyjo.Server.Prethread.new(
            listen=[f'http+unix://{sock.replace("/", "%2F")}'], pid_file=dir.child('prethread.pid'), workers=2
        )
        prethread.unsubscribe('request')

        @prethread.on('request')
        def request(prethread, tx):
            tx.res.code = 200
            tx.res.body = b'unix'
            tx.resume()

        tx = None

        @prethread.on('heartbeat')
        def heartbeat(prethread, id):
            global tx
            if prethread.healthy < 2 or tx is not None:
                return
            with Pyjo.UserAgent.new() as ua:
                tx = ua.get(f'http+unix://{sock.replace("/", "%2F")}/')
            signal.raise_signal(signal.SIGTERM)

        prethread.heartbeat_interval = 0.5
        prethread.run()
        is_ok(tx.res.body, b'unix', 'right content')
        ok(os.path.exists(sock), 'socket is still there')

with subtest('Second INT and TERM'):

    def second_signal(second):
        prethread = Pyjo.Server.Prethread.new(
            heartbeat_interval=0.5, listen=['http://127.0.0.1'], pid_file=tempdir().child('prethread.pid'), workers=1
        )
        prethread.unsubscribe('request')

        # A request that keeps the worker from stopping gracefully
        @prethread.on('request')
        def request(prethread, tx):
            pass

        finished, connections, signalled = [], [], []
        prethread.on('finish', lambda prethread, graceful: finished.append(graceful))

        @prethread.once('heartbeat')
        def heartbeat(prethread, id):
            connections.append(connection := socket.create_connection(('127.0.0.1', prethread.ports()[0])))
            connection.sendall(b'GET / HTTP/1.1\r\nHost: x\r\n\r\n')
            signalled.append(time.monotonic())
            signal.raise_signal(signal.SIGINT)

            # The second signal once the manager has handled the first, as Python handles two of the same signal that
            # come before its handler runs once
            @prethread.once('finish')
            def again(prethread, graceful):
                signal.raise_signal(second)

        prethread.graceful_timeout = 2
        prethread.run()
        for connection in connections:
            connection.close()
        # The time since the first signal, without the start of the workers
        return finished, time.monotonic() - signalled[0]

    finished, elapsed = second_signal(signal.SIGTERM)
    is_deeply_ok(finished, [True], 'a second TERM does nothing')
    finished, elapsed = second_signal(signal.SIGINT)
    is_deeply_ok(finished, [True, False], 'a second INT shuts the server down immediately')
    ok(elapsed < 2, 'stopped before the graceful timeout')

# The manager and the workers close their listen sockets when the server stops gracefully, so that a new connection is
# refused, while a request in progress keeps the worker, but on Windows, where the workers share the sockets of the
# manager
with subtest('A new connection while it stops gracefully'):
    prethread = Pyjo.Server.Prethread.new(
        heartbeat_interval=0.5, listen=['http://127.0.0.1'], pid_file=tempdir().child('prethread.pid'), workers=1
    )
    prethread.graceful_timeout = 3
    prethread.unsubscribe('request')

    # A request that keeps the worker from stopping gracefully
    @prethread.on('request')
    def request(prethread, tx):
        pass

    connections, refused, finished = [], [], []

    @prethread.once('heartbeat')
    def heartbeat(prethread, id):
        port = prethread.ports()[0]
        connections.append(connection := socket.create_connection(('127.0.0.1', port)))
        connection.sendall(b'GET / HTTP/1.1\r\nHost: x\r\n\r\n')
        signal.raise_signal(signal.SIGTERM)

        # A new connection each time the manager waits, until one is refused
        @prethread.on('wait')
        def wait(prethread):
            if refused:
                return
            # Longer than the second after which a client sends its SYN again, as Linux drops the SYN that comes while
            # the socket closes, and refuses the next one
            try:
                socket.create_connection(('127.0.0.1', port), timeout=3).close()
            # A connection that comes while the socket closes is reset, as a refused one is
            except (ConnectionRefusedError, ConnectionResetError):
                refused.append(time.monotonic())

    prethread.on('finish', lambda prethread, graceful: finished.append(time.monotonic()))
    prethread.run()
    for connection in connections:
        connection.close()
    if sys.platform == 'win32':
        ok(not refused, 'the sockets that the workers share stay open on Windows')
    else:
        ok(refused, 'a new connection is refused')
        ok(refused and refused[0] - finished[0] < 2, 'refused before the graceful timeout')

# The delay of a graceful shutdown, which the manager tells the workers, while they serve as before and readiness
# fails, and the listen sockets are closed after it, but on Windows
with subtest('Shutdown delay'):
    import Pyjoyment

    import http.client

    app = Pyjoyment.new()
    app.log.level = 'fatal'
    app.plugin('Health')
    app.routes.get('/wait').to(cb=lambda c: c.render_later())
    prethread = Pyjo.Server.Prethread.new(
        app=app,
        heartbeat_interval=0.5,
        listen=['http://127.0.0.1'],
        pid_file=tempdir().child('prethread.pid'),
        shutdown_delay=1,
        workers=1,
    )
    prethread.graceful_timeout = 2

    def get(port, path):
        connection = http.client.HTTPConnection('127.0.0.1', port, timeout=2)
        try:
            connection.request('GET', path)
            return connection.getresponse().status
        finally:
            connection.close()

    connections, codes, refused, finished, started = [], {'livez': [], 'readyz': []}, [], [], []
    waits = []

    @prethread.once('heartbeat')
    def heartbeat(prethread, id):
        port = prethread.ports()[0]
        # A request that keeps the worker from stopping gracefully
        connections.append(connection := socket.create_connection(('127.0.0.1', port)))
        connection.sendall(b'GET /wait HTTP/1.1\r\nHost: x\r\n\r\n')
        started.append(time.monotonic())
        signal.raise_signal(signal.SIGTERM)

        # The probes during the delay, and a new connection after it, each time the manager waits
        @prethread.on('wait')
        def wait(prethread):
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

    prethread.on('finish', lambda prethread, graceful: finished.append(time.monotonic()))
    prethread.run()
    for connection in connections:
        connection.close()
    ok(codes['livez'] and set(codes['livez']) == {200}, 'served during the delay')
    ok(503 in codes['readyz'], 'not ready during the delay')
    ok(finished and finished[0] - started[0] >= 1, 'graceful shutdown after the delay')
    ok(len(waits) < 50, f'the manager waits as before after the delay ({len(waits)} times)')
    if sys.platform == 'win32':
        ok(not refused, 'the sockets that the workers share stay open on Windows')
    else:
        ok(refused, 'a new connection is refused after the delay')

with subtest('HUP'):
    if sys.platform == 'win32':
        skip('no HUP on Windows', 3)
    else:
        prethread = Pyjo.Server.Prethread.new(
            heartbeat_interval=0.5, listen=['http://127.0.0.1'], pid_file=tempdir().child('prethread.pid'), workers=1
        )
        spawn, reap = [], []
        prethread.on('spawn', lambda prethread, id: spawn.append(id))

        @prethread.on('reap')
        def reaped(prethread, id):
            reap.append(id)
            signal.raise_signal(signal.SIGTERM)

        prethread.once('heartbeat', lambda prethread, id: signal.raise_signal(signal.SIGHUP))
        prethread.run()
        ok(len(spawn) >= 2, 'worker restarted')
        is_ok(reap[0], spawn[0], 'first worker stopped')

        prethread = Pyjo.Server.Prethread.new(
            heartbeat_interval=0.5, listen=['http://127.0.0.1'], pid_file=tempdir().child('prethread.pid'), workers=1
        )
        reloads = []

        @prethread.on('reload')
        def reload(prethread):
            reloads.append(True)
            signal.raise_signal(signal.SIGTERM)

        prethread.once('heartbeat', lambda prethread, id: signal.raise_signal(signal.SIGHUP))
        prethread.run()
        is_deeply_ok(reloads, [True], 'event emitted')

with subtest('A worker that does not stop is left'):
    prethread = Pyjo.Server.Prethread.new(
        graceful_timeout=0.5,
        heartbeat_interval=0.2,
        listen=['http://127.0.0.1'],
        pid_file=tempdir().child('prethread.pid'),
        workers=1,
    )
    prethread.unsubscribe('request')
    release, blocked = threading.Event(), threading.Event()

    # A request that blocks the event loop of the worker
    @prethread.on('request')
    def request(prethread, tx):
        blocked.set()
        release.wait(30)

    prethread.app.log.level = 'trace'
    prethread.app.log.unsubscribe('message')
    log = ''
    cb = prethread.app.log.on('message', message)
    connections = []

    @prethread.once('heartbeat')
    def heartbeat(prethread, id):
        connections.append(connection := socket.create_connection(('127.0.0.1', prethread.ports()[0])))
        connection.sendall(b'GET / HTTP/1.1\r\nHost: x\r\n\r\n')

        # TERM once the worker is blocked by the request, which a loaded system may give it later than the next wait
        @prethread.on('wait')
        def wait(prethread):
            if blocked.is_set():
                prethread.unsubscribe('wait', wait)
                signal.raise_signal(signal.SIGTERM)

    # The debug mode of asyncio, which PYTHONDEVMODE turns on, logs the callback that blocks the worker, as it is slow,
    # until the worker that is left ends
    logger = logging.getLogger('asyncio')
    level = logger.level
    logger.setLevel(logging.ERROR)
    try:
        started = time.monotonic()
        prethread.run()
        elapsed = time.monotonic() - started
        release.set()
        for thread in threading.enumerate():
            if thread.name == 'Pyjo.Server.Prethread':
                thread.join(10)
    finally:
        logger.setLevel(level)
    for connection in connections:
        connection.close()
    prethread.app.log.unsubscribe('message', cb)
    ok(elapsed < 10, 'manager stopped')
    like_ok(log, r'Worker \d+ does not stop, leaving it', 'right message')

with subtest('The manager leaves the children of the application'):
    if sys.platform == 'win32':
        skip('no CHLD on Windows', 1)
    else:
        prethread = Pyjo.Server.Prethread.new(
            heartbeat_interval=0.5, listen=['http://127.0.0.1'], pid_file=tempdir().child('prethread.pid'), workers=1
        )
        handler = signal.getsignal(signal.SIGCHLD)
        handlers = []

        @prethread.once('heartbeat')
        def heartbeat(prethread, id):
            handlers.append(signal.getsignal(signal.SIGCHLD))
            signal.raise_signal(signal.SIGTERM)

        prethread.run()
        is_deeply_ok(handlers, [handler], 'no handler of CHLD')

# Not in Mojolicious: a thread of management, which serves the listen sockets of management alone, apart from the threads
# of the application, and starts again when it stops
with subtest('Thread of management'):
    import Pyjoyment

    app = Pyjoyment.new()
    app.routes.get('/', lambda c: c.render(text=str(threading.get_native_id())))
    app.routes.get('/metrics').requires(management=True).to(cb=lambda c: c.render(text=str(threading.get_native_id())))
    listen = ['http://127.0.0.1', 'http://127.0.0.1?management=1']
    prethread = Pyjo.Server.Prethread.new(
        app=app, heartbeat_interval=0.5, listen=listen, pid_file=tempdir().child('prethread.pid'), workers=2
    )
    spawn, reap, got = [], [], {}
    prethread.on('spawn', lambda prethread, id: spawn.append(id))
    prethread.on('reap', lambda prethread, id: reap.append(id))
    prethread.app.log.level = 'trace'
    prethread.app.log.unsubscribe('message')
    log = ''
    cb = prethread.app.log.on('message', message)

    @prethread.on('heartbeat')
    def heartbeat(prethread, id):
        if prethread.healthy < 3 or 'second' in got:
            return
        application, management = prethread.ports()
        with Pyjo.UserAgent.new() as ua:
            metrics = int(ua.get(f'http://127.0.0.1:{management}/metrics').res.text)
            if 'first' not in got:
                got['first'] = {int(ua.get(f'http://127.0.0.1:{management}/metrics').res.text) for _ in range(4)}
                got['application'] = {int(ua.get(f'http://127.0.0.1:{application}/').res.text) for _ in range(4)}
                got['codes'] = [
                    ua.get(f'http://127.0.0.1:{management}/').res.code,
                    ua.get(f'http://127.0.0.1:{application}/metrics').res.code,
                ]
                # The manager stops the thread gracefully, as it does a worker without a heartbeat
                prethread._kill_worker(metrics, True)
            elif metrics not in got['first']:
                got['second'] = metrics
                signal.raise_signal(signal.SIGTERM)

    prethread.run()
    is_ok(len(got['first']), 1, 'one thread of management')
    ok(not got['first'] & got['application'], 'apart from the threads of the application')
    ok(got['first'] < set(spawn), 'a thread of the server')
    is_deeply_ok(got['codes'], [404, 404], 'each route on its own port')
    ok(got['second'] in spawn, 'started again')
    is_ok(len(spawn), 4, 'two threads of the application and two of management')
    is_deeply_ok(sorted(spawn), sorted(reap), 'all reaped')
    like_ok(log, rf'Worker {got["second"]} of management started', 'right message')
    prethread.app.log.unsubscribe('message', cb)

with subtest('Threads that are ready'):
    import Pyjo.Metrics
    import Pyjo.Metrics.Export
    import Pyjo.Promise
    import Pyjoyment

    # The threads are ready once a file exists, and a route of management tells how many the thread of management knows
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
    # The threads share the metrics, so a reader of all the workers collects them once
    reader = Pyjo.Metrics.Export.MetricReader.new(workers=True)
    app.metrics = Pyjo.Metrics.new().add_reader(reader)

    def values(name):
        return [
            p.value
            for rm in reader.collect().resource_metrics
            for sm in rm.scope_metrics
            for m in sm.metrics
            if m.name == name
            for p in m.data.data_points
        ]

    def gauge(c):
        c.render(text=str(values('pyjo.server.workers.ready')))

    app.routes.get('/gauge').requires(management=True).to(cb=gauge)
    listen = ['http://127.0.0.1', 'http://127.0.0.1?management=1']
    prethread = Pyjo.Server.Prethread.new(
        app=app,
        heartbeat_interval=0.5,
        listen=listen,
        max_clients=7,
        pid_file=tempdir().child('prethread.pid'),
        workers=2,
    )
    prethread.app.log.level = 'fatal'
    ready, got = [], {}
    prethread.on('ready', lambda prethread, id: ready.append(id))

    @prethread.on('heartbeat')
    def heartbeat(prethread, id):
        if prethread.healthy < 3 or 'after' in got:
            return
        application, management = prethread.ports()
        with Pyjo.UserAgent.new() as ua:
            told = ua.get(f'http://127.0.0.1:{management}/ready').res.text
            if 'before' not in got:
                got['before'] = (told, prethread.ready)
                gate.touch()
            elif told == '2':
                got['after'] = (told, prethread.ready)
                got['gauge'] = ua.get(f'http://127.0.0.1:{management}/gauge').res.text
                # The connections of the threads of the application, which share the metrics, without the one of management
                connections = [socket.create_connection(('127.0.0.1', application)) for _ in range(3)]
                for _ in range(200):
                    got['connections'] = values('pyjo.server.connection.count')
                    if got['connections'] == [3]:
                        break
                    time.sleep(0.01)
                got['max'] = values('pyjo.server.connection.max')
                for connection in connections:
                    connection.close()
                signal.raise_signal(signal.SIGTERM)

    prethread.run()
    is_deeply_ok(got['before'], ('0', 0), 'no thread is ready')
    is_deeply_ok(got['after'], ('2', 2), 'the threads of the application are ready')
    is_ok(got['gauge'], '[2]', 'in the metrics of the worker of management')
    is_deeply_ok(got['connections'], [3], 'the connections of the threads of the application')
    is_deeply_ok(got['max'], [14], 'their limits')
    is_deeply_ok(values('pyjo.server.connection.max'), [], 'none once the threads have stopped')
    is_ok(len(ready), 3, 'each thread has told that it is ready')

done_testing()
