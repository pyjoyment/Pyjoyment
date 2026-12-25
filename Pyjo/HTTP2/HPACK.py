"""
Pyjo.HTTP2.HPACK - Header compression of HTTP/2
===============================================
::

    import Pyjo.HTTP2.HPACK

    # The contexts of both ends of a connection, one for each direction
    encoder = Pyjo.HTTP2.HPACK.new()
    decoder = Pyjo.HTTP2.HPACK.new()

    block = encoder.encode([(':method', 'GET'), (':path', '/'), ('user-agent', 'Pyjoyment')])
    headers = decoder.decode(block)

:mod:`Pyjo.HTTP2.HPACK` implements HPACK of :rfc:`7541`, the compression of
the header fields of HTTP/2, in pure Python. An object is the context of one
direction of a connection, with its dynamic table, which the encoder of one
end and the decoder of the other keep the same, so a connection has one for
the header blocks that it reads and one for those that it writes.

A header field is a tuple of its name and its value, both :class:`str` of the
octets of the field, as Latin-1, as :mod:`Pyjo.Headers` reads them. HPACK does
not change them, so the lower case of the names of HTTP/2 is up to the
connection, and so are their characters, which :func:`is_valid` checks.

The encoder finds a field in the static table and the dynamic table, and adds
the others to the dynamic table, with a name of a table where it has one. A
name of :attr:`~Pyjo_HTTP2_HPACK.never_indexed`, as ``authorization``, is
never added to a table, and is marked so that no intermediary adds it. A
string is coded with the Huffman code of :rfc:`7541`, where it is not longer,
unless :attr:`~Pyjo_HTTP2_HPACK.huffman` is false. ::

    # A context of 256 octets, the size of SETTINGS_HEADER_TABLE_SIZE, without Huffman
    encoder = Pyjo.HTTP2.HPACK.new(max_table_size=256, huffman=False)

The decoder raises a :class:`Error` for a header block that is not valid,
which is a ``COMPRESSION_ERROR`` of the connection, as its dynamic table is
lost then. A header list that is larger than
:attr:`~Pyjo_HTTP2_HPACK.max_header_list_size` is decoded to its end, so that
the table stays the same as the one of the encoder, without the fields that
exceed it, and then raises a :class:`Error` whose
:attr:`~Error.compression` is false, which a server answers with
``431 Request Header Fields Too Large``, and the connection goes on. ::

    try:
        headers = decoder.decode(block)
    except Pyjo.HTTP2.HPACK.Error as e:
        if e.compression:
            ...  # COMPRESSION_ERROR, the connection ends
        else:
            ...  # 431, the stream ends

See also
--------

:mod:`Pyjo.Headers`, :mod:`Pyjoyment`, https://mojolicious.org.

It has no counterpart in Mojolicious, which has no HTTP/2.

Classes
-------
"""

import Pyjo.Base
import Pyjo.Exception

import re


__all__ = ['Error', 'Pyjo_HTTP2_HPACK', 'is_valid']

# The overhead of an entry of the dynamic table and of a field of SETTINGS_MAX_HEADER_LIST_SIZE, in octets
_OVERHEAD = 32

# The characters of a name, with the colon of a pseudo-header, and of a value, in RFC 9113 8.2.1, but the upper case, which
# a server checks on its own, as the names of the response of a lenient server are read
_NAME_RE = re.compile(r':?[^\x00-\x20:\x7f-\xff]+')
_VALUE_RE = re.compile(r'[^\x00\x0a\x0d]*')

# The largest integer that a header block may have, an index, a length or a size, as RFC 7541 lets a decoder limit it
_MAX_INTEGER = 2**31 - 1


