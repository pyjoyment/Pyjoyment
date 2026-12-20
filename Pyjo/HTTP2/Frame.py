"""
Pyjo.HTTP2.Frame - Frames of HTTP/2
===================================
::

    import Pyjo.HTTP2.Frame

    from Pyjo.HTTP2.Frame import END_HEADERS, END_STREAM, HEADERS, SETTINGS, SETTINGS_MAX_CONCURRENT_STREAMS

    # Build
    frame = Pyjo.HTTP2.Frame.new(type=SETTINGS, settings=[(SETTINGS_MAX_CONCURRENT_STREAMS, 100)])
    octets = frame.to_bytes()
    octets += Pyjo.HTTP2.Frame.new(type=HEADERS, stream=1, flags=END_HEADERS | END_STREAM, data=block).to_bytes()

    # Parse the frames that are whole at the front of a buffer
    buffer = bytearray(octets)
    while (frame := Pyjo.HTTP2.Frame.parse(buffer)) is not None:
        print(frame.type, frame.stream, frame.end_stream)

:mod:`Pyjo.HTTP2.Frame` implements the frames of HTTP/2 of :rfc:`9113`, which
it builds and parses, and checks as the RFC asks of each type, as a stream of
0 for a DATA frame or a PING frame of another size than 8 octets. It knows
nothing of the state of a connection or of its streams, which the connection
checks.

A frame of a type that is not known is parsed with its payload in
:attr:`~Pyjo_HTTP2_Frame.data`, as the RFC asks of a receiver to ignore it,
and the reserved bit of the stream identifier is ignored.

A frame that is not valid raises a :class:`Error`, with the code of the RFC and
the stream that it is an error of, ``0`` for an error of the connection, which
the connection answers with GOAWAY, and the identifier of a stream for an error
of that stream, which it answers with RST_STREAM. The frame is taken from the
buffer, so that the connection reads the next one after an error of a stream.
A frame larger than the maximum size is an error of the connection, before its
payload is read, as the RFC lets an endpoint treat any error of a stream, so
that it is never buffered. ::

    try:
        frame = Pyjo.HTTP2.Frame.parse(buffer, max_size=16384)
    except Pyjo.HTTP2.Frame.Error as e:
        if e.stream:
            ...  # RST_STREAM with e.code
        else:
            ...  # GOAWAY with e.code

See also
--------

:mod:`Pyjo.HTTP2.HPACK`, :mod:`Pyjoyment`, https://mojolicious.org.

It has no counterpart in Mojolicious, which has no HTTP/2.

Classes
-------
"""

import Pyjo.Base
import Pyjo.Exception


__all__ = ['Error', 'Pyjo_HTTP2_Frame', 'data_frames', 'parse', 'split_headers']

PREFACE = b'PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n'
"""The connection preface of a client, before its first SETTINGS frame."""

# The types of the frames
DATA = 0x0
HEADERS = 0x1
PRIORITY = 0x2
RST_STREAM = 0x3
SETTINGS = 0x4
PUSH_PROMISE = 0x5
PING = 0x6
GOAWAY = 0x7
WINDOW_UPDATE = 0x8
CONTINUATION = 0x9

TYPES = {
    DATA: 'DATA',
    HEADERS: 'HEADERS',
    PRIORITY: 'PRIORITY',
    RST_STREAM: 'RST_STREAM',
    SETTINGS: 'SETTINGS',
    PUSH_PROMISE: 'PUSH_PROMISE',
    PING: 'PING',
    GOAWAY: 'GOAWAY',
    WINDOW_UPDATE: 'WINDOW_UPDATE',
    CONTINUATION: 'CONTINUATION',
}
"""The names of the types of the frames, by their codes."""

# The flags of the frames; the one of the priority of HEADERS is set by its priority
END_STREAM = 0x1
ACK = 0x1
END_HEADERS = 0x4
PADDED = 0x8
_PRIORITY = 0x20

