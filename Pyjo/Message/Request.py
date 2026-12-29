r"""
Pyjo.Message.Request - HTTP request
===================================
::

    from Pyjo.Message.Request import Request

    # Parse
    req = Request()
    req.parse(b'GET /foo HTTP/1.0\x0d\x0a')
    req.parse(b'Content-Length: 12\x0d\x0a')
    req.parse(b'Content-Type: text/plain\x0d\x0a\x0d\x0a')
    req.parse(b'Hello World!')
    print(req.method)
    print(req.headers.content_type)
    print(req.body)

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Message.Request

    # Parse
    req = Pyjo.Message.Request.new()
    req.parse(b'GET /foo HTTP/1.0\x0d\x0a')
    req.parse(b'Content-Length: 12\x0d\x0a')
    req.parse(b'Content-Type: text/plain\x0d\x0a\x0d\x0a')
    req.parse(b'Hello World!')
    print(req.method)
    print(req.headers.content_type)
    print(req.body)

    # Build
    req = Pyjo.Message.Request.new()
    req.url.parse('http://127.0.0.1/foo/bar')
    req.method = 'GET'
    print(req.to_bytes())

:mod:`Pyjo.Message.Request` is a container for HTTP requests, based on
`RFC 7230 <https://tools.ietf.org/html/rfc7230>`_,
`RFC 7231 <https://tools.ietf.org/html/rfc7231>`_,
`RFC 7235 <https://tools.ietf.org/html/rfc7235>`_ and
`RFC 2817 <https://tools.ietf.org/html/rfc2817>`_.

Events
------

:mod:`Pyjo.Message.Request` inherits all events from :mod:`Pyjo.Message`.

See also
--------

:mod:`Pyjoyment`, https://mojolicious.org.

Ported from `Mojo::Message::Request <https://github.com/mojolicious/mojo/blob/v9.58/lib/Mojo/Message/Request.pm>`_
of Mojolicious 9.58.
"""

import Pyjo.Cookie.Request
import Pyjo.Message
import Pyjo.Parameters
import Pyjo.URL

from Pyjo.Util import b64_decode, b64_encode, b64url_encode, decode, sha1_bytes, url_escape, url_unescape

import builtins
import os
import random
import re
import time
import urllib.request

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any, Self, cast, overload


if TYPE_CHECKING:
    import http.server


type Anything = builtins.object

# Not in Mojolicious: a token, as the method of a request, and a host with a port of no more digits than int converts, as
# Host, or as :authority of HTTP/2, where the path of a UNIX domain socket is one too, as Pyjo.UserAgent and
# Mojo::UserAgent send it, with its slashes
TOKEN_RE = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")
AUTHORITY_RE = re.compile(r'(?:\[[^\x00-\x20\x7f/?#@\[\]]+\]|[^\x00-\x20\x7f?#@:\[\]\\]*)(?::[0-9]{0,5})?')


