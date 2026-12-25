import Pyjo.HTTP2.HPACK

from Pyjo.Test import *


# The examples of the documentation of the module, as t/docs checks the documentation of each module
with subtest('Synopsis'):
    # The contexts of both ends of a connection, one for each direction
    encoder = Pyjo.HTTP2.HPACK.new()
    decoder = Pyjo.HTTP2.HPACK.new()

    block = encoder.encode([(':method', 'GET'), (':path', '/'), ('user-agent', 'Pyjoyment')])
    headers = decoder.decode(block)
    is_deeply_ok(headers, [(':method', 'GET'), (':path', '/'), ('user-agent', 'Pyjoyment')], 'headers')
    is_deeply_ok(decoder.table, encoder.table, 'same dynamic table')

with subtest('Description'):
    # A context of 256 octets, the size of SETTINGS_HEADER_TABLE_SIZE, without Huffman
    encoder = Pyjo.HTTP2.HPACK.new(max_table_size=256, huffman=False)
    is_ok(encoder.max_table_size, 256, 'max_table_size')
    is_ok(encoder.encode([('x-custom', 'value')]), b'\x40\x08x-custom\x05value', 'without Huffman')

    encoder = Pyjo.HTTP2.HPACK.new()
    decoder = Pyjo.HTTP2.HPACK.new(max_header_list_size=40)
    for block, compression in ((b'\x80', True), (encoder.encode([('x-custom', 'a' * 10)]), False)):
        try:
            headers = decoder.decode(block)
        except Pyjo.HTTP2.HPACK.Error as e:
            is_ok(e.compression, compression, f'compression {compression}')

with subtest('Functions'):
    ok(Pyjo.HTTP2.HPACK.is_valid('x-foo', 'bar'), 'is_valid')

with subtest('Methods'):
    hpack = Pyjo.HTTP2.HPACK.new()
    headers = hpack.decode(b'\x82\x86\x84\x41\x8c\xf1\xe3\xc2\xe5\xf2\x3a\x6b\xa0\xab\x90\xf4\xff')
    is_deeply_ok(
        headers,
        [(':method', 'GET'), (':scheme', 'http'), (':path', '/'), (':authority', 'www.example.com')],
        'decode',
    )
    is_ok(Pyjo.HTTP2.HPACK.new().encode([(':method', 'GET'), (':path', '/')]), b'\x82\x84', 'encode')
    e = Pyjo.HTTP2.HPACK.Error.new('Header list too large', compression=False)
    is_ok(e.message, 'Header list too large', 'message')
    ok(not e.compression, 'compression')

done_testing()
