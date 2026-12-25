import Pyjo.HTTP2.HPACK

from Pyjo.Test import *


def eval_(cb):
    try:
        cb()
    except Exception as e:
        return e


# The examples of Appendix C of RFC 7541, whose header blocks the decoder reads and the encoder writes, octet for
# octet, with the size of the dynamic table after each of them
def example(hpack, block, headers, size, name):
    decoded = hpack.decode(bytes.fromhex(block))
    is_deeply_ok(decoded, headers, f'{name}: headers')
    is_ok(hpack.table_size, size, f'{name}: size of the dynamic table')


with subtest('Integer representation'):
    # C.1.1 and C.1.2, as the size updates of the encoder have a prefix of 5 bits, and C.1.3 of 8 bits
    hpack = Pyjo.HTTP2.HPACK.new()
    hpack.max_table_size = 10
    is_ok(hpack.encode([]), bytes.fromhex('2a'), '10 with a 5-bit prefix')
    hpack.max_table_size = 1337
    is_ok(hpack.encode([]), bytes.fromhex('3f9a0a'), '1337 with a 5-bit prefix')
    hpack = Pyjo.HTTP2.HPACK.new(max_table_size=2000)
    is_ok(hpack.decode(bytes.fromhex('3f9a0a')), [], 'size update of 1337')

with subtest('Header field representation'):
    hpack = Pyjo.HTTP2.HPACK.new()
    example(
        hpack, '400a637573746f6d2d6b65790d637573746f6d2d686561646572', [('custom-key', 'custom-header')], 55, 'C.2.1'
    )
    hpack = Pyjo.HTTP2.HPACK.new()
    example(hpack, '040c2f73616d706c652f70617468', [(':path', '/sample/path')], 0, 'C.2.2')
    hpack = Pyjo.HTTP2.HPACK.new()
    example(hpack, '100870617373776f726406736563726574', [('password', 'secret')], 0, 'C.2.3')
    hpack = Pyjo.HTTP2.HPACK.new()
    example(hpack, '82', [(':method', 'GET')], 0, 'C.2.4')

with subtest('Requests without Huffman coding'):
    decoder = Pyjo.HTTP2.HPACK.new()
    encoder = Pyjo.HTTP2.HPACK.new(huffman=False)
    block = '828684410f7777772e6578616d706c652e636f6d'
    headers = [
        (':method', 'GET'),
        (':scheme', 'http'),
        (':path', '/'),
        (':authority', 'www.example.com'),
    ]
    example(decoder, block, headers, 57, 'C.3.1')
    is_ok(encoder.encode(headers), bytes.fromhex(block), 'C.3.1: encoded')
    block = '828684be58086e6f2d6361636865'
    headers = [
        (':method', 'GET'),
        (':scheme', 'http'),
        (':path', '/'),
        (':authority', 'www.example.com'),
        ('cache-control', 'no-cache'),
    ]
    example(decoder, block, headers, 110, 'C.3.2')
    is_ok(encoder.encode(headers), bytes.fromhex(block), 'C.3.2: encoded')
    block = '828785bf400a637573746f6d2d6b65790c637573746f6d2d76616c7565'
    headers = [
        (':method', 'GET'),
        (':scheme', 'https'),
        (':path', '/index.html'),
        (':authority', 'www.example.com'),
        ('custom-key', 'custom-value'),
    ]
    example(decoder, block, headers, 164, 'C.3.3')
    is_ok(encoder.encode(headers), bytes.fromhex(block), 'C.3.3: encoded')

with subtest('Requests with Huffman coding'):
    decoder = Pyjo.HTTP2.HPACK.new()
    encoder = Pyjo.HTTP2.HPACK.new()
    block = '828684418cf1e3c2e5f23a6ba0ab90f4ff'
    headers = [
        (':method', 'GET'),
        (':scheme', 'http'),
        (':path', '/'),
        (':authority', 'www.example.com'),
    ]
    example(decoder, block, headers, 57, 'C.4.1')
    is_ok(encoder.encode(headers), bytes.fromhex(block), 'C.4.1: encoded')
    block = '828684be5886a8eb10649cbf'
    headers = [
        (':method', 'GET'),
        (':scheme', 'http'),
        (':path', '/'),
        (':authority', 'www.example.com'),
        ('cache-control', 'no-cache'),
    ]
    example(decoder, block, headers, 110, 'C.4.2')
    is_ok(encoder.encode(headers), bytes.fromhex(block), 'C.4.2: encoded')
    block = '828785bf408825a849e95ba97d7f8925a849e95bb8e8b4bf'
    headers = [
        (':method', 'GET'),
        (':scheme', 'https'),
        (':path', '/index.html'),
        (':authority', 'www.example.com'),
        ('custom-key', 'custom-value'),
    ]
    example(decoder, block, headers, 164, 'C.4.3')
    is_ok(encoder.encode(headers), bytes.fromhex(block), 'C.4.3: encoded')

