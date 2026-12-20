import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Server.Daemon
import Pyjo.UserAgent

from Pyjo.Test import *
from Pyjoyment.Lite import app, group, helper, post, under

import importlib.util
import re
import threading
import time


# Not in Mojolicious: a minimal service of gRPC on the routes of Pyjoyment, over HTTP/2 with prior knowledge, which
# the client of grpcio of the dependency group "servers" calls with messages of bytes, without Protobuf, so that the
# core is known to give what the distribution of gRPC needs: the framing of the messages, the trailers of the status,
# Trailers-Only for an error, the body of a request as it arrives, both ways at once, the deadline of grpc-timeout and
# the cancellation of a call

if not importlib.util.find_spec('grpc'):
    plan(skip_all='needs the dependency group "servers", without grpcio')

import grpc  # noqa: E402


app.log.level = 'fatal'
events = []


def message(data):
    # A message of gRPC: no compression, the length and the data
    return b'\x00' + len(data).to_bytes(4, 'big') + data


def messages(buffer):
    # The messages that are whole at the front of the buffer, which keeps the rest
    while len(buffer) >= 5 and len(buffer) >= 5 + (length := int.from_bytes(buffer[1:5], 'big')):
        data = bytes(buffer[5 : 5 + length])
        del buffer[: 5 + length]
        yield data


def reply(c, *datas, status=0, details=None):
    c.res.headers.content_type = 'application/grpc'
    c.res.trailers.header('grpc-status', str(status))
    if details is not None:
        c.res.trailers.header('grpc-message', details)
    c.render(data=b''.join(message(data) for data in datas))


# The deadline of a call, as the distribution would set it from grpc-timeout before every action of its service
def deadline(c):
    if m := re.fullmatch(r'(\d+)([HMSmun])', c.req.headers.header('grpc-timeout') or ''):
        units = {'H': 3600, 'M': 60, 'S': 1, 'm': 1e-3, 'u': 1e-6, 'n': 1e-9}
        c.request_timeout(int(m[1]) * units[m[2]])
    return True


# The deadline that passes, which gRPC answers with DEADLINE_EXCEEDED in the trailers, of a 200 before the response,
# Trailers-Only, and at the end of a response that has started, as the distribution would replace reply.timeout
@helper('reply.timeout')
def deadline_exceeded(c):
    c.res.trailers.header('grpc-status', '4').header('grpc-message', 'Deadline exceeded')
    if c.res.content.is_dynamic:
        return c.finish()
    c.res.headers.content_type = 'application/grpc'
    c.res.body = b''
    return c.rendered(200)


with group():
    under('/test.Echo', deadline)

    @post('/Say')
    def say(c):
        data = next(messages(bytearray(c.req.body)), b'')
        reply(c, data.upper())

    @post('/Fail')
    def fail(c):
        reply(c, status=3, details='Not valid')

    @post('/Count')
    def count(c):
        c.res.headers.content_type = 'application/grpc'
        n = int(next(messages(bytearray(c.req.body)), b'0'))

        def write(c, i=1):
            if i > n:
                c.res.trailers.header('grpc-status', '0')
                return c.write_chunk(b'')
            c.write_chunk(message(str(i).encode()), lambda c: write(c, i + 1))

        write(c)

    @post('/Sum', {'stream_request': True})
    async def sum_(c):
        buffer, total = bytearray(), 0
        async for chunk in c.req.content:
            buffer += chunk
            total += sum(int(data) for data in messages(buffer))
        reply(c, str(total).encode())

    @post('/Chat', {'stream_request': True})
    async def chat(c):
        c.res.headers.content_type = 'application/grpc'
        buffer = bytearray()
        async for chunk in c.req.content:
            buffer += chunk
            for data in messages(buffer):
                c.write_chunk(message(data.upper()))
        c.res.trailers.header('grpc-status', '0')
        c.write_chunk(b'')

    @post('/Stall')
    async def stall(c):
        c.request_timeout(0.2)
        c.res.headers.content_type = 'application/grpc'
        c.write_chunk(message(b'first'))
        try:
            await Pyjo.Promise.timer(5)
        finally:
            events.append('stalled')

    @post('/Wait')
    async def wait(c):
        # The deadline of the server before the one of the client
        if next(messages(bytearray(c.req.body)), b'') == b'server':
            c.request_timeout(0.2)
        try:
            await Pyjo.Promise.timer(5)
            reply(c, b'late')
        finally:
            events.append('cancelled')


daemon = Pyjo.Server.Daemon.new(app=app, listen=['h2c://127.0.0.1'], silent=True)
port = daemon.start().ports()[0]


def run(calls):
    # The calls of grpcio block, so they run in a thread of their own while the event loop runs the daemon
    results = {}

    def target():
        with grpc.insecure_channel(f'127.0.0.1:{port}') as channel:
            for name, call in calls.items():
                try:
                    results[name] = call(channel)
                except grpc.RpcError as e:
                    results[name] = (e.code(), e.details())

    worker = threading.Thread(target=target)
    worker.start()
    id = Pyjo.IOLoop.recurring(0.05, lambda loop: worker.is_alive() or loop.stop())
    Pyjo.IOLoop.start()
    Pyjo.IOLoop.remove(id)
    worker.join()
    return results


