import Pyjo.EventEmitter
import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Server.Daemon
import Pyjo.Server.WSGI
import Pyjo.UserAgent
import Pyjoyment

from Pyjo.Test import *

import contextvars
import socket


var = contextvars.ContextVar('var', default=None)


# Run in a context of its own with a value of the variable, as a request of another one does
def within(value, cb):
    def run():
        var.set(value)
        return cb()

    return contextvars.copy_context().run(run)


# Run the event loop until the promise is settled, with a limit of time
def wait(promise):
    Pyjo.Promise.race(promise, Pyjo.Promise.timeout(5, 'nothing has come')).catch(lambda err: diag(err)).wait()


with subtest('Timers and ticks'):
    results = []
    loop = Pyjo.IOLoop.singleton
    within('a', lambda: loop.next_tick(lambda loop: results.append(('tick', var.get()))))
    within('b', lambda: loop.next_tick(lambda loop: results.append(('tick', var.get()))))
    within('c', lambda: loop.timer(0, lambda loop: results.append(('timer', var.get()))))
    id = within('d', lambda: loop.timer(0.01, lambda loop: results.append(('again', var.get()))))
    within('e', lambda: loop.reactor.again(id, 0.02))
    promise = Pyjo.Promise.new()

    def recurring(loop):
        results.append(('recurring', var.get()))
        var.set('changed')
        if len([name for name, value in results if name == 'recurring']) == 3:
            promise.resolve()

    recurring_id = within('f', lambda: loop.recurring(0.03, recurring))
    wait(promise)
    loop.remove(recurring_id)
    is_deeply_ok(
        results,
        [('tick', 'a'), ('tick', 'b'), ('timer', 'c'), ('again', 'd'), *[('recurring', 'f')] * 3],
        'the context where the callback is given',
    )
    is_ok(var.get(), None, 'nothing left')

with subtest('Handles'):
    reader, writer = socket.socketpair()
    reactor = Pyjo.IOLoop.singleton.reactor
    results, promise = [], Pyjo.Promise.new()

    def readable(reactor, writable):
        results.append((reader.recv(1), var.get()))
        var.set('changed')
        if len(results) == 2:
            promise.resolve()
        else:
            # Watched again in another context
            within('b', lambda: reactor.watch(reader, False, False).watch(reader, True, False))

    within('a', lambda: reactor.io(reader, readable).watch(reader, True, False))
    writer.send(b'12')
    wait(promise)
    reactor.remove(reader)
    reader.close()
    writer.close()
    is_deeply_ok(results, [(b'1', 'a'), (b'2', 'a')], 'the context of the watcher each time')

with subtest('Promises'):
    promise, results = Pyjo.Promise.new(), []

    async def coroutine(value):
        results.append(('coroutine', var.get()))
        var.set('changed')
        await Pyjo.Promise.timer(0.01)
        results.append(('after', var.get()))
        return value

    def handler(value):
        results.append((value, var.get()))
        var.set('changed')

    first = within('a', lambda: promise.then(handler))
    second = within('b', lambda: promise.then(coroutine))
    within('c', lambda: promise.resolve('value'))
    third = within('d', lambda: promise.then(handler))
    fourth = within('e', lambda: Pyjo.Promise.reject('error').catch(handler))
    fifth = within('f', lambda: Pyjo.Promise.new(coroutine('value')))
    wait(Pyjo.Promise.all(first, second, third, fourth, fifth))
    is_deeply_ok(
        sorted(results),
        sorted(
            [
                ('value', 'a'),
                ('coroutine', 'b'),
                ('after', 'changed'),
                ('value', 'd'),
                ('error', 'e'),
                ('coroutine', 'f'),
                ('after', 'changed'),
            ]
        ),
        'the context where the handler is given',
    )
    is_ok(var.get(), None, 'nothing left')

with subtest('Subscribers'):
    emitter, results = Pyjo.EventEmitter.new(), []
    within('a', lambda: emitter.on('event', lambda emitter: results.append(var.get())))
    within('b', lambda: emitter.emit('event'))
    is_deeply_ok(results, ['b'], 'the context of the event')

