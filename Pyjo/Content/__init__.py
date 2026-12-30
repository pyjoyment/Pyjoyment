r"""
Pyjo.Content - HTTP content base class
======================================
::

    from Pyjo.Content import Content

    class MyContent(Content):
        def body_contains(self, chunk): ...
        @property
        def body_size(self): ...
        def get_body_chunk(self, offset): ...

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Content

    class MyContent(Pyjo.Content.object):
        def body_contains(self, chunk): ...
        @property
        def body_size(self): ...
        def get_body_chunk(self, offset): ...

:mod:`Pyjo.Content` is an abstract base class for HTTP content containers,
based on `RFC 7230 <https://tools.ietf.org/html/rfc7230>`_ and
`RFC 7231 <https://tools.ietf.org/html/rfc7231>`_, like
:mod:`Pyjo.Content.MultiPart` and :mod:`Pyjo.Content.Single`.

Events
------

:mod:`Pyjo.Content` inherits all events from :mod:`Pyjo.EventEmitter` and can
emit the following new ones.

backpressure
~~~~~~~~~~~~
::

    content.on('backpressure', lambda content, full: ...)

Emitted when the chunks of the body that wait in its iterator pass
:attr:`~Pyjo_Content.max_buffer_size`, with ``True``, and when the iterator
has taken them below it again, with ``False``, for the server of the request,
which stops reading it meanwhile. Note that this event is **EXPERIMENTAL** and
may change without warning!

body
~~~~
::

    content.on('body', lambda content: ...)

Emitted once all headers have been parsed and the body starts. ::

    @content.on('body')
    def body(content):
        if content.headers.header('X-No-MultiPart'):
            content.auto_upgrade = False

drain
~~~~~
::

    content.on('drain', lambda content, offset: ...)

Emitted once all data has been written. ::

    content.on('drain', lambda content, offset: content.write_chunk(str(time.time()).encode()))

finish
~~~~~~
::

    content.on('finish', lambda content: ...)

Emitted once the content of a message has been parsed whole, or its message
has ended with an error, for an iterator of its body. Note that this event is
**EXPERIMENTAL** and may change without warning!

read
~~~~
::

    content.on('read', lambda content, chunk: ...)

Emitted when a new chunk of content arrives. ::

    content.on('read', lambda content, chunk: print(f'Streaming: {chunk}'))

sse
~~~
::

    content.on('sse', lambda content, event: ...)

Emitted when a new Server-Sent Event (SSE) connection has been established,
with ``None`` for the event, and for each new event that arrives. A
subscriber takes the events of the stream from the body, which has them, as
of any other response, without one. Note that this event is
**EXPERIMENTAL** and may change without warning! ::

    @content.on('sse')
    def sse(content, event):
        if event:
            print(f'Type: {event["type"]}, Data: {event["text"]}')
        else:
            print('SSE connection established')

See also
--------

:mod:`Pyjoyment`, https://mojolicious.org.

Ported from `Mojo::Content <https://github.com/mojolicious/mojo/blob/v9.57/lib/Mojo/Content.pm>`_
of Mojolicious 9.57.
"""

import Pyjo.Asset.Memory
import Pyjo.EventEmitter
import Pyjo.Headers
import Pyjo.Promise

from Pyjo.SSE import build_event, parse_event
from Pyjo.Util import _append, _bind_context  # pyright: ignore[reportPrivateUsage]

import builtins
import codecs
import os
import re
import weakref
import zlib

from collections import deque
from collections.abc import AsyncIterator, Callable, Mapping
from typing import Any, Self


type Anything = builtins.object

# A callback of a write gets the content once all data has been written
type DrainCallback = Callable[..., Anything]

BOUNDARY_RE = re.compile(r'\s*multipart.*boundary\s*=\s*(?:"([^"]+)"|([\w\'(),.:?\-+/]+))', re.I)

CHUNK_RE = re.compile(rb'(\x0d\x0a)?([0-9a-fA-F]{1,15})(?:[ \t]*;[^\x0d\x0a]*)?\x0d\x0a')