# The codes of the errors
NO_ERROR = 0x0
PROTOCOL_ERROR = 0x1
INTERNAL_ERROR = 0x2
FLOW_CONTROL_ERROR = 0x3
SETTINGS_TIMEOUT = 0x4
STREAM_CLOSED = 0x5
FRAME_SIZE_ERROR = 0x6
REFUSED_STREAM = 0x7
CANCEL = 0x8
COMPRESSION_ERROR = 0x9
CONNECT_ERROR = 0xA
ENHANCE_YOUR_CALM = 0xB
INADEQUATE_SECURITY = 0xC
HTTP_1_1_REQUIRED = 0xD

ERRORS = {
    NO_ERROR: 'NO_ERROR',
    PROTOCOL_ERROR: 'PROTOCOL_ERROR',
    INTERNAL_ERROR: 'INTERNAL_ERROR',
    FLOW_CONTROL_ERROR: 'FLOW_CONTROL_ERROR',
    SETTINGS_TIMEOUT: 'SETTINGS_TIMEOUT',
    STREAM_CLOSED: 'STREAM_CLOSED',
    FRAME_SIZE_ERROR: 'FRAME_SIZE_ERROR',
    REFUSED_STREAM: 'REFUSED_STREAM',
    CANCEL: 'CANCEL',
    COMPRESSION_ERROR: 'COMPRESSION_ERROR',
    CONNECT_ERROR: 'CONNECT_ERROR',
    ENHANCE_YOUR_CALM: 'ENHANCE_YOUR_CALM',
    INADEQUATE_SECURITY: 'INADEQUATE_SECURITY',
    HTTP_1_1_REQUIRED: 'HTTP_1_1_REQUIRED',
}
"""The names of the codes of the errors."""

# The identifiers of the settings, of RFC 9113, of the extended CONNECT of RFC 8441 and of RFC 9218
SETTINGS_HEADER_TABLE_SIZE = 0x1
SETTINGS_ENABLE_PUSH = 0x2
SETTINGS_MAX_CONCURRENT_STREAMS = 0x3
SETTINGS_INITIAL_WINDOW_SIZE = 0x4
SETTINGS_MAX_FRAME_SIZE = 0x5
SETTINGS_MAX_HEADER_LIST_SIZE = 0x6
SETTINGS_ENABLE_CONNECT_PROTOCOL = 0x8
SETTINGS_NO_RFC7540_PRIORITIES = 0x9

DEFAULT_SETTINGS = {
    SETTINGS_HEADER_TABLE_SIZE: 4096,
    SETTINGS_ENABLE_PUSH: 1,
    SETTINGS_INITIAL_WINDOW_SIZE: 65535,
    SETTINGS_MAX_FRAME_SIZE: 16384,
}
"""The initial values of the settings that have one, until a SETTINGS frame changes them."""

MAX_WINDOW_SIZE = 2**31 - 1
"""The largest window of flow control, and of ``SETTINGS_INITIAL_WINDOW_SIZE``."""

MAX_FRAME_SIZE = 2**24 - 1
"""The largest ``SETTINGS_MAX_FRAME_SIZE``."""

MIN_FRAME_SIZE = 2**14
"""The smallest ``SETTINGS_MAX_FRAME_SIZE``, and its initial value."""


class Error(Pyjo.Exception.object):
    """
    An error of a frame that :func:`parse` reads. ::

        raise Pyjo.HTTP2.Frame.Error.new(PROTOCOL_ERROR, 'DATA frame on stream 0')
    """

    def __init__(self, code: int = PROTOCOL_ERROR, message: str | None = None, stream: int = 0) -> None:
        """::

            e = Pyjo.HTTP2.Frame.Error.new(PROTOCOL_ERROR, 'DATA frame on stream 0')
            e = Pyjo.HTTP2.Frame.Error.new(FRAME_SIZE_ERROR, 'PRIORITY frame of 4 octets', stream=3)

        Construct a new :class:`Error` object, whose message starts with the
        name of its code.
        """
        name = ERRORS.get(code, f'0x{code:x}')
        super().__init__(f'{name}: {message}' if message else name)

        self.code = code
        """::

            code = e.code

        The code of the error, as :data:`PROTOCOL_ERROR`.
        """

        self.stream = stream
        """::

            stream = e.stream

        The stream that it is an error of, ``0`` for an error of the
        connection.
        """


