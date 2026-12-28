import Pyjo.Cookie.Response
import Pyjo.Message.Response

from Pyjo.Test import *

import contextlib
import http.server
import io
import os
import re
import threading
import urllib.request


def output(cb):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        cb()
    return out.getvalue()


# A server of http.server for the examples with urllib.request.urlopen
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Length', '3')
        self.end_headers()
        self.wfile.write(b'Hi!')

    def log_message(self, *args):
        pass


server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
port = server.server_address[1]


with subtest('Synopsis'):

    def parse():
        from Pyjo.Message.Response import Response

        # Parse
        res = Response()
        res.parse(b'HTTP/1.0 200 OK\x0d\x0a')
        res.parse(b'Content-Length: 12\x0d\x0a')
        res.parse(b'Content-Type: text/plain\x0d\x0a\x0d\x0a')
        res.parse(b'Hello World!')
        print(res.code)
        print(res.headers.content_type)
        print(res.body)

    is_ok(output(parse), "200\ntext/plain\nb'Hello World!'\n", 'parse')

    def parse():
        # Or import the module, as in Google Python Style Guide

        import Pyjo.Message.Response

        # Parse
        res = Pyjo.Message.Response.new()
        res.parse(b'HTTP/1.0 200 OK\x0d\x0a')
        res.parse(b'Content-Length: 12\x0d\x0a')
        res.parse(b'Content-Type: text/plain\x0d\x0a\x0d\x0a')
        res.parse(b'Hello World!')
        print(res.code)
        print(res.headers.content_type)
        print(res.body)

    is_ok(output(parse), "200\ntext/plain\nb'Hello World!'\n", 'parse')

    def build():
        import Pyjo.Message.Response

        # Build
        res = Pyjo.Message.Response.new()
        res.code = 200
        res.headers.content_type = 'text/plain'
        res.body = b'Hello World!'
        print(res.to_bytes())

    like_ok(
        output(build),
        re.compile(
            r"^b'HTTP/1\.1 200 OK\\r\\nContent-Length: 12\\r\\nContent-Type: text/plain\\r\\n"
            r"Date: .+ GMT\\r\\n\\r\\nHello World!'\n$"
        ),
        'build',
    )

with subtest('new'):
    res = Pyjo.Message.Response.new()
    is_ok(res.code, None, 'default')
    res = Pyjo.Message.Response.new(code=200, message='OK')
    is_ok(res.code, 200, 'code')
    is_ok(res.message, 'OK', 'message')
    res = Pyjo.Message.Response.new(urllib.request.urlopen(f'http://127.0.0.1:{port}/'))
    is_ok(res.code, 200, 'code of urllib')
    is_ok(res.body, b'Hi!', 'body of urllib')

with subtest('code'):
    res = Pyjo.Message.Response.new()
    code = res.code
    is_ok(code, None, 'default')
    res.code = 200
    is_ok(res.code, 200, 'set')

with subtest('message'):
    res = Pyjo.Message.Response.new()
    message = res.message
    is_ok(message, None, 'default')
    res.message = 'OK'
    is_ok(res.message, 'OK', 'set')

with subtest('max_message_size'):
    res = Pyjo.Message.Response.new()
    size = res.max_message_size
    is_ok(size, int(os.environ.get('PYJO_MAX_MESSAGE_SIZE') or 2147483648), 'default')
    res.max_message_size = 1024
    is_ok(res.max_message_size, 1024, 'set')

with subtest('text'):
    res = Pyjo.Message.Response.new().set(body='☃'.encode())
    string = res.text
    is_ok(string, '☃', 'decoded')

with subtest('cookies'):
    res = Pyjo.Message.Response.new()
    cookies = res.cookies()
    is_deeply_ok(cookies, [], 'no cookies')
    res = res.cookies(Pyjo.Cookie.Response.new(name='foo', value='bar'))
    res = res.cookies({'name': 'bar', 'value': 'baz'})
    is_deeply_ok(res.headers.every_header('Set-Cookie'), ['foo=bar', 'bar=baz'], 'added')

    def names():
        for cookie in res.cookies():
            print(cookie.name)

    is_ok(output(names), 'foo\nbar\n', 'names of all cookies')