def stall(channel):
    # The messages of a stream before its deadline, and its status
    received = []
    try:
        for data in channel.unary_stream('/test.Echo/Stall')(b'', timeout=5):
            received.append(data)
    except grpc.RpcError as e:
        return received, e.code(), e.details()
    return received, None


def bidi(channel):
    # The next message only once the answer of the one before has come, both ways at once
    answered = threading.Event()
    answers = []

    def requests():
        for data in (b'one', b'two', b'three'):
            answered.clear()
            yield data
            if not answered.wait(5):
                return

    for answer in channel.stream_stream('/test.Echo/Chat')(requests(), timeout=5):
        answers.append(answer)
        answered.set()
    return answers


with subtest('The client of grpcio'):
    results = run(
        {
            'unary': lambda channel: channel.unary_unary('/test.Echo/Say')(b'hello', timeout=5),
            'error': lambda channel: channel.unary_unary('/test.Echo/Fail')(b'', timeout=5),
            'server streaming': lambda channel: list(channel.unary_stream('/test.Echo/Count')(b'3', timeout=5)),
            'client streaming': lambda channel: channel.stream_unary('/test.Echo/Sum')(
                iter((b'1', b'2', b'39')), timeout=5
            ),
            'bidi': bidi,
            'deadline': lambda channel: channel.unary_unary('/test.Echo/Wait')(b'', timeout=0.3),
            'deadline of the server': lambda channel: channel.unary_unary('/test.Echo/Wait')(b'server', timeout=5),
            'deadline of a stream': stall,
        }
    )
    is_ok(results['unary'], b'HELLO', 'unary')
    is_deeply_ok(results['error'], (grpc.StatusCode.INVALID_ARGUMENT, 'Not valid'), 'status of an error, Trailers-Only')
    is_deeply_ok(results['server streaming'], [b'1', b'2', b'3'], 'server streaming')
    is_ok(results['client streaming'], b'42', 'client streaming')
    is_deeply_ok(results['bidi'], [b'ONE', b'TWO', b'THREE'], 'both ways at once')
    is_ok(results['deadline'][0], grpc.StatusCode.DEADLINE_EXCEEDED, 'deadline of the client')
    is_deeply_ok(
        results['deadline of the server'],
        (grpc.StatusCode.DEADLINE_EXCEEDED, 'Deadline exceeded'),
        'deadline of the server, Trailers-Only of reply.timeout',
    )
    is_deeply_ok(
        results['deadline of a stream'],
        ([b'first'], grpc.StatusCode.DEADLINE_EXCEEDED, 'Deadline exceeded'),
        'deadline of the server after a message, in the trailers of reply.timeout',
    )
    start = time.monotonic()
    while len(events) < 3 and time.monotonic() - start < 5:
        Pyjo.IOLoop.one_tick()
    is_deeply_ok(sorted(events), ['cancelled', 'cancelled', 'stalled'], 'actions cancelled at the deadlines')

with subtest('Cancellation of a call'):
    events.clear()

    def cancel(channel):
        future = channel.unary_unary('/test.Echo/Wait').future(b'', timeout=5)
        time.sleep(0.3)
        future.cancel()
        return future.cancelled()

    is_ok(run({'cancel': cancel})['cancel'], True, 'cancelled')
    start = time.monotonic()
    while 'cancelled' not in events and time.monotonic() - start < 5:
        Pyjo.IOLoop.one_tick()
    is_deeply_ok(events, ['cancelled'], 'action cancelled')

with subtest('The client of Pyjo.UserAgent'):
    ua = Pyjo.UserAgent.new(ioloop=Pyjo.IOLoop.singleton)
    url = f'h2c://127.0.0.1:{port}/test.Echo'
    headers = {'Content-Type': 'application/grpc', 'TE': 'trailers'}
    results = []
    ua.post_p(f'{url}/Say', headers, message(b'hello')).then(results.append).wait()
    res = results.pop().res
    is_deeply_ok(list(messages(bytearray(res.body))), [b'HELLO'], 'unary')
    is_ok(res.trailers.header('grpc-status'), '0', 'status in the trailers')

    ua.post_p(f'{url}/Fail', headers, message(b'')).then(results.append).wait()
    res = results.pop().res
    is_deeply_ok((res.headers.header('grpc-status'), res.body), ('3', b''), 'status with the headers, Trailers-Only')

    tx = ua.build_tx('POST', f'{url}/Chat', headers)
    tx.req.content.write_chunk(message(b'one'))
    answers = bytearray()
    tx.res.content.unsubscribe('read').on('read', lambda content, chunk: answers.extend(chunk))
    finished = []
    ua.start(tx, lambda ua, tx: finished.append(tx))
    start = time.monotonic()
    while answers != message(b'ONE') and time.monotonic() - start < 5:
        Pyjo.IOLoop.one_tick()
    is_ok(bytes(answers), message(b'ONE'), 'first answer before the next message')
    tx.req.content.write_chunk(message(b'two'), lambda content, *args: content.write_chunk(b''))
    tx.resume()
    while not finished and time.monotonic() - start < 5:
        Pyjo.IOLoop.one_tick()
    is_deeply_ok(list(messages(answers)), [b'ONE', b'TWO'], 'both ways at once')
    is_ok(tx.res.trailers.header('grpc-status'), '0', 'status')
    ua.close()

daemon.stop()

done_testing()
