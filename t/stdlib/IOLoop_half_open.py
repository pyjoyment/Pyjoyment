import Pyjo.File
import Pyjo.IOLoop
import Pyjo.IOLoop.Messages
import Pyjo.IOLoop.Stream
import Pyjo.Promise

from Pyjo.Test import *

import os
import re
import socket
import ssl
import struct
import sys


# A peer that ends only its output, as nc -N and socat do with shutdown, whose connection half_open keeps open for the
# answer, where a stream closes otherwise


# More than the buffers of a socket take at once
big = b'x' * 3_000_000


def tcp():
    listen = socket.create_server(('127.0.0.1', 0))
    # Buffers of a fixed size, as the ones that the system tunes grow to several megabytes on a busy machine
    peer = socket.socket()
    peer.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
    peer.connect(listen.getsockname())
    handle, _ = listen.accept()
    handle.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 65536)
    listen.close()
    handle.setblocking(False)
    return handle, peer


def pair(make=tcp, half_open=True):
    handle, peer = make()
    stream = Pyjo.IOLoop.Stream.new(handle)
    stream.half_open = half_open
    stream.start()
    return stream, peer


def sleep(seconds):
    Pyjo.Promise.timer(seconds).wait()


# The data of a blocking peer until the end
def drain(peer):
    peer.settimeout(10)
    data = b''
    while chunk := peer.recv(131072):
        data += chunk
    peer.close()
    return data


@Pyjo.Promise.coroutine
async def answer(stream):
    request = await stream.read_all_p()
    await stream.write_p(b'got ' + request)
    await stream.close_gracefully_p()


def request(half_open, **options):
    answers = []

    @Pyjo.IOLoop.server(half_open=half_open, **options)
    def server(loop, stream, id):
        answers.append(answer(stream))

    if path := options.get('path'):
        peer = socket.socket(socket.AF_UNIX)
        peer.connect(path)
    else:
        peer = socket.create_connection(('127.0.0.1', Pyjo.IOLoop.acceptor(server).port))
    peer.sendall(b'hello')
    peer.shutdown(socket.SHUT_WR)
    while not answers:
        Pyjo.IOLoop.one_tick()
    errors = []
    answers[0].catch(lambda err: errors.append(str(err))).wait()
    Pyjo.IOLoop.remove(server)
    return drain(peer), errors


with subtest('Server'):
    is_deeply_ok(list(request(True, address='127.0.0.1')), [b'got hello', []], 'answer')
    data, errors = request(False, address='127.0.0.1')
    is_ok(data, b'', 'no answer by default')
    like_ok(errors[0], r'Stream closed before all data has been written', 'closed by default')

with subtest('UNIX domain socket'):
    if sys.platform == 'win32':
        skip('no UNIX domain sockets on Windows', 1)
    else:
        with Pyjo.File.tempdir() as dir:
            path = dir.child('test.sock').to_str()
            is_deeply_ok(list(request(True, path=path)), [b'got hello', []], 'answer')

for name, make in (('TCP', tcp), ('socketpair', socket.socketpair)):
    with subtest(f'Event end: {name}'):
        stream, peer = pair(make)
        events, reads = [], []
        stream.on('read', lambda stream, chunk, events=events: events.append(chunk))
        stream.on('end', lambda stream, events=events: events.append('end'))
        stream.on('close', lambda stream, events=events: events.append('close'))

        # A handle that is still watched would be readable all the time
        def read(reads=reads, original=stream._read_handle):
            reads.append(True)
            original()

        stream._read_handle = read
        peer.sendall(b'abc')
        peer.shutdown(socket.SHUT_WR)
        stream.once_p('end').wait()
        is_deeply_ok(events, [b'abc', 'end'], 'end without close')
        count = len(reads)
        sleep(0.1)
        stream.stop()
        stream.start()
        sleep(0.1)
        is_ok(len(reads), count, 'not watched for reading')
        ok(stream.can_write, 'can be written')
        stream.once_p('end').wait()
        pass_ok('once_p of an end that has come')
        got = []
        stream.read_p().then(got.append).wait()
        is_deeply_ok(got, [None], 'read_p of a stream that has ended')
        stream.write_p(b'answer').wait()
        is_ok(peer.recv(100), b'answer', 'written after the end')
        stream.write(b' and more').close_gracefully()
        stream.once_p('close').wait()
        is_deeply_ok(events, [b'abc', 'end', 'close'], 'closed once')
        is_ok(drain(peer), b' and more', 'written before the close')

with subtest('Without a subscriber of end'):
    stream, peer = pair()
    stream.on('read', lambda stream, chunk: stream.write(chunk * 1_000_000))
    peer.sendall(b'abc')
    peer.shutdown(socket.SHUT_WR)
    closed = stream.once_p('close')
    stream.once_p('read').wait()
    sleep(0.1)
    isnt_ok(stream.handle, None, 'open while something waits to be written')
    received = []
    peer.setblocking(False)
    reader = Pyjo.IOLoop.Stream.new(peer)
    reader.start()
    reader.read_all_p().then(received.append).wait()
    closed.wait()
    is_ok(len(received[0]), 3_000_000, 'everything is written')
    is_ok(stream.handle, None, 'closed gracefully')