class Pyjo_HTTP2_Frame(Pyjo.Base.object):
    """
    :mod:`Pyjo.HTTP2.Frame` inherits all methods from :mod:`Pyjo.Base` and
    implements the following new ones.
    """

    def __init__(
        self,
        type: int = DATA,
        stream: int = 0,
        flags: int = 0,
        data: bytes = b'',
        padding: int = 0,
        priority: tuple[bool, int, int] | None = None,
        settings: list[tuple[int, int]] | None = None,
        error: int = NO_ERROR,
        last_stream: int = 0,
        increment: int = 0,
        promised: int = 0,
        length: int = 0,
    ) -> None:
        self.type = type
        """::

            type = frame.type

        Type of the frame, as :data:`DATA`, defaults to :data:`DATA`.
        """

        self.stream = stream
        """::

            stream = frame.stream

        Identifier of the stream of the frame, ``0`` for the connection.
        """

        self.flags = flags
        """::

            flags = frame.flags
            frame.flags = END_HEADERS | END_STREAM

        Flags of the frame, as :data:`END_STREAM`. :data:`PADDED` and the
        flag of a priority are set by :attr:`padding` and :attr:`priority`.
        """

        self.data = data
        """::

            data = frame.data

        Payload of a DATA frame without its padding, field block fragment of a
        HEADERS, PUSH_PROMISE or CONTINUATION frame, the 8 octets of a PING
        frame, the debug data of a GOAWAY frame, or the payload of a frame of a
        type that is not known.
        """

        self.padding = padding
        """::

            padding = frame.padding
            frame.padding = 16

        Number of octets of padding of a DATA, HEADERS or PUSH_PROMISE frame,
        which :meth:`to_bytes` adds with :data:`PADDED`.
        """

        self.priority = priority
        """::

            exclusive, dependency, weight = frame.priority

        Priority of a PRIORITY frame, or of a HEADERS frame, where it is
        optional: whether the dependency is exclusive, the stream that it
        depends on, and its weight, from ``0`` to ``255``, for ``1`` to
        ``256``. HTTP/2 deprecates it, so it is read and ignored.
        """

        self.settings: list[tuple[int, int]] = settings if settings is not None else []
        """::

            for identifier, value in frame.settings:
                ...

        Settings of a SETTINGS frame, their identifiers and their values, in
        their order, as :data:`SETTINGS_MAX_CONCURRENT_STREAMS`.
        """

        self.error = error
        """::

            error = frame.error

        Code of the error of a RST_STREAM or GOAWAY frame, as
        :data:`NO_ERROR`.
        """

        self.last_stream = last_stream
        """::

            stream = frame.last_stream

        Last stream of a GOAWAY frame that its sender may have processed.
        """

        self.increment = increment
        """::

            increment = frame.increment

        Increment of the window of a WINDOW_UPDATE frame, from ``1`` to
        :data:`MAX_WINDOW_SIZE`.
        """

        self.promised = promised
        """::

            stream = frame.promised

        Stream that a PUSH_PROMISE frame promises.
        """

        self.length = length
        """::

            length = frame.length

        Length of the payload of a frame that :func:`parse` read, with its
        padding, which counts against the flow control of a DATA frame.
        """

    @property
    def ack(self) -> bool:
        """::

            ack = frame.ack

        Whether a SETTINGS or PING frame acknowledges one of the peer.
        """
        return bool(self.flags & ACK) and self.type in (SETTINGS, PING)

    @property
    def end_headers(self) -> bool:
        """::

            end = frame.end_headers

        Whether a HEADERS, PUSH_PROMISE or CONTINUATION frame ends its field
        block.
        """
        return bool(self.flags & END_HEADERS) and self.type in (HEADERS, PUSH_PROMISE, CONTINUATION)

    @property
    def end_stream(self) -> bool:
        """::

            end = frame.end_stream

        Whether a DATA or HEADERS frame ends its stream.
        """
        return bool(self.flags & END_STREAM) and self.type in (DATA, HEADERS)

    def to_bytes(self) -> bytes:
        """::

            octets = frame.to_bytes()

        The octets of the frame, its header of 9 octets and its payload.
        """
        type = self.type
        flags = self.flags & ~(PADDED | _PRIORITY)
        payload = bytearray()

        if type == HEADERS and self.priority is not None:
            flags |= _PRIORITY
            payload += _priority(self.priority)
        elif type == PRIORITY:
            payload += _priority(self.priority or (False, 0, 15))
        elif type == RST_STREAM:
            payload += self.error.to_bytes(4, 'big')
        elif type == SETTINGS:
            for identifier, value in self.settings:
                payload += identifier.to_bytes(2, 'big') + value.to_bytes(4, 'big')
        elif type == PUSH_PROMISE:
            payload += (self.promised & MAX_WINDOW_SIZE).to_bytes(4, 'big')
        elif type == GOAWAY:
            payload += (self.last_stream & MAX_WINDOW_SIZE).to_bytes(4, 'big') + self.error.to_bytes(4, 'big')
        elif type == WINDOW_UPDATE:
            payload += (self.increment & MAX_WINDOW_SIZE).to_bytes(4, 'big')
        if type not in (PRIORITY, RST_STREAM, SETTINGS, WINDOW_UPDATE):
            payload += self.data

        if self.padding and type in (DATA, HEADERS, PUSH_PROMISE):
            flags |= PADDED
            payload = bytearray((self.padding,)) + payload + bytes(self.padding)

        if len(payload) > MAX_FRAME_SIZE:
            raise Pyjo.Exception.new(f'Frame of {len(payload)} octets larger than {MAX_FRAME_SIZE}')
        header = (
            len(payload).to_bytes(3, 'big') + bytes((type, flags)) + (self.stream & MAX_WINDOW_SIZE).to_bytes(4, 'big')
        )
        return header + bytes(payload)