class Error(Pyjo.Exception.object):
    """
    An error of a header block that :meth:`Pyjo_HTTP2_HPACK.decode` reads. ::

        raise Pyjo.HTTP2.HPACK.Error.new('Invalid index 70')
    """

    def __init__(self, message: str | None = None, compression: bool = True) -> None:
        """::

            e = Pyjo.HTTP2.HPACK.Error.new('Invalid index 70')
            e = Pyjo.HTTP2.HPACK.Error.new('Header list too large', compression=False)

        Construct a new :class:`Error` object.
        """
        super().__init__(message)

        self.compression = compression
        """::

            compression = e.compression

        True for a header block that is not valid, a ``COMPRESSION_ERROR`` of
        the connection, whose dynamic table is lost, and false for a header
        list that is too large, whose dynamic table is kept.
        """


class Pyjo_HTTP2_HPACK(Pyjo.Base.object):
    """
    :mod:`Pyjo.HTTP2.HPACK` inherits all methods from :mod:`Pyjo.Base` and
    implements the following new ones.
    """

    def __init__(
        self,
        max_table_size: int = 4096,
        max_header_list_size: int | None = None,
        huffman: bool = True,
        never_indexed: set[str] | None = None,
    ) -> None:
        self.huffman = huffman
        """::

            huffman = hpack.huffman
            hpack.huffman = False

        Code the strings of :meth:`encode` with the Huffman code where it is
        not longer, defaults to ``True``. The decoder reads both.
        """

        self.max_header_list_size = max_header_list_size
        """::

            size = hpack.max_header_list_size
            hpack.max_header_list_size = 65536

        Maximum size of a header list that :meth:`decode` returns, the octets
        of the names and the values and 32 more for each field, as
        ``SETTINGS_MAX_HEADER_LIST_SIZE`` of HTTP/2 counts them, unlimited
        with ``None``, the default.
        """

        self.never_indexed: set[str] = (
            {'authorization', 'proxy-authorization'} if never_indexed is None else never_indexed
        )
        """::

            names = hpack.never_indexed
            hpack.never_indexed = {'authorization', 'cookie'}

        Names of the fields that :meth:`encode` never adds to a table, and
        marks so that no intermediary adds them, as the secrets that a guess of
        their compressed size would reveal, defaults to ``authorization`` and
        ``proxy-authorization``.
        """

        # The dynamic table, the newest entry first, its size in octets, and the size that limits it, which the size
        # updates of the decoder set within max_table_size
        self._table: list[tuple[str, str]] = []
        self._size = 0
        self._max_table_size = self._limit = max_table_size

        # The smallest max_table_size since the last header block of the encoder, which it tells the decoder first
        self._lowest: int | None = None

    @property
    def max_table_size(self) -> int:
        """::

            size = hpack.max_table_size
            hpack.max_table_size = 256

        Maximum size of the dynamic table, in octets, defaults to ``4096``, the
        one of ``SETTINGS_HEADER_TABLE_SIZE`` of HTTP/2: the size that the
        updates of a header block may set for the decoder, and the size that
        the encoder uses, which it tells the decoder at the start of its next
        header block. A smaller one evicts the oldest entries at once.
        """
        return self._max_table_size

    @max_table_size.setter
    def max_table_size(self, size: int) -> None:
        self._lowest = size if self._lowest is None else min(self._lowest, size)
        self._max_table_size = self._limit = size
        self._evict(size)

    @property
    def table(self) -> list[tuple[str, str]]:
        """::

            entries = hpack.table

        Entries of the dynamic table, the newest first.
        """
        return list(self._table)

    @property
    def table_size(self) -> int:
        """::

            size = hpack.table_size

        Size of the dynamic table, in octets, the ones of the names and the
        values and 32 more for each entry.
        """
        return self._size

    def decode(self, block: bytes) -> list[tuple[str, str]]:
        """::

            headers = hpack.decode(b'\\x82\\x86\\x84\\x41\\x8c\\xf1\\xe3\\xc2\\xe5\\xf2\\x3a\\x6b\\xa0\\xab\\x90\\xf4\\xff')

        Decode a header block, the fields of HEADERS and the CONTINUATION
        frames that follow it, into a list of fields, and keep the dynamic
        table, or raise a :class:`Error`.
        """
        headers: list[tuple[str, str]] = []
        size = 0
        limit = self.max_header_list_size
        pos = 0
        end = len(block)
        updates = True
        while pos < end:
            octet = block[pos]

            # Indexed header field
            if octet & 0x80:
                index, pos = _integer(block, pos, 7)
                name, value = self._entry(index)
                updates = False

            # Dynamic table size update, at the start of the block only
            elif octet & 0xE0 == 0x20:
                if not updates:
                    raise Error.new('Dynamic table size update after a header field')
                size_update, pos = _integer(block, pos, 5)
                if size_update > self._max_table_size:
                    raise Error.new(f'Dynamic table size update {size_update} larger than {self._max_table_size}')
                self._evict(size_update)
                self._limit = size_update
                continue

            # Literal header field, with incremental indexing, without indexing or never indexed
            else:
                indexing = octet & 0xC0 == 0x40
                index, pos = _integer(block, pos, 6 if indexing else 4)
                if index:
                    name = self._entry(index)[0]
                else:
                    name, pos = _string(block, pos)
                value, pos = _string(block, pos)
                if indexing:
                    self._add(name, value)
                updates = False

            size += len(name) + len(value) + _OVERHEAD
            if limit is None or size <= limit:
                headers.append((name, value))

        if limit is not None and size > limit:
            raise Error.new(f'Header list of {size} octets larger than {limit}', compression=False)
        return headers

    def encode(self, headers: list[tuple[str, str]]) -> bytes:
        """::

            block = hpack.encode([(':method', 'GET'), (':path', '/')])

        Encode a list of fields into a header block, and keep the dynamic
        table.
        """
        block = bytearray()

        # The size updates of max_table_size, the smallest one first when it shrank and grew again
        if self._lowest is not None:
            if self._lowest < self._max_table_size:
                block += _encode_integer(self._lowest, 5, 0x20)
            block += _encode_integer(self._max_table_size, 5, 0x20)
            self._lowest = None

        for name, value in headers:
            if name in self.never_indexed:
                index = _STATIC_NAMES.get(name) or self._find_name(name)
                block += _encode_integer(index or 0, 4, 0x10)
                if not index:
                    block += self._encode_string(name)
                block += self._encode_string(value)
                continue

            # A whole field of a table, or its name
            if index := self._find(name, value):
                block += _encode_integer(index, 7, 0x80)
                continue
            index = _STATIC_NAMES.get(name) or self._find_name(name)
            block += _encode_integer(index or 0, 6, 0x40)
            if not index:
                block += self._encode_string(name)
            block += self._encode_string(value)
            self._add(name, value)

        return bytes(block)

    def _add(self, name: str, value: str) -> None:
        # An entry larger than the table empties it, as RFC 7541 has it, without an error
        size = len(name) + len(value) + _OVERHEAD
        self._evict(self._limit - size)
        if size <= self._limit:
            self._table.insert(0, (name, value))
            self._size += size

    def _encode_string(self, string: str) -> bytes:
        octets = string.encode('latin-1')
        if self.huffman and (coded := _huffman_encode(octets)) and len(coded) <= len(octets):
            return _encode_integer(len(coded), 7, 0x80) + coded
        return _encode_integer(len(octets), 7, 0x00) + octets

    def _entry(self, index: int) -> tuple[str, str]:
        if 0 < index <= len(_STATIC):
            return _STATIC[index - 1]
        if 0 < index - len(_STATIC) <= len(self._table):
            return self._table[index - len(_STATIC) - 1]
        raise Error.new(f'Invalid index {index}')

    def _evict(self, size: int) -> None:
        while self._table and self._size > max(size, 0):
            name, value = self._table.pop()
            self._size -= len(name) + len(value) + _OVERHEAD

    def _find(self, name: str, value: str) -> int:
        if index := _STATIC_FIELDS.get((name, value)):
            return index
        for i, entry in enumerate(self._table):
            if entry == (name, value):
                return len(_STATIC) + i + 1
        return 0

    def _find_name(self, name: str) -> int:
        for i, entry in enumerate(self._table):
            if entry[0] == name:
                return len(_STATIC) + i + 1
        return 0