with subtest('Responses without Huffman coding'):
    decoder = Pyjo.HTTP2.HPACK.new(max_table_size=256)
    encoder = Pyjo.HTTP2.HPACK.new(max_table_size=256, huffman=False)
    block = (
        '4803333032580770726976617465611d4d6f6e2c203231204f63742032303133'
        '2032303a31333a323120474d546e1768747470733a2f2f7777772e6578616d70'
        '6c652e636f6d'
    )
    headers = [
        (':status', '302'),
        ('cache-control', 'private'),
        ('date', 'Mon, 21 Oct 2013 20:13:21 GMT'),
        ('location', 'https://www.example.com'),
    ]
    example(decoder, block, headers, 222, 'C.5.1')
    is_ok(encoder.encode(headers), bytes.fromhex(block), 'C.5.1: encoded')
    block = '4803333037c1c0bf'
    headers = [
        (':status', '307'),
        ('cache-control', 'private'),
        ('date', 'Mon, 21 Oct 2013 20:13:21 GMT'),
        ('location', 'https://www.example.com'),
    ]
    example(decoder, block, headers, 222, 'C.5.2')
    is_ok(encoder.encode(headers), bytes.fromhex(block), 'C.5.2: encoded')
    block = (
        '88c1611d4d6f6e2c203231204f637420323031332032303a31333a323220474d'
        '54c05a04677a69707738666f6f3d4153444a4b48514b425a584f5157454f5049'
        '5541585157454f49553b206d61782d6167653d333630303b2076657273696f6e'
        '3d31'
    )
    headers = [
        (':status', '200'),
        ('cache-control', 'private'),
        ('date', 'Mon, 21 Oct 2013 20:13:22 GMT'),
        ('location', 'https://www.example.com'),
        ('content-encoding', 'gzip'),
        ('set-cookie', 'foo=ASDJKHQKBZXOQWEOPIUAXQWEOIU; max-age=3600; version=1'),
    ]
    example(decoder, block, headers, 215, 'C.5.3')
    is_ok(encoder.encode(headers), bytes.fromhex(block), 'C.5.3: encoded')

with subtest('Responses with Huffman coding'):
    decoder = Pyjo.HTTP2.HPACK.new(max_table_size=256)
    encoder = Pyjo.HTTP2.HPACK.new(max_table_size=256)
    block = (
        '488264025885aec3771a4b6196d07abe941054d444a8200595040b8166e082a62d1bff6e919d29ad171863c78f0b97c8e9ae82ae43d3'
    )
    headers = [
        (':status', '302'),
        ('cache-control', 'private'),
        ('date', 'Mon, 21 Oct 2013 20:13:21 GMT'),
        ('location', 'https://www.example.com'),
    ]
    example(decoder, block, headers, 222, 'C.6.1')
    is_ok(encoder.encode(headers), bytes.fromhex(block), 'C.6.1: encoded')
    block = '4883640effc1c0bf'
    headers = [
        (':status', '307'),
        ('cache-control', 'private'),
        ('date', 'Mon, 21 Oct 2013 20:13:21 GMT'),
        ('location', 'https://www.example.com'),
    ]
    example(decoder, block, headers, 222, 'C.6.2')
    is_ok(encoder.encode(headers), bytes.fromhex(block), 'C.6.2: encoded')
    block = (
        '88c16196d07abe941054d444a8200595040b8166e084a62d1bffc05a839bd9ab'
        '77ad94e7821dd7f2e6c7b335dfdfcd5b3960d5af27087f3672c1ab270fb5291f'
        '9587316065c003ed4ee5b1063d5007'
    )
    headers = [
        (':status', '200'),
        ('cache-control', 'private'),
        ('date', 'Mon, 21 Oct 2013 20:13:22 GMT'),
        ('location', 'https://www.example.com'),
        ('content-encoding', 'gzip'),
        ('set-cookie', 'foo=ASDJKHQKBZXOQWEOPIUAXQWEOIU; max-age=3600; version=1'),
    ]
    example(decoder, block, headers, 215, 'C.6.3')
    is_ok(encoder.encode(headers), bytes.fromhex(block), 'C.6.3: encoded')

with subtest('Huffman code of every octet'):
    hpack = Pyjo.HTTP2.HPACK.new()
    value = bytes(range(256)).decode('latin-1')
    is_deeply_ok(Pyjo.HTTP2.HPACK.new().decode(hpack.encode([('x-octets', value)])), [('x-octets', value)], 'roundtrip')