def parse(buffer: bytearray, max_size: int = MIN_FRAME_SIZE) -> Pyjo_HTTP2_Frame | None:
    """::

        frame = Pyjo.HTTP2.Frame.parse(buffer)
        frame = Pyjo.HTTP2.Frame.parse(buffer, max_size=65536)

    Take the next frame that is whole from the front of ``buffer``, or return
    ``None`` until it is whole, or raise a :class:`Error` for a frame that is
    not valid or larger than ``max_size``, the ``SETTINGS_MAX_FRAME_SIZE`` that
    the endpoint sent, ``16384`` by default.
    """
    if len(buffer) < 9:
        return None
    length = int.from_bytes(buffer[0:3], 'big')
    type = buffer[3]
    flags = buffer[4]
    stream = int.from_bytes(buffer[5:9], 'big') & MAX_WINDOW_SIZE
    name = TYPES.get(type, f'0x{type:x}')

    # Before the payload, so that a frame that is too large is never buffered
    if length > max_size:
        raise Error.new(FRAME_SIZE_ERROR, f'{name} frame of {length} octets larger than {max_size}')
    if len(buffer) < 9 + length:
        return None
    # One copy of a large payload, as a slice of the bytearray would be a second one, through a view that is released
    # before the buffer shrinks, which an export of it forbids, with its slice, which PyPy 8.1.1 keeps exported until its
    # garbage collection; a small one is sliced, as the view costs more than it
    if length > 1024:
        with memoryview(buffer) as view, view[9 : 9 + length] as part:
            payload = bytes(part)
    else:
        payload = bytes(buffer[9 : 9 + length])
    del buffer[: 9 + length]

    frame = Pyjo_HTTP2_Frame(type=type, stream=stream, flags=flags, length=length)

    # The frames of a stream, and the ones of the connection
    if type in (DATA, HEADERS, PRIORITY, RST_STREAM, PUSH_PROMISE, CONTINUATION) and not stream:
        raise Error.new(PROTOCOL_ERROR, f'{name} frame on stream 0')
    if type in (SETTINGS, PING, GOAWAY) and stream:
        raise Error.new(PROTOCOL_ERROR, f'{name} frame on stream {stream}')

    if type in (DATA, HEADERS, PUSH_PROMISE):
        payload = _unpad(frame, payload, name)
        if type == HEADERS and flags & _PRIORITY:
            if len(payload) < 5:
                raise Error.new(FRAME_SIZE_ERROR, f'HEADERS frame of {length} octets without its priority')
            frame.priority = _parse_priority(frame, payload[:5])
            payload = payload[5:]
        elif type == PUSH_PROMISE:
            if len(payload) < 4:
                raise Error.new(FRAME_SIZE_ERROR, f'PUSH_PROMISE frame of {length} octets without its stream')
            frame.promised = int.from_bytes(payload[:4], 'big') & MAX_WINDOW_SIZE
            payload = payload[4:]
        frame.data = payload

    elif type == PRIORITY:
        if length != 5:
            raise Error.new(FRAME_SIZE_ERROR, f'PRIORITY frame of {length} octets', stream)
        frame.priority = _parse_priority(frame, payload)

    elif type == RST_STREAM:
        if length != 4:
            raise Error.new(FRAME_SIZE_ERROR, f'RST_STREAM frame of {length} octets')
        frame.error = int.from_bytes(payload, 'big')

    elif type == SETTINGS:
        if flags & ACK and length:
            raise Error.new(FRAME_SIZE_ERROR, f'SETTINGS frame with ACK of {length} octets')
        if length % 6:
            raise Error.new(FRAME_SIZE_ERROR, f'SETTINGS frame of {length} octets')
        for offset in range(0, length, 6):
            identifier = int.from_bytes(payload[offset : offset + 2], 'big')
            value = int.from_bytes(payload[offset + 2 : offset + 6], 'big')
            _check_setting(identifier, value)
            frame.settings.append((identifier, value))

    elif type == PING:
        if length != 8:
            raise Error.new(FRAME_SIZE_ERROR, f'PING frame of {length} octets')
        frame.data = payload

    elif type == GOAWAY:
        if length < 8:
            raise Error.new(FRAME_SIZE_ERROR, f'GOAWAY frame of {length} octets')
        frame.last_stream = int.from_bytes(payload[:4], 'big') & MAX_WINDOW_SIZE
        frame.error = int.from_bytes(payload[4:8], 'big')
        frame.data = payload[8:]

    elif type == WINDOW_UPDATE:
        if length != 4:
            raise Error.new(FRAME_SIZE_ERROR, f'WINDOW_UPDATE frame of {length} octets')
        frame.increment = int.from_bytes(payload, 'big') & MAX_WINDOW_SIZE
        if not frame.increment:
            raise Error.new(PROTOCOL_ERROR, f'WINDOW_UPDATE frame of 0 on stream {stream}', stream)

    # CONTINUATION, and the types that are not known, which the RFC asks to ignore
    else:
        frame.data = payload

    return frame


