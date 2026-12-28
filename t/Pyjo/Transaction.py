import Pyjo.Exception
import Pyjo.IOLoop.Server
import Pyjo.Message.Response
import Pyjo.Transaction
import Pyjo.Transaction.HTTP
import Pyjo.UserAgent

from Pyjo.Test import *
from Pyjoyment.Lite import app, get, post, websocket


# raise_for_status of the transactions of a user agent, which Mojolicious does not have

app.log.level = 'fatal'


@get('/')
def index(c):
    c.render(json={'token': 'abc'})


@post('/empty')
def empty(c):
    c.rendered(204)


@get('/redirect')
def redirect(c):
    c.redirect_to('/')


@get('/broken')
def broken(c):
    c.render(json={'detail': 'out of order'}, status=503)


@websocket('/echo')
def echo(c):
    c.on('message', lambda c, msg: c.send(msg).finish())


ua = Pyjo.UserAgent.new()
ua.server.app = app


def error(cb):
    try:
        cb()
    except Pyjo.Transaction.Error as e:
        return e
    return None


def base():
    return f'http://127.0.0.1:{ua.server.url().port}'


with subtest('Success'):
    is_ok(ua.get('/').raise_for_status().json('/token'), 'abc', 'response in a chain')
    tx = ua.post('/empty')
    ok(tx.raise_for_status() is tx.res, 'no content')

with subtest('Response of an error'):
    e = error(lambda: ua.get('/missing').raise_for_status())
    is_ok(e.message, f'GET {base()}/missing: 404 Not Found', 'client error')
    isa_ok(e, Pyjo.Exception.object, 'exception')
    e = error(lambda: ua.get('/broken').raise_for_status())
    is_ok(e.message, f'GET {base()}/broken: 503 Service Unavailable', 'server error without the body')
    is_ok(e.tx.res.json('/detail'), 'out of order', 'body of the response')
    ok(e.res is e.tx.res, 'response')
    isa_ok(e, Pyjo.Message.Response.Error, 'exception of the response')

with subtest('Redirect'):
    e = error(lambda: ua.get('/redirect').raise_for_status())
    is_ok(e.message, f'GET {base()}/redirect: 302 Found', 'not followed')
    ua.max_redirects = 1
    is_ok(ua.get('/redirect').raise_for_status().json('/token'), 'abc', 'followed')
    ua.max_redirects = 0

with subtest('User information'):
    url = ua.server.url().set(path='/missing', userinfo='sri:s3cret')
    e = error(lambda: ua.get(url).raise_for_status())
    unlike_ok(e.message, 's3cret', 'not in the message')

with subtest('Connection error'):
    port = Pyjo.IOLoop.Server.object.generate_port()
    e = error(lambda: ua.get(f'http://127.0.0.1:{port}/').raise_for_status())
    like_ok(e.message, rf'^GET http://127\.0\.0\.1:{port}/: \S', 'request and reason')
    is_ok(e.tx.res.code, None, 'no response')

with subtest('Transaction that is not finished'):
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://example.com/')
    is_ok(error(tx.raise_for_status).message, 'GET http://example.com/: No response', 'no response')

with subtest('Response without a message'):
    # As one of HTTP/2
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://example.com/')
    tx.res.code = 429
    is_ok(error(tx.raise_for_status).message, 'GET http://example.com/: 429 Too Many Requests', 'default message')
    tx.res.code = 599
    is_ok(error(tx.raise_for_status).message, 'GET http://example.com/: 599', 'status only')

with subtest('WebSocket'):
    results = []
    ua.websocket_p('/echo').then(lambda ws: results.append((ws.raise_for_status().code, ws.finish()))).wait()
    is_ok(results[0][0], 101, 'established')

done_testing()
