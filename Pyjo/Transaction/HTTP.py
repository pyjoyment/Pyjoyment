r"""
Pyjo.Transaction.HTTP - HTTP transaction
========================================
::

    from Pyjo.Transaction.HTTP import HTTP

    # Client
    tx = HTTP()
    tx.req.method = 'GET'
    tx.req.url.parse('http://example.com')
    tx.req.headers.accept = 'application/json'
    print(tx.res.code)
    print(tx.res.headers.content_type)
    print(tx.res.body)
    print(tx.remote_address)

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Transaction.HTTP

    # Client
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.method = 'GET'
    tx.req.url.parse('http://example.com')
    tx.req.headers.accept = 'application/json'
    print(tx.res.code)
    print(tx.res.headers.content_type)
    print(tx.res.body)
    print(tx.remote_address)

    # Server
    tx = Pyjo.Transaction.HTTP.new()
    print(tx.req.method)
    print(tx.req.url.to_abs())
    print(tx.req.headers.accept)
    print(tx.remote_address)
    tx.res.code = 200
    tx.res.headers.content_type = 'text/plain'
    tx.res.body = b'Hello World!'

:mod:`Pyjo.Transaction.HTTP` is a container for HTTP transactions, based on
`RFC 7230 <https://tools.ietf.org/html/rfc7230>`_ and
`RFC 7231 <https://tools.ietf.org/html/rfc7231>`_.

The end of a ``with`` block resumes the transaction with
:meth:`~Pyjo_Transaction_HTTP.resume`, so that a server writes the response
that the block prepares. An exception that the block does not catch ends it
with the default error: the response is replaced with a
``500 Internal Server Error``, which is resumed, and the exception goes to
``sys.stderr`` as a warning, so that the server writes the response. ::

    # Server
    with tx:
        tx.res.code = 200
        tx.res.headers.content_type = 'text/plain'
        tx.res.body = b'Hello World!'

Events
------

:mod:`Pyjo.Transaction.HTTP` inherits all events from :mod:`Pyjo.Transaction`
and can emit the following new ones.

request
~~~~~~~
::

    tx.on('request', lambda tx: ...)

Emitted when a request is ready and needs to be handled. ::

    tx.on('request', lambda tx: tx.res.headers.header('X-Bender', 'Bite my shiny metal ass!'))

resume
~~~~~~
::

    tx.on('resume', lambda tx: ...)

Emitted when transaction is resumed.

unexpected
~~~~~~~~~~
::

    tx.on('unexpected', lambda tx, res: ...)

Emitted for unexpected ``1xx`` responses that will be ignored. ::

    tx.on('unexpected', lambda tx, res: tx.res.on('finish', lambda res: print('Follow-up response is finished.')))

See also
--------

:mod:`Pyjoyment`, https://mojolicious.org.

Ported from `Mojo::Transaction::HTTP <https://github.com/mojolicious/mojo/blob/v9.56/lib/Mojo/Transaction/HTTP.pm>`_
of Mojolicious 9.56.
"""

import Pyjo.Content.Single
import Pyjo.Exception
import Pyjo.Message
import Pyjo.Message.Response
import Pyjo.Transaction

from Pyjo.Util import steady_time, warn

import re

from types import TracebackType
from typing import Any, Self


# Maximum number of unexpected 1xx responses
_MAX_INFOS = 1000