def data_frames(
    stream: int, data: bytes | memoryview, max_size: int = MIN_FRAME_SIZE, end_stream: bool = False
) -> bytes:
    """::

        octets = Pyjo.HTTP2.Frame.data_frames(1, body)
        octets = Pyjo.HTTP2.Frame.data_frames(1, body, max_size=16384, end_stream=True)

    The octets of the DATA frames of ``data``, within ``max_size``, the
    ``SETTINGS_MAX_FRAME_SIZE`` of the peer, the last one with
    :data:`END_STREAM` when ``end_stream`` is true, also of no data. The data
    is copied once, as the frames are joined from a view of it.
    """
    view = memoryview(data)
    length = len(view)
    parts: list[bytes | memoryview] = []
    for offset in range(0, length, max_size) if length else (0,):
        part = view[offset : offset + max_size]
        last = offset + max_size >= length
        flags = END_STREAM if end_stream and last else 0
        parts.append(
            len(part).to_bytes(3, 'big') + bytes((DATA, flags)) + (stream & MAX_WINDOW_SIZE).to_bytes(4, 'big')
        )
        parts.append(part)
    if not end_stream and not length:
        return b''
    return b''.join(parts)


def split_headers(
    stream: int,
    block: bytes,
    max_size: int = MIN_FRAME_SIZE,
    end_stream: bool = False,
    priority: tuple[bool, int, int] | None = None,
) -> list[Pyjo_HTTP2_Frame]:
    """::

        frames = Pyjo.HTTP2.Frame.split_headers(1, block)
        frames = Pyjo.HTTP2.Frame.split_headers(1, block, max_size=16384, end_stream=True)

    A HEADERS frame of a field block, and the CONTINUATION frames that the rest
    of it needs, within ``max_size``, the ``SETTINGS_MAX_FRAME_SIZE`` of the
    peer, the last one with :data:`END_HEADERS`.
    """
    first = max_size - (5 if priority is not None else 0)
    frames = [
        Pyjo_HTTP2_Frame(
            type=HEADERS,
            stream=stream,
            flags=END_STREAM if end_stream else 0,
            data=block[:first],
            priority=priority,
        )
    ]
    for offset in range(first, len(block), max_size):
        frames.append(Pyjo_HTTP2_Frame(type=CONTINUATION, stream=stream, data=block[offset : offset + max_size]))
    frames[-1].flags |= END_HEADERS
    return frames


