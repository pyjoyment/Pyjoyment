import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Server.Daemon
import Pyjo.UserAgent

from Pyjo.Test import *
from Pyjoyment.Lite import app, websocket

import importlib.util
import os
import socket
import sys
import tempfile
import textwrap
import threading


# Not in Mojolicious: WebSockets over HTTP/2 with the extended CONNECT of RFC 8441, which the client of the libraries
# h2 and wsproto of the dependency group "servers" speaks, as Hypercorn does with them, so that the server is known to
# speak it as another implementation does, and not only as the client of t/Pyjo/Server_HTTP2.py, and the client of
# Pyjo.UserAgent, which speaks it to Hypercorn

if missing := [m for m in ('h2', 'hypercorn', 'wsproto') if not importlib.util.find_spec(m)]:
    plan(skip_all=f'needs the dependency group "servers", without {", ".join(missing)}')

import h2.config  # noqa: E402
import h2.connection  # noqa: E402
import h2.events  # noqa: E402
import h2.settings  # noqa: E402
import wsproto.connection  # noqa: E402
import wsproto.events  # noqa: E402


ENABLE_CONNECT_PROTOCOL = h2.settings.SettingCodes.ENABLE_CONNECT_PROTOCOL


app.log.level = 'fatal'
finished = []


@websocket('/echo')
def echo(c):
    c.on('message', lambda c, msg: c.send(f'echo {msg}'))
    c.on('finish', lambda c, code, reason: finished.append(code))


daemon = Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1'], silent=True)
port = daemon.start().ports()[0]


def client():
    # A WebSocket on a stream of HTTP/2, both of the libraries, with a request of HTTP on another stream meanwhile
    results = {}
    with socket.create_connection(('127.0.0.1', port), timeout=5) as sock:
        conn = h2.connection.H2Connection(config=h2.config.H2Configuration(client_side=True))
        conn.initiate_connection()
        sock.sendall(conn.data_to_send())
        ws = wsproto.connection.Connection(wsproto.connection.ConnectionType.CLIENT)

        def receive(until):
            while not until():
                if not (data := sock.recv(65536)):
                    return
                for event in conn.receive_data(data):
                    if isinstance(event, h2.events.RemoteSettingsChanged):
                        if (setting := event.changed_settings.get(ENABLE_CONNECT_PROTOCOL)) is not None:
                            results['enable_connect_protocol'] = setting.new_value
                    elif isinstance(event, h2.events.ResponseReceived):
                        results.setdefault('status', {})[event.stream_id] = dict(event.headers)[b':status']
                    elif isinstance(event, h2.events.DataReceived):
                        conn.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
                        if event.stream_id == 1 and event.data:
                            ws.receive_data(event.data)
                            for message in ws.events():
                                results.setdefault('messages', []).append(message)
                        else:
                            results['body'] = results.get('body', b'') + event.data
                    elif isinstance(event, h2.events.StreamEnded):
                        results.setdefault('ended', []).append(event.stream_id)
                    elif isinstance(event, h2.events.StreamReset):
                        results.setdefault('reset', []).append(event.stream_id)
                sock.sendall(conn.data_to_send())

        receive(lambda: 'enable_connect_protocol' in results)
        headers = [
            (':method', 'CONNECT'),
            (':protocol', 'websocket'),
            (':scheme', 'http'),
            (':authority', f'127.0.0.1:{port}'),
            (':path', '/echo'),
            ('sec-websocket-version', '13'),
        ]
        conn.send_headers(1, headers)
        sock.sendall(conn.data_to_send())
        receive(lambda: 1 in results.get('status', {}))

        conn.send_data(1, ws.send(wsproto.events.TextMessage(data='hello')))
        conn.send_headers(3, [(':method', 'GET'), (':scheme', 'http'), (':authority', 'x'), (':path', '/echo')], True)
        sock.sendall(conn.data_to_send())
        receive(lambda: results.get('messages') and 3 in results.get('ended', []))

        # The close frame of the client, which the server answers, and the end of the stream of each side
        conn.send_data(1, ws.send(wsproto.events.CloseConnection(code=1000)))
        sock.sendall(conn.data_to_send())
        receive(lambda: 1 in results.get('ended', []) or 1 in results.get('reset', []))
        conn.end_stream(1)
        conn.close_connection()
        sock.sendall(conn.data_to_send())
    return results


