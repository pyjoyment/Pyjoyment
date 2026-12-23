import os


os.environ['PYJO_MODE'] = 'development'

import Pyjo.IOLoop
import Pyjo.Metrics
import Pyjo.Metrics.Export
import Pyjo.Promise
import Pyjo.Reactor.Asyncio
import Pyjo.Server.ASGI
import Pyjo.Server.Daemon
import Pyjo.Server.WSGI
import Pyjo.UserAgent

from Pyjo.File import tempdir
from Pyjo.Test import *
from Pyjo.Util import url_escape
from Pyjoyment.Lite import app, get, websocket

import importlib
import io
import socket
import sys


# Not in Mojolicious: the metrics of the requests on each server, as each one emits the event of a request itself

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lib'))
ASGIClient = importlib.import_module('ASGIClient')

app.log.level = 'fatal'


# The requests in progress, while the request is in progress
@get('/active/:id')
def active(c):
    c.render(text=str(in_progress()))


@websocket('/ws/:id')
def echo(c):
    c.on('message', lambda c, msg: c.send(f'{msg} {in_progress()}').finish(1000))


def collect():
    # The data points of the metrics by name
    return {
        metric.name: list(metric.data.data_points)
        for resource_metrics in reader.collect().resource_metrics
        for scope_metrics in resource_metrics.scope_metrics
        for metric in scope_metrics.metrics
    }


def in_progress():
    return sum(point.value for point in collect().get('http.server.active_requests', []))


def requests():
    # The number of the requests by the route, the status and the version
    return {
        tuple(
            point.attributes.get(name)
            for name in ('http.route', 'http.response.status_code', 'network.protocol.version', 'url.scheme')
        ): point.count
        for point in collect().get('http.server.request.duration', [])
    }


def measure():
    # Metrics of its own for each server
    global reader
    app.metrics = Pyjo.Metrics.new()
    app.metrics.add_reader(reader := Pyjo.Metrics.Export.MetricReader.new())


def talk(ua, url):
    # A WebSocket that sends a message, gets one and is closed by the server
    messages = []

    def connected(ua, tx):
        if not tx.is_websocket:
            messages.append('no WebSocket')
            return Pyjo.IOLoop.stop()
        tx.on('finish', lambda tx, code, reason: Pyjo.IOLoop.stop())
        tx.on('message', lambda tx, msg: messages.append(str(msg)))
        tx.send('hi')

    ua.websocket(url, connected)
    Pyjo.IOLoop.start()
    return messages


# The first one, as the ProactorEventLoop of asyncio.run on Windows cannot watch the connections that the servers of the
# other subtests leave in the reactor
@subtest('ASGI')
def asgi():
    if not isinstance(Pyjo.IOLoop.singleton.reactor, Pyjo.Reactor.Asyncio.object):
        plan(skip_all='the server ASGI needs the reactor of asyncio')
    measure()
    server = Pyjo.Server.ASGI.new(app=app).to_asgi_app()
    status, _, body = ASGIClient.response(ASGIClient.run(server, *ASGIClient.http(path='/active/1')))
    is_deeply_ok([status, body], [200, b'1'], 'one request in progress')
    is_ok(in_progress(), 0, 'no request in progress')
    messages = [{'type': 'websocket.receive', 'text': 'hi'}, {'type': 'websocket.disconnect', 'code': 1000}]
    sent = ASGIClient.run(server, *ASGIClient.websocket('/ws/1', messages))
    is_ok(sent[0]['type'], 'websocket.accept', 'WebSocket')
    is_deeply_ok(
        requests(),
        {('/active/:id', 200, '1.1', 'http'): 1, ('/ws/:id', 101, '1.1', 'http'): 1},
        'right requests with the pattern of the route',
    )
    is_ok(in_progress(), 0, 'no request in progress')


with subtest('HTTP/1.1'):
    measure()
    with Pyjo.Server.Daemon.new(app=app, listen=['http://127.0.0.1'], silent=True) as daemon:
        port = daemon.start().ports()[0]
        with Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton) as ua:
            is_ok(ua.get(f'http://127.0.0.1:{port}/active/1').res.text, '1', 'one request in progress')
            is_ok(ua.get(f'http://127.0.0.1:{port}/active/2').res.text, '1', 'one request on the same connection')
            is_deeply_ok(talk(ua, f'ws://127.0.0.1:{port}/ws/1'), ['hi 0'], 'the handshake is not in progress')
    is_deeply_ok(
        requests(),
        {('/active/:id', 200, '1.1', 'http'): 2, ('/ws/:id', 101, '1.1', 'http'): 1},
        'right requests with the pattern of the route',
    )
    is_ok(in_progress(), 0, 'no request in progress')

with subtest('HTTP/1.1 with subscribers of the application'):
    measure()
    with Pyjo.Server.Daemon.new(app=app, listen=['http://127.0.0.1'], silent=True) as daemon:
        daemon.unsubscribe('request')
        daemon.on('request', lambda daemon, tx: app.handler(tx))
        port = daemon.start().ports()[0]
        with Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton) as ua:
            is_ok(ua.get(f'http://127.0.0.1:{port}/active/1').res.text, '1', 'one request in progress')
    is_ok(in_progress(), 0, 'no request in progress')

