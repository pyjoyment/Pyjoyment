import Pyjo.HTTP2.Frame

from Pyjo.HTTP2.Frame import (
    ACK,
    CONTINUATION,
    DATA,
    END_HEADERS,
    END_STREAM,
    ENHANCE_YOUR_CALM,
    FLOW_CONTROL_ERROR,
    FRAME_SIZE_ERROR,
    GOAWAY,
    HEADERS,
    PING,
    PRIORITY,
    PROTOCOL_ERROR,
    PUSH_PROMISE,
    RST_STREAM,
    SETTINGS,
    SETTINGS_ENABLE_PUSH,
    SETTINGS_INITIAL_WINDOW_SIZE,
    SETTINGS_MAX_CONCURRENT_STREAMS,
    SETTINGS_MAX_FRAME_SIZE,
    WINDOW_UPDATE,
)
from Pyjo.Test import *


def eval_(cb):
    try:
        cb()
    except Exception as e:
        return e


def roundtrip(frame):
    buffer = bytearray(frame.to_bytes())
    parsed = Pyjo.HTTP2.Frame.parse(buffer)
    is_ok(buffer, bytearray(), 'whole frame taken')
    return parsed


def header(length, type, flags, stream):
    return length.to_bytes(3, 'big') + bytes((type, flags)) + stream.to_bytes(4, 'big')


with subtest('DATA'):
    frame = Pyjo.HTTP2.Frame.new(type=DATA, stream=1, flags=END_STREAM, data=b'Hello')
    is_ok(frame.to_bytes(), header(5, DATA, END_STREAM, 1) + b'Hello', 'octets')
    frame = roundtrip(frame)
    is_ok(frame.type, DATA, 'type')
    is_ok(frame.stream, 1, 'stream')
    is_ok(frame.data, b'Hello', 'data')
    ok(frame.end_stream, 'end of stream')
    is_ok(frame.length, 5, 'length')

with subtest('Padding'):
    frame = roundtrip(Pyjo.HTTP2.Frame.new(type=DATA, stream=3, data=b'Hi', padding=4))
    is_ok(frame.data, b'Hi', 'data without padding')
    is_ok(frame.padding, 4, 'padding')
    is_ok(frame.length, 7, 'length with padding, as flow control counts it')
    ok(not frame.end_stream, 'not the end of the stream')

with subtest('HEADERS'):
    frame = roundtrip(
        Pyjo.HTTP2.Frame.new(
            type=HEADERS, stream=5, flags=END_HEADERS | END_STREAM, data=b'\x82\x84', priority=(True, 3, 15), padding=2
        )
    )
    is_ok(frame.data, b'\x82\x84', 'field block fragment')
    is_deeply_ok(frame.priority, (True, 3, 15), 'priority')
    ok(frame.end_headers, 'end of headers')
    ok(frame.end_stream, 'end of stream')
    frame = roundtrip(Pyjo.HTTP2.Frame.new(type=HEADERS, stream=7, data=b'\x82'))
    is_ok(frame.priority, None, 'no priority')
    ok(not frame.end_headers, 'not the end of headers')

with subtest('PRIORITY, RST_STREAM, WINDOW_UPDATE'):
    is_deeply_ok(
        roundtrip(Pyjo.HTTP2.Frame.new(type=PRIORITY, stream=3, priority=(False, 1, 200))).priority,
        (False, 1, 200),
        'priority',
    )
    is_ok(roundtrip(Pyjo.HTTP2.Frame.new(type=RST_STREAM, stream=3, error=0x8)).error, 0x8, 'error of RST_STREAM')
    is_ok(roundtrip(Pyjo.HTTP2.Frame.new(type=WINDOW_UPDATE, stream=0, increment=65535)).increment, 65535, 'increment')

with subtest('SETTINGS'):
    settings = [(SETTINGS_MAX_CONCURRENT_STREAMS, 100), (SETTINGS_INITIAL_WINDOW_SIZE, 1048576), (0x99, 7)]
    frame = roundtrip(Pyjo.HTTP2.Frame.new(type=SETTINGS, settings=settings))
    is_deeply_ok(frame.settings, settings, 'settings, an unknown one too')
    ok(not frame.ack, 'no ACK')
    frame = Pyjo.HTTP2.Frame.new(type=SETTINGS, flags=ACK)
    is_ok(frame.to_bytes(), header(0, SETTINGS, ACK, 0), 'octets of ACK')
    ok(roundtrip(frame).ack, 'ACK')

