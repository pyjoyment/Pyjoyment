import Pyjo.HTTP2.Frame
import Pyjo.HTTP2.HPACK

from Pyjo.HTTP2.Frame import DATA, END_HEADERS, END_STREAM, HEADERS, PREFACE, SETTINGS
from Pyjo.Test import *

import socket
import threading


# A client of HTTP/2 with prior knowledge, in a thread of its own, as daemon.run() runs the event loop
def h2c(port, path, results):
    encoder, decoder = Pyjo.HTTP2.HPACK.new(), Pyjo.HTTP2.HPACK.new()
    block = encoder.encode([(':method', 'GET'), (':scheme', 'http'), (':authority', 'localhost'), (':path', path)])
    request = Pyjo.HTTP2.Frame.new(type=HEADERS, stream=1, flags=END_HEADERS | END_STREAM, data=block)
    with socket.create_connection(('127.0.0.1', port), timeout=10) as conn:
        conn.sendall(PREFACE + Pyjo.HTTP2.Frame.new(type=SETTINGS).to_bytes() + request.to_bytes())
        buffer, headers, body = bytearray(), {}, b''
        while chunk := conn.recv(65536):
            buffer += chunk
            while (frame := Pyjo.HTTP2.Frame.parse(buffer)) is not None:
                if frame.type == HEADERS and frame.stream == 1:
                    headers = dict(decoder.decode(frame.data))
                elif frame.type == DATA and frame.stream == 1:
                    body += frame.data
                if frame.end_stream and frame.stream == 1:
                    results.append((headers, body))
                    return


with subtest('Synopsis'):
    import Pyjo.IOLoop
    import Pyjo.Server.Daemon

    daemon = Pyjo.Server.Daemon.new(listen=['h2c://127.0.0.1'], silent=True)

    @daemon.unsubscribe('request').on('request')
    def request(daemon, tx):
        # Request
        method = tx.req.method
        path = tx.req.url.path

        # Response
        tx.res.code = 200
        tx.res.headers.content_type = 'text/plain'
        tx.res.body = f'{method} request for {path}!'.encode()

        # Resume transaction
        tx.resume()

    port = daemon.start().ports()[0]
    results = []

    # The client in a thread of its own, and the event loop stops when it is done
    worker = threading.Thread(target=h2c, args=(port, '/foo', results))
    worker.start()
    Pyjo.IOLoop.recurring(0.05, lambda loop: worker.is_alive() or loop.stop())
    daemon.run()
    worker.join()
    is_ok(len(results), 1, 'daemon.run()')
    headers, body = results[0]
    is_ok(headers[':status'], '200', 'status')
    is_ok(headers['content-type'], 'text/plain', 'header')
    is_ok(body, b'GET request for /foo!', 'content')

with subtest('new'):
    import Pyjo.Server.HTTP2

    h2 = Pyjo.Server.HTTP2.new(daemon, 'b8f8b6e2c6a1f5a9d0e3c4b7a2f1e0d9')
    ok(isinstance(h2, Pyjo.Server.HTTP2.object), 'h2')

with subtest('Attributes'):
    is_ok(h2.id, 'b8f8b6e2c6a1f5a9d0e3c4b7a2f1e0d9', 'id')
    is_ok(h2.max_streams, 100, 'max_streams')
    is_ok(h2.max_header_list_size, 65536, 'max_header_list_size')
    is_ok(h2.max_resets, 200, 'max_resets')
    is_ok(h2.max_control_frames, 1000, 'max_control_frames')

with subtest('read'):
    # The preface and a SETTINGS frame, whose answer goes nowhere, as the connection does not exist
    h2.read(PREFACE + Pyjo.HTTP2.Frame.new(type=SETTINGS).to_bytes())
    pass_ok('h2.read(chunk)')

with subtest('goaway'):
    h2.goaway()
    h2.goaway(Pyjo.HTTP2.Frame.PROTOCOL_ERROR, 'DATA frame on stream 0')
    pass_ok('h2.goaway()')

with subtest('closed'):
    h2.closed()
    pass_ok('h2.closed()')

daemon.stop()

done_testing()