def run():
    # The calls of the libraries block, so they run in a thread of their own while the event loop runs the daemon
    results = {}

    def target():
        try:
            results.update(client())
        except Exception as e:
            results['error'] = repr(e)

    worker = threading.Thread(target=target)
    worker.start()
    id = Pyjo.IOLoop.recurring(0.05, lambda loop: worker.is_alive() or loop.stop())
    Pyjo.IOLoop.start()
    Pyjo.IOLoop.remove(id)
    worker.join()
    return results


with subtest('The client of h2 and wsproto'):
    results = run()
    is_ok(results.get('error'), None, 'no error')
    is_ok(results.get('enable_connect_protocol'), 1, 'SETTINGS_ENABLE_CONNECT_PROTOCOL')
    is_deeply_ok(results.get('status'), {1: b'200', 3: b'404'}, 'WebSocket handshake and the other stream')
    messages = results.get('messages', [])
    ok(isinstance(messages[0], wsproto.events.TextMessage), 'text message')
    is_ok(messages[0].data, 'echo hello', 'echo')
    ok(isinstance(messages[-1], wsproto.events.CloseConnection), 'close frame answered')
    is_ok(messages[-1].code, 1000, 'its code')
    ok(1 in results.get('ended', []), 'stream ended by the server')
    is_ok(results.get('reset'), None, 'no stream reset')
    is_deeply_ok(finished, [1000], 'WebSocket finished with the code of the client')

daemon.stop()

# An application of ASGI alone, which Hypercorn serves over HTTP/2 with prior knowledge
ASGI = """
async def app(scope, receive, send):
    if scope['type'] == 'websocket':
        await receive()
        await send({'type': 'websocket.accept'})
        while (event := await receive())['type'] == 'websocket.receive':
            if event.get('text') == 'bye':
                return await send({'type': 'websocket.close', 'code': 4000, 'reason': 'Bye!'})
            await send({'type': 'websocket.send', 'text': f"echo {event.get('text')} {scope['http_version']}"})
    elif scope['type'] == 'http':
        await receive()
        await send({'type': 'http.response.start', 'status': 200, 'headers': []})
        await send({'type': 'http.response.body', 'body': scope['http_version'].encode()})
"""

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lib'))
Server = importlib.import_module('ServerProcess').Server

with subtest('Pyjo.UserAgent and Hypercorn'):
    with tempfile.TemporaryDirectory() as dir:
        with open(os.path.join(dir, 'app.py'), 'w') as file:
            file.write(textwrap.dedent(ASGI))
        server = Server(dir, [sys.executable, '-m', 'hypercorn', 'app:app', '--bind', '127.0.0.1:{port}'])
        try:
            ua = Pyjo.UserAgent.new()
            url = f'h2c://127.0.0.1:{server.port}'
            is_ok(ua.get(f'{url}/').result.body, b'2', 'request of HTTP/2')
            results = []
            ua.websocket_p(f'{url}/echo').then(results.append, results.append).wait()
            ws = results.pop()
            ok(getattr(ws, 'is_websocket', False), f'WebSocket ({ws})')
            is_ok(ws.handshake.res.version, '2', 'over HTTP/2')
            closes, finished = [], Pyjo.Promise.new()
            ws.on('message', lambda ws, msg: results.append(msg))
            ws.on('finish', lambda ws, code, reason: (closes.append((code, reason)), finished.resolve()))
            ws.send('hello')
            ws.send('bye')
            Pyjo.Promise.race(finished, Pyjo.Promise.timeout(5)).catch(lambda err: None).wait()
            is_deeply_ok(results, ['echo hello 2'], 'message both ways')
            is_deeply_ok(closes, [(4000, 'Bye!')], 'closed by the server')
            ua.close()
        except Exception:
            diag(server.output())
            raise
        finally:
            server.close()

done_testing()