class Pyjo_Transaction_HTTP(Pyjo.Transaction.object):
    """
    :mod:`Pyjo.Transaction.HTTP` inherits all methods from
    :mod:`Pyjo.Transaction` and implements the following new ones.
    """

    def __init__(self, *, previous: 'Pyjo_Transaction_HTTP | None' = None, **kwargs: Any) -> None:
        """::

            tx = Pyjo.Transaction.HTTP.new()
            tx = Pyjo.Transaction.HTTP.new(req=Pyjo.Message.Request.new())

        Construct a new :mod:`Pyjo.Transaction.HTTP` object.
        """
        super().__init__(**kwargs)

        self.previous = previous
        """::

            previous = tx.previous
            tx.previous = Pyjo.Transaction.HTTP.new()

        Previous transaction that triggered this follow-up transaction, usually
        a :mod:`Pyjo.Transaction.HTTP` object. ::

            # Paths of previous requests
            print(tx.previous.previous.req.url.path)
            print(tx.previous.req.url.path)
        """

        self.stream_request = False
        """::

            boolean = tx.stream_request
            tx.stream_request = True

        Server-side, the event ``request`` comes once the headers of the
        request are complete, while its body arrives, to an action that reads
        it as it comes, with the iterator of
        :class:`~Pyjo.Content.Pyjo_Content`, and whose response can start
        before the end of the request, which an application sets in the event
        ``body`` of the content of the request, as :mod:`Pyjoyment` does for a
        route with the value ``stream_request``. Note that this attribute is
        **EXPERIMENTAL** and may change without warning!
        """

        # Not in Mojolicious: the request again on another connection of HTTP/2, for Pyjo.UserAgent: how many times, the end
        # of its request timeout, and if it goes through a proxy
        self._deadline: float | None = None
        self._retries = 0
        self._via_proxy = True

        # The state of the reader and of the writer, as the keys of Mojo's hash
        self._handled = False
        self._http_state: str | None = None
        self._info: Pyjo.Message.Response.object | None = None
        self._infos = 0
        self._offset = 0
        self._unchunk: _Unchunk | None = None
        self._write = 0
        self._writing: bool | None = None

    def client_read(self, chunk: bytes) -> Self | None:
        """::

            tx.client_read(data)

        Read data client-side, used to implement user agents such as
        :mod:`Pyjo.UserAgent`.
        """
        return self._in_context(self._client_read, chunk)

    def _client_read(self, chunk: bytes) -> Self | None:
        # Not in Mojolicious: the moment of the first data of the response
        self.times.setdefault('response', steady_time())

        # Unexpected 1xx responses (parsed separately to preserve the limits and subscribers of the real response)
        res = self.res
        while (found := self._parse_info(chunk)) is not None:
            info, chunk = found
            if not info.parse(chunk).is_finished:
                return None
            self._info = None
            self._infos += 1
            if self._infos > _MAX_INFOS:
                info.error = {'message': 'Maximum number of 1xx responses exceeded'}
            if (err := info.error) is not None:
                res.error = err
                return self.completed()
            self.emit('unexpected', info)
            if not len(chunk := info.content.leftovers()):
                return None

        # Skip body for HEAD request
        if self.req.method.upper() == 'HEAD':
            res.content.skip_body = True
        return self.completed() if res.parse(chunk).is_finished else None

    def client_write(self) -> bytes:
        """::

            data = tx.client_write()

        Write data client-side, used to implement user agents such as
        :mod:`Pyjo.UserAgent`.
        """
        return self._in_context(self._write_chunk, False)

    @property
    def is_empty(self) -> bool:
        """::

            boolean = tx.is_empty

        Check transaction for ``HEAD`` request and ``1xx``, ``204`` or ``304``
        response.
        """
        return self.req.method.upper() == 'HEAD' or self.res.is_empty

    @property
    def keep_alive(self) -> bool:
        """::

            boolean = tx.keep_alive

        Check if connection can be kept alive.
        """
        # Close
        req, res = self.req, self.res
        req_conn = (req.headers.connection or '').lower()
        res_conn = (res.headers.connection or '').lower()
        if req_conn == 'close' or res_conn == 'close':
            return False

        # Proxies might disagree about where ambiguous messages end (chunked messages are not allowed for 1.0)
        for msg in (req, res):
            content = msg.content
            if content._ambiguous or content.headers._invalid:  # pyright: ignore[reportPrivateUsage]
                return False
            # Not in Mojolicious: the leftovers have a gap, after which another message would start
            if content._dropped:  # pyright: ignore[reportPrivateUsage]
                return False
            if msg.version == '1.0' and (content.is_chunked or content._chunk_state):  # pyright: ignore[reportPrivateUsage]
                return False

        # Keep-alive is optional for 1.0
        if res.version == '1.0':
            return res_conn == 'keep-alive'
        if req.version == '1.0':
            return req_conn == 'keep-alive'

        # Keep-alive is the default for 1.1
        return True

    def redirects(self) -> list['Pyjo_Transaction_HTTP']:
        """::

            redirects = tx.redirects()

        Return a list with all previous transactions that preceded this
        follow-up transaction. ::

            # Paths of all previous requests
            for previous in tx.redirects():
                print(previous.req.url.path)
        """
        redirects: list[Pyjo_Transaction_HTTP] = []
        previous = self
        while previous := previous.previous:
            redirects.insert(0, previous)
        return redirects

    def resume(self) -> Self:
        """::

            tx = tx.resume()

        Resume transaction.
        """
        # Not in Mojolicious: the moment of the response, the first time the application resumes the transaction
        self.times.setdefault('response', steady_time())
        self._writing = True
        return self.emit('resume')

    # Not in Mojolicious: a context manager, which resumes the transaction where the block ends, as a handler of a
    # server ends with a call of resume, with the default error after an exception, which it does not pass on, as the
    # server writes the response after the handler returns
    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, type: type[BaseException] | None, value: BaseException | None, traceback: TracebackType | None
    ) -> bool:
        error = isinstance(value, Exception)
        if error:
            warn(str(Pyjo.Exception.new(value)))
            res = self.res = Pyjo.Message.Response.new()
            res.code = 500
            res.headers.content_type = 'text/plain;charset=UTF-8'
            res.body = b'Internal Server Error'
        self.resume()
        return error

    def server_read(self, chunk: bytes) -> None:
        """::

            tx.server_read(data)

        Read data server-side, used to implement web servers such as
        :mod:`Pyjo.Server.Daemon`.
        """
        self._in_context(self._server_read, chunk)

    def _server_read(self, chunk: bytes) -> None:
        # Parse request
        req = self.req
        if not req.error:
            req.parse(chunk)

        # Generate response
        # Not in Mojolicious: also once the headers are complete, for a request whose body streams into its action
        if (req.is_finished or self.stream_request) and not self._handled:
            self._handled = True
            self.emit('request')

    def server_write(self) -> bytes:
        """::

            data = tx.server_write()

        Write data server-side, used to implement web servers such as
        :mod:`Pyjo.Server.Daemon`.
        """
        return self._in_context(self._write_chunk, True)

    def _body(self, msg: Pyjo.Message.object, finish: bool) -> bytes:
        # Prepare body chunk (never more than announced, since files might still be growing)
        buffer = msg.get_body_chunk(self._offset)
        content = msg.content
        length = None if content.is_chunked else content._number(content.headers.content_length)  # pyright: ignore[reportPrivateUsage]
        if buffer is not None:
            if length is not None:
                buffer = buffer[: length - self._offset]
            self._offset += len(buffer)

        # Delayed
        if buffer is None:
            self._writing = False

        # Finished (static content does not need an extra round trip for the empty chunk)
        elif not len(buffer) or (not content.is_dynamic and self._offset >= msg.body_size):
            if length is not None and self._offset < length:
                msg.error = {'message': 'Premature end of body'}
            else:
                msg.finish()
            if finish:
                self.completed()
            else:
                self._writing = False

        return buffer if buffer is not None else b''

    def _headers(self, msg: Pyjo.Message.object, head: bool) -> bytes:
        # Prepare header chunk
        buffer = msg.get_header_chunk(self._offset)
        written = len(buffer)
        self._write -= written
        self._offset += written

        # Switch to body
        if self._write <= 0:
            self._http_state, self._offset = 'body', 0

            # Response without body
            if head and self.is_empty:
                self.completed()._http_state = 'empty'

        return buffer

    # Unlike Mojolicious: the response to a request of HTTP/1.0, where Mojo sends the one of HTTP/1.1, whose chunks a
    # client of HTTP/1.0 takes for the body, with their sizes, and which does not tell the client that its connection is
    # kept alive, so that it waits for the end of the connection until the keep-alive timeout
    def _http10(self) -> None:
        res = self.res.fix_headers()
        headers = res.headers

        # A server must not send Transfer-Encoding to such a client (RFC 9112 6.1), so the end of the connection is the
        # end of the body
        if res.content.is_chunked:
            headers.remove('Transfer-Encoding')
            headers.remove('Content-Length')
            headers.connection = 'close'
            self._unchunk = _Unchunk()

        # The connection persists only with this option in the response (RFC 9112 9.3)
        elif headers.connection is None and self.keep_alive:
            headers.connection = 'keep-alive'

    # Renamed from Mojolicious: _info, the attribute _info is the 1xx response that is not complete yet; returned with the
    # chunk, which Mojo changes in place
    def _parse_info(self, chunk: bytes) -> tuple[Pyjo.Message.Response.object, bytes] | None:
        if self._info is not None:
            return self._info, chunk

        # Start-line might not be complete yet
        res = self.res
        if res.code is not None:
            return None
        buffer = res._buffer  # pyright: ignore[reportPrivateUsage]
        start = bytes(buffer) + chunk if buffer else chunk
        if not (m := re.match(rb'\s*HTTP/\d\.\d\s+1(\d\d)', start)):
            return None

        # Upgrade
        if m[1] == b'01' and self.req.headers.upgrade:
            return None

        buffer.clear()
        res._raw_size = 0  # pyright: ignore[reportPrivateUsage]
        self._info = res.new()
        return self._info, start

    def _start_line(self, msg: Pyjo.Message.object) -> bytes:
        # Prepare start-line chunk
        buffer = msg.get_start_line_chunk(self._offset)
        written = len(buffer)
        self._write -= written
        self._offset += written

        # Switch to headers
        if self._write <= 0:
            self._http_state, self._write, self._offset = 'headers', msg.header_size, 0

        return buffer

    # Renamed from Mojolicious: _write, the attribute _write is the size left to write
    def _write_chunk(self, server: bool) -> bytes:
        # Client starts writing right away
        if self._writing is None and not server:
            self._writing = True
        if not self._writing:
            return b''

        # Nothing written yet
        msg = self.res if server else self.req
        if not self._http_state:
            # Not in Mojolicious: a response to a client of HTTP/1.0
            if server and self.req.version == '1.0':
                self._http10()
            # Not in Mojolicious: a connection that ends with this response, as its leftovers have a gap
            elif server and self.req.content._dropped and self.res.code != 101:  # pyright: ignore[reportPrivateUsage]
                self.res.headers.connection = 'close'
            self._http_state, self._write = 'start_line', msg.start_line_size

        # Start-line
        chunk = b''
        if self._http_state == 'start_line':
            chunk += self._start_line(msg)

        # Headers
        if self._http_state == 'headers':
            chunk += self._headers(msg, server)

        # Body
        if self._http_state == 'body':
            # Not in Mojolicious: the chunks without their sizes, where a piece of the framing alone, as the end of the
            # last chunk, gives nothing to write, after which the server would not ask for more
            if (unchunk := self._unchunk) is None:
                chunk += self._body(msg, server)
            else:
                while len(body := self._body(msg, server)):
                    chunk += unchunk.parse(body)
                    if len(chunk):
                        break

        return chunk


# Not in Mojolicious: chunked content without its framing, as in Pyjo.Server.WSGI
class _Unchunk:
    def __init__(self) -> None:
        self._chunks: list[bytes] = []
        self._parser = Pyjo.Content.Single.new()
        self._parser.unsubscribe('read').on('read', self._read)
        self._parser.parse(b'Transfer-Encoding: chunked\x0d\x0a\x0d\x0a')

    def _read(self, content: Pyjo.Content.Single.object, chunk: bytes) -> None:
        self._chunks.append(chunk)

    def parse(self, chunk: bytes) -> bytes:
        self._parser.parse(chunk)
        chunks, self._chunks = self._chunks, []
        return b''.join(chunks)


new = Pyjo_Transaction_HTTP.new
object = Pyjo_Transaction_HTTP
HTTP = Pyjo_Transaction_HTTP
