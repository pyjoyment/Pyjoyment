from Pyjo.Test import *

import importlib
import importlib.util
import json
import os
import sys
import tempfile


# The function of examples/cloud_run_functions on Functions Framework, which Cloud Run runs it on, of the dependency
# group "servers"
if not importlib.util.find_spec('functions_framework'):
    plan(skip_all='needs the dependency group "servers", without functions_framework')
if sys.platform == 'win32':
    plan(skip_all='Functions Framework runs on Gunicorn, which Windows does not have')

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lib'))
Server = importlib.import_module('ServerProcess').Server

SOURCE = os.path.join(os.path.dirname(__file__), '..', '..', 'examples', 'cloud_run_functions', 'function', 'main.py')
CLI = 'from functions_framework import _cli; _cli._cli()'
ENV = {'FUNCTION_TARGET': 'hello', 'PYJO_MODE': 'production', 'PYJO_REVERSE_PROXY': '1', 'PYJO_WSGI': '1'}

with tempfile.TemporaryDirectory() as dir:
    command = [
        sys.executable,
        '-c',
        CLI,
        '--source',
        os.path.abspath(SOURCE),
        '--host',
        '127.0.0.1',
        '--port',
        '{port}',
    ]
    server = Server(dir, command, env=ENV)
    try:
        with subtest('Hello'):
            status, headers, body = server.request('GET', '/')
            is_ok(status, 200, 'right status')
            is_ok(body, b'Hello Pyjoyment on Cloud Run functions!', 'right content')

        with subtest('Function behind the proxy'):
            proxy = {'Host': 'example.com', 'X-Forwarded-Proto': 'https'}
            status, headers, body = server.request('GET', '/function', headers=proxy)
            is_ok(status, 200, 'right status')
            is_ok(json.loads(body)['target'], 'hello', 'right function')
            is_ok(json.loads(body)['url'], 'https://example.com/function', 'right URL')

        with subtest('Body of the request'):
            data = json.dumps({'text': 'x' * 1_000_000}).encode()
            type = {'Content-Type': 'application/json'}
            status, headers, body = server.request('POST', '/echo', data, type)
            is_ok(status, 200, 'right status')
            is_deeply_ok(json.loads(body), json.loads(data), 'right content')
            status, headers, body = server.request('POST', '/echo', [b'{"a"', b':1}'], type, chunked=True)
            is_deeply_ok(json.loads(body), {'a': 1}, 'right content of a chunked request')

        with subtest('Action that waits'):
            is_ok(server.request('GET', '/later')[2], b'Hello later!', 'right content')

        with subtest('Not found'):
            is_ok(server.request('GET', '/missing')[0], 404, 'right status')
    except Exception:
        diag(server.output())
        raise
    finally:
        server.close()
    is_ok(server.process.returncode, 0, 'graceful stop')

done_testing()