def is_valid(name: str, value: str) -> bool:
    """::

        bool = Pyjo.HTTP2.HPACK.is_valid('x-foo', 'bar')

    Check if a decoded field has only the characters that HTTP/2 allows (:rfc:`9113#section-8.2.1`), as HPACK carries any
    octets: no whitespace, control characters, colons and octets beyond ASCII in the name, but the colon that starts a
    pseudo-header, and no null character, carriage return and line feed in the value. A field that is not valid makes
    the request or the response malformed, as it could end its line where HTTP/1.1 carries it on.
    """
    return _NAME_RE.fullmatch(name) is not None and _VALUE_RE.fullmatch(value) is not None


def _encode_integer(value: int, prefix: int, flags: int) -> bytes:
    limit = (1 << prefix) - 1
    if value < limit:
        return bytes((flags | value,))
    octets = bytearray((flags | limit,))
    value -= limit
    while value >= 0x80:
        octets.append(value & 0x7F | 0x80)
        value >>= 7
    octets.append(value)
    return bytes(octets)


def _integer(block: bytes, pos: int, prefix: int) -> tuple[int, int]:
    limit = (1 << prefix) - 1
    value = block[pos] & limit
    pos += 1
    if value < limit:
        return value, pos
    shift = 0
    while True:
        if pos >= len(block):
            raise Error.new('Truncated integer')
        octet = block[pos]
        pos += 1
        value += (octet & 0x7F) << shift
        if value > _MAX_INTEGER:
            raise Error.new('Integer too large')
        if not octet & 0x80:
            return value, pos
        shift += 7