with subtest('HTTP/2'):
    measure()
    with Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1'], silent=True) as daemon:
        port = daemon.start().ports()[0]
        with Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton) as ua:
            is_ok(ua.get(f'h2c://127.0.0.1:{port}/active/1').res.text, '1', 'one request in progress')
    is_deeply_ok(requests(), {('/active/:id', 200, '2', 'http'): 1}, 'right request')
    is_ok(in_progress(), 0, 'no request in progress')

with subtest('WSGI'):
    measure()
    env = {
        'REQUEST_METHOD': 'GET',
        'SCRIPT_NAME': '',
        'PATH_INFO': '/active/1',
        'SERVER_PROTOCOL': 'HTTP/1.1',
        'HTTP_HOST': 'localhost:8080',
        'wsgi.input': io.BytesIO(),
        'wsgi.url_scheme': 'http',
    }
    body = Pyjo.Server.WSGI.new(app=app).to_wsgi_app()(env, lambda status, headers, exc_info=None: None)
    is_ok(b''.join(body), b'1', 'one request in progress')
    body.close()
    is_deeply_ok(requests(), {('/active/:id', 200, '1.1', 'http'): 1}, 'right request')
    is_ok(in_progress(), 0, 'no request in progress')


@subtest('User agent on a UNIX domain socket')
def unix():
    dir = tempdir()
    path = dir.child('test.sock').to_str()
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.bind(dir.child('dummy.sock').to_str())
    except (AttributeError, OSError):
        plan(skip_all='UNIX domain socket support required for this test!')
    measure()
    encoded = url_escape(path)
    with Pyjo.Server.Daemon.new(app=app, listen=[f'http+unix://{encoded}'], silent=True) as daemon:
        daemon.start()
        with Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton, metrics=app.metrics) as ua:
            is_ok(ua.get(f'http+unix://{encoded}/active/1').res.text, '1', 'one request in progress')
    is_deeply_ok(
        [point.attributes for point in collect()['http.client.request.duration']],
        [
            {
                'http.request.method': 'GET',
                'http.response.status_code': 200,
                'network.protocol.version': '1.1',
                'server.address': path,
                'url.scheme': 'http',
            }
        ],
        'the path is the address, without a port',
    )


with subtest('Connections of a server'):
    # A connection that is kept alive and a WebSocket, which are open without a request in progress
    measure()

    def connections():
        collected = collect()
        names = ('pyjo.server.connection.count', 'pyjo.server.connection.max', 'http.server.active_requests')
        return [sum(p.value for p in collected[name]) if name in collected else None for name in names]

    got = {}
    daemon = Pyjo.Server.Daemon.new(app=app, listen=['http://127.0.0.1'], max_clients=5, silent=True)
    other = Pyjo.Server.Daemon.new(app=app, ioloop=Pyjo.IOLoop.new(), max_clients=7, silent=True)
    ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)

    async def closed(count):
        # The server learns the end of a connection in a later cycle of the event loop
        for _ in range(200):
            if connections()[0] == count:
                break
            await Pyjo.Promise.timer(0.01)
        return connections()

    async def scenario():
        try:
            port = daemon.ports()[0]
            got['start'] = connections()
            await ua.get_p(f'http://127.0.0.1:{port}/active/1')
            got['keep-alive'] = await closed(1)
            ws = await ua.websocket_p(f'ws://127.0.0.1:{port}/ws/1')
            got['websocket'] = await closed(1)
            await ua.get_p(f'http://127.0.0.1:{port}/active/1')
            got['both'] = await closed(2)
            served = other._serving(other.ioloop)
            got['two servers'] = connections()
            served()
            got['one server'] = connections()
            finished = Pyjo.Promise.new()
            ws.on('finish', lambda *args: finished.resolve())
            ws.finish()
            await finished
            got['closed'] = await closed(1)
        except Exception as e:
            got['error'] = repr(e)
        finally:
            Pyjo.IOLoop.stop()

    max_connections = Pyjo.IOLoop.singleton.max_connections
    Pyjo.IOLoop.next_tick(lambda loop: scenario())
    timeout = Pyjo.IOLoop.timer(10, lambda loop: loop.stop())
    other.ioloop.max_connections = 7
    daemon.run()
    Pyjo.IOLoop.remove(timeout)
    Pyjo.IOLoop.singleton.max_connections = max_connections
    ua.close()
    is_ok(got.get('error'), None, 'no error')
    is_deeply_ok(got.get('start'), [0, 5, None], 'no connection')
    is_deeply_ok(got.get('keep-alive'), [1, 5, 0], 'kept alive without a request')
    is_deeply_ok(got.get('websocket'), [1, 5, 0], 'WebSocket on the same connection')
    is_deeply_ok(got.get('both'), [2, 5, 0], 'WebSocket and one kept alive')
    is_deeply_ok(got.get('two servers'), [2, 12, 0], 'two servers of the same metrics')
    is_deeply_ok(got.get('one server'), [2, 5, 0], 'one of them has stopped')
    is_deeply_ok(got.get('closed'), [1, 5, 0], 'WebSocket closed')
    is_deeply_ok(connections()[:2], [None, None], 'none once the server has stopped')
    daemon.close()

done_testing()
