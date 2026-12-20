import Pyjo.HTTP2.Frame

from Pyjo.HTTP2.Frame import END_HEADERS, END_STREAM, HEADERS, SETTINGS, SETTINGS_MAX_CONCURRENT_STREAMS
from Pyjo.Test import *


# The examples of the documentation of the module, as t/docs checks the documentation of each module
with subtest('Synopsis'):
    block = b'\x82\x84'

    # Build
    frame = Pyjo.HTTP2.Frame.new(type=SETTINGS, settings=[(SETTINGS_MAX_CONCURRENT_STREAMS, 100)])
    octets = frame.to_bytes()
    octets += Pyjo.HTTP2.Frame.new(type=HEADERS, stream=1, flags=END_HEADERS | END_STREAM, data=block).to_bytes()

    # Parse the frames that are whole at the front of a buffer
    buffer = bytearray(octets)
    parsed = []
    while (frame := Pyjo.HTTP2.Frame.parse(buffer)) is not None:
        parsed.append((frame.type, frame.stream, frame.end_stream))
    is_deeply_ok(parsed, [(SETTINGS, 0, False), (HEADERS, 1, True)], 'frames')

with subtest('Description'):
    for octets, stream in (
        (bytes.fromhex('000000000000000000'), 0),
        (bytes.fromhex('000004020000000003') + bytes(4), 3),
    ):
        buffer = bytearray(octets)
        try:
            frame = Pyjo.HTTP2.Frame.parse(buffer, max_size=16384)
        except Pyjo.HTTP2.Frame.Error as e:
            is_ok(e.stream, stream, f'error of stream {stream}')

with subtest('Functions'):
    body = b'Hello'
    octets = Pyjo.HTTP2.Frame.data_frames(1, body)
    octets = Pyjo.HTTP2.Frame.data_frames(1, body, max_size=16384, end_stream=True)
    is_ok(Pyjo.HTTP2.Frame.parse(bytearray(octets)).data, b'Hello', 'data_frames')
    frames = Pyjo.HTTP2.Frame.split_headers(1, b'\x82\x84', max_size=16384, end_stream=True)
    is_ok(len(frames), 1, 'split_headers')
    is_ok(frames[0].flags, END_HEADERS | END_STREAM, 'flags')
    e = Pyjo.HTTP2.Frame.Error.new(Pyjo.HTTP2.Frame.FRAME_SIZE_ERROR, 'PRIORITY frame of 4 octets', stream=3)
    is_ok(e.message, 'FRAME_SIZE_ERROR: PRIORITY frame of 4 octets', 'message of Error')

done_testing()
