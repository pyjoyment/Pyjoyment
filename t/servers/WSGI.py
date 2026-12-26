from Pyjo.Test import *

import importlib
import importlib.util
import os
import shutil
import sys
import tempfile
import textwrap

from http.client import IncompleteRead


# The servers of the dependency group "servers": uv run --only-group servers python -m Pyjo.Prove t/servers
if missing := [m for m in ('waitress',) if not importlib.util.find_spec(m)]:
    plan(skip_all=f'needs the dependency group "servers", without {", ".join(missing)}')

# The servers in processes of their own
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lib'))
Server = importlib.import_module('ServerProcess').Server

APP = """
import Pyjo.IOLoop
import Pyjo.Server.WSGI

wsgi = Pyjo.Server.WSGI.new()
wsgi.unsubscribe('request')


@wsgi.on('request')
def request(wsgi, tx):
    path = str(tx.req.url.path)

    # Path as it was sent
    if path.startswith('/raw/'):
        tx.res.code = 200
        tx.res.body = str(tx.req.raw_path).encode()
        return tx.resume()

    # Chunked content
    if path == '/stream':
        tx.res.code = 200
        tx.res.content.write_chunk(b'Hello ').write_chunk(b'World!').write_chunk(b'')
        return tx.resume()

    # Content given later
    if path == '/later':
        tx.res.code = 200
        tx.res.content.write_chunk(b'Hello ')

        def more(loop):
            tx.res.content.write_chunk(b'World!').write_chunk(b'')

        Pyjo.IOLoop.timer(0.1, more)
        return tx.resume()

    # Response given later
    if path == '/delayed':

        def later(loop):
            tx.res.code = 200
            tx.res.body = b'Hello later!'
            tx.resume()

        Pyjo.IOLoop.timer(0.1, later)
        return

    # Response that ends before its content
    if path == '/abort':
        tx.res.code = 200
        tx.res.content.write_chunk(b'Hello ')
        Pyjo.IOLoop.timer(0.1, lambda loop: tx.abort())
        return tx.resume()

    # Dynamic content
    if path == '/dynamic':
        tx.res.code = 200
        tx.res.content.write(b'Hello ', lambda content, offset: content.write(b'World!').write(b''))
        return tx.resume()

    tx.res.code = 200
    tx.res.headers.content_type = 'text/plain'
    tx.res.body = f'{tx.req.method} {tx.req.url.path} {tx.req.params.to_dict()} {tx.req.body!r}'.encode()
    tx.resume()


app = wsgi.to_wsgi_app()
"""

LITE = """
from Pyjoyment.Lite import app, get

get('/hello', {'text': 'Hello WSGI!'})

application = app.start()
"""

PYTHON = sys.executable
UWSGI = shutil.which('uwsgi', path=os.path.dirname(sys.executable))
SERVERS = [
    (
        'Gunicorn',
        importlib.util.find_spec('gunicorn'),
        [PYTHON, '-m', 'gunicorn', 'app:app', '--bind', '127.0.0.1:{port}'],
    ),
    ('uWSGI', UWSGI, [UWSGI, '--http-socket', '127.0.0.1:{port}', '--module', 'app:app']),
    ('Waitress', True, [PYTHON, '-m', 'waitress', '--listen=127.0.0.1:{port}', 'app:app']),
    (
        'Werkzeug',
        importlib.util.find_spec('werkzeug'),
        [
            PYTHON,
            '-c',
            "from werkzeug.serving import run_simple; from app import app; run_simple('127.0.0.1', {port}, app)",
        ],
    ),
]


with tempfile.TemporaryDirectory() as dir:
    with open(os.path.join(dir, 'app.py'), 'w') as file:
        file.write(textwrap.dedent(APP))

    for name, available, command in SERVERS:
        if not available:
            continue

        with subtest(name):
            server = Server(dir, command)
            try:
                status, headers, body = server.request('GET', '/foo?a=1')
                is_ok(status, 200, 'right status')
                is_ok(body, b"GET /foo {'a': '1'} b''", 'right content')
                # Werkzeug adds a Date header of its own, as http.server does for every response
                is_ok(len(headers.get_all('Date') or []), 2 if name == 'Werkzeug' else 1, 'Date header')

                type = {'Content-Type': 'application/x-www-form-urlencoded'}
                status, headers, body = server.request('POST', '/form', b'x=1&y=2', type)
                is_ok(body, b"POST /form {'x': '1', 'y': '2'} b'x=1&y=2'", 'form')

                # uWSGI with --http-socket does not read a chunked request body for the application
                status, headers, body = server.request('POST', '/chunked', iter([b'x=1', b'&y=2']), type, True)
                expected = (
                    b"POST /chunked {} b''" if name == 'uWSGI' else b"POST /chunked {'x': '1', 'y': '2'} b'x=1&y=2'"
                )
                is_ok(body, expected, 'chunked request')

                status, headers, body = server.request('GET', '/stream')
                is_ok(body, b'Hello World!', 'chunked content')

                status, headers, body = server.request('GET', '/later')
                is_ok(body, b'Hello World!', 'content given later')

                status, headers, body = server.request('GET', '/delayed')
                is_ok(body, b'Hello later!', 'response given later')

                status, headers, body = server.request('GET', '/dynamic')
                is_ok(body, b'Hello World!', 'dynamic content')

                # uWSGI with --http-socket and Werkzeug send no chunks, so the end of the connection is the end of the body
                if name in ('uWSGI', 'Werkzeug'):
                    is_ok(server.request('GET', '/abort')[2], b'Hello ', 'aborted response')
                else:
                    throws_ok(lambda server=server: server.request('GET', '/abort'), IncompleteRead, 'aborted response')

                status, headers, body = server.request('HEAD', '/foo')
                is_ok(status, 200, 'HEAD request')
                is_ok(body, b'', 'no content')

                status, headers, body = server.request('GET', '/caf%C3%A9/a%20b')
                is_ok(body, b"GET /caf%C3%A9/a%20b {} b''", 'path with UTF-8')

                status, headers, body = server.request('GET', '/raw/a%2Fb%2Cc?d=e')
                is_ok(body, b'/raw/a%2Fb%2Cc', 'raw path')
            except Exception:
                diag(server.output())
                raise
            finally:
                server.close()

    # The script of an application of Pyjoyment.Lite, whose command PYJO_WSGI tells, whatever the arguments of the
    # server are
    with open(os.path.join(dir, 'lite.py'), 'w') as file:
        file.write(textwrap.dedent(LITE))

    with subtest('Pyjoyment.Lite on Waitress, detected with PYJO_WSGI'):
        os.environ['PYJO_WSGI'] = '1'
        try:
            server = Server(dir, [PYTHON, '-m', 'waitress', '--listen=127.0.0.1:{port}', 'lite:application'])
        finally:
            del os.environ['PYJO_WSGI']
        try:
            status, headers, body = server.request('GET', '/hello')
            is_ok(status, 200, 'right status')
            is_ok(body, b'Hello WSGI!', 'right content')
        except Exception:
            diag(server.output())
            raise
        finally:
            server.close()

done_testing()