with subtest('PUSH_PROMISE, PING, GOAWAY, CONTINUATION'):
    frame = roundtrip(Pyjo.HTTP2.Frame.new(type=PUSH_PROMISE, stream=1, flags=END_HEADERS, promised=2, data=b'\x82'))
    is_ok(frame.promised, 2, 'promised stream')
    is_ok(frame.data, b'\x82', 'field block fragment')
    frame = roundtrip(Pyjo.HTTP2.Frame.new(type=PING, flags=ACK, data=b'12345678'))
    is_ok(frame.data, b'12345678', 'data of PING')
    ok(frame.ack, 'ACK of PING')
    frame = roundtrip(Pyjo.HTTP2.Frame.new(type=GOAWAY, last_stream=7, error=ENHANCE_YOUR_CALM, data=b'calm down'))
    is_ok(frame.last_stream, 7, 'last stream')
    is_ok(frame.error, ENHANCE_YOUR_CALM, 'error')
    is_ok(frame.data, b'calm down', 'debug data')
    frame = roundtrip(Pyjo.HTTP2.Frame.new(type=CONTINUATION, stream=1, flags=END_HEADERS, data=b'\x84'))
    ok(frame.end_headers, 'end of headers of CONTINUATION')

with subtest('Unknown type and reserved bit'):
    buffer = bytearray(header(3, 0xFA, 0xFF, 0x80000001) + b'abc')
    frame = Pyjo.HTTP2.Frame.parse(buffer)
    is_ok(frame.type, 0xFA, 'type')
    is_ok(frame.stream, 1, 'reserved bit ignored')
    is_ok(frame.data, b'abc', 'payload')
    ok(not frame.end_stream and not frame.ack and not frame.end_headers, 'flags of other types')

with subtest('Incomplete and several frames'):
    octets = Pyjo.HTTP2.Frame.new(type=DATA, stream=1, data=b'one').to_bytes()
    octets += Pyjo.HTTP2.Frame.new(type=DATA, stream=3, data=b'two').to_bytes()
    buffer = bytearray(octets[:5])
    is_ok(Pyjo.HTTP2.Frame.parse(buffer), None, 'header not whole')
    buffer = bytearray(octets[:11])
    is_ok(Pyjo.HTTP2.Frame.parse(buffer), None, 'payload not whole')
    is_ok(len(buffer), 11, 'buffer kept')
    buffer = bytearray(octets)
    is_deeply_ok([Pyjo.HTTP2.Frame.parse(buffer).data, Pyjo.HTTP2.Frame.parse(buffer).data], [b'one', b'two'], 'two')
    is_ok(Pyjo.HTTP2.Frame.parse(buffer), None, 'no more')

with subtest('Maximum size'):
    buffer = bytearray(header(16385, DATA, 0, 1))
    e = eval_(lambda: Pyjo.HTTP2.Frame.parse(buffer))
    is_ok(e.code, FRAME_SIZE_ERROR, 'error before the payload')
    is_ok(e.stream, 0, 'error of the connection')
    is_ok(e.message, 'FRAME_SIZE_ERROR: DATA frame of 16385 octets larger than 16384', 'right message')
    buffer = bytearray(header(16385, DATA, 0, 1) + bytes(16385))
    is_ok(Pyjo.HTTP2.Frame.parse(buffer, max_size=65536).length, 16385, 'larger maximum')

with subtest('split_headers'):
    frames = Pyjo.HTTP2.Frame.split_headers(1, b'a' * 40000, end_stream=True)
    is_deeply_ok([f.type for f in frames], [HEADERS, CONTINUATION, CONTINUATION], 'types')
    is_deeply_ok([len(f.data) for f in frames], [16384, 16384, 7232], 'sizes')
    is_deeply_ok([f.flags for f in frames], [END_STREAM, 0, END_HEADERS], 'flags')
    frames = Pyjo.HTTP2.Frame.split_headers(3, b'\x82', priority=(False, 0, 15))
    is_ok(len(frames), 1, 'one frame')
    is_ok(frames[0].flags, END_HEADERS, 'END_HEADERS')
    is_deeply_ok(roundtrip(frames[0]).priority, (False, 0, 15), 'priority')

with subtest('data_frames'):
    octets = Pyjo.HTTP2.Frame.data_frames(1, b'a' * 40000, end_stream=True)
    buffer = bytearray(octets)
    frames = [Pyjo.HTTP2.Frame.parse(buffer) for _ in range(3)]
    is_ok(buffer, bytearray(), 'three frames')
    is_deeply_ok([len(f.data) for f in frames], [16384, 16384, 7232], 'sizes')
    is_deeply_ok([f.flags for f in frames], [0, 0, END_STREAM], 'END_STREAM on the last one')
    is_ok(b''.join(f.data for f in frames), b'a' * 40000, 'data')
    is_ok(Pyjo.HTTP2.Frame.data_frames(3, memoryview(b'xyz')), header(3, DATA, 0, 3) + b'xyz', 'a view')
    is_ok(Pyjo.HTTP2.Frame.data_frames(5, b'', end_stream=True), header(0, DATA, END_STREAM, 5), 'the end of no data')
    is_ok(Pyjo.HTTP2.Frame.data_frames(5, b''), b'', 'no data without the end')