with subtest('Writes'):
    promise = Pyjo.Promise.new()

    @Pyjo.IOLoop.server(address='127.0.0.1')
    def server(loop, stream, id):
        stream.on('read', lambda stream, chunk: None)

    @Pyjo.IOLoop.client(port=Pyjo.IOLoop.acceptor(server).port)
    def client(loop, err, stream):
        results = []
        within('a', lambda: stream.write(b'a', lambda stream: results.append(var.get())))
        within('b', lambda: stream.write(b'b', lambda stream: promise.resolve([*results, var.get()])))

    values = []
    promise.then(values.append)
    wait(promise)
    Pyjo.IOLoop.remove(client)
    Pyjo.IOLoop.remove(server)
    is_deeply_ok(values, [['a', 'b']], 'the context of each write')

# An application whose requests set the variable before they are dispatched, in the context of the request
app = Pyjoyment.new()
app.log.level = 'fatal'
seen, finished = [], []


@app.hook('before_dispatch')
def before_dispatch(c):
    seen.append(var.get())
    if value := c.param('value'):
        var.set(value)
    c.tx.on('finish', lambda tx, *args: finished.append(var.get()))


@app.routes.get('/value')
def value(c):
    c.render(text=str(var.get()))


@app.routes.get('/later')
async def later(c):
    await Pyjo.Promise.timer(0.01)
    c.render(text=str(var.get()))


@app.routes.get('/chunks')
def chunks(c):
    values = [var.get()]

    def last(c):
        c.finish(' '.join([*values, var.get()]).encode())

    def next(loop):
        var.set('timer')
        c.write_chunk(b'2 ', last)

    def first(c):
        values.append(var.get())
        Pyjo.IOLoop.timer(0.01, next)

    c.write_chunk(b'1 ', first)


def under(c):
    var.set('under')
    return True


app.routes.under('/under', under).get('/').to(cb=lambda c: Pyjo.IOLoop.next_tick(lambda loop: c.render(text=var.get())))


@app.routes.get('/redirect')
def redirect(c):
    c.redirect_to('/value')


@app.routes.websocket('/echo')
def echo(c):
    @c.on('message')
    def message(c, msg):
        c.send(f'{msg} {var.get()}')


daemon = Pyjo.Server.Daemon.new(app=app, listen=['http://127.0.0.1', 'h2c://127.0.0.1'], silent=True).start()
port, h2_port = daemon.ports()

with subtest('Requests of one connection'):
    seen.clear()
    finished.clear()
    buffer, promise = [], Pyjo.Promise.new()

    # Pipelined, so that each is read when the one before it ends
    @Pyjo.IOLoop.client(port=port)
    def connected(loop, err, stream):
        stream.on('read', lambda stream, chunk: buffer.append(chunk))
        stream.on('close', lambda stream: promise.resolve())
        request = 'GET {} HTTP/1.1\r\nHost: x\r\n{}\r\n'
        stream.write(
            ''.join(
                [
                    request.format('/value?value=a', ''),
                    request.format('/later?value=b', ''),
                    request.format('/chunks?value=c', ''),
                    request.format('/value', 'Connection: close\r\n'),
                ]
            ).encode()
        )

    wait(promise)
    body = b''.join(buffer)
    is_ok(body.count(b'HTTP/1.1 200 OK'), 4, 'four responses')
    is_deeply_ok(seen, [None] * 4, 'nothing of the request before')
    is_deeply_ok(finished, ['a', 'b', 'c', None], 'the end of each request')
    like_ok(body, rb'(?s)\r\n\r\naHTTP.*\r\n\r\nbHTTP.*\r\n\r\n2\r\n1 \r\n2\r\n2 \r\n.*\r\nNone$', 'right content')
    ok(b'c c timer' in body, 'the callbacks of the chunks')