def _check_setting(identifier: int, value: int) -> None:
    # The values that the RFCs restrict; the settings that are not known are ignored
    if identifier in (SETTINGS_ENABLE_PUSH, SETTINGS_ENABLE_CONNECT_PROTOCOL, SETTINGS_NO_RFC7540_PRIORITIES):
        if value > 1:
            raise Error.new(PROTOCOL_ERROR, f'Setting 0x{identifier:x} of {value}, not 0 or 1')
    elif identifier == SETTINGS_INITIAL_WINDOW_SIZE:
        if value > MAX_WINDOW_SIZE:
            raise Error.new(FLOW_CONTROL_ERROR, f'SETTINGS_INITIAL_WINDOW_SIZE of {value}')
    elif identifier == SETTINGS_MAX_FRAME_SIZE:
        if not MIN_FRAME_SIZE <= value <= MAX_FRAME_SIZE:
            raise Error.new(PROTOCOL_ERROR, f'SETTINGS_MAX_FRAME_SIZE of {value}')


def _parse_priority(frame: Pyjo_HTTP2_Frame, payload: bytes) -> tuple[bool, int, int]:
    # A stream that depends on itself is an error of RFC 7540, which RFC 9113 drops with the priorities, and h2spec
    # checks still
    value = int.from_bytes(payload[:4], 'big')
    dependency = value & MAX_WINDOW_SIZE
    if dependency == frame.stream:
        raise Error.new(PROTOCOL_ERROR, f'Stream {frame.stream} depends on itself', frame.stream)
    return bool(value >> 31), dependency, payload[4]


def _priority(priority: tuple[bool, int, int]) -> bytes:
    exclusive, dependency, weight = priority
    return ((exclusive << 31) | dependency & MAX_WINDOW_SIZE).to_bytes(4, 'big') + bytes((weight,))


def _unpad(frame: Pyjo_HTTP2_Frame, payload: bytes, name: str) -> bytes:
    if not frame.flags & PADDED:
        return payload
    if not payload:
        raise Error.new(FRAME_SIZE_ERROR, f'{name} frame with PADDED of 0 octets')
    padding = payload[0]
    if padding >= len(payload):
        raise Error.new(PROTOCOL_ERROR, f'{name} frame with {padding} octets of padding of {len(payload)}')
    frame.padding = padding
    return payload[1 : len(payload) - padding]


new = Pyjo_HTTP2_Frame.new
object = Pyjo_HTTP2_Frame
Frame = Pyjo_HTTP2_Frame