with subtest('Huffman code of a long value'):
    # 2000 octets of digits and letters, whose codes of 5 to 7 bits make 1500 octets, coded 32 bits at a time
    value = ('A1b2C3d4E5f6' * 167)[:2000]
    block = Pyjo.HTTP2.HPACK.new(huffman=True).encode([('set-cookie', value)])
    is_ok(block[:4], bytes.fromhex('77ffdd0a'), 'name of the static table, Huffman literal of 1500 octets')
    is_ok(len(block), 4 + 1500, 'length')
    is_deeply_ok(Pyjo.HTTP2.HPACK.new().decode(block), [('set-cookie', value)], 'roundtrip')

with subtest('Dynamic table'):
    hpack = Pyjo.HTTP2.HPACK.new(max_table_size=100)
    hpack.encode([('x-first', 'a' * 30), ('x-second', 'b' * 30)])
    is_deeply_ok(hpack.table, [('x-second', 'b' * 30)], 'oldest entry evicted')
    is_ok(hpack.table_size, 70, 'size')
    hpack.encode([('x-large', 'c' * 100)])
    is_deeply_ok(hpack.table, [], 'entry larger than the table empties it')
    hpack = Pyjo.HTTP2.HPACK.new()
    hpack.encode([('x-first', 'a'), ('x-second', 'b')])
    hpack.max_table_size = 41
    is_deeply_ok(hpack.table, [('x-second', 'b')], 'smaller table evicts at once')
    hpack.max_table_size = 4096
    is_ok(hpack.encode([])[:2], bytes.fromhex('3f0a'), 'smallest size first')
    is_ok(hpack.encode([]), b'', 'no more size updates')

with subtest('Never indexed'):
    hpack = Pyjo.HTTP2.HPACK.new(huffman=False)
    block = hpack.encode([('authorization', 'Bearer secret'), ('x-custom', 'value')])
    is_ok(block[:2], bytes.fromhex('1f08'), 'never indexed, with the name of the static table')
    is_deeply_ok(hpack.table, [('x-custom', 'value')], 'not in the dynamic table')
    decoder = Pyjo.HTTP2.HPACK.new()
    headers = decoder.decode(block)
    is_deeply_ok(headers, [('authorization', 'Bearer secret'), ('x-custom', 'value')], 'decoded')
    is_deeply_ok(decoder.table, [('x-custom', 'value')], 'not in the dynamic table of the decoder')

with subtest('Maximum header list size'):
    encoder = Pyjo.HTTP2.HPACK.new()
    decoder = Pyjo.HTTP2.HPACK.new(max_header_list_size=60)
    block = encoder.encode([('x-first', 'a' * 10), ('x-second', 'b' * 10)])
    e = eval_(lambda: decoder.decode(block))
    isa_ok(e, Pyjo.HTTP2.HPACK.Error, 'error')
    like_ok(e.message, r'^Header list of 99 octets larger than 60', 'right message')
    ok(not e.compression, 'not a compression error')
    is_ok(decoder.table_size, 99, 'dynamic table kept')
    headers = decoder.decode(encoder.encode([('x-first', 'a' * 10)]))
    is_deeply_ok(headers, [('x-first', 'a' * 10)], 'next block of the same table')

with subtest('Characters of a field'):
    for name, value in ((':path', '/'), ('x-foo_1', ''), ('Upper', 'any \t"\xf6\x7f'), ("!#$%&'*+-.^_`|~", ',')):
        ok(Pyjo.HTTP2.HPACK.is_valid(name, value), f'{name!r} of {value!r} is valid')
    for name in '', ':', 'a:', 'a:b', 'a b', ' a', 'a\t', 'a\x0d\x0ab', 'a\x00', '\x7f', '\xf6':
        ok(not Pyjo.HTTP2.HPACK.is_valid(name, 'value'), f'name {name!r} is not valid')
    for value in 'a\x0d\x0ab', '\x0a', 'a\x0d', '\x00':
        ok(not Pyjo.HTTP2.HPACK.is_valid('name', value), f'value {value!r} is not valid')

with subtest('Errors'):
    for block, message in (
        ('80', 'Invalid index 0'),
        ('be', 'Invalid index 62'),
        ('7f', 'Truncated integer'),
        ('7fffffffffff7f', 'Integer too large'),
        ('40056162', 'Truncated string'),
        ('40810000', 'Invalid Huffman padding'),
        ('4084ffffffff00', 'Invalid Huffman code'),
        ('8220', 'Dynamic table size update after a header field'),
        ('3fe21f', 'Dynamic table size update 4097 larger than 4096'),
    ):
        e = eval_(lambda block=block: Pyjo.HTTP2.HPACK.new().decode(bytes.fromhex(block)))
        isa_ok(e, Pyjo.HTTP2.HPACK.Error, f'{block}: error')
        is_ok(e and e.message, message, f'{block}: right message')
        ok(e and e.compression, f'{block}: compression error')

done_testing()