def user_agent(base):
    seen.clear()
    ua = Pyjo.UserAgent.new(max_redirects=2)
    results, starts = [], []
    ua.on('start', lambda ua, tx: starts.append(var.get()))

    def get(path, value):
        promise = Pyjo.Promise.new()

        def done(ua, tx):
            results.append((tx.res.text, var.get()))
            var.set('changed')
            promise.resolve(tx)

        def start():
            tx = ua.build_tx('GET', base + path)
            tx.on('finish', lambda tx: results.append(('finish', var.get())))
            ua.start(tx, done)

        within(value, start)
        return promise

    # One after another, on the connection that is kept alive
    transactions = []
    for value in 'a', 'b':
        promise = get(f'/value?value={value * 2}', value)
        promise.then(transactions.append)
        wait(promise)
    is_deeply_ok(results, [('finish', 'a'), ('aa', 'a'), ('finish', 'b'), ('bb', 'b')], 'each its own')
    is_ok(transactions[0].connection, transactions[1].connection, 'same connection')
    is_deeply_ok(starts, ['a', 'b'], 'the context of the request for a subscriber of the user agent')

    # At the same time
    results.clear()
    wait(Pyjo.Promise.all(get('/later?value=1', 'c'), get('/later?value=2', 'd')))
    is_deeply_ok(sorted(results), [('1', 'c'), ('2', 'd'), ('finish', 'c'), ('finish', 'd')], 'at the same time')

    # A nested route
    results.clear()
    wait(get('/under', 'e'))
    is_deeply_ok(results, [('finish', 'e'), ('under', 'e')], 'variable of a nested route')

    # A redirect
    results.clear()
    wait(get('/redirect', 'e'))
    is_deeply_ok(results, [('finish', 'e'), ('None', 'e')], 'redirect')
    is_deeply_ok([value for value in seen if value is not None], [], 'the server has contexts of its own')

    # A timeout, which comes from a timer
    results.clear()
    ua.request_timeout = 0.001
    wait(get('/later', 'f'))
    ua.request_timeout = 0
    is_deeply_ok(results, [('finish', 'f'), ('', 'f')], 'timeout')

    # Cancelled in another context
    results.clear()
    cancelled = within('g', lambda: ua.get_p(f'{base}/later'))
    handled = within('h', lambda: cancelled.catch(lambda err: results.append(var.get())))
    within('i', cancelled.cancel)
    wait(handled)
    is_deeply_ok(results, ['h'], 'cancelled')
    ua.close()


with subtest('User agent with HTTP/1.1'):
    user_agent(f'http://127.0.0.1:{port}')

with subtest('User agent with HTTP/2'):
    user_agent(f'h2c://127.0.0.1:{h2_port}')

with subtest('User agent without a connection'):
    with socket.socket() as free:
        free.bind(('127.0.0.1', 0))
        closed = free.getsockname()[1]
    ua, results, promise = Pyjo.UserAgent.new(), [], Pyjo.Promise.new()

    def refused(ua, tx):
        results.append((bool(tx.error), var.get()))
        promise.resolve()

    within('a', lambda: ua.get(f'http://127.0.0.1:{closed}', refused))
    wait(promise)
    ua.close()
    is_deeply_ok(results, [(True, 'a')], 'connection refused')

with subtest('WebSockets'):
    ua, results, promise = Pyjo.UserAgent.new(), [], Pyjo.Promise.new()

    def opened(ua, tx):
        results.append(('opened', var.get()))
        tx.on('finish', lambda tx, code, reason: promise.resolve(results.append(('finish', var.get()))))

        @tx.on('message')
        def message(tx, msg):
            results.append((msg, var.get()))
            tx.finish()

        within('b', lambda: tx.send('hi', lambda tx: results.append(('sent', var.get()))))

    within('a', lambda: ua.websocket(f'ws://127.0.0.1:{port}/echo?value=server', opened))
    wait(promise)
    ua.close()
    is_deeply_ok(
        results, [('opened', 'a'), ('sent', 'b'), ('hi server', 'a'), ('finish', 'a')], 'the context of the handshake'
    )

daemon.stop()

with subtest('Listen socket that a limit has stopped'):
    loop, results = Pyjo.IOLoop.new(max_connections=1), []

    def accepted(loop, stream, id):
        results.append(var.get())
        var.set('connection')
        stream.on('read', lambda stream, chunk: stream.close())

    id = within('server', lambda: loop.server(accepted, address='127.0.0.1'))
    server_port = loop.acceptor(id).port
    for i in 1, 2:
        with socket.create_connection(('127.0.0.1', server_port)) as handle:
            handle.send(b'x')
            timeout = loop.timer(5, lambda loop: loop.stop())
            while len(results) < i or len(loop._in):
                loop.one_tick()
            loop.remove(timeout)
    loop.remove(id)
    is_deeply_ok(results, ['server', 'server'], 'the context of the server')

with subtest('WSGI'):
    wsgi, seen[:] = Pyjo.Server.WSGI.new(app=app).to_wsgi_app(), []
    for value in 'a', '':
        environ = {
            'PATH_INFO': '/value',
            'QUERY_STRING': f'value={value}',
            'REQUEST_METHOD': 'GET',
            'SCRIPT_NAME': '',
            'SERVER_PROTOCOL': 'HTTP/1.1',
        }
        body = wsgi(environ, lambda status, headers: None)
        is_ok(b''.join(body), b'a' if value else b'None', 'right content')
        body.close()
    is_deeply_ok(seen, [None, None], 'nothing of the request before')

done_testing()