# Unlike Mojolicious: a length of no more digits than int converts, where Mojo takes any number of them
LENGTH_RE = re.compile(r'([0-9]{1,1024})[ \t]*')


class Pyjo_Content(Pyjo.EventEmitter.object):
    """
    :mod:`Pyjo.Content` inherits all methods from :mod:`Pyjo.EventEmitter` and
    implements the following new ones.
    """

    def __init__(
        self,
        *,
        auto_decompress: bool | None = None,
        auto_relax: bool | None = None,
        headers: Pyjo.Headers.object | None = None,
        max_buffer_size: int | None = None,
        max_leftover_size: int | None = None,
        relaxed: bool | None = None,
        skip_body: bool | None = None,
    ) -> None:
        """::

            content = Pyjo.Content.Single.new()
            content = Pyjo.Content.Single.new(headers=Pyjo.Headers.new())

        Construct a new content object.
        """
        super().__init__()

        self.auto_decompress = auto_decompress
        """::

            boolean = content.auto_decompress
            content.auto_decompress = boolean

        Decompress content automatically if :attr:`is_compressed` is true.
        """

        self.auto_relax = auto_relax
        """::

            boolean = content.auto_relax
            content.auto_relax = boolean

        Try to detect when relaxed parsing is necessary.
        """

        self._max_buffer_size: int | None = max_buffer_size
        self._max_leftover_size: int | None = max_leftover_size

        self.relaxed = relaxed
        """::

            boolean = content.relaxed
            content.relaxed = boolean

        Activate relaxed parsing for responses that are terminated with a
        connection close.
        """

        self.skip_body = skip_body
        """::

            boolean = content.skip_body
            content.skip_body = boolean

        Skip body parsing and finish after headers.
        """

        self._headers = headers

        # The state of the parser and of the generator, as the keys of Mojo's hash
        self._ambiguous = False
        self._body = False
        self._body_buffer: bytes | bytearray | None = None
        self._buffer = bytearray()
        self._chunk_len = 0
        self._chunk_state: str | None = None
        self._chunked = False
        self._chunks = 0
        self._content_length: str | None = None
        # The depth of the parts of nested multipart content
        self._depth = 1
        self._dynamic = False
        self._eof = False
        self._gz: Any = None
        self._gz_total = 0
        self._header_buffer: bytes | None = None
        # A part of multipart content that has exceeded the limits of its headers
        self._header_limit = False
        self._header_size: int | None = None
        self._limit = False
        # The count of the parts that nested multipart content shares, as a reference to a scalar in Mojo
        # The maximum size of the message that has this content, for the decompression
        self._max_size = 0
        self._part_count: list[int] | None = None
        self._post_buffer = b''
        self._pre_buffer = bytearray()
        self._raw_size = 0
        self._real_size: int | None = None
        self._size = 0
        self._sse = False
        self._sse_buffer = bytearray()
        self._sse_start = True
        self._state: str | None = None
        self._too_many_parts = False
        self._trailers: Pyjo.Headers.object | None = None
        self._chunks_iterator: _Chunks | None = None

    @property
    def max_buffer_size(self) -> int:
        """::

            size = content.max_buffer_size
            content.max_buffer_size = 1024

        Maximum size in bytes of buffer for content parser, defaults to the
        value of the ``PYJO_MAX_BUFFER_SIZE`` environment variable or
        ``262144`` (256KiB).
        """
        if self._max_buffer_size is None:
            self._max_buffer_size = int(os.environ.get('PYJO_MAX_BUFFER_SIZE') or 262144)
        return self._max_buffer_size

    @max_buffer_size.setter
    def max_buffer_size(self, value: int) -> None:
        self._max_buffer_size = value

    @property
    def max_leftover_size(self) -> int:
        """::

            size = content.max_leftover_size
            content.max_leftover_size = 1024

        Maximum size in bytes of buffer for pipelined HTTP requests, defaults
        to the value of the ``PYJO_MAX_LEFTOVER_SIZE`` environment variable or
        ``262144`` (256KiB).
        """
        if self._max_leftover_size is None:
            self._max_leftover_size = int(os.environ.get('PYJO_MAX_LEFTOVER_SIZE') or 262144)
        return self._max_leftover_size

    @max_leftover_size.setter
    def max_leftover_size(self, value: int) -> None:
        self._max_leftover_size = value

    @property
    def headers(self) -> Pyjo.Headers.object:
        """::

            headers = content.headers
            content.headers = Pyjo.Headers.new()

        Content headers, defaults to a :mod:`Pyjo.Headers` object.
        """
        if self._headers is None:
            self._headers = Pyjo.Headers.new()
        return self._headers

    @headers.setter
    def headers(self, value: Pyjo.Headers.object) -> None:
        self._headers = value

    # Not in Mojolicious: the body as it arrives, for an action that runs before its end
    def __aiter__(self) -> AsyncIterator[bytes]:
        """::

            async for chunk in content:
                ...

        The chunks of the body as they arrive, first the one that has been
        read already, until the end of the content. The body goes to the
        iterator only, as the event ``read`` of the content does not keep it
        anymore, and the limit of the size of its message does not apply, so
        that a long stream does not fill the memory. The chunks that wait for
        the iterator past :attr:`max_buffer_size` make the server stop
        reading the request until they are taken, with the event
        ``backpressure``. Multipart content is
        parsed into its parts, and cannot be iterated. Note that this method
        is **EXPERIMENTAL** and may change without warning! ::

            # The body of a request whose route has the value stream_request
            async for chunk in c.req.content:
                c.write_chunk(chunk)
            c.write_chunk(b'')
        """
        if self._chunks_iterator is None:
            if self.is_multipart:
                raise TypeError('Multipart content is parsed into its parts, and cannot be iterated')
            self._chunks_iterator = _Chunks(self)
        return self._chunks_iterator

    # Not in Mojolicious: the trailing headers apart, which Mojolicious discards
    @property
    def trailers(self) -> Pyjo.Headers.object:
        """::

            trailers = content.trailers
            content.trailers = Pyjo.Headers.new()

        Trailing headers, which the last chunk of :meth:`write_chunk` sends
        after the body, and which the parser takes from the last chunk of a
        chunked body. They are not merged into :attr:`headers`, as they arrive
        too late to be trusted like normal headers, and more of them than
        :attr:`Pyjo.Headers.Pyjo_Headers.max_lines` are discarded.
        Content that is not chunked has no place for them in HTTP/1.1, but
        :mod:`Pyjo.Server.HTTP2` sends them after any body, and with the
        headers of a response without a body. ::

            # End a stream of chunks with the status of gRPC
            content.trailers.header('Grpc-Status', '0')
            content.write_chunk(b'')
        """
        if self._trailers is None:
            headers = self.headers
            self._trailers = Pyjo.Headers.new(max_line_size=headers.max_line_size, max_lines=headers.max_lines)
        return self._trailers

    @trailers.setter
    def trailers(self, value: Pyjo.Headers.object) -> None:
        self._trailers = value

    def body_contains(self, chunk: bytes) -> bool:
        """::

            boolean = content.body_contains(b'foo bar baz')

        Check if content contains a specific string. Meant to be overloaded in
        a subclass.
        """
        raise NotImplementedError('Method "body_contains" not implemented by subclass')

    @property
    def body_size(self) -> int:
        """::

            size = content.body_size

        Content size in bytes. Meant to be overloaded in a subclass.
        """
        raise NotImplementedError('Method "body_size" not implemented by subclass')

    @property
    def boundary(self) -> str | None:
        """::

            boundary = content.boundary

        Extract multipart boundary from ``Content-Type`` header.
        """
        if m := BOUNDARY_RE.match(self.headers.content_type or ''):
            return m[1] if m[1] is not None else m[2]
        return None

    @property
    def charset(self) -> str | None:
        """::

            charset = content.charset

        Extract charset from ``Content-Type`` header.
        """
        if m := re.search(r'charset\s*=\s*"?([^"\s;]+)"?', self.headers.content_type or '', re.I):
            return m[1]
        return None

    def clone(self) -> Self | None:
        """::

            clone = content.clone()

        Return a new content object cloned from this content if possible,
        otherwise return ``None``.
        """
        if self.is_dynamic:
            return None
        return type(self).new(headers=self.headers.clone())

    def generate_body_chunk(self, offset: int) -> bytes | None:
        """::

            chunk = content.generate_body_chunk(0)

        Generate dynamic content.
        """
        if self._body_buffer is None:
            self._body_buffer = b''
        if not len(self._body_buffer):
            self.emit('drain', offset)
        if len(self._body_buffer):
            chunk, self._body_buffer = bytes(self._body_buffer), None
            return chunk
        if self._eof:
            return b''

        length = self._number(self.headers.content_length)
        return b'' if length is not None and length == offset else None

    def get_body_chunk(self, offset: int) -> bytes | None:
        """::

            chunk = content.get_body_chunk(0)

        Get a chunk of content starting from a specific position. Meant to be
        overloaded in a subclass.
        """
        raise NotImplementedError('Method "get_body_chunk" not implemented by subclass')

    def get_header_chunk(self, offset: int) -> bytes:
        """::

            chunk = content.get_header_chunk(13)

        Get a chunk of the headers starting from a specific position. Note that
        this method finalizes the content.
        """
        return self._headers_buffer()[offset : offset + 131072]

    @property
    def header_size(self) -> int:
        """::

            size = content.header_size

        Size of headers in bytes. Note that this method finalizes the content.
        """
        return len(self._headers_buffer())

    def headers_contain(self, chunk: bytes) -> bool:
        """::

            boolean = content.headers_contain(b'foo bar baz')

        Check if headers contain a specific string. Note that this method
        finalizes the content.
        """
        return self._headers_buffer().find(chunk) >= 0

    @property
    def is_chunked(self) -> bool:
        """::

            boolean = content.is_chunked

        Check if ``Transfer-Encoding`` header indicates chunked transfer
        encoding, or if the content has been written with :meth:`write_chunk`.
        """
        # Unlike Mojolicious: also once a server has removed the header, as it sends the chunks without their sizes, so
        # that finish of the controller, which comes later, still writes its last chunk as the ones before it
        return self._chunked or bool(self.headers.transfer_encoding)

    @property
    def is_compressed(self) -> bool:
        """::

            boolean = content.is_compressed

        Check ``Content-Encoding`` header for ``gzip`` value.
        """
        return (self.headers.content_encoding or '').lower() == 'gzip'

    @property
    def is_dynamic(self) -> bool:
        """::

            boolean = content.is_dynamic

        Check if content will be dynamically generated, which prevents
        :meth:`clone` from working.
        """
        return self._dynamic

    # Not in Mojolicious: whether something is still to be written
    @property
    def is_ended(self) -> bool:
        """::

            boolean = content.is_ended

        Check if the end of dynamic content has been written, with an empty
        chunk of data. Note that this attribute is **EXPERIMENTAL** and may
        change without warning!
        """
        return self._eof

    @property
    def is_finished(self) -> bool:
        """::

            boolean = content.is_finished

        Check if parser is finished.
        """
        return self._state == 'finished'

    @property
    def is_limit_exceeded(self) -> bool:
        """::

            boolean = content.is_limit_exceeded

        Check if buffer has exceeded :attr:`max_buffer_size`.
        """
        return self._limit

    @property
    def is_multipart(self) -> bool:
        """::

            boolean = content.is_multipart

        False, this is not a :mod:`Pyjo.Content.MultiPart` object.
        """
        return False

    @property
    def is_parsing_body(self) -> bool:
        """::

            boolean = content.is_parsing_body

        Check if body parsing started yet.
        """
        return self._state == 'body'

    @property
    def is_sse(self) -> bool:
        """::

            boolean = content.is_sse

        Check if ``Content-Type`` header indicates Server-Sent Events (SSE).
        Note that this method is **EXPERIMENTAL** and may change without
        warning!
        """
        # Unlike Mojolicious: the media type without its parameters and in any case (RFC 9110 8.3.1), as Starlette and PHP
        # send it with a charset, where Mojo compares the whole header and gives no events of such a stream
        return (self.headers.content_type or '').partition(';')[0].strip().lower() == 'text/event-stream'

    def leftovers(self) -> bytes:
        """::

            data = content.leftovers()

        Get leftover data from content parser.
        """
        return bytes(self._buffer)

    def parse(self, chunk: bytes | None = None) -> 'Pyjo_Content':
        r"""::

            content = content.parse(b'Content-Length: 12\x0d\x0a\x0d\x0aHello World!')

        Parse content chunk.
        """
        # Headers
        self._parse_until_body(chunk)
        if self._state == 'headers':
            return self

        # SSE connection established, with None for the event that Mojo leaves out
        # Unlike Mojolicious: for a subscriber only, also one that comes after the beginning of the body
        if not self._sse and self._takes_sse():
            self._sse = True
            self.emit('sse', None)

        # Chunked content
        if self._real_size is None:
            self._real_size = 0
        if self.is_chunked:
            self._parse_chunked()
            if self._chunk_state == 'finished':
                self._state = 'finished'

        # Not chunked, pass through to second buffer
        else:
            if not self._chunk_state:
                self._real_size += len(self._pre_buffer)
            limit = self.is_finished and len(self._buffer) > self.max_leftover_size
            if not limit:
                self._buffer += self._pre_buffer
            # Unlike Mojolicious: only once something is dropped, as Mojo sets it for an empty chunk too
            elif len(self._pre_buffer):
                self._limit = True
            self._pre_buffer = bytearray()

        # No content
        if self.skip_body:
            self._state = 'finished'
            return self

        # Relaxed parsing
        headers = self.headers
        if self._chunk_state:
            length = str(self._real_size)
        else:
            if self._content_length is None:
                self._content_length = headers.content_length or ''
            length = self._content_length
        if self.auto_relax and not len(length) and not self.is_chunked:
            connection = (headers.connection or '').lower()
            if connection == 'close' or not connection:
                self.relaxed = True

        # Chunked or relaxed content
        if self.is_chunked or self.relaxed:
            self._decompress(bytes(self._buffer))
            self._size += len(self._buffer)
            self._buffer = bytearray()
            return self

        # Normal content
        size = self._number(length) or 0
        if (need := size - self._size) > 0:
            have = len(self._buffer)
            take = need if need < have else have
            chunk = bytes(self._buffer[:take])
            del self._buffer[:take]
            self._decompress(chunk)
            self._size += len(chunk)
        if size <= self.progress:
            self._state = 'finished'

        return self

    def parse_body(self, chunk: bytes | None = None) -> 'Pyjo_Content':
        """::

            content = content.parse_body(b'Hi!')

        Parse body chunk and skip headers.
        """
        self._state = 'body'
        return self.parse(chunk)

    @property
    def progress(self) -> int:
        """::

            size = content.progress

        Size of content already received from message in bytes.
        """
        if self._state not in ('body', 'finished'):
            return 0
        return self._raw_size - (self._header_size or 0)

    def write(self, chunk: bytes | None = None, cb: DrainCallback | None = None) -> Self:
        """::

            content = content.write()
            content = content.write(b'')
            content = content.write(chunk)
            content = content.write(chunk, lambda content, offset: ...)

        Write dynamic content non-blocking, the optional drain callback will
        be executed once all data has been written. Calling this method
        without a chunk of data will finalize the :attr:`headers` and allow
        for dynamic content to be written later. You can write an empty chunk
        of data at any time to end the stream. ::

            # Make sure previous chunk of data has been written before continuing
            content.write(
                b'He',
                lambda content, offset: content.write(b'llo!', lambda content, offset: content.write(b'')),
            )
        """
        self._dynamic = True
        if chunk is not None:
            self._body_buffer = _append(self._body_buffer, chunk)
        if cb is not None:
            self.once('drain', _bind_context(cb))
        if chunk is not None and not len(chunk):
            self._eof = True

        return self

    def write_chunk(self, chunk: bytes | None = None, cb: DrainCallback | None = None) -> Self:
        """::

            content = content.write_chunk()
            content = content.write_chunk(b'')
            content = content.write_chunk(chunk)
            content = content.write_chunk(chunk, lambda content, offset: ...)

        Write dynamic content non-blocking with chunked transfer encoding, the
        optional drain callback will be executed once all data has been
        written. Calling this method without a chunk of data will finalize the
        :attr:`headers` and allow for dynamic content to be written later. You
        can write an empty chunk of data at any time to end the stream, with
        the :attr:`trailers` that are set by then. ::

            # Make sure previous chunk of data has been written before continuing
            content.write_chunk(
                b'He',
                lambda content, offset: content.write_chunk(b'llo!', lambda content, offset: content.write_chunk(b'')),
            )
        """
        if not self._chunked:
            self.headers.transfer_encoding = 'chunked'
        self._chunked = self._dynamic = True

        if chunk is not None:
            self._body_buffer = _append(self._body_buffer, self._build_chunk(chunk))
        if cb is not None:
            self.once('drain', _bind_context(cb))
        if chunk is not None and not len(chunk):
            self._eof = True

        return self

    def write_sse(self, event: Mapping[str, Any] | None = None, cb: DrainCallback | None = None) -> Self:
        """::

            content = content.write_sse()
            content = content.write_sse(event)
            content = content.write_sse(event, lambda content, offset: ...)

        Write Server-Sent Event (SSE) non-blocking, the optional drain callback
        will be executed once all data has been written. Calling this method
        without an event will finalize the response headers and allow for
        events to be written later. Note that this method is **EXPERIMENTAL**
        and may change without warning!
        """
        if not self._sse:
            self.headers.content_type = 'text/event-stream'
        self._sse = True

        return self.write(None if event is None else build_event(event), cb)

    def _build_chunk(self, chunk: bytes) -> bytes:
        # First chunk has no leading CRLF
        crlf = b'\x0d\x0a' if self._chunks else b''
        self._chunks += 1

        # End
        if not len(chunk):
            # Not in Mojolicious: the trailing headers
            trailers = self._trailers.to_bytes() if self._trailers is not None else b''
            return crlf + b'0\x0d\x0a' + (trailers + b'\x0d\x0a' if trailers else b'') + b'\x0d\x0a'

        return crlf + f'{len(chunk):x}'.encode() + b'\x0d\x0a' + chunk

    def _decompress(self, chunk: bytes) -> None:
        # No compression
        if not (self.auto_decompress and self.is_compressed):
            return self._parse_body(chunk)

        # Decompress (in small pieces to limit memory usage)
        self._post_buffer += chunk
        if self._gz is None:
            self._gz = zlib.decompressobj(wbits=16 + zlib.MAX_WBITS)
        gz = self._gz
        while len(self._post_buffer) and not gz.eof:
            try:
                out = gz.decompress(self._post_buffer, 131072)
            except zlib.error:
                break
            self._post_buffer = gz.unused_data if gz.eof else gz.unconsumed_tail
            self._gz_total += len(out)
            if len(out):
                self._parse_body(out)
            # Not in Mojolicious: a body that goes to an iterator, which keeps none of it, has no limit
            exceeded = 0 < self._max_size < self._gz_total and self._chunks_iterator is None
            if not len(out) or self._limit or exceeded:
                break

        # Replace Content-Encoding with Content-Length
        if self._gz.eof:
            self.headers.content_length = self._gz_total
            self.headers.remove('Content-Encoding')

        # Check buffer size
        if len(self._post_buffer) > self.max_buffer_size:
            self._state, self._limit = 'finished', True

    # Renamed from Mojolicious: _headers, the attribute _headers is the headers
    def _headers_buffer(self) -> bytes:
        if self._header_buffer is None:
            headers = self.headers.to_bytes()
            self._header_buffer = headers + b'\x0d\x0a\x0d\x0a' if headers else b'\x0d\x0a'
        return self._header_buffer

    def _parse_chunked(self) -> None:
        while length := len(self._pre_buffer):
            if self._chunk_state == 'trailing_headers':
                break

            # Start new chunk (ignore the chunk extension, and only the first chunk has no leading CRLF)
            if not self._chunk_len:
                end = self._pre_buffer.find(b'\x0a', 2) + 1
                if (m := CHUNK_RE.fullmatch(bytes(self._pre_buffer[:end]))) and bool(m[1]) == bool(self._real_size):
                    self._chunk_len = int(m[2], 16)
                    del self._pre_buffer[:end]

                # Invalid chunk (only tolerated in responses)
                elif self.auto_relax:
                    line = bytes(self._pre_buffer[: end or None])
                    if not (m := re.match(rb'(?:\x0d?\x0a)?([0-9a-fA-F]++)[^\x0a]*\x0a', line)):
                        break
                    self._ambiguous, self._chunk_len = True, int(m[1], 16)
                    del self._pre_buffer[: m.end()]
                else:
                    if end:
                        self._ambiguous, self._chunk_state = True, 'finished'
                    break
                if self._chunk_len:
                    continue

                # Last chunk
                self._chunk_state = 'trailing_headers'
                break

            # Remove as much as possible from payload
            if self._chunk_len < length:
                length = self._chunk_len
            self._buffer += self._pre_buffer[:length]
            del self._pre_buffer[:length]
            self._real_size = (self._real_size or 0) + length
            self._chunk_len -= length

        # Trailing headers
        if self._chunk_state == 'trailing_headers':
            self._parse_chunked_trailing_headers()

        # Check buffer size
        if len(self._pre_buffer) > self.max_buffer_size:
            self._state, self._limit = 'finished', True

    def _parse_chunked_trailing_headers(self) -> None:
        # Trailing headers do not go into the headers, they arrive too late to be trusted like normal headers
        # Not in Mojolicious: the trailing headers apart, unless they are not valid or over their limits
        m = re.search(rb'(?:^|\x0a)\x0d?\x0a', bytes(self._pre_buffer))
        end = m.end() if m else self._pre_buffer.rfind(b'\x0a') + 1
        if (end > 2 or self._trailers is not None) and not (trailers := self.trailers).is_finished:
            trailers.parse(self._pre_buffer[:end])
            if trailers._invalid:  # pyright: ignore[reportPrivateUsage]
                for name in trailers.names():
                    trailers.remove(name)
        del self._pre_buffer[:end]
        if not m:
            return
        self._chunk_state = 'finished'

        # Take care of leftover and replace Transfer-Encoding with Content-Length
        self._buffer += self._pre_buffer
        self._pre_buffer = bytearray()
        headers = self.headers
        headers.remove('Transfer-Encoding')
        if not headers.content_length:
            headers.content_length = self._real_size

    def _parse_headers(self) -> None:
        headers = self.headers.parse(self._pre_buffer)
        self._pre_buffer = bytearray()
        if not headers.is_finished:
            return
        self._state = 'body'

        # Ambiguous framing
        length, encoding = headers.content_length, headers.transfer_encoding
        if (
            length is not None
            and not LENGTH_RE.fullmatch(length)
            or encoding is not None
            and (length is not None or not re.fullmatch(r'chunked[ \t]*', encoding, re.I))
        ):
            self._ambiguous = True

        # Take care of leftovers
        leftovers = headers.leftovers()
        self._pre_buffer = bytearray(leftovers)
        self._header_size = self._raw_size - len(leftovers)

    # Unlike Mojolicious: also once the subscriber is gone, as the rest of a stream of events is not a body
    def _takes_sse(self) -> bool:
        return self.is_sse and (self._sse or self.has_subscribers('sse'))

    def _parse_body(self, chunk: bytes) -> None:
        # Not SSE (events are only parsed if somebody is interested in them)
        if not self._takes_sse():
            self.emit('read', chunk)
            return

        # Parse SSE (without transfer and content encoding)
        buffer = self._sse_buffer
        offset = len(buffer) - 3
        buffer += chunk

        # Unlike Mojolicious: one byte order mark at the start of the stream, which HTML ignores, decided once with the
        # first bytes of the stream, which is UTF-8, where Mojo makes it a part of the name of the first field
        if self._sse_start:
            if len(buffer) < len(codecs.BOM_UTF8) and codecs.BOM_UTF8.startswith(buffer):
                return
            if buffer.startswith(codecs.BOM_UTF8):
                del buffer[: len(codecs.BOM_UTF8)]
            self._sse_start = False

        while event := parse_event(buffer, offset):
            offset = 0
            self.emit('sse', event)

        # Check buffer size
        if len(buffer) > self.max_buffer_size:
            self._state, self._limit = 'finished', True

    # Unlike Mojolicious: the digits of a length only, where Mojo takes any number of Perl, as "1e1"
    @staticmethod
    def _number(value: str | None) -> int | None:
        return int(m[1]) if value is not None and (m := LENGTH_RE.fullmatch(value)) else None

    def _parse_until_body(self, chunk: bytes | None) -> None:
        chunk = chunk if chunk is not None else b''
        self._raw_size += len(chunk)
        self._pre_buffer += chunk
        if not self._state:
            self._state = 'headers'
        if self._state == 'headers':
            self._parse_headers()
        if self._state != 'headers' and not self._body:
            self._body = True
            self.emit('body')