class Pyjo_Message_Request(Pyjo.Message.object):
    """
    :mod:`Pyjo.Message.Request` inherits all methods from :mod:`Pyjo.Message`
    and implements the following new ones.
    """

    def __init__(
        self,
        request: 'urllib.request.Request | http.server.BaseHTTPRequestHandler | None' = None,
        /,
        *,
        env: Mapping[str, Any] | None = None,
        max_cookies: int | None = None,
        with_jar: bool = True,
        method: str = 'GET',
        proxy: Pyjo.URL.object | None = None,
        request_id: str | None = None,
        reverse_proxy: bool | None = None,
        trusted_proxies: list[str] | None = None,
        url: Pyjo.URL.object | None = None,
        via_proxy: bool = True,
        **kwargs: Any,
    ) -> None:
        """::

            req = Pyjo.Message.Request.new()
            req = Pyjo.Message.Request.new(method='POST', url=Pyjo.URL.new('http://127.0.0.1/'))
            req = Pyjo.Message.Request.new(urllib.request.Request('http://127.0.0.1/', data=b'Hi!'))
            req = Pyjo.Message.Request.new(handler)

        Construct a new :mod:`Pyjo.Message.Request` object, from a request of
        the standard library if it is given: the method, URL, headers and data
        of a :class:`urllib.request.Request`, or the request that a
        :class:`http.server.BaseHTTPRequestHandler` has parsed, which is parsed
        again, as :meth:`parse` does, with the body that it reads from the
        ``rfile`` of the handler, of the ``Content-Length`` or chunked, and not
        further. ::

            # A request in a handler of http.server
            class Handler(http.server.BaseHTTPRequestHandler):
                def do_GET(self):
                    req = Pyjo.Message.Request.new(self)
                    res = Pyjo.Message.Response.new(code=200).set(body=bytes(req.url.path))
                    self.wfile.write(res.to_bytes())
        """
        super().__init__(**kwargs)

        self.env: Mapping[str, Any] = env if env is not None else {}
        """::

            env = req.env
            req.env = {'PATH_INFO': '/'}

        Direct access to the ``CGI`` or ``WSGI`` environment dict if
        available. ::

            # Check CGI version
            version = req.env['GATEWAY_INTERFACE']

            # Check WSGI version
            version = req.env['wsgi.version']
        """

        self._max_cookies: int | None = max_cookies

        self.method = method
        """::

            method = req.method
            req.method = 'POST'

        HTTP request method, defaults to ``GET``.
        """

        self.proxy = proxy
        """::

            url = req.proxy
            req.proxy = Pyjo.URL.new('http://127.0.0.1:3000')

        Proxy URL for request.
        """

        self.reverse_proxy = reverse_proxy
        """::

            boolean = req.reverse_proxy
            req.reverse_proxy = boolean

        Request has been performed through a reverse proxy.
        """

        self.trusted_proxies: list[str] = trusted_proxies if trusted_proxies is not None else []
        """::

            proxies = req.trusted_proxies
            req.trusted_proxies = ['10.0.0.0/8', '127.0.0.1', '172.16.0.0/12', '192.168.0.0/16', 'fc00::/7']

        Trusted reverse proxies, addresses or networks in CIDR form.
        """

        self.via_proxy = via_proxy
        """::

            boolean = req.via_proxy
            req.via_proxy = boolean

        Request can be performed through a proxy server.
        """

        self.with_jar = with_jar
        """::

            boolean = req.with_jar
            req.with_jar = boolean

        Request can use the cookie jar of the user agent, defaults to a true
        value. Note that this attribute is **EXPERIMENTAL** and may change
        without warning!
        """

        self._bad = False
        self._bad_host = False
        self._fixed = False
        self._params: Pyjo.Parameters.object | None = None
        self._request_id = request_id
        self._start_buffer: bytes | None = None
        self._target: str | None = None
        self._url = url

        # Not in Mojolicious: a request of urllib or http.server
        if isinstance(request, urllib.request.Request):
            self._from_urllib(request)
        elif request is not None:
            self._from_http_server(request)

    @property
    def max_cookies(self) -> int:
        """::

            max = req.max_cookies
            req.max_cookies = 100

        Maximum number of cookies to parse from the ``Cookie`` header, defaults
        to the value of the ``PYJO_MAX_COOKIES`` environment variable or
        ``1000``. The limit applies whenever :meth:`cookies` is used to parse
        cookies, for requests that have been received as well as for requests
        that are about to be sent. Note that this attribute is **EXPERIMENTAL**
        and might change without warning!
        """
        if self._max_cookies is None:
            self._max_cookies = int(os.environ.get('PYJO_MAX_COOKIES') or 1000)
        return self._max_cookies

    @max_cookies.setter
    def max_cookies(self, value: int) -> None:
        self._max_cookies = value

    # Not in Mojolicious: the path before it is normalized, as a signature of the request signs it
    @property
    def raw_path(self) -> str | None:
        """::

            path = req.raw_path

        Path of a received request as it was sent, still percent-encoded and
        without the query string, or ``None`` if it is not known, as for a request
        that has not been received or a server that does not give it. It is the
        whole path, also with the base path of an application that is mounted or
        behind ``SCRIPT_NAME``. For ``CGI``, ``FastCGI`` and ``WSGI`` it comes from
        ``REQUEST_URI`` or ``RAW_URI`` of the environment. ::

            # Path that the client has signed, as with Signature Version 4 of AWS
            path = req.raw_path or req.url.path.to_str()

        Note that this path is not normalized, and the router and the static files
        do not use it, so it is not safe for access checks, which need the path of
        :attr:`url`.
        """
        target = self._target
        if target is None and (target := self.env.get('REQUEST_URI') or self.env.get('RAW_URI')) is None:
            return None
        return re.sub(r'^[^:/?#]+:(?://[^/?#]*)?|[?#].*', '', str(target), flags=re.S)

    @property
    def request_id(self) -> str:
        """::

            request_id = req.request_id
            req.request_id = 'aee7d5d8'

        Request ID, defaults to a reasonably unique value.
        """
        if self._request_id is None:
            self._request_id = _request_id()
        return self._request_id

    @request_id.setter
    def request_id(self, value: str) -> None:
        self._request_id = value

    @property
    def url(self) -> Pyjo.URL.object:
        """::

            url = req.url
            req.url = Pyjo.URL.new()

        HTTP request URL, defaults to a :mod:`Pyjo.URL` object. Note that the path of
        received requests is normalized and that ``%2F`` will be treated as ``/`` for
        security reasons. ::

            # Get request information
            info = req.url.to_abs().userinfo
            host = req.url.to_abs().host
            path = req.url.to_abs().path
        """
        if self._url is None:
            self._url = Pyjo.URL.new()
        return self._url

    @url.setter
    def url(self, value: Pyjo.URL.object) -> None:
        self._url = value

    def clone(self) -> Self | None:
        """::

            clone = req.clone()

        Return a new :mod:`Pyjo.Message.Request` object cloned from this
        request if possible, otherwise return ``None``.
        """
        # Dynamic requests cannot be cloned
        if (content := self.content.clone()) is None:
            return None
        clone = self.new(content=content, method=self.method, url=self.url.clone(), version=self.version)
        if self.proxy:
            clone.proxy = self.proxy.clone()

        return clone

    @overload
    def cookies(self) -> list[Pyjo.Cookie.Request.object]: ...

    @overload
    def cookies(self, cookie: Pyjo.Cookie.object | Mapping[str, Any], /, *cookies: Anything) -> Self: ...

    def cookies(self, *cookies: Anything) -> list[Pyjo.Cookie.Request.object] | Self:
        """::

            cookies = req.cookies()
            req = req.cookies(Pyjo.Cookie.Request.new())
            req = req.cookies({'name': 'foo', 'value': 'bar'})

        Access request cookies, usually :mod:`Pyjo.Cookie.Request` objects. ::

            # Names of all cookies
            for cookie in req.cookies():
                print(cookie.name)
        """
        # Parse cookies (and check number of cookies)
        headers = self.headers
        header = '; '.join(headers.every_header('Cookie'))
        if not cookies:
            if header.count(';') < self.max_cookies:
                return Pyjo.Cookie.Request.parse(header)
            self._limit_exceeded('Maximum number of cookies exceeded')
            return []

        # Add cookies
        values = [header] if header else []
        for cookie in cookies:
            values.append(
                str(
                    Pyjo.Cookie.Request.new(**cast(Mapping[str, Any], cookie))
                    if isinstance(cookie, Mapping)
                    else cookie
                )
            )
        headers.cookie = '; '.join(values)

        return self

    def every_param(self, name: str) -> list[str]:
        """::

            values = req.every_param('foo')

        Similar to :meth:`param`, but returns all values sharing the same name
        as a list. ::

            # Get first value
            print(req.every_param('foo')[0])
        """
        return self.params.every_param(name)

    def extract_start_line(self, buffer: bytearray) -> bool | None:
        """::

            boolean = req.extract_start_line(buffer)

        Extract request-line from a :class:`bytearray`, which loses it.
        """
        if not (m := re.match(rb'(.*?)\x0d?\x0a', bytes(buffer))):
            return None
        del buffer[: m.end()]

        # We have a (hopefully) full request-line
        # Unlike Mojolicious: a token as the method, and spaces and tabs between the parts, where Mojo takes any whitespace,
        # as a carriage return, which another server could take for the end of the line, and a target with a null character
        if not (m := re.fullmatch(rb'(\S+)[ \t]+([^\x00\s]+)[ \t]+HTTP/(\d\.\d)', m[1])) or not (
            TOKEN_RE.fullmatch(m[1].decode('latin-1'))
        ):
            self._bad = True
            self.error = {'message': 'Bad request start-line'}
            return False
        self.method, self.version = m[1].decode('latin-1'), m[3].decode('latin-1')
        url = self.url
        target = m[2].decode('latin-1')
        if self.method == 'CONNECT':
            url.host_port = target
            return True
        self._target = target
        if re.match(r'[^:/?#]+:', target):
            url.parse(target).fragment = None
        else:
            url.path_query = target
        return self._normalize_path()

    def fix_headers(self) -> Self:
        """::

            req = req.fix_headers()

        Make sure request has all required headers, and replace
        ``Content-Length`` and ``Transfer-Encoding`` headers that do not match
        the content.
        """
        # The parser still needs the original headers
        content = self.content
        if self._fix or content.is_parsing_body:
            return self

        # Headers might have been copied from another request with different content
        headers = self.headers
        if not content.is_dynamic:
            headers.remove('Content-Length')
            headers.remove('Transfer-Encoding')
        elif content.is_chunked:
            headers.remove('Content-Length')
        super().fix_headers()

        # Empty
        if headers.content_length == '0' and self.method == 'GET':
            headers.remove('Content-Length')

        # Host
        url = self.url
        if headers.host is None:
            headers.host = url.host_port or ''

        # Basic authentication
        if (info := url.userinfo) and not headers.authorization:
            headers.authorization = 'Basic ' + _basic_encode(info)

        # Basic proxy authentication
        if not ((proxy := self.proxy) and self.via_proxy):
            return self
        if not (info := proxy.userinfo):
            return self
        if not headers.proxy_authorization:
            headers.proxy_authorization = 'Basic ' + _basic_encode(info)
        return self

    def get_start_line_chunk(self, offset: int) -> bytes:
        """::

            data = req.get_start_line_chunk(offset)

        Get a chunk of request-line data starting from a specific position.
        Note that this method finalizes the request.
        """
        buffer = self._start_line()
        self.emit('progress', 'start_line', offset)
        return buffer[offset : offset + 131072]

    @property
    def is_handshake(self) -> bool:
        """::

            boolean = req.is_handshake

        Check ``Upgrade`` header for ``websocket`` value.
        """
        return (self.headers.upgrade or '').lower() == 'websocket'

    @property
    def is_secure(self) -> bool:
        """::

            boolean = req.is_secure

        Check if connection is secure.
        """
        url = self.url
        # Not in Mojolicious: h2, HTTP/2 only over TLS
        return (url.protocol or url.base.protocol) in ('https', 'h2')

    @property
    def is_xhr(self) -> bool:
        """::

            boolean = req.is_xhr

        Check ``X-Requested-With`` header for ``XMLHttpRequest`` value.
        """
        return bool(re.search(r'XMLHttpRequest', self.headers.header('X-Requested-With') or '', re.I))

    @overload
    def param(self, name: str, /) -> str | None: ...

    @overload
    def param(self, name: str, value: Anything, /, *values: Anything) -> Pyjo.Parameters.object: ...

    def param(self, name: str, /, *values: Anything) -> str | None | Pyjo.Parameters.object:
        """::

            value = req.param('foo')

        Access ``GET`` and ``POST`` parameters extracted from the query string
        and ``application/x-www-form-urlencoded`` or ``multipart/form-data``
        message body. If there are multiple values sharing the same name, and
        you want to access more than just the last one, you can use
        :meth:`every_param`. Note that this method caches all data, so it
        should not be called before the entire request body has been received.
        Parts of the request body need to be loaded into memory to parse
        ``POST`` parameters, so you have to make sure it is not excessively
        large. There's a 16MiB limit for requests by default.
        """
        return self.params.param(name, *values)

    @property
    def params(self) -> Pyjo.Parameters.object:
        """::

            params = req.params

        All ``GET`` and ``POST`` parameters extracted from the query string and
        ``application/x-www-form-urlencoded`` or ``multipart/form-data``
        message body, usually a :mod:`Pyjo.Parameters` object. Note that this
        method caches all data, so it should not be called before the entire
        request body has been received. Parts of the request body need to be
        loaded into memory to parse ``POST`` parameters, so you have to make
        sure it is not excessively large. There's a 16MiB limit for requests by
        default. ::

            # Get parameter names and values
            params = req.params.to_dict()
        """
        if self._params is None:
            self._params = self.body_params.clone().append(self.query_params)
        return self._params

    def parse(self, chunk: bytes | Mapping[str, Any]) -> Self:
        """::

            req = req.parse(b'GET /foo/bar HTTP/1.1')
            req = req.parse({'PATH_INFO': '/'})

        Parse HTTP request chunks or environment dict.
        """
        env, chunk = (chunk, b'') if isinstance(chunk, Mapping) else (None, chunk)

        # Parse CGI environment
        if env is not None:
            self.env = env
            self._parse_env(env)

        # Parse normal message
        if (self._state or '') != 'cgi':
            super().parse(chunk)

        # Parse CGI content
        else:
            if env is None:
                self._raw_size += len(chunk)
            self.content = self.content.parse_body(chunk)
            super().parse(b'')

        # Check if we can fix things that require all headers
        # Unlike Mojolicious: once the headers are complete, also before the end of the body, for an action that runs
        # while its body arrives, where Mojo fixes them at the end of the request
        content = self.content
        if not (self.is_finished or content.is_parsing_body):
            return self
        headers = self.headers

        # Invalid headers and ambiguous framing
        # Unlike Mojolicious: also more than one Host, or one that is not a host with a port, which another server on the way
        # could have taken for another host (RFC 9112 3.2); a web server has parsed the ones of a CGI environment
        if not self._fixed and self._state != 'cgi':
            hosts = headers.every_header('Host')
            self._bad_host = len(hosts) > 1 or any(not AUTHORITY_RE.fullmatch(host) for host in hosts)
        invalid = headers._invalid or self._bad_host  # pyright: ignore[reportPrivateUsage]
        ambiguous = content._ambiguous  # pyright: ignore[reportPrivateUsage]
        if invalid or ambiguous:
            self._bad = True
            if self.is_finished and self._error is None:
                self.error = {'message': 'Bad request header' if invalid else 'Bad request framing'}

        # Requests with errors are only safe to handle if all of their headers could be parsed
        if self._error is not None and (
            headers.is_limit_exceeded or not (content.is_parsing_body or content.is_finished)
        ):
            self._bad = True
        if self._fixed:
            return self
        self._fixed = True

        # Base URL
        base = self.url.base
        if not base.scheme:
            base.scheme = 'http'
        if not base.host and (host := headers.host):
            base.host_port = host

        # Basic authentication
        if basic := _basic(headers.authorization):
            base.userinfo = basic

        # Basic proxy authentication
        if basic := _basic(headers.proxy_authorization):
            self.proxy = Pyjo.URL.new().set(userinfo=basic)

        # "X-Forwarded-Proto"
        if self.reverse_proxy and headers.header('X-Forwarded-Proto') == 'https':
            base.scheme = 'https'

        return self

    @property
    def query_params(self) -> Pyjo.Parameters.object:
        """::

            params = req.query_params

        All ``GET`` parameters, usually a :mod:`Pyjo.Parameters` object. ::

            # Turn GET parameters to dict and extract value
            print(req.query_params.to_dict()['foo'])
        """
        return self.url.query

    @property
    def start_line_size(self) -> int:
        """::

            size = req.start_line_size

        Size of the request-line in bytes. Note that this method finalizes the
        request.
        """
        return len(self._start_line())

    # Not in Mojolicious: a request of urllib
    def to_urllib(self) -> urllib.request.Request:
        """::

            request = req.to_urllib()

        Turn request into a :class:`urllib.request.Request`, with the absolute
        :attr:`url`, the headers, the body and the :attr:`proxy`. urllib takes
        no userinfo in a URL, so the userinfo of :attr:`url` and :attr:`proxy`
        becomes the ``Authorization`` and ``Proxy-Authorization`` headers, as
        :meth:`fix_headers` does. ::

            # Send the request with urllib
            with urllib.request.urlopen(req.to_urllib()) as response:
                res = Pyjo.Message.Response.new(response)
        """
        url = self.url.to_abs()
        headers = self.headers
        body = self.build_body() if self.content.is_multipart else self.body
        request = urllib.request.Request(
            str(url),
            data=body or None,
            headers={name: value for name in headers.names() if (value := headers.header(name)) is not None},
            method=self.method,
        )

        # Basic authentication
        if (info := url.userinfo) and not headers.authorization:
            request.add_header('Authorization', 'Basic ' + _basic_encode(info))

        # Proxy with basic authentication
        if (proxy := self.proxy) and self.via_proxy:
            request.set_proxy(proxy.host_port or '', proxy.scheme or 'http')
            if (info := proxy.userinfo) and not headers.proxy_authorization:
                request.add_header('Proxy-Authorization', 'Basic ' + _basic_encode(info))

        return request

    # Not in Mojolicious: a request of http.server
    def _from_http_server(self, handler: 'http.server.BaseHTTPRequestHandler') -> None:
        start = f'{handler.command} {handler.path} {handler.request_version}\x0d\x0a'
        headers = ''.join(f'{name}: {value}\x0d\x0a' for name, value in handler.headers.items())
        self.parse(f'{start}{headers}\x0d\x0a'.encode('latin-1'))

        # The body of the Content-Length, or chunked line by line, so that nothing of the next request is read
        rfile = handler.rfile
        if not self.is_finished and (length := self.headers.content_length or '').isdigit():
            self.parse(rfile.read(int(length)))
        while not self.is_finished and (line := rfile.readline(131072)):
            self.parse(line)

    # Not in Mojolicious: a request of urllib
    def _from_urllib(self, request: urllib.request.Request) -> None:
        self.method = request.get_method()
        self.url = Pyjo.URL.new(request.full_url)
        headers = self.headers
        for name, value in request.header_items():
            headers.add(name, value)

        # Data as bytes, a file or an iterable of bytes
        data = request.data
        if data is None:
            return
        if isinstance(data, bytes | bytearray):
            self.body = bytes(data)
        elif isinstance(data, memoryview):
            self.body = data.tobytes()
        elif (read := getattr(data, 'read', None)) is not None:
            self.body = bytes(read())
        else:
            self.body = b''.join(bytes(chunk) for chunk in cast(Iterable[bytes], data))

    # Router, static files and access checks all have to see the same path, so "%2F" stays a path separator here
    def _normalize_path(self) -> bool:
        parts = self.url.path.parts
        path = '/'.join(parts)
        parts[:] = path.split('/') if path else []
        if not re.search(r'(?:^|/)\.\.?(?:/|\Z)', path):
            return True
        self._bad = True
        self.error = {'message': 'Bad request path'}
        return False

    def _parse_env(self, env: Mapping[str, Any]) -> None:
        # Bypass normal message parser
        self._state = 'cgi'

        # Extract headers
        headers = self.headers
        url = self.url
        base = url.base
        for name, value in env.items():
            if not (m := re.match(r'HTTP_(.*)', name, re.I | re.S)):
                continue
            name, value = m[1].replace('_', '-'), str(value)
            headers.header(name, value)

            # Host/Port
            if name == 'HOST':
                # Unlike Mojolicious: a port of no more digits than int converts, as in the host_port of a URL
                if m := re.search(r':(\d{1,1024})$', value):
                    base.host, base.port = value[: m.start()], int(m[1])
                else:
                    base.host = value

        # Content-Type is a special case on some servers
        if env.get('CONTENT_TYPE'):
            headers.content_type = str(env['CONTENT_TYPE'])

        # Content-Length is a special case on some servers
        if env.get('CONTENT_LENGTH'):
            headers.content_length = str(env['CONTENT_LENGTH'])

        # Query
        if env.get('QUERY_STRING'):
            url.query.parse(str(env['QUERY_STRING']))

        # Method
        if env.get('REQUEST_METHOD') is not None:
            self.method = str(env['REQUEST_METHOD'])

        # Scheme/Version
        if m := re.fullmatch(r'([^/]+)/([^/]+)', str(env.get('SERVER_PROTOCOL', ''))):
            base.scheme, self.version = m[1], m[2]

        # HTTPS
        if str(env.get('HTTPS', '')).upper() == 'ON':
            base.scheme = 'https'

        # Path (already decoded by the server)
        path_info = str(env.get('PATH_INFO') or '')
        path = url.path.parse(url_escape(_path_bytes(path_info), rb"^A-Za-z0-9\-._~!$&'()*+,;=:@/").decode('ascii'))

        # Base path
        if value := env.get('SCRIPT_NAME'):
            value = str(value)

            # Make sure there is a trailing slash (important for merging)
            base.path.parse(value if value.endswith('/') else f'{value}/')

            # Remove SCRIPT_NAME prefix if necessary (only if the whole request path is in PATH_INFO)
            buffer = path.to_str()
            value = re.sub(r'^/|/$', '', value)
            uri = url_unescape(re.sub(r'\?.*$', '', str(env.get('REQUEST_URI') or ''), count=1))
            if env.get('REQUEST_URI') is None or uri == path_info:
                buffer = re.sub(rf'^/?{re.escape(value)}(?:/|$)', '', buffer, count=1)
            buffer = re.sub(r'^/', '', buffer, count=1)
            path.parse(buffer)

        self._normalize_path()

    # Unlike Mojolicious: a method with whitespace, which would end the line or a part of it, is an error, as such a value of
    # a header is; Mojo writes it as it is
    def _checked_method(self) -> str:
        if re.search(r'\s', self.method):
            raise ValueError(f'Invalid characters in request method {self.method!r}')
        return self.method.upper()

    def _start_line(self) -> bytes:
        if self._start_buffer is not None:
            return self._start_buffer

        # Path
        url = self.url
        path = url.path_query
        if not path.startswith('/'):
            path = f'/{path}'

        # CONNECT
        method = self._checked_method()
        if method == 'CONNECT':
            port = url.port if url.port is not None else 443 if url.protocol in ('https', 'h2') else 80
            path = f'{url.ihost}:{port}'

        # Proxy
        elif self.proxy and self.via_proxy and url.protocol not in ('https', 'h2'):
            if not self.is_handshake:
                path = url.clone().set(userinfo=None).to_str()

        self._start_buffer = f'{method} {path} HTTP/{self.version}\x0d\x0a'.encode('latin-1')
        return self._start_buffer