def _string(block: bytes, pos: int) -> tuple[str, int]:
    if pos >= len(block):
        raise Error.new('Truncated string')
    huffman = block[pos] & 0x80
    length, pos = _integer(block, pos, 7)
    if pos + length > len(block):
        raise Error.new('Truncated string')
    octets = block[pos : pos + length]
    return (_huffman_decode(octets) if huffman else octets).decode('latin-1'), pos + length


def _huffman_encode(octets: bytes) -> bytes:
    # The bits go out 32 at a time, as one integer of all of them makes each shift copy it, which is quadratic: a value
    # of 2000 octets, as a long cookie, took three times as long
    coded = bytearray()
    bits = 0
    count = 0
    for octet in octets:
        code, length = _HUFFMAN[octet]
        bits = bits << length | code
        count += length
        if count >= 32:
            count -= 32
            coded += (bits >> count).to_bytes(4, 'big')
            bits &= (1 << count) - 1

    # Padded with the most significant bits of EOS, ones
    padding = -count % 8
    bits = bits << padding | (1 << padding) - 1
    coded += bits.to_bytes((count + padding) // 8, 'big')
    return bytes(coded)


def _huffman_decode(octets: bytes) -> bytes:
    decoded = bytearray()
    state = 0
    for octet in octets:
        for nibble in (octet >> 4, octet & 0x0F):
            state, symbol = _DECODE[state * 16 + nibble]
            if state < 0:
                raise Error.new('Invalid Huffman code')
            if symbol >= 0:
                decoded.append(symbol)
    if not _PADDING[state]:
        raise Error.new('Invalid Huffman padding')
    return bytes(decoded)


def _decoder() -> tuple[list[tuple[int, int]], list[bool]]:
    # The tree of the code: the children of the nodes that are not leaves, and the symbols of the leaves
    children: list[list[int]] = [[-1, -1]]
    symbols: list[int] = [-1]
    for symbol, (code, length) in enumerate(_HUFFMAN):
        node = 0
        for shift in range(length - 1, -1, -1):
            bit = code >> shift & 1
            if children[node][bit] < 0:
                children[node][bit] = len(children)
                children.append([-1, -1])
                symbols.append(-1)
            node = children[node][bit]
        symbols[node] = symbol

    # The nodes that are not leaves are the states, and the ones of up to 7 bits that are all ones end a string
    states = {node: state for state, node in enumerate(n for n in range(len(children)) if symbols[n] < 0)}
    padding = [False] * len(states)
    node = 0
    for _ in range(8):
        padding[states[node]] = True
        node = children[node][1]

    # The next state and the symbol, if any, of each state and each 4 bits, as no code is shorter than 5 bits
    table: list[tuple[int, int]] = []
    for node in states:
        for nibble in range(16):
            current = node
            symbol = -1
            for shift in (3, 2, 1, 0):
                current = children[current][nibble >> shift & 1]
                if symbols[current] >= 0:
                    if symbols[current] == 256:
                        current = -1
                        break
                    symbol = symbols[current]
                    current = 0
            table.append((states[current] if current >= 0 else -1, symbol))
    return table, padding


# The static table of Appendix A of RFC 7541, whose index is the position in it plus one
_STATIC: tuple[tuple[str, str], ...] = (
    (':authority', ''),
    (':method', 'GET'),
    (':method', 'POST'),
    (':path', '/'),
    (':path', '/index.html'),
    (':scheme', 'http'),
    (':scheme', 'https'),
    (':status', '200'),
    (':status', '204'),
    (':status', '206'),
    (':status', '304'),
    (':status', '400'),
    (':status', '404'),
    (':status', '500'),
    ('accept-charset', ''),
    ('accept-encoding', 'gzip, deflate'),
    ('accept-language', ''),
    ('accept-ranges', ''),
    ('accept', ''),
    ('access-control-allow-origin', ''),
    ('age', ''),
    ('allow', ''),
    ('authorization', ''),
    ('cache-control', ''),
    ('content-disposition', ''),
    ('content-encoding', ''),
    ('content-language', ''),
    ('content-length', ''),
    ('content-location', ''),
    ('content-range', ''),
    ('content-type', ''),
    ('cookie', ''),
    ('date', ''),
    ('etag', ''),
    ('expect', ''),
    ('expires', ''),
    ('from', ''),
    ('host', ''),
    ('if-match', ''),
    ('if-modified-since', ''),
    ('if-none-match', ''),
    ('if-range', ''),
    ('if-unmodified-since', ''),
    ('last-modified', ''),
    ('link', ''),
    ('location', ''),
    ('max-forwards', ''),
    ('proxy-authenticate', ''),
    ('proxy-authorization', ''),
    ('range', ''),
    ('referer', ''),
    ('refresh', ''),
    ('retry-after', ''),
    ('server', ''),
    ('set-cookie', ''),
    ('strict-transport-security', ''),
    ('transfer-encoding', ''),
    ('user-agent', ''),
    ('vary', ''),
    ('via', ''),
    ('www-authenticate', ''),
)

# The Huffman code of Appendix B of RFC 7541, the code and its length in bits of each octet and of EOS, 256
_HUFFMAN: tuple[tuple[int, int], ...] = (
    (0x1FF8, 13),
    (0x7FFFD8, 23),
    (0xFFFFFE2, 28),
    (0xFFFFFE3, 28),
    (0xFFFFFE4, 28),
    (0xFFFFFE5, 28),
    (0xFFFFFE6, 28),
    (0xFFFFFE7, 28),
    (0xFFFFFE8, 28),
    (0xFFFFEA, 24),
    (0x3FFFFFFC, 30),
    (0xFFFFFE9, 28),
    (0xFFFFFEA, 28),
    (0x3FFFFFFD, 30),
    (0xFFFFFEB, 28),
    (0xFFFFFEC, 28),
    (0xFFFFFED, 28),
    (0xFFFFFEE, 28),
    (0xFFFFFEF, 28),
    (0xFFFFFF0, 28),
    (0xFFFFFF1, 28),
    (0xFFFFFF2, 28),
    (0x3FFFFFFE, 30),
    (0xFFFFFF3, 28),
    (0xFFFFFF4, 28),
    (0xFFFFFF5, 28),
    (0xFFFFFF6, 28),
    (0xFFFFFF7, 28),
    (0xFFFFFF8, 28),
    (0xFFFFFF9, 28),
    (0xFFFFFFA, 28),
    (0xFFFFFFB, 28),
    (0x14, 6),
    (0x3F8, 10),
    (0x3F9, 10),
    (0xFFA, 12),
    (0x1FF9, 13),
    (0x15, 6),
    (0xF8, 8),
    (0x7FA, 11),
    (0x3FA, 10),
    (0x3FB, 10),
    (0xF9, 8),
    (0x7FB, 11),
    (0xFA, 8),
    (0x16, 6),
    (0x17, 6),
    (0x18, 6),
    (0x0, 5),
    (0x1, 5),
    (0x2, 5),
    (0x19, 6),
    (0x1A, 6),
    (0x1B, 6),
    (0x1C, 6),
    (0x1D, 6),
    (0x1E, 6),
    (0x1F, 6),
    (0x5C, 7),
    (0xFB, 8),
    (0x7FFC, 15),
    (0x20, 6),
    (0xFFB, 12),
    (0x3FC, 10),
    (0x1FFA, 13),
    (0x21, 6),
    (0x5D, 7),
    (0x5E, 7),
    (0x5F, 7),
    (0x60, 7),
    (0x61, 7),
    (0x62, 7),
    (0x63, 7),
    (0x64, 7),
    (0x65, 7),
    (0x66, 7),
    (0x67, 7),
    (0x68, 7),
    (0x69, 7),
    (0x6A, 7),
    (0x6B, 7),
    (0x6C, 7),
    (0x6D, 7),
    (0x6E, 7),
    (0x6F, 7),
    (0x70, 7),
    (0x71, 7),
    (0x72, 7),
    (0xFC, 8),
    (0x73, 7),
    (0xFD, 8),
    (0x1FFB, 13),
    (0x7FFF0, 19),
    (0x1FFC, 13),
    (0x3FFC, 14),
    (0x22, 6),
    (0x7FFD, 15),
    (0x3, 5),
    (0x23, 6),
    (0x4, 5),
    (0x24, 6),
    (0x5, 5),
    (0x25, 6),
    (0x26, 6),
    (0x27, 6),
    (0x6, 5),
    (0x74, 7),
    (0x75, 7),
    (0x28, 6),
    (0x29, 6),
    (0x2A, 6),
    (0x7, 5),
    (0x2B, 6),
    (0x76, 7),
    (0x2C, 6),
    (0x8, 5),
    (0x9, 5),
    (0x2D, 6),
    (0x77, 7),
    (0x78, 7),
    (0x79, 7),
    (0x7A, 7),
    (0x7B, 7),
    (0x7FFE, 15),
    (0x7FC, 11),
    (0x3FFD, 14),
    (0x1FFD, 13),
    (0xFFFFFFC, 28),
    (0xFFFE6, 20),
    (0x3FFFD2, 22),
    (0xFFFE7, 20),
    (0xFFFE8, 20),
    (0x3FFFD3, 22),
    (0x3FFFD4, 22),
    (0x3FFFD5, 22),
    (0x7FFFD9, 23),
    (0x3FFFD6, 22),
    (0x7FFFDA, 23),
    (0x7FFFDB, 23),
    (0x7FFFDC, 23),
    (0x7FFFDD, 23),
    (0x7FFFDE, 23),
    (0xFFFFEB, 24),
    (0x7FFFDF, 23),
    (0xFFFFEC, 24),
    (0xFFFFED, 24),
    (0x3FFFD7, 22),
    (0x7FFFE0, 23),
    (0xFFFFEE, 24),
    (0x7FFFE1, 23),
    (0x7FFFE2, 23),
    (0x7FFFE3, 23),
    (0x7FFFE4, 23),
    (0x1FFFDC, 21),
    (0x3FFFD8, 22),
    (0x7FFFE5, 23),
    (0x3FFFD9, 22),
    (0x7FFFE6, 23),
    (0x7FFFE7, 23),
    (0xFFFFEF, 24),
    (0x3FFFDA, 22),
    (0x1FFFDD, 21),
    (0xFFFE9, 20),
    (0x3FFFDB, 22),
    (0x3FFFDC, 22),
    (0x7FFFE8, 23),
    (0x7FFFE9, 23),
    (0x1FFFDE, 21),
    (0x7FFFEA, 23),
    (0x3FFFDD, 22),
    (0x3FFFDE, 22),
    (0xFFFFF0, 24),
    (0x1FFFDF, 21),
    (0x3FFFDF, 22),
    (0x7FFFEB, 23),
    (0x7FFFEC, 23),
    (0x1FFFE0, 21),
    (0x1FFFE1, 21),
    (0x3FFFE0, 22),
    (0x1FFFE2, 21),
    (0x7FFFED, 23),
    (0x3FFFE1, 22),
    (0x7FFFEE, 23),
    (0x7FFFEF, 23),
    (0xFFFEA, 20),
    (0x3FFFE2, 22),
    (0x3FFFE3, 22),
    (0x3FFFE4, 22),
    (0x7FFFF0, 23),
    (0x3FFFE5, 22),
    (0x3FFFE6, 22),
    (0x7FFFF1, 23),
    (0x3FFFFE0, 26),
    (0x3FFFFE1, 26),
    (0xFFFEB, 20),
    (0x7FFF1, 19),
    (0x3FFFE7, 22),
    (0x7FFFF2, 23),
    (0x3FFFE8, 22),
    (0x1FFFFEC, 25),
    (0x3FFFFE2, 26),
    (0x3FFFFE3, 26),
    (0x3FFFFE4, 26),
    (0x7FFFFDE, 27),
    (0x7FFFFDF, 27),
    (0x3FFFFE5, 26),
    (0xFFFFF1, 24),
    (0x1FFFFED, 25),
    (0x7FFF2, 19),
    (0x1FFFE3, 21),
    (0x3FFFFE6, 26),
    (0x7FFFFE0, 27),
    (0x7FFFFE1, 27),
    (0x3FFFFE7, 26),
    (0x7FFFFE2, 27),
    (0xFFFFF2, 24),
    (0x1FFFE4, 21),
    (0x1FFFE5, 21),
    (0x3FFFFE8, 26),
    (0x3FFFFE9, 26),
    (0xFFFFFFD, 28),
    (0x7FFFFE3, 27),
    (0x7FFFFE4, 27),
    (0x7FFFFE5, 27),
    (0xFFFEC, 20),
    (0xFFFFF3, 24),
    (0xFFFED, 20),
    (0x1FFFE6, 21),
    (0x3FFFE9, 22),
    (0x1FFFE7, 21),
    (0x1FFFE8, 21),
    (0x7FFFF3, 23),
    (0x3FFFEA, 22),
    (0x3FFFEB, 22),
    (0x1FFFFEE, 25),
    (0x1FFFFEF, 25),
    (0xFFFFF4, 24),
    (0xFFFFF5, 24),
    (0x3FFFFEA, 26),
    (0x7FFFF4, 23),
    (0x3FFFFEB, 26),
    (0x7FFFFE6, 27),
    (0x3FFFFEC, 26),
    (0x3FFFFED, 26),
    (0x7FFFFE7, 27),
    (0x7FFFFE8, 27),
    (0x7FFFFE9, 27),
    (0x7FFFFEA, 27),
    (0x7FFFFEB, 27),
    (0xFFFFFFE, 28),
    (0x7FFFFEC, 27),
    (0x7FFFFED, 27),
    (0x7FFFFEE, 27),
    (0x7FFFFEF, 27),
    (0x7FFFFF0, 27),
    (0x3FFFFEE, 26),
    (0x3FFFFFFF, 30),
)

_STATIC_FIELDS: dict[tuple[str, str], int] = {field: index for index, field in reversed(list(enumerate(_STATIC, 1)))}
_STATIC_NAMES: dict[str, int] = {name: index for index, (name, _) in reversed(list(enumerate(_STATIC, 1)))}
_DECODE, _PADDING = _decoder()


new = Pyjo_HTTP2_HPACK.new
object = Pyjo_HTTP2_HPACK
HPACK = Pyjo_HTTP2_HPACK