# The chunks of a body as they arrive, after the one that the content keeps already, which it keeps no more, and the
# backpressure of their size, past the buffer of the content, which the content refers to weakly, as it keeps them
class _Chunks:
    def __init__(self, content: Pyjo_Content) -> None:
        self._chunks: deque[bytes] = deque()
        self._content = weakref.ref(content)
        self._finished = content.is_finished
        self._full = False
        self._size = 0
        self._waiting: Pyjo.Promise.object | None = None
        asset: Any = getattr(content, 'asset', None)
        if asset is not None and asset.size:
            self._add(content, asset.slurp())
            content.asset = Pyjo.Asset.Memory.new()  # pyright: ignore[reportAttributeAccessIssue]
        content.unsubscribe('read').on('read', self._read)
        content.once('finish', self._finish)

    def __aiter__(self) -> Self:
        return self

    async def __anext__(self) -> bytes:
        while not self._chunks:
            if self._finished:
                raise StopAsyncIteration
            self._waiting = waiting = Pyjo.Promise.new()
            await waiting
        chunk = self._chunks.popleft()
        self._size -= len(chunk)
        if self._full and (content := self._content()) is not None and self._size < content.max_buffer_size:
            self._full = False
            content.emit('backpressure', False)
        return chunk

    # The chunks that nothing has taken, for a content that keeps its body again
    def release(self, content: Pyjo_Content) -> list[bytes]:
        content.unsubscribe('read', self._read)
        chunks = list(self._chunks)
        self._chunks.clear()
        self._size = 0
        if self._full:
            self._full = False
            content.emit('backpressure', False)
        return chunks

    def _add(self, content: Pyjo_Content, chunk: bytes) -> None:
        self._chunks.append(chunk)
        self._size += len(chunk)
        if not self._full and not self._finished and self._size >= content.max_buffer_size:
            self._full = True
            content.emit('backpressure', True)

    def _read(self, content: Pyjo_Content, chunk: bytes) -> None:
        if len(chunk):
            self._add(content, bytes(chunk))
            self._wake()

    def _finish(self, content: Pyjo_Content) -> None:
        self._finished = True
        self._wake()

    def _wake(self) -> None:
        if (waiting := self._waiting) is not None:
            self._waiting = None
            waiting.resolve()


new = Pyjo_Content.new
object = Pyjo_Content
Content = Pyjo_Content