# Not in Mojolicious: the path of a CGI environment as bytes, which are the characters 0-255, as in PEP 3333, unless it
# has other characters
def _path_bytes(path: str) -> bytes:
    try:
        return path.encode('latin-1')
    except UnicodeEncodeError:
        return path.encode('utf-8', 'surrogateescape')


def _basic(header: str | None) -> str | None:
    if not header or not (m := re.match(r'\s*Basic\s+(\S+)\s*\Z', header, re.I)):
        return None
    # Unlike Mojolicious: the userinfo is decoded from UTF-8 where it can be, as the URL decodes it; Mojo keeps the bytes
    info = b64_decode(m[1])
    return decoded if (decoded := decode('UTF-8', info)) is not None else info.decode('latin-1')


def _basic_encode(info: str) -> str:
    # Unlike Mojolicious: the userinfo is encoded as UTF-8, as the URL decodes it from UTF-8; Mojo encodes it as
    # Latin-1 and dies of "Wide character" on any other character
    return b64_encode(info.encode('UTF-8'), '')


# The seed and the counter of request IDs, made on first use, as Perl's state variables
_seed: str | None = None
_counter = 0


def _request_id() -> str:
    global _seed, _counter
    if _seed is None:
        _seed, _counter = f'{os.getpid()}{time.time()}{random.random()}', random.randrange(0xFFFFFF)
    _counter = (_counter + 1) % 0xFFFFFF
    return b64url_encode(sha1_bytes(f'{_seed}{_counter}'.encode()))[:12]


new = Pyjo_Message_Request.new
object = Pyjo_Message_Request
Request = Pyjo_Message_Request