with subtest('default_message'):
    res = Pyjo.Message.Response.new()
    message = res.default_message()
    is_ok(message, 'Not Found', 'default')
    message = res.default_message(418)
    is_ok(message, "I'm a teapot", 'code')

with subtest('extract_start_line'):
    res = Pyjo.Message.Response.new()
    buffer = bytearray(b'HTTP/1.1 200 OK\x0d\x0a')
    boolean = res.extract_start_line(buffer)
    ok(boolean, 'status-line extracted')
    is_ok(buffer, b'', 'buffer lost the status-line')

with subtest('fix_headers'):
    res = Pyjo.Message.Response.new()
    res = res.fix_headers()
    ok(res.headers.date, 'Date')

with subtest('get_start_line_chunk'):
    res = Pyjo.Message.Response.new()
    offset = 0
    data = res.get_start_line_chunk(offset)
    is_ok(data, b'HTTP/1.1 404 Not Found\x0d\x0a', 'chunk')

with subtest('is_client_error'):
    res = Pyjo.Message.Response.new(code=404)
    boolean = res.is_client_error
    is_ok(boolean, True, '4xx')

with subtest('is_empty'):
    res = Pyjo.Message.Response.new(code=204)
    boolean = res.is_empty
    is_ok(boolean, True, 'no content')

with subtest('is_error'):
    res = Pyjo.Message.Response.new(code=500)
    boolean = res.is_error
    is_ok(boolean, True, '5xx')

with subtest('is_info'):
    res = Pyjo.Message.Response.new(code=100)
    boolean = res.is_info
    is_ok(boolean, True, '1xx')

with subtest('is_redirect'):
    res = Pyjo.Message.Response.new(code=302)
    boolean = res.is_redirect
    is_ok(boolean, True, '3xx')

with subtest('is_server_error'):
    res = Pyjo.Message.Response.new(code=503)
    boolean = res.is_server_error
    is_ok(boolean, True, '5xx')

with subtest('is_success'):
    res = Pyjo.Message.Response.new(code=200)
    boolean = res.is_success
    is_ok(boolean, True, '2xx')

with subtest('raise_for_status'):
    res = Pyjo.Message.Response.new(code=200)
    ok(res.raise_for_status() is res, 'response')

    # "404 Not Found"
    throws_ok(
        lambda: Pyjo.Message.Response.new(code=404).raise_for_status(), re.compile(r'^404 Not Found'), 'exception'
    )

with subtest('Error'):
    res = Pyjo.Message.Response.new(code=404).set(body=b'Oops')
    message = None
    try:
        res.raise_for_status()
    except Pyjo.Message.Response.Error as e:
        message = f'{e.message} {e.res.text}'
    is_ok(message, '404 Not Found Oops', 'message and body')
    e = Pyjo.Message.Response.Error.new('404 Not Found', res)
    is_ok(e.message, '404 Not Found', 'message')
    res = e.res
    is_ok(res.code, 404, 'response')

with subtest('start_line_size'):
    res = Pyjo.Message.Response.new()
    size = res.start_line_size
    is_ok(size, 24, 'size')

with subtest('to_urllib'):
    import http.client

    res = Pyjo.Message.Response.new(code=200)
    response = res.to_urllib()
    isa_ok(response, http.client.HTTPResponse, 'response')
    response = res.to_urllib(method='HEAD', url='http://127.0.0.1/')
    is_ok(response.geturl(), 'http://127.0.0.1/', 'response.geturl()')

    # A response for the code that uses urllib
    response = Pyjo.Message.Response.new(code=200).set(body=b'Hi!').to_urllib()
    is_ok(response.read(), b'Hi!', 'response.read()')

server.shutdown()
server.server_close()

done_testing()