with subtest('Iterator'):
    stream, peer = pair()
    got = []

    @Pyjo.Promise.coroutine
    async def collect():
        async for chunk in stream:
            got.append(chunk)
        await stream.write_p(b'done')
        stream.close()

    promise = collect()
    peer.sendall(b'abc')
    peer.shutdown(socket.SHUT_WR)
    promise.wait()
    is_ok(b''.join(got), b'abc', 'chunks until the end')
    is_ok(drain(peer), b'done', 'answer')

with subtest('end_write'):
    requests = []

    @Pyjo.Promise.coroutine
    async def reply(stream):
        requests.append(await stream.read_all_p())
        stream.write(b'got %d' % len(requests[0])).end_write()

    @Pyjo.IOLoop.server(address='127.0.0.1', half_open=True)
    def server(loop, stream, id):
        reply(stream)

    @Pyjo.Promise.coroutine
    async def client():
        stream = await Pyjo.IOLoop.client_p(address='127.0.0.1', port=Pyjo.IOLoop.acceptor(server).port)
        stream.write(big).end_write()
        stream.end_write()
        ok(not stream.can_write, 'cannot be written')
        throws_ok(lambda: stream.write(b'more'), re.compile(r'^Stream has ended its output'), 'write')
        errors = []
        await stream.write_p(b'more').catch(lambda err: errors.append(str(err)))
        like_ok(errors[0], r'Stream has ended its output', 'write_p')
        is_ok(await stream.read_all_p(), b'got 3000000', 'answer')
        is_ok(stream.handle, None, 'closed')

    client().wait()
    ok(requests[0] == big, 'everything is written before the end')
    Pyjo.IOLoop.remove(server)

with subtest('Both directions'):
    stream, peer = pair()
    stream.on('end', lambda stream: None)
    peer.shutdown(socket.SHUT_WR)
    stream.once_p('end').wait()
    isnt_ok(stream.handle, None, 'open')
    stream.end_write()
    is_ok(stream.handle, None, 'end_write after the end')
    is_ok(drain(peer), b'', 'end')

    stream, peer = pair()
    events = []
    stream.on('end', lambda stream: events.append('end'))
    stream.on('close', lambda stream: events.append('close'))
    stream.end_write()
    is_ok(peer.recv(100), b'', 'end of the output')
    sleep(0.1)
    is_deeply_ok(events, [], 'still read')
    peer.close()
    stream.once_p('close').wait()
    is_deeply_ok(events, ['end', 'close'], 'the end after end_write')
    stream.end_write()
    pass_ok('end_write of a stream that is closed')

with subtest('Inactivity timeout'):
    stream, peer = pair()
    events = []
    stream.on('end', lambda stream: events.append('end'))
    stream.on('timeout', lambda stream: events.append('timeout'))
    stream.timeout = 0.3
    peer.shutdown(socket.SHUT_WR)
    stream.once_p('close').wait()
    is_deeply_ok(events, ['end', 'timeout'], 'closed after the timeout')
    peer.close()

with subtest('A peer that is gone'):
    stream, peer = pair()
    stream.on('end', lambda stream: None)
    peer.shutdown(socket.SHUT_WR)
    stream.once_p('end').wait()
    peer.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('hh' if sys.platform == 'win32' else 'ii', 1, 0))
    peer.close()
    errors = []
    stream.write_p(big).catch(lambda err: errors.append(str(err))).wait()
    like_ok(errors[0], r'Stream closed before all data has been written', 'rejected')
    is_ok(stream.handle, None, 'closed')

with subtest('Messages'):
    stream, peer = pair()
    messages = Pyjo.IOLoop.Messages.new(stream)
    got = []
    messages.on('message', lambda messages, message: got.append(message))

    @messages.on('end')
    def end(messages):
        messages.send(b'%d' % len(got))
        messages.close_gracefully()

    peer.sendall(b'one\ntwo\n')
    peer.shutdown(socket.SHUT_WR)
    stream.once_p('close').wait()
    is_deeply_ok(got, [b'one', b'two'], 'messages')
    is_ok(drain(peer), b'2\n', 'a message after the end')

with subtest('TLS'):
    error = re.compile(r'^TLS cannot end one direction of a connection')
    throws_ok(lambda: Pyjo.IOLoop.server(lambda *args: None, tls=True, half_open=True), error, 'server')
    throws_ok(lambda: Pyjo.IOLoop.client(lambda *args: None, tls=True, half_open=True), error, 'client')
    handle, peer = tcp()
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    with Pyjo.IOLoop.Stream.new(context.wrap_socket(handle, do_handshake_on_connect=False)) as stream:
        throws_ok(lambda: setattr(stream, 'half_open', True), error, 'half_open')
        stream.half_open = False
        ok(not stream.half_open, 'false is allowed')
        throws_ok(stream.end_write, error, 'end_write')
    peer.close()

with subtest('A pipe'):
    r, w = os.pipe()
    os.close(r)
    with Pyjo.IOLoop.Stream.new(os.fdopen(w, 'wb', buffering=0)) as stream:
        throws_ok(stream.end_write, re.compile(r'^Only a socket has one direction to end'), 'end_write')

done_testing()