with subtest('Errors'):
    for octets, code, stream, message in (
        (header(0, DATA, 0, 0), PROTOCOL_ERROR, 0, 'DATA frame on stream 0'),
        (header(0, HEADERS, 0, 0), PROTOCOL_ERROR, 0, 'HEADERS frame on stream 0'),
        (header(0, CONTINUATION, 0, 0), PROTOCOL_ERROR, 0, 'CONTINUATION frame on stream 0'),
        (header(0, SETTINGS, 0, 1), PROTOCOL_ERROR, 0, 'SETTINGS frame on stream 1'),
        (header(8, PING, 0, 1) + bytes(8), PROTOCOL_ERROR, 0, 'PING frame on stream 1'),
        (header(8, GOAWAY, 0, 1) + bytes(8), PROTOCOL_ERROR, 0, 'GOAWAY frame on stream 1'),
        (header(0, DATA, 0x8, 1), FRAME_SIZE_ERROR, 0, 'DATA frame with PADDED of 0 octets'),
        (header(3, DATA, 0x8, 1) + b'\x03ab', PROTOCOL_ERROR, 0, 'DATA frame with 3 octets of padding of 3'),
        (header(3, HEADERS, 0x20, 1) + b'abc', FRAME_SIZE_ERROR, 0, 'HEADERS frame of 3 octets without its priority'),
        (header(4, PRIORITY, 0, 1) + bytes(4), FRAME_SIZE_ERROR, 1, 'PRIORITY frame of 4 octets'),
        (header(5, PRIORITY, 0, 3) + b'\x00\x00\x00\x03\x10', PROTOCOL_ERROR, 3, 'Stream 3 depends on itself'),
        (header(5, RST_STREAM, 0, 1) + bytes(5), FRAME_SIZE_ERROR, 0, 'RST_STREAM frame of 5 octets'),
        (header(6, SETTINGS, ACK, 0) + bytes(6), FRAME_SIZE_ERROR, 0, 'SETTINGS frame with ACK of 6 octets'),
        (header(5, SETTINGS, 0, 0) + bytes(5), FRAME_SIZE_ERROR, 0, 'SETTINGS frame of 5 octets'),
        (
            header(6, SETTINGS, 0, 0) + SETTINGS_ENABLE_PUSH.to_bytes(2, 'big') + (2).to_bytes(4, 'big'),
            PROTOCOL_ERROR,
            0,
            'Setting 0x2 of 2, not 0 or 1',
        ),
        (
            header(6, SETTINGS, 0, 0) + SETTINGS_INITIAL_WINDOW_SIZE.to_bytes(2, 'big') + (2**31).to_bytes(4, 'big'),
            FLOW_CONTROL_ERROR,
            0,
            'SETTINGS_INITIAL_WINDOW_SIZE of 2147483648',
        ),
        (
            header(6, SETTINGS, 0, 0) + SETTINGS_MAX_FRAME_SIZE.to_bytes(2, 'big') + (16383).to_bytes(4, 'big'),
            PROTOCOL_ERROR,
            0,
            'SETTINGS_MAX_FRAME_SIZE of 16383',
        ),
        (
            header(3, PUSH_PROMISE, 0, 1) + bytes(3),
            FRAME_SIZE_ERROR,
            0,
            'PUSH_PROMISE frame of 3 octets without its stream',
        ),
        (header(7, PING, 0, 0) + bytes(7), FRAME_SIZE_ERROR, 0, 'PING frame of 7 octets'),
        (header(7, GOAWAY, 0, 0) + bytes(7), FRAME_SIZE_ERROR, 0, 'GOAWAY frame of 7 octets'),
        (header(3, WINDOW_UPDATE, 0, 1) + bytes(3), FRAME_SIZE_ERROR, 0, 'WINDOW_UPDATE frame of 3 octets'),
        (header(4, WINDOW_UPDATE, 0, 5) + bytes(4), PROTOCOL_ERROR, 5, 'WINDOW_UPDATE frame of 0 on stream 5'),
        (header(4, WINDOW_UPDATE, 0, 0) + bytes(4), PROTOCOL_ERROR, 0, 'WINDOW_UPDATE frame of 0 on stream 0'),
    ):
        buffer = bytearray(octets + b'next')
        e = eval_(lambda buffer=buffer: Pyjo.HTTP2.Frame.parse(buffer))
        isa_ok(e, Pyjo.HTTP2.Frame.Error, f'{message}: error')
        is_ok(e and e.code, code, f'{message}: code')
        is_ok(e and e.stream, stream, f'{message}: stream')
        like_ok(e and e.message, rf'^\w+: {message}$', f'{message}: message')
        is_ok(buffer, bytearray(b'next'), f'{message}: frame taken')

with subtest('Too large to build'):
    e = eval_(lambda: Pyjo.HTTP2.Frame.new(type=DATA, stream=1, data=bytes(2**24)).to_bytes())
    like_ok(e and e.message, r'^Frame of 16777216 octets larger than 16777215', 'right message')

done_testing()
