import Pyjo.Asset.File
import Pyjo.Content.MultiPart
import Pyjo.Content.Single
import Pyjo.Message.Response

from Pyjo.Exception import raise_
from Pyjo.File import tempdir
from Pyjo.JSON import encode_json
from Pyjo.Test import *
from Pyjo.Util import encode, gzip

import os
import re


# Renamed from Mojolicious: to_string of a message is to_bytes

with subtest('Defaults'):
    res = Pyjo.Message.Response.new()
    is_ok(res.max_message_size, 2147483648, 'right default')

with subtest('Common status codes'):
    res = Pyjo.Message.Response.new()
    is_ok(res.set(code=100).default_message(), 'Continue', 'right message')
    is_ok(res.set(code=101).default_message(), 'Switching Protocols', 'right message')
    is_ok(res.set(code=102).default_message(), 'Processing', 'right message')
    is_ok(res.set(code=103).default_message(), 'Early Hints', 'right message')
    is_ok(res.set(code=200).default_message(), 'OK', 'right message')
    is_ok(res.set(code=201).default_message(), 'Created', 'right message')
    is_ok(res.set(code=202).default_message(), 'Accepted', 'right message')
    is_ok(res.set(code=203).default_message(), 'Non-Authoritative Information', 'right message')
    is_ok(res.set(code=204).default_message(), 'No Content', 'right message')
    is_ok(res.set(code=205).default_message(), 'Reset Content', 'right message')
    is_ok(res.set(code=206).default_message(), 'Partial Content', 'right message')
    is_ok(res.set(code=207).default_message(), 'Multi-Status', 'right message')
    is_ok(res.set(code=208).default_message(), 'Already Reported', 'right message')
    is_ok(res.set(code=226).default_message(), 'IM Used', 'right message')
    is_ok(res.set(code=300).default_message(), 'Multiple Choices', 'right message')
    is_ok(res.set(code=301).default_message(), 'Moved Permanently', 'right message')
    is_ok(res.set(code=302).default_message(), 'Found', 'right message')
    is_ok(res.set(code=303).default_message(), 'See Other', 'right message')
    is_ok(res.set(code=304).default_message(), 'Not Modified', 'right message')
    is_ok(res.set(code=305).default_message(), 'Use Proxy', 'right message')
    is_ok(res.set(code=307).default_message(), 'Temporary Redirect', 'right message')
    is_ok(res.set(code=308).default_message(), 'Permanent Redirect', 'right message')
    is_ok(res.set(code=400).default_message(), 'Bad Request', 'right message')
    is_ok(res.set(code=401).default_message(), 'Unauthorized', 'right message')
    is_ok(res.set(code=402).default_message(), 'Payment Required', 'right message')
    is_ok(res.set(code=403).default_message(), 'Forbidden', 'right message')
    is_ok(res.set(code=404).default_message(), 'Not Found', 'right message')
    is_ok(res.set(code=405).default_message(), 'Method Not Allowed', 'right message')
    is_ok(res.set(code=406).default_message(), 'Not Acceptable', 'right message')
    is_ok(res.set(code=407).default_message(), 'Proxy Authentication Required', 'right message')
    is_ok(res.set(code=408).default_message(), 'Request Timeout', 'right message')
    is_ok(res.set(code=409).default_message(), 'Conflict', 'right message')
    is_ok(res.set(code=410).default_message(), 'Gone', 'right message')
    is_ok(res.set(code=411).default_message(), 'Length Required', 'right message')
    is_ok(res.set(code=412).default_message(), 'Precondition Failed', 'right message')
    is_ok(res.set(code=413).default_message(), 'Request Entity Too Large', 'right message')
    is_ok(res.set(code=414).default_message(), 'Request-URI Too Long', 'right message')
    is_ok(res.set(code=415).default_message(), 'Unsupported Media Type', 'right message')
    is_ok(res.set(code=416).default_message(), 'Request Range Not Satisfiable', 'right message')
    is_ok(res.set(code=417).default_message(), 'Expectation Failed', 'right message')
    is_ok(res.set(code=418).default_message(), "I'm a teapot", 'right message')
    is_ok(res.set(code=421).default_message(), 'Misdirected Request', 'right message')
    is_ok(res.set(code=422).default_message(), 'Unprocessable Entity', 'right message')
    is_ok(res.set(code=423).default_message(), 'Locked', 'right message')
    is_ok(res.set(code=424).default_message(), 'Failed Dependency', 'right message')
    is_ok(res.set(code=425).default_message(), 'Too Early', 'right message')
    is_ok(res.set(code=426).default_message(), 'Upgrade Required', 'right message')
    is_ok(res.set(code=428).default_message(), 'Precondition Required', 'right message')
    is_ok(res.set(code=429).default_message(), 'Too Many Requests', 'right message')
    is_ok(res.set(code=431).default_message(), 'Request Header Fields Too Large', 'right message')
    is_ok(res.set(code=451).default_message(), 'Unavailable For Legal Reasons', 'right message')
    is_ok(res.set(code=500).default_message(), 'Internal Server Error', 'right message')
    is_ok(res.set(code=501).default_message(), 'Not Implemented', 'right message')
    is_ok(res.set(code=502).default_message(), 'Bad Gateway', 'right message')
    is_ok(res.set(code=503).default_message(), 'Service Unavailable', 'right message')
    is_ok(res.set(code=504).default_message(), 'Gateway Timeout', 'right message')
    is_ok(res.set(code=505).default_message(), 'HTTP Version Not Supported', 'right message')
    is_ok(res.set(code=506).default_message(), 'Variant Also Negotiates', 'right message')
    is_ok(res.set(code=507).default_message(), 'Insufficient Storage', 'right message')
    is_ok(res.set(code=508).default_message(), 'Loop Detected', 'right message')
    is_ok(res.set(code=509).default_message(), 'Bandwidth Limit Exceeded', 'right message')
    is_ok(res.set(code=510).default_message(), 'Not Extended', 'right message')
    is_ok(res.set(code=511).default_message(), 'Network Authentication Required', 'right message')
    is_ok(res.default_message(100), 'Continue', 'right message')

with subtest('Status code ranges'):
    res = Pyjo.Message.Response.new()
    ok(res.set(code=101).is_info, 'is in range')
    ok(res.set(code=199).is_info, 'is in range')
    ok(res.set(code=200).is_success, 'is in range')
    ok(res.set(code=202).is_success, 'is in range')
    ok(res.set(code=299).is_success, 'is in range')
    ok(res.set(code=301).is_redirect, 'is in range')
    ok(res.set(code=399).is_redirect, 'is in range')
    ok(res.set(code=401).is_client_error, 'is in range')
    ok(res.set(code=499).is_client_error, 'is in range')
    ok(res.set(code=400).is_error, 'is in range')
    ok(res.set(code=599).is_error, 'is in range')
    ok(res.set(code=501).is_server_error, 'is in range')
    ok(res.set(code=599).is_server_error, 'is in range')
    ok(not res.set(code=200).is_info, 'not in range')
    ok(not res.set(code=199).is_success, 'not in range')
    ok(not res.set(code=300).is_success, 'not in range')
    ok(not res.set(code=200).is_redirect, 'not in range')
    ok(not res.set(code=200).is_error, 'not in range')
    ok(not res.set(code=200).is_client_error, 'not in range')
    ok(not res.set(code=200).is_server_error, 'not in range')
    ok(not res.set(code=None).is_success, 'no range')

with subtest('Status code and message'):
    res = Pyjo.Message.Response.new()
    is_ok(res.code, None, 'no status')
    is_ok(res.default_message(), 'Not Found', 'right default message')
    is_ok(res.message, None, 'no message')
    res.message = 'Test'
    is_ok(res.message, 'Test', 'right message')
    res.code = 500
    is_ok(res.code, 500, 'right status')
    is_ok(res.message, 'Test', 'right message')
    is_ok(res.default_message(), 'Internal Server Error', 'right default message')
    res = Pyjo.Message.Response.new()
    is_ok(res.set(code=400).default_message(), 'Bad Request', 'right default message')
    res = Pyjo.Message.Response.new()
    is_ok(res.set(code=1).default_message(), '', 'empty default message')

with subtest('Parse HTTP 1.1 response start-line, no headers and body'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a\x0d\x0a')
    ok(not res.is_finished, 'response is not finished')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.1', 'right version')

with subtest('Parse HTTP 1.1 response start-line, no headers and body (small chunks)'):
    res = Pyjo.Message.Response.new()
    res.parse(b'H')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'T')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'T')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'P')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'/')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'1')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'.')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'1')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b' ')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'2')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'0')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'0')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b' ')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'O')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'K')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'\x0d')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'\x0a')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'\x0d')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'\x0a')
    ok(not res.is_finished, 'response is not finished')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.1', 'right version')

with subtest('Parse HTTP 1.1 response start-line, no headers and body (no message)'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200\x0d\x0a\x0d\x0a')
    ok(not res.is_finished, 'response is not finished')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, None, 'no message')
    is_ok(res.version, '1.1', 'right version')

with subtest('Parse HTTP 1.0 response start-line and headers but no body'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.0 404 Damn it\x0d\x0a')
    res.parse(b'Content-Type: text/plain\x0d\x0a')
    res.parse(b'Content-Length: 0\x0d\x0a\x0d\x0a')
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 404, 'right status')
    is_ok(res.message, 'Damn it', 'right message')
    is_ok(res.version, '1.0', 'right version')
    is_ok(res.headers.content_type, 'text/plain', 'right "Content-Type" value')
    is_ok(res.headers.content_length, '0', 'right "Content-Length" value')

with subtest('Parse full HTTP 1.0 response'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.0 500 Internal Server Error\x0d\x0a')
    res.parse(b'Content-Type: text/plain\x0d\x0a')
    res.parse(b'Content-Length: 27\x0d\x0a\x0d\x0a')
    res.parse(b'Hello World!\n1234\nlalalala\n')
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 500, 'right status')
    is_ok(res.message, 'Internal Server Error', 'right message')
    is_ok(res.version, '1.0', 'right version')
    is_ok(res.headers.content_type, 'text/plain', 'right "Content-Type" value')
    is_ok(res.headers.content_length, '27', 'right "Content-Length" value')
    is_ok(res.body, b'Hello World!\n1234\nlalalala\n', 'right content')

with subtest('Parse full HTTP 1.0 response (keep-alive)'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.0 500 Internal Server Error\x0d\x0a')
    res.parse(b'Connection: keep-alive\x0d\x0a\x0d\x0a')
    res.parse(b'HTTP/1.0 200 OK\x0d\x0a\x0d\x0a')
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 500, 'right status')
    is_ok(res.message, 'Internal Server Error', 'right message')
    is_ok(res.version, '1.0', 'right version')
    is_ok(res.body, b'', 'no content')
    is_ok(res.content.leftovers(), b'HTTP/1.0 200 OK\x0d\x0a\x0d\x0a', 'next response in leftovers')

with subtest('Parse full HTTP 1.0 response (no limit)'):
    os.environ['PYJO_MAX_MESSAGE_SIZE'] = '0'
    try:
        res = Pyjo.Message.Response.new()
        is_ok(res.max_message_size, 0, 'right size')
        res.parse(b'HTTP/1.0 500 Internal Server Error\x0d\x0a')
        res.parse(b'Content-Type: text/plain\x0d\x0a')
        res.parse(b'Content-Length: 27\x0d\x0a\x0d\x0a')
        res.parse(b'Hello World!\n1234\nlalalala\n')
        ok(res.is_finished, 'response is finished')
        ok(not res.error, 'no error')
        is_ok(res.code, 500, 'right status')
        is_ok(res.message, 'Internal Server Error', 'right message')
        is_ok(res.version, '1.0', 'right version')
        is_ok(res.headers.content_type, 'text/plain', 'right "Content-Type" value')
        is_ok(res.headers.content_length, '27', 'right "Content-Length" value')
        is_ok(res.body, b'Hello World!\n1234\nlalalala\n', 'right content')
    finally:
        del os.environ['PYJO_MAX_MESSAGE_SIZE']

with subtest('Parse broken start-line'):
    res = Pyjo.Message.Response.new()
    res.parse(b'12345\x0d\x0a')
    ok(res.is_finished, 'response is finished')
    is_ok(res.error['message'], 'Bad response start-line', 'right error')

with subtest('Parse full HTTP 1.0 response (missing Content-Length)'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.0 500 Internal Server Error\x0d\x0a')
    res.parse(b'Content-Type: text/plain\x0d\x0a')
    res.parse(b'Connection: close\x0d\x0a\x0d\x0a')
    res.parse(b'Hello World!\n1234\nlalalala\n')
    ok(not res.is_finished, 'response is not finished')
    is_ok(res.code, 500, 'right status')
    is_ok(res.message, 'Internal Server Error', 'right message')
    is_ok(res.version, '1.0', 'right version')
    is_ok(res.headers.content_type, 'text/plain', 'right "Content-Type" value')
    is_ok(res.headers.content_length, None, 'no "Content-Length" value')
    is_ok(res.body, b'Hello World!\n1234\nlalalala\n', 'right content')

with subtest('Parse full HTTP 1.0 response (missing Content-Length and Connection)'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.0 500 Internal Server Error\x0d\x0a')
    res.parse(b'Content-Type: text/plain\x0d\x0a\x0d\x0a')
    res.parse(b'Hello World!\n1')
    res.parse(b'234\nlala')
    res.parse(b'lala\n')
    ok(not res.is_finished, 'response is not finished')
    is_ok(res.code, 500, 'right status')
    is_ok(res.message, 'Internal Server Error', 'right message')
    is_ok(res.version, '1.0', 'right version')
    is_ok(res.headers.content_type, 'text/plain', 'right "Content-Type" value')
    is_ok(res.headers.content_length, None, 'no "Content-Length" value')
    is_ok(res.body, b'Hello World!\n1234\nlalalala\n', 'right content')

with subtest('Parse full HTTP 1.1 response (missing Content-Length)'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 500 Internal Server Error\x0d\x0a')
    res.parse(b'Content-Type: text/plain\x0d\x0a')
    res.parse(b'Connection: close\x0d\x0a\x0d\x0a')
    res.parse(b'Hello World!\n1234\nlalalala\n')
    ok(not res.is_finished, 'response is not finished')
    ok(not res.is_empty, 'response is not empty')
    ok(not res.content.skip_body, 'body has not been skipped')
    ok(res.content.relaxed, 'relaxed response')
    is_ok(res.code, 500, 'right status')
    is_ok(res.message, 'Internal Server Error', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.content_type, 'text/plain', 'right "Content-Type" value')
    is_ok(res.headers.content_length, None, 'no "Content-Length" value')
    is_ok(res.body, b'Hello World!\n1234\nlalalala\n', 'right content')

with subtest('Parse full HTTP 1.1 response (broken Content-Length)'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(b'Content-Length: 123test\x0d\x0a\x0d\x0a')
    res.parse(b'Hello World!')
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.content_length, '123test', 'right "Content-Length" value')
    is_ok(res.body, b'', 'no content')
    is_ok(res.content.leftovers(), b'Hello World!', 'content in leftovers')

with subtest('Parse full HTTP 1.1 response (bare carriage return)'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(b'X-Foo: a\x0db\x0d\x0aContent-Length: 12\x0d\x0a\x0d\x0a')
    res.parse(b'Hello World!')
    ok(res.is_finished, 'response is finished')
    ok(not res.error, 'no error')
    is_ok(res.code, 200, 'right status')
    is_ok(res.headers.header('X-Foo'), 'a b', 'right "X-Foo" value')
    is_ok(res.body, b'Hello World!', 'right content')

with subtest('Parse full HTTP 1.1 response (100 Continue)'):
    res = Pyjo.Message.Response.new()
    res.content.on('body', lambda content: content.headers.header('X-Body', 'one'))
    res.on('progress', lambda res, *args: res.headers.header('X-Progress', 'two'))
    res.on('finish', lambda res: res.headers.header('X-Finish', 'three'))
    res.parse(b'HTTP/1.1 100 Continue\x0d\x0a\x0d\x0a')
    ok(res.is_finished, 'response is finished')
    ok(res.is_empty, 'response is empty')
    ok(res.content.skip_body, 'body has been skipped')
    is_ok(res.code, 100, 'right status')
    is_ok(res.message, 'Continue', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.content_length, None, 'no "Content-Length" value')
    is_ok(res.headers.header('X-Body'), 'one', 'right "X-Body" value')
    is_ok(res.headers.header('X-Progress'), 'two', 'right "X-Progress" value')
    is_ok(res.headers.header('X-Finish'), 'three', 'right "X-Finish" value')
    is_ok(res.body, b'', 'no content')

with subtest('Parse full HTTP 1.1 response (304 Not Modified)'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 304 Not Modified\x0d\x0a')
    res.parse(b'Content-Type: text/html\x0d\x0a')
    res.parse(b'Content-Length: 9000\x0d\x0a')
    res.parse(b'Connection: keep-alive\x0d\x0a\x0d\x0a')
    ok(res.is_finished, 'response is finished')
    ok(res.is_empty, 'response is empty')
    ok(res.content.skip_body, 'body has been skipped')
    is_ok(res.code, 304, 'right status')
    is_ok(res.message, 'Not Modified', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.content_type, 'text/html', 'right "Content-Type" value')
    is_ok(res.headers.content_length, '9000', 'right "Content-Length" value')
    is_ok(res.headers.connection, 'keep-alive', 'right "Connection" value')
    is_ok(res.body, b'', 'no content')

with subtest('Parse full HTTP 1.1 response (204 No Content)'):
    res = Pyjo.Message.Response.new()
    res.content.on('body', lambda content: content.headers.header('X-Body', 'one'))
    res.on('finish', lambda res: res.headers.header('X-Finish', 'two'))
    res.parse(b'HTTP/1.1 204 No Content\x0d\x0a')
    res.parse(b'Content-Type: text/html\x0d\x0a')
    res.parse(b'Content-Length: 9001\x0d\x0a')
    res.parse(b'Connection: keep-alive\x0d\x0a\x0d\x0a')
    ok(res.is_finished, 'response is finished')
    ok(res.is_empty, 'response is empty')
    ok(res.content.skip_body, 'body has been skipped')
    is_ok(res.code, 204, 'right status')
    is_ok(res.message, 'No Content', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.content_type, 'text/html', 'right "Content-Type" value')
    is_ok(res.headers.content_length, '9001', 'right "Content-Length" value')
    is_ok(res.headers.connection, 'keep-alive', 'right "Connection" value')
    is_ok(res.headers.header('X-Body'), 'one', 'right "X-Body" value')
    is_ok(res.headers.header('X-Finish'), 'two', 'right "X-Finish" value')
    is_ok(res.body, b'', 'no content')

with subtest('Parse HTTP 1.1 response (413 error in one big chunk)'):
    res = Pyjo.Message.Response.new()
    res.parse(
        b'HTTP/1.1 413 Request Entity Too Large\x0d\x0a'
        + b'Connection: Close\x0d\x0a'
        + b'Date: Tue, 09 Feb 2010 16:34:51 GMT\x0d\x0a'
        + b'Server: Mojolicious (Perl)\x0d\x0a\x0d\x0a'
    )
    ok(not res.is_finished, 'response is not finished')
    is_ok(res.code, 413, 'right status')
    is_ok(res.message, 'Request Entity Too Large', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.content_length, None, 'right "Content-Length" value')

with subtest('Parse HTTP 1.1 chunked response (exceeding limit)'):
    os.environ['PYJO_MAX_BUFFER_SIZE'] = '12'
    try:
        res = Pyjo.Message.Response.new()
        is_ok(res.content.max_buffer_size, 12, 'right size')
        res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
        res.parse(b'Content-Type: text/plain\x0d\x0a')
        res.parse(b'Transfer-Encoding: chunked\x0d\x0a\x0d\x0a')
        ok(not res.is_limit_exceeded, 'limit is not exceeded')
        res.parse(b'a' * 1000)
        ok(res.is_finished, 'response is finished')
        ok(res.content.is_finished, 'content is finished')
        is_ok(res.error['message'], 'Maximum buffer size exceeded', 'right error')
        ok(res.is_limit_exceeded, 'limit is not exceeded')
        is_ok(res.code, 200, 'right status')
        is_ok(res.message, 'OK', 'right message')
        is_ok(res.version, '1.1', 'right version')
        is_ok(res.headers.content_type, 'text/plain', 'right "Content-Type" value')
    finally:
        del os.environ['PYJO_MAX_BUFFER_SIZE']

with subtest('Parse HTTP 1.1 multipart response (exceeding limit)'):
    os.environ['PYJO_MAX_BUFFER_SIZE'] = '12'
    try:
        res = Pyjo.Message.Response.new()
        is_ok(res.content.max_buffer_size, 12, 'right size')
        res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
        res.parse(b'Content-Length: 420\x0d\x0a')
        res.parse(b'Content-Type: multipart/form-data; bo')
        res.parse(b'undary=----------0xKhTmLbOuNdArY\x0d\x0a\x0d\x0a')
        ok(not res.content.is_limit_exceeded, 'limit is not exceeded')
        res.parse(b'a' * 200)
        ok(res.content.is_limit_exceeded, 'limit is exceeded')
        ok(res.is_finished, 'response is finished')
        ok(res.content.is_finished, 'content is finished')
        is_ok(res.error['message'], 'Maximum buffer size exceeded', 'right error')
        is_ok(res.code, 200, 'right status')
        is_ok(res.message, 'OK', 'right message')
        is_ok(res.version, '1.1', 'right version')
        is_ok(
            res.headers.content_type,
            'multipart/form-data; boundary=----------0xKhTmLbOuNdArY',
            'right "Content-Type" value',
        )
    finally:
        del os.environ['PYJO_MAX_BUFFER_SIZE']

with subtest('Parse HTTP 1.1 gzip compressed response (garbage bytes exceeding limit)'):
    os.environ['PYJO_MAX_BUFFER_SIZE'] = '12'
    try:
        res = Pyjo.Message.Response.new()
        is_ok(res.content.max_buffer_size, 12, 'right size')
        res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
        res.parse(b'Content-Length: 1000\x0d\x0a')
        res.parse(b'Content-Encoding: gzip\x0d\x0a\x0d\x0a')
        res.parse(b'a' * 5)
        ok(not res.content.is_limit_exceeded, 'limit is not exceeded')
        res.parse(b'a' * 995)
        ok(res.content.is_limit_exceeded, 'limit is exceeded')
        ok(res.is_finished, 'response is finished')
        ok(res.content.is_finished, 'content is finished')
        is_ok(res.error['message'], 'Maximum buffer size exceeded', 'right error')
        is_ok(res.code, 200, 'right status')
        is_ok(res.message, 'OK', 'right message')
        is_ok(res.version, '1.1', 'right version')
        is_ok(res.body, b'', 'no content')
    finally:
        del os.environ['PYJO_MAX_BUFFER_SIZE']

with subtest('Parse HTTP 1.1 gzip compressed response (decompressed content exceeding limit)'):
    compressed = gzip(b'a' * 100000)
    res = Pyjo.Message.Response.new()
    res.max_message_size = 50000
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(f'Content-Length: {len(compressed)}\x0d\x0a'.encode())
    res.parse(b'Content-Encoding: gzip\x0d\x0a\x0d\x0a')
    ok(not res.is_limit_exceeded, 'limit is not exceeded')
    res.parse(compressed)
    ok(res.is_limit_exceeded, 'limit is exceeded')
    ok(res.is_finished, 'response is finished')
    is_ok(res.error['message'], 'Maximum message size exceeded', 'right error')

with subtest('Parse HTTP 1.1 gzip compressed response (decompression stops at limit)'):
    compressed = gzip(b'a' * 10000000)
    head = b'HTTP/1.1 200 OK\x0d\x0aContent-Encoding: gzip\x0d\x0aContent-Length: %d\x0d\x0a' % len(compressed)

    with subtest('Message size'):
        res = Pyjo.Message.Response.new(max_message_size=500000)
        res.parse(head + b'\x0d\x0a' + compressed)
        ok(res.is_limit_exceeded, 'limit is exceeded')
        is_ok(res.error['message'], 'Maximum message size exceeded', 'right error')
        ok(len(res.body) < 1000000, 'only partially decompressed')

    with subtest('Buffer size'):
        res = Pyjo.Message.Response.new()
        res.content.on('sse', lambda content, event: None)
        res.parse(head + b'Content-Type: text/event-stream\x0d\x0a\x0d\x0a' + compressed)
        ok(res.is_limit_exceeded, 'limit is exceeded')
        is_ok(res.error['message'], 'Maximum buffer size exceeded', 'right error')

with subtest('Parse HTTP 1.1 chunked response'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 500 Internal Server Error\x0d\x0a')
    res.parse(b'Content-Type: text/plain\x0d\x0a')
    res.parse(b'Transfer-Encoding: chunked\x0d\x0a\x0d\x0a')
    res.parse(b'4\x0d\x0a')
    res.parse(b'abcd\x0d\x0a')
    res.parse(b'9\x0d\x0a')
    res.parse(b'abcdefghi\x0d\x0a')
    res.parse(b'0\x0d\x0a\x0d\x0a')
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 500, 'right status')
    is_ok(res.message, 'Internal Server Error', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.content_type, 'text/plain', 'right "Content-Type" value')
    is_ok(res.headers.content_length, '13', 'right "Content-Length" value')
    is_ok(res.headers.transfer_encoding, None, 'no "Transfer-Encoding" value')
    is_ok(res.body_size, 13, 'right size')

with subtest('Parse HTTP 1.1 multipart response'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(b'Content-Length: 420\x0d\x0a')
    res.parse(b'Content-Type: multipart/form-data; bo')
    res.parse(b'undary=----------0xKhTmLbOuNdArY\x0d\x0a\x0d\x0a')
    res.parse(b'\x0d\x0a------------0xKhTmLbOuNdArY\x0d\x0a')
    res.parse(b'Content-Disposition: form-data; name="text1"\x0d\x0a')
    res.parse(b'\x0d\x0ahallo welt test123\n')
    res.parse(b'\x0d\x0a------------0xKhTmLbOuNdArY\x0d\x0a')
    res.parse(b'Content-Disposition: form-data; name="text2"\x0d\x0a')
    res.parse(b'\x0d\x0a\x0d\x0a------------0xKhTmLbOuNdArY\x0d\x0a')
    res.parse(b'Content-Disposition: form-data; name="upload"; file')
    res.parse(b'name="hello.pl"\x0d\x0a\x0d\x0a')
    res.parse(b'Content-Type: application/octet-stream\x0d\x0a\x0d\x0a')
    res.parse(b'#!/usr/bin/perl\n\n')
    res.parse(b'use strict;\n')
    res.parse(b'use warnings;\n\n')
    res.parse(b'print "Hello World :)\\n"\n')
    res.parse(b'\x0d\x0a------------0xKhTmLbOuNdArY--')
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(
        res.headers.content_type,
        'multipart/form-data; boundary=----------0xKhTmLbOuNdArY',
        'right "Content-Type" value',
    )
    ok(not res.content.parts[0].is_multipart, 'no multipart content')
    ok(not res.content.parts[1].is_multipart, 'no multipart content')
    ok(not res.content.parts[2].is_multipart, 'no multipart content')
    is_ok(res.content.parts[0].asset.slurp(), b'hallo welt test123\n', 'right content')

    dir = tempdir()
    file = dir.child('multipart.html')
    throws_ok(lambda: res.save_to(file), re.compile(r'^Multipart content cannot be saved to files'), 'right error')

with subtest('Parse HTTP 1.1 chunked response with leftovers (in multiple small chunks)'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(b'Transfer-Encoding: chunked\x0d\x0a\x0d\x0a')
    res.parse(b'4\x0d\x0a')
    ok(not res.content.relaxed, 'content is not relaxed')
    res.parse(b'abcd\x0d\x0a')
    res.parse(b'0\x0d\x0a')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'\x0d\x0a')
    ok(res.is_finished, 'response is finished')
    res.parse(b'HTTP/1.1 204 No Content\x0d\x0a\x0d\x0a')
    is_ok(res.code, 200, 'right status')
    is_ok(res.headers.content_length, '4', 'right "Content-Length" value')
    is_ok(res.body, b'abcd', 'right content')
    is_ok(res.content.leftovers(), b'HTTP/1.1 204 No Content\x0d\x0a\x0d\x0a', 'right leftovers')

with subtest('Parse HTTP 1.1 chunked multipart response with leftovers (at once)'):
    res = Pyjo.Message.Response.new()
    multipart = (
        b'HTTP/1.1 200 OK\x0d\x0a'
        b'Transfer-Encoding: chunked\x0d\x0a'
        b'Content-Type: multipart/form-data; bo'
        b'undary=----------0xKhTmLbOuNdArY\x0d\x0a\x0d\x0a'
        b'19f\x0d\x0a------------0xKhTmLbOuNdArY\x0d\x0a'
        b'Content-Disposition: form-data; name="text1"\x0d\x0a'
        b'\x0d\x0ahallo welt test123\n'
        b'\x0d\x0a------------0xKhTmLbOuNdArY\x0d\x0a'
        b'Content-Disposition: form-data; name="text2"\x0d\x0a'
        b'\x0d\x0a\x0d\x0a------------0xKhTmLbOuNdArY\x0d\x0a'
        b'Content-Disposition: form-data; name="upload"; file'
        b'name="hello.pl"\x0d\x0a'
        b'Content-Type: application/octet-stream\x0d\x0a\x0d\x0a'
        b'#!/usr/bin/perl\n\n'
        b'use strict;\n'
        b'use warnings;\n\n'
        b'print "Hello World :)\\n"\n'
        b'\x0d\x0a------------0xKhTmLbOuNdA'
        b'r\x0d\x0a3\x0d\x0aY--\x0d\x0a'
        b'0\x0d\x0a\x0d\x0a'
        b'HTTP/1.0 200 OK\x0d\x0a\x0d\x0a'
    )
    res.parse(multipart)
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(
        res.headers.content_type,
        'multipart/form-data; boundary=----------0xKhTmLbOuNdArY',
        'right "Content-Type" value',
    )
    is_ok(res.headers.content_length, '418', 'right "Content-Length" value')
    is_ok(res.headers.transfer_encoding, None, 'no "Transfer-Encoding" value')
    is_ok(res.body_size, 418, 'right size')
    ok(not res.content.parts[0].is_multipart, 'no multipart content')
    ok(not res.content.parts[1].is_multipart, 'no multipart content')
    ok(not res.content.parts[2].is_multipart, 'no multipart content')
    is_ok(res.content.parts[0].asset.slurp(), b'hallo welt test123\n', 'right content')
    is_ok(res.upload('upload').filename, 'hello.pl', 'right filename')
    ok(not res.upload('upload').asset.is_file, 'stored in memory')
    is_ok(res.upload('upload').asset.size, 69, 'right size')
    is_ok(res.content.parts[2].headers.content_type, 'application/octet-stream', 'right "Content-Type" value')
    is_ok(res.content.leftovers(), b'HTTP/1.0 200 OK\x0d\x0a\x0d\x0a', 'next response in leftovers')

with subtest('Parse HTTP 1.1 chunked multipart response (in multiple small chunks)'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(b'Transfer-Encoding: chunked\x0d\x0a')
    res.parse(b'Content-Type: multipart/parallel; boundary=AAA; charset=utf-8')
    res.parse(b'\x0d\x0a\x0d\x0a')
    res.parse(b'7\x0d\x0a')
    res.parse(b'--AAA\x0d\x0a')
    res.parse(b'\x0d\x0a1a\x0d\x0a')
    res.parse(b'Content-Type: image/jpeg\x0d\x0a')
    res.parse(b'\x0d\x0a16\x0d\x0a')
    res.parse(b'Content-ID: 600050\x0d\x0a\x0d\x0a')
    res.parse(b'\x0d')
    res.parse(b'\x0a6')
    res.parse(b'\x0d\x0aabcd\x0d\x0a')
    res.parse(b'\x0d\x0a7\x0d\x0a')
    res.parse(b'--AAA\x0d\x0a')
    res.parse(b'\x0d\x0a1a\x0d\x0a')
    res.parse(b'Content-Type: image/jpeg\x0d\x0a')
    res.parse(b'\x0d\x0a16\x0d\x0a')
    res.parse(b'Content-ID: 600051\x0d\x0a\x0d\x0a')
    res.parse(b'\x0d\x0a6\x0d\x0a')
    res.parse(b'efgh\x0d\x0a')
    res.parse(b'\x0d\x0a7\x0d\x0a')
    res.parse(b'--AAA--')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'\x0d\x0a0\x0d\x0a\x0d\x0a')
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.content_type, 'multipart/parallel; boundary=AAA; charset=utf-8', 'right "Content-Type" value')
    is_ok(res.headers.content_length, '129', 'right "Content-Length" value')
    is_ok(res.headers.transfer_encoding, None, 'no "Transfer-Encoding" value')
    is_ok(res.body_size, 129, 'right size')
    ok(not res.content.parts[0].is_multipart, 'no multipart content')
    ok(not res.content.parts[1].is_multipart, 'no multipart content')
    is_ok(res.content.parts[0].asset.slurp(), b'abcd', 'right content')
    is_ok(res.content.parts[0].headers.content_type, 'image/jpeg', 'right "Content-Type" value')
    is_ok(res.content.parts[0].headers.header('Content-ID'), '600050', 'right "Content-ID" value')
    is_ok(res.content.parts[1].asset.slurp(), b'efgh', 'right content')
    is_ok(res.content.parts[1].headers.content_type, 'image/jpeg', 'right "Content-Type" value')
    is_ok(res.content.parts[1].headers.header('Content-ID'), '600051', 'right "Content-ID" value')

with subtest('Parse HTTP 1.1 multipart response with missing boundary'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(b'Content-Length: 420\x0d\x0a')
    res.parse(b'Content-Type: multipart/form-data; bo\x0d\x0a\x0d\x0a')
    res.parse(b'\x0d\x0a------------0xKhTmLbOuNdArY\x0d\x0a')
    res.parse(b'Content-Disposition: form-data; name="text1"\x0d\x0a')
    res.parse(b'\x0d\x0ahallo welt test123\n')
    res.parse(b'\x0d\x0a------------0xKhTmLbOuNdArY\x0d\x0a')
    res.parse(b'Content-Disposition: form-data; name="text2"\x0d\x0a')
    res.parse(b'\x0d\x0a\x0d\x0a------------0xKhTmLbOuNdArY\x0d\x0a')
    res.parse(b'Content-Disposition: form-data; name="upload"; file')
    res.parse(b'name="hello.pl"\x0d\x0a\x0d\x0a')
    res.parse(b'Content-Type: application/octet-stream\x0d\x0a\x0d\x0a')
    res.parse(b'#!/usr/bin/perl\n\n')
    res.parse(b'use strict;\n')
    res.parse(b'use warnings;\n\n')
    res.parse(b'print "Hello World :)\\n"\n')
    res.parse(b'\x0d\x0a------------0xKhTmLbOuNdArY--')
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.content_type, 'multipart/form-data; bo', 'right "Content-Type" value')
    ok(not res.content.is_multipart, 'no multipart content')
    like_ok(res.content.asset.slurp(), rb'hallo welt', 'right content')

with subtest('Parse HTTP 1.1 gzip compressed response'):
    uncompressed = b'abc' * 1000
    compressed = gzip(uncompressed)
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(b'Content-Type: text/plain\x0d\x0a')
    res.parse(f'Content-Length: {len(compressed)}\x0d\x0a'.encode())
    res.parse(b'Content-Encoding: GZip\x0d\x0a\x0d\x0a')
    ok(res.content.is_compressed, 'content is compressed')
    is_ok(res.content.progress, 0, 'right progress')
    res.parse(compressed[0:1])
    is_ok(res.content.progress, 1, 'right progress')
    res.parse(compressed[1:])
    is_ok(res.content.progress, len(compressed), 'right progress')
    ok(not res.content.is_compressed, 'content is not compressed anymore')
    ok(res.is_finished, 'response is finished')
    ok(not res.error, 'no error')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.content_type, 'text/plain', 'right "Content-Type" value')
    is_ok(res.headers.content_length, str(len(uncompressed)), 'right "Content-Length" value')
    is_ok(res.headers.content_encoding, None, 'no "Content-Encoding" value')
    is_ok(res.body, uncompressed, 'right content')

with subtest('Parse HTTP 1.1 gzip compressed response (compressed content smaller than "Content-Length")'):
    res = Pyjo.Message.Response.new()
    compressed = gzip(b'abc')
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(b'Content-Length: %d\x0d\x0a' % (len(compressed) + 2))
    res.parse(b'Content-Encoding: gzip\x0d\x0a\x0d\x0a')
    res.parse(compressed)
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'a')
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'b')
    ok(res.is_finished, 'response is finished')

with subtest('Parse HTTP 1.1 chunked gzip compressed response'):
    uncompressed = b'abc' * 1000
    compressed = None
    compressed = gzip(uncompressed)
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(b'Content-Type: text/plain\x0d\x0a')
    res.parse(b'Content-Encoding: gzip\x0d\x0a')
    res.parse(b'Transfer-Encoding: chunked\x0d\x0a\x0d\x0a')
    ok(res.content.is_chunked, 'content is chunked')
    ok(res.content.is_compressed, 'content is compressed')
    res.parse(b'1\x0d\x0a')
    res.parse(compressed[0:1])
    res.parse(b'\x0d\x0a')
    res.parse(b'%x' % (len(compressed) - 1))
    res.parse(b'\x0d\x0a')
    res.parse(compressed[1:])
    res.parse(b'\x0d\x0a')
    res.parse(b'0\x0d\x0a\x0d\x0a')
    ok(not res.content.is_chunked, 'content is not chunked anymore')
    ok(not res.content.is_compressed, 'content is not compressed anymore')
    ok(res.is_finished, 'response is finished')
    ok(not res.error, 'no error')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.content_type, 'text/plain', 'right "Content-Type" value')
    is_ok(res.headers.content_length, str(len(uncompressed)), 'right "Content-Length" value')
    is_ok(res.headers.transfer_encoding, None, 'no "Transfer-Encoding" value')
    is_ok(res.headers.content_encoding, None, 'no "Content-Encoding" value')
    is_ok(res.body, uncompressed, 'right content')

with subtest('Parse pipelined HTTP 1.1 chunked gzip compressed responses'):
    uncompressed = b'abc' * 1000
    compressed = gzip(uncompressed)
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(b'Connection: keep-alive\x0d\x0a')
    res.parse(b'Content-Encoding: gzip\x0d\x0a')
    res.parse(b'Transfer-Encoding: chunked\x0d\x0a\x0d\x0a')
    res.parse(b'%x\x0d\x0a%s\x0d\x0a' % (len(compressed), compressed))
    res.parse(b'0\x0d\x0a\x0d\x0aHTTP/1.1 404 Not Found\x0d\x0a\x0d\x0a')
    ok(res.is_finished, 'response is finished')
    ok(not res.error, 'no error')
    is_ok(res.code, 200, 'right status')
    is_ok(res.headers.content_length, str(len(uncompressed)), 'right "Content-Length" value')
    is_ok(res.body, uncompressed, 'right content')
    is_ok(res.content.leftovers(), b'HTTP/1.1 404 Not Found\x0d\x0a\x0d\x0a', 'right leftovers')

with subtest('Parse pipelined HTTP 1.1 chunked responses with "Content-Length" header'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(b'Transfer-Encoding: chunked\x0d\x0a')
    res.parse(b'Content-Length: 30\x0d\x0a\x0d\x0a')
    res.parse(b'5\x0d\x0aHello\x0d\x0a0\x0d\x0a\x0d\x0aHTTP/1.1 404 Not Found\x0d\x0a\x0d\x0a')
    ok(res.is_finished, 'response is finished')
    ok(not res.error, 'no error')
    is_ok(res.code, 200, 'right status')
    is_ok(res.body, b'Hello', 'right content')
    is_ok(res.content.leftovers(), b'HTTP/1.1 404 Not Found\x0d\x0a\x0d\x0a', 'right leftovers')

with subtest('Parse HTTP 1.1 chunked SSE response'):
    res = Pyjo.Message.Response.new()
    events = []
    res.content.on('sse', lambda content, event: events.append(event))
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(b'Content-Type: text/event-stream\x0d\x0a')
    res.parse(b'Transfer-Encoding: chunked\x0d\x0a\x0d\x0a')
    is_deeply_ok(events, [None], 'connection established')
    res.parse(b'd\x0d\x0adata: One\x0a\x0aid\x0d\x0a')
    res.parse(b'f\x0d\x0a: 2\x0adata: Two\x0a\x0a\x0d\x0a')
    res.parse(b'0\x0d\x0a\x0d\x0a')
    ok(res.is_finished, 'response is finished')
    ok(not res.error, 'no error')
    is_deeply_ok(
        events,
        [None, {'id': None, 'type': 'message', 'text': 'One'}, {'id': '2', 'type': 'message', 'text': 'Two'}],
        'right events',
    )
    is_ok(res.body, b'', 'no content')

with subtest('Parse HTTP 1.1 SSE response (one byte at a time)'):
    for newline in (b'\x0a', b'\x0d\x0a'):
        res = Pyjo.Message.Response.new()
        events = []
        res.content.on('sse', lambda content, event, events=events: events.append(event))
        res.parse(b'HTTP/1.1 200 OK\x0d\x0aContent-Type: text/event-stream\x0d\x0a\x0d\x0a')
        for char in newline.join([b'data: One', b'', b'data: Two', b'data: Three', b'', b'']):
            res.parse(bytes([char]))
        is_deeply_ok([event and event['text'] for event in events], [None, 'One', 'Two\nThree'], 'right events')

with subtest('Parse HTTP 1.1 SSE response (different content types)'):

    def parse(type):
        res = Pyjo.Message.Response.new()
        events = []
        res.content.on('sse', lambda content, event: events.append(event))
        res.parse(
            b'HTTP/1.1 200 OK\x0d\x0aContent-Type: %s\x0d\x0aContent-Length: 11\x0d\x0a\x0d\x0adata: One\x0a\x0a' % type
        )
        return [res.content.is_sse, len(events), res.body]

    for type in (
        b'text/event-stream; charset=utf-8',
        b'text/event-stream;charset=UTF-8',
        b'text/event-stream ; foo=bar',
        b'Text/Event-Stream',
    ):
        is_deeply_ok(parse(type), [True, 2, b''], f'{type.decode()} is SSE')
    for type in b'text/event-streams', b'text/event-stream-foo', b'text/plain; foo=text/event-stream':
        is_deeply_ok(parse(type), [False, 0, b'data: One\x0a\x0a'], f'{type.decode()} is not SSE')

with subtest('Parse HTTP 1.1 gzip compressed SSE response'):
    compressed = gzip(b'data: One\x0a\x0adata: Two\x0a\x0a')
    res = Pyjo.Message.Response.new()
    events = []
    res.content.on('sse', lambda content, event: events.append(event))
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(b'Content-Type: text/event-stream\x0d\x0a')
    res.parse(b'Content-Length: %d\x0d\x0a' % len(compressed))
    res.parse(b'Content-Encoding: gzip\x0d\x0a\x0d\x0a')
    res.parse(compressed[:10])
    res.parse(compressed[10:])
    ok(res.is_finished, 'response is finished')
    ok(not res.error, 'no error')
    is_deeply_ok([event and event['text'] for event in events], [None, 'One', 'Two'], 'right events')
    is_ok(res.body, b'', 'no content')

with subtest('Parse HTTP 1.1 gzip compressed SSE response (many events)'):
    compressed = gzip(b'data: One\x0a\x0a' * 50000)
    head = b'HTTP/1.1 200 OK\x0d\x0aContent-Type: text/event-stream\x0d\x0aContent-Encoding: gzip\x0d\x0a\x0d\x0a'

    with subtest('One read'):
        res = Pyjo.Message.Response.new()
        events = []
        res.content.on('sse', lambda content, event: events.append(event))
        res.parse(head + compressed)
        is_ok(res.error, None, 'no error')
        is_ok(len(events), 50001, 'right number of events')

    with subtest('Multiple reads'):
        res = Pyjo.Message.Response.new()
        events = []
        res.content.on('sse', lambda content, event: events.append(event))
        res.parse(head)
        for i in range(0, len(compressed), 500):
            res.parse(compressed[i : i + 500])
        is_ok(res.error, None, 'no error')
        is_ok(len(events), 50001, 'right number of events')

    with subtest('No subscribers'):
        res = Pyjo.Message.Response.new()
        res.parse(head + compressed)
        is_ok(res.error, None, 'no error')
        is_ok(res.content.asset.size, 550000, 'right size')

with subtest('Parse HTTP 1.1 chunked gzip compressed SSE response'):
    compressed = gzip(b'data: One\x0a\x0adata: Two\x0a\x0a')
    res = Pyjo.Message.Response.new()
    events = []
    res.content.on('sse', lambda content, event: events.append(event))
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(b'Content-Type: text/event-stream\x0d\x0a')
    res.parse(b'Content-Encoding: gzip\x0d\x0a')
    res.parse(b'Transfer-Encoding: chunked\x0d\x0a\x0d\x0a')
    res.parse(b'%x\x0d\x0a%s\x0d\x0a' % (len(compressed), compressed))
    res.parse(b'0\x0d\x0a\x0d\x0a')
    ok(res.is_finished, 'response is finished')
    ok(not res.error, 'no error')
    is_deeply_ok([event and event['text'] for event in events], [None, 'One', 'Two'], 'right events')
    is_ok(res.body, b'', 'no content')

# Not in Mojolicious: the first event in a part of the compressed content
with subtest('Parse HTTP 1.1 gzip compressed SSE response (split in the stream)'):
    uncompressed = b''.join(b'data: %d %s\x0a\x0a' % (i, b'x' * 50) for i in range(40))
    compressed = gzip(uncompressed)
    res = Pyjo.Message.Response.new()
    events = []
    res.content.on('sse', lambda content, event: events.append(event))
    res.parse(b'HTTP/1.1 200 OK\x0d\x0a')
    res.parse(b'Content-Type: text/event-stream\x0d\x0a')
    res.parse(b'Content-Encoding: gzip\x0d\x0a')
    res.parse(b'Content-Length: %d\x0d\x0a\x0d\x0a' % len(compressed))
    ok(res.content.is_sse, 'content is SSE')
    ok(res.content.is_compressed, 'content is compressed')
    res.parse(compressed[0:1])
    is_deeply_ok(events, [None], 'connection established')
    res.parse(compressed[1:100])
    res.parse(compressed[100:])
    ok(res.is_finished, 'response is finished')
    ok(not res.error, 'no error')
    is_ok(len(events), 41, 'right number of events')
    is_deeply_ok(events[1], {'type': 'message', 'text': '0 ' + 'x' * 50, 'id': None}, 'right event')
    is_ok(events[40]['text'], '39 ' + 'x' * 50, 'right event')
    is_ok(res.body, b'', 'no content')

# Not in Mojolicious: the events in parts of chunks, as uvicorn and Pyjo.App.ASGI send them, with leftovers
with subtest('Parse HTTP 1.1 chunked SSE response (parts of chunks)'):

    def chunk(data):
        return b'%x\x0d\x0a%s\x0d\x0a' % (len(data), data)

    res = Pyjo.Message.Response.new()
    events = []
    res.content.on('sse', lambda content, event: events.append(event))
    res.parse(b'HTTP/1.1 200 OK\x0d\x0aContent-Type: text/event-stream\x0d\x0aConnection: keep-alive\x0d\x0a')
    res.parse(b'Transfer-Encoding: chunked\x0d\x0a\x0d\x0a')
    ok(res.content.is_sse, 'content is SSE')
    ok(res.content.is_chunked, 'content is chunked')
    is_deeply_ok(events, [None], 'connection established')
    res.parse(chunk(b'data: event 0\x0a\x0a'))
    is_deeply_ok(events[1:], [{'type': 'message', 'text': 'event 0', 'id': None}], 'event of one chunk')
    # An event in two chunks, the second of them split, and three events in one chunk
    stream = (
        chunk(b'data: ')
        + chunk(b'event 1\x0a\x0a')
        + chunk(b'event: foo\x0adata: event 2\x0a\x0aid: 3\x0adata\x0a\x0a')
    )
    split = stream.index(b'nt 1')
    res.parse(stream[:split])
    is_ok(len(events), 2, 'no event of a part')
    res.parse(stream[split:])
    is_deeply_ok(
        events[2:],
        [
            {'type': 'message', 'text': 'event 1', 'id': None},
            {'type': 'foo', 'text': 'event 2', 'id': None},
            {'type': 'message', 'text': '', 'id': '3'},
        ],
        'events of parts of chunks',
    )
    ok(not res.is_finished, 'response is not finished')
    res.parse(b'0\x0d\x0a\x0d\x0aHTTP/1.0 200 OK\x0d\x0a\x0d\x0a')
    ok(res.is_finished, 'response is finished')
    ok(not res.error, 'no error')
    is_ok(len(events), 5, 'no more events')
    is_ok(res.body, b'', 'no content')
    is_ok(res.content.leftovers(), b'HTTP/1.0 200 OK\x0d\x0a\x0d\x0a', 'next response in leftovers')

    # Compressed
    uncompressed = b''.join(b'data: %d %s\x0a\x0a' % (i, b'x' * 50) for i in range(40))
    compressed = gzip(uncompressed)
    res = Pyjo.Message.Response.new()
    events = []
    res.content.on('sse', lambda content, event: events.append(event))
    res.parse(b'HTTP/1.1 200 OK\x0d\x0aContent-Type: text/event-stream\x0d\x0aContent-Encoding: gzip\x0d\x0a')
    res.parse(b'Transfer-Encoding: chunked\x0d\x0a\x0d\x0a')
    for i in range(0, len(compressed), 50):
        res.parse(chunk(compressed[i : i + 50]))
    res.parse(b'0\x0d\x0a\x0d\x0a')
    ok(res.is_finished, 'compressed response is finished')
    ok(not res.error, 'no error')
    is_ok(len(events), 41, 'right number of events')
    is_ok(events[40]['text'], '39 ' + 'x' * 50, 'right event')

# Not in Mojolicious: the parameters, as Starlette sends them, with each framing of the body
with subtest('Parse HTTP 1.1 SSE response with parameters of its Content-Type'):
    event = b'data: one\x0a\x0a'
    for framing, body in (
        (b'Content-Length: %d' % len(event), event),
        (b'Transfer-Encoding: chunked', b'%x\x0d\x0a%s\x0d\x0a0\x0d\x0a\x0d\x0a' % (len(event), event)),
    ):
        for type in b'text/event-stream; charset=utf-8', b'text/event-stream;charset=utf-8', b'Text/Event-Stream ;a=b':
            res = Pyjo.Message.Response.new()
            events = []
            res.content.on('sse', lambda content, event, events=events: events.append(event))
            res.parse(b'HTTP/1.1 200 OK\x0d\x0aContent-Type: %s\x0d\x0a%s\x0d\x0a\x0d\x0a' % (type, framing))
            ok(res.content.is_sse, 'content is SSE')
            res.parse(body)
            is_deeply_ok(events, [None, {'type': 'message', 'text': 'one', 'id': None}], 'connection and event')
            ok(res.is_finished, 'response is finished')
            is_ok(res.body, b'', 'no content')
    for type in 'text/event-streams', 'text/plain; a=text/event-stream', '':
        res = Pyjo.Message.Response.new()
        res.headers.content_type = type
        ok(not res.content.is_sse, f'"{type}" is not SSE')

# Unlike Mojolicious: the events stay in the body without a subscriber, where Mojo takes them from every stream
with subtest('Parse HTTP 1.1 SSE response without a subscriber'):
    for framing, body in (
        (b'Connection: close', b'data: one\x0a\x0a'),
        (
            b'Transfer-Encoding: chunked',
            b'b\x0d\x0adata: one\x0a\x0a\x0d\x0a0\x0d\x0a\x0d\x0a',
        ),
    ):
        res = Pyjo.Message.Response.new()
        read = []
        res.content.on('read', lambda content, chunk, read=read: read.append(chunk))
        res.parse(b'HTTP/1.1 200 OK\x0d\x0aContent-Type: text/event-stream\x0d\x0a%s\x0d\x0a\x0d\x0a' % framing)
        ok(res.content.is_sse, 'content is SSE')
        res.parse(body)
        is_ok(b''.join(read), b'data: one\x0a\x0a', 'event read')
        is_ok(res.body, b'data: one\x0a\x0a', 'event in the content')

# Unlike Mojolicious: one byte order mark at the start of a stream of events, which HTML ignores, where Mojo makes it a
# part of the name of the first field
with subtest('Parse HTTP 1.1 SSE response with a byte order mark'):

    def texts(*chunks):
        res = Pyjo.Message.Response.new()
        events = []
        res.content.on('sse', lambda content, event: events.append(event))
        res.parse(b'HTTP/1.1 200 OK\x0d\x0aContent-Type: text/event-stream\x0d\x0a\x0d\x0a')
        for chunk in chunks:
            res.parse(chunk)
        return [event['text'] for event in events[1:]]

    is_deeply_ok(texts(b'\xef\xbb\xbfdata: one\x0a\x0adata: two\x0a\x0a'), ['one', 'two'], 'whole')
    is_deeply_ok(
        texts(b'\xef', b'\xbb', b'\xbfdata: one\x0a\x0a', b'data: two\x0a\x0a'), ['one', 'two'], 'byte order mark split'
    )
    # A byte order mark after the start is a part of the name of a field, which is not known, so the event has no data
    is_deeply_ok(
        texts(b'data: one\x0a\x0a', b'\xef\xbb\xbfdata: two\x0a\x0a'), ['one'], 'byte order mark after the start'
    )

with subtest('Build HTTP 1.1 response start-line with minimal headers'):
    res = Pyjo.Message.Response.new()
    res.code = 404
    res.headers.date = 'Sun, 17 Aug 2008 16:27:35 GMT'
    res = Pyjo.Message.Response.new().parse(res.to_bytes())
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 404, 'right status')
    is_ok(res.message, 'Not Found', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.date, 'Sun, 17 Aug 2008 16:27:35 GMT', 'right "Date" value')
    is_ok(res.headers.content_length, '0', 'right "Content-Length" value')

with subtest('Build HTTP 1.1 response start-line with minimal headers (strange message)'):
    res = Pyjo.Message.Response.new()
    res.code = 404
    res.message = 'Looks-0k!@ ;\':" #$%^<>,.\\o/ &*()'
    res.headers.date = 'Sun, 17 Aug 2008 16:27:35 GMT'
    res = Pyjo.Message.Response.new().parse(res.to_bytes())
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 404, 'right status')
    is_ok(res.message, 'Looks-0k!@ ;\':" #$%^<>,.\\o/ &*()', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.date, 'Sun, 17 Aug 2008 16:27:35 GMT', 'right "Date" value')
    is_ok(res.headers.content_length, '0', 'right "Content-Length" value')

with subtest('Build HTTP 1.1 response start-line and header'):
    res = Pyjo.Message.Response.new()
    res.code = 200
    res.headers.connection = 'keep-alive'
    res.headers.date = 'Sun, 17 Aug 2008 16:27:35 GMT'
    res = Pyjo.Message.Response.new().parse(res.to_bytes())
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.connection, 'keep-alive', 'right "Connection" value')
    is_ok(res.headers.date, 'Sun, 17 Aug 2008 16:27:35 GMT', 'right "Date" value')

with subtest('Build full HTTP 1.1 response'):
    res = Pyjo.Message.Response.new()
    res.code = 200
    res.headers.connection = 'keep-alive'
    res.headers.date = 'Sun, 17 Aug 2008 16:27:35 GMT'
    res.body = b'Hello World!\n'
    res = Pyjo.Message.Response.new().parse(res.to_bytes())
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.connection, 'keep-alive', 'right "Connection" value')
    is_ok(res.headers.date, 'Sun, 17 Aug 2008 16:27:35 GMT', 'right "Date" value')
    is_ok(res.headers.content_length, '13', 'right "Content-Length" value')
    is_ok(res.body, b'Hello World!\n', 'right content')

with subtest('Build HTTP 1.1 response parts with progress'):
    res = Pyjo.Message.Response.new()
    finished = state = progress = None

    @res.on('finish')
    def finish(res):
        global finished
        finished = res.is_finished

    @res.on('progress')
    def progress_cb(res, part, offset):
        global state, progress
        state = part
        progress = (progress or 0) + offset

    res.code = 200
    res.headers.connection = 'keep-alive'
    res.headers.date = 'Sun, 17 Aug 2008 16:27:35 GMT'
    res.body = b'Hello World!\n'
    ok(not state, 'no state')
    ok(not progress, 'no progress')
    ok(not finished, 'not finished')
    ok(res.build_start_line(), 'built start-line')
    is_ok(state, 'start_line', 'made progress on start_line')
    ok(progress, 'made progress')
    progress = 0
    ok(not finished, 'not finished')
    ok(res.build_headers(), 'built headers')
    is_ok(state, 'headers', 'made progress on headers')
    ok(progress, 'made progress')
    progress = 0
    ok(not finished, 'not finished')
    ok(res.build_body(), 'built body')
    is_ok(state, 'body', 'made progress on headers')
    ok(progress, 'made progress')
    ok(finished, 'finished')

with subtest('Build HTTP 1.1 response with dynamic content'):
    res = Pyjo.Message.Response.new()
    res.code = 200
    res.content.write_chunk(
        b'Hello ',
        lambda content, *args: content.write_chunk(
            None, lambda content, *args: content.write_chunk(b'World!').write_chunk(b'')
        ),
    )
    ok(res.content.is_dynamic, 'dynamic content')
    res = Pyjo.Message.Response.new().parse(res.to_bytes())
    ok(not res.content.is_dynamic, 'no dynamic content')
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.content_length, '12', 'right "Content-Length" value')
    is_ok(res.body, b'Hello World!', 'right content')

with subtest('Build HTTP 1.1 multipart response'):
    res = Pyjo.Message.Response.new()
    res.content = Pyjo.Content.MultiPart.new()
    res.code = 200
    res.headers.content_type = 'multipart/mixed; boundary=7am1X'
    res.headers.date = 'Sun, 17 Aug 2008 16:27:35 GMT'
    res.content.parts.append(Pyjo.Content.Single.new(asset=Pyjo.Asset.File.new()))
    res.content.parts[-1].asset.add_chunk(b'Hallo Welt lalalalalala!')
    content = Pyjo.Content.Single.new()
    content.asset.add_chunk(b'lala\nfoobar\nperl rocks\n')
    content.headers.content_type = 'text/plain'
    res.content.parts.append(content)
    res = Pyjo.Message.Response.new().parse(res.to_bytes())
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.date, 'Sun, 17 Aug 2008 16:27:35 GMT', 'right "Date" value')
    is_ok(res.headers.content_length, '110', 'right "Content-Length" value')
    is_ok(res.headers.content_type, 'multipart/mixed; boundary=7am1X', 'right "Content-Type" value')
    is_ok(res.content.parts[0].asset.slurp(), b'Hallo Welt lalalalalala!', 'right content')
    is_ok(res.content.parts[1].headers.content_type, 'text/plain', 'right "Content-Type" value')
    is_ok(res.content.parts[1].asset.slurp(), b'lala\nfoobar\nperl rocks\n', 'right content')

with subtest('Parse response with cookie'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.0 200 OK\x0d\x0a')
    res.parse(b'Content-Type: text/plain\x0d\x0a')
    res.parse(b'Content-Length: 27\x0d\x0a')
    res.parse(b'Set-Cookie: foo=bar; path=/test\x0d\x0a\x0d\x0a')
    res.parse(b'Hello World!\n1234\nlalalala\n')
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.0', 'right version')
    is_ok(res.headers.content_type, 'text/plain', 'right "Content-Type" value')
    is_ok(res.headers.content_length, '27', 'right "Content-Length" value')
    is_ok(res.headers.set_cookie, 'foo=bar; path=/test', 'right "Set-Cookie" value')
    cookies = res.cookies()
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'bar', 'right value')
    is_ok(cookies[0].path, '/test', 'right path')
    is_ok(res.cookie('foo').value, 'bar', 'right value')
    is_ok(res.cookie('foo').path, '/test', 'right path')

with subtest('Parse WebSocket handshake response'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 101 Switching Protocols\x0d\x0a')
    res.parse(b'Upgrade: websocket\x0d\x0a')
    res.parse(b'Connection: Upgrade\x0d\x0a')
    res.parse(b'Sec-WebSocket-Accept: abcdef=\x0d\x0a')
    res.parse(b'Sec-WebSocket-Protocol: sample\x0d\x0a\x0d\x0a')
    ok(res.is_finished, 'response is finished')
    ok(res.is_empty, 'response is empty')
    ok(res.content.skip_body, 'body has been skipped')
    is_ok(res.code, 101, 'right status')
    is_ok(res.message, 'Switching Protocols', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.upgrade, 'websocket', 'right "Upgrade" value')
    is_ok(res.headers.connection, 'Upgrade', 'right "Connection" value')
    is_ok(res.headers.sec_websocket_accept, 'abcdef=', 'right "Sec-WebSocket-Accept" value')
    is_ok(res.headers.sec_websocket_protocol, 'sample', 'right "Sec-WebSocket-Protocol" value')
    is_ok(res.body, b'', 'no content')
    ok(res.headers.content_length is None, '"Content-Length" does not exist')

with subtest('Parse WebSocket handshake response (with frame)'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 101 Switching Protocols\x0d\x0a')
    res.parse(b'Upgrade: websocket\x0d\x0a')
    res.parse(b'Connection: Upgrade\x0d\x0a')
    res.parse(b'Sec-WebSocket-Accept: abcdef=\x0d\x0a')
    res.parse(b'Sec-WebSocket-Protocol: sample\x0d\x0a')
    res.parse(b'\x0d\x0a\x81\x08\x77\x68\x61\x74\x65\x76\x65\x72')
    ok(res.is_finished, 'response is finished')
    ok(res.is_empty, 'response is empty')
    ok(res.content.skip_body, 'body has been skipped')
    is_ok(res.code, 101, 'right status')
    is_ok(res.message, 'Switching Protocols', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.upgrade, 'websocket', 'right "Upgrade" value')
    is_ok(res.headers.connection, 'Upgrade', 'right "Connection" value')
    is_ok(res.headers.sec_websocket_accept, 'abcdef=', 'right "Sec-WebSocket-Accept" value')
    is_ok(res.headers.sec_websocket_protocol, 'sample', 'right "Sec-WebSocket-Protocol" value')
    is_ok(res.body, b'', 'no content')
    is_ok(res.content.leftovers(), b'\x81\x08\x77\x68\x61\x74\x65\x76\x65\x72', 'frame in leftovers')
    ok(res.headers.content_length is None, '"Content-Length" does not exist')

with subtest('Build WebSocket handshake response'):
    res = Pyjo.Message.Response.new()
    res.code = 101
    res.headers.date = 'Sun, 17 Aug 2008 16:27:35 GMT'
    res.headers.upgrade = 'websocket'
    res.headers.connection = 'Upgrade'
    res.headers.sec_websocket_accept = 'abcdef='
    res.headers.sec_websocket_protocol = 'sample'
    res = Pyjo.Message.Response.new().parse(res.to_bytes())
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 101, 'right status')
    is_ok(res.message, 'Switching Protocols', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.headers.connection, 'Upgrade', 'right "Connection" value')
    is_ok(res.headers.date, 'Sun, 17 Aug 2008 16:27:35 GMT', 'right "Date" value')
    ok(res.headers.content_length is None, '"Content-Length" does not exist')
    is_ok(res.headers.upgrade, 'websocket', 'right "Upgrade" value')
    is_ok(res.headers.sec_websocket_accept, 'abcdef=', 'right "Sec-WebSocket-Accept" value')
    is_ok(res.headers.sec_websocket_protocol, 'sample', 'right "Sec-WebSocket-Protocol" value')
    is_ok(res.body, b'', 'no content')
    ok(res.headers.content_length is None, '"Content-Length" does not exist')

with subtest('Build and parse HTTP 1.1 response with 3 cookies'):
    res = Pyjo.Message.Response.new()
    res.code = 404
    res.headers.date = 'Sun, 17 Aug 2008 16:27:35 GMT'
    res.cookies({'name': 'foo', 'value': 'bar', 'path': '/foobar'}, {'name': 'bar', 'value': 'baz', 'path': '/test/23'})
    res.cookies({'name': 'baz', 'value': 'yada', 'path': '/foobar'})
    ok(not not res.to_bytes(), 'message built')
    res2 = Pyjo.Message.Response.new()
    res2.parse(res.to_bytes())
    ok(res2.is_finished, 'response is finished')
    is_ok(res2.code, 404, 'right status')
    is_ok(res2.version, '1.1', 'right version')
    is_ok(res2.headers.content_length, '0', 'right "Content-Length" value')
    ok(res2.cookie('foo') is not None, 'cookie "foo" exists')
    ok(res2.cookie('bar') is not None, 'cookie "bar" exists')
    ok(res2.cookie('baz') is not None, 'cookie "baz" exists')
    ok(res2.cookie('yada') is None, 'cookie "yada" does not exist')
    is_ok(res2.cookie('foo').path, '/foobar', 'right path')
    is_ok(res2.cookie('foo').value, 'bar', 'right value')
    is_ok(res2.cookie('bar').path, '/test/23', 'right path')
    is_ok(res2.cookie('bar').value, 'baz', 'right value')
    is_ok(res2.cookie('baz').path, '/foobar', 'right path')
    is_ok(res2.cookie('baz').value, 'yada', 'right value')

with subtest('Build chunked response body'):
    res = Pyjo.Message.Response.new()
    res.code = 200
    invocant = None

    def drain(content, *args):
        global invocant
        invocant = content

    res.content.write_chunk(b'hello!', drain)
    res.content.write_chunk(b'hello world!').write_chunk(b'')
    ok(res.content.is_chunked, 'chunked content')
    ok(res.content.is_dynamic, 'dynamic content')
    is_ok(res.build_body(), b'6\x0d\x0ahello!\x0d\x0ac\x0d\x0ahello world!\x0d\x0a0\x0d\x0a\x0d\x0a', 'right format')
    isa_ok(invocant, Pyjo.Content.Single.object, 'right invocant')

with subtest('Build dynamic response body'):
    res = Pyjo.Message.Response.new()
    res.code = 200
    invocant = None

    def drain(content, *args):
        global invocant
        invocant = content

    res.content.write(b'hello!', drain)
    res.content.write(b'hello world!').write(b'')
    ok(not res.content.is_chunked, 'no chunked content')
    ok(res.content.is_dynamic, 'dynamic content')
    is_ok(res.build_body(), b'hello!hello world!', 'right format')
    isa_ok(invocant, Pyjo.Content.Single.object, 'right invocant')

with subtest('Build response with callback (make sure it is called)'):
    res = Pyjo.Message.Response.new()
    res.code = 200
    res.headers.content_length = 10
    res.content.write(b'lala', lambda *args: raise_('Body callback was called properly\n'))
    res.get_body_chunk(0)
    throws_ok(lambda: res.get_body_chunk(3), 'Body callback was called properly\n', 'right error')

with subtest('Build response with callback (consistency calls)'):
    res = Pyjo.Message.Response.new()
    body = b'I is here'
    res.headers.content_length = len(body)

    def cb(content, offset):
        content.write(body[offset : offset + 1], cb)

    res.content.write(b'', cb)
    full = b''
    count = 0
    offset = 0

    while True:
        chunk = res.get_body_chunk(offset)
        if not chunk:
            break
        full += chunk
        offset = len(full)
        count += 1
    res.fix_headers()
    is_ok(res.headers.connection, None, 'no "Connection" value')
    ok(res.content.is_dynamic, 'dynamic content')
    is_ok(count, len(body), 'right length')
    is_ok(full, body, 'right content')

with subtest('Build response with callback (no Content-Length header)'):
    res = Pyjo.Message.Response.new()
    body = b'I is here'
    cb = None

    def cb(content, offset):
        content.write(body[offset : offset + 1], cb)

    res.content.write(b'', cb)
    res.fix_headers()
    full = b''
    count = 0
    offset = 0

    while True:
        chunk = res.get_body_chunk(offset)
        if not chunk:
            break
        full += chunk
        offset = len(full)
        count += 1
    is_ok(res.headers.connection, 'close', 'right "Connection" value')
    ok(res.content.is_dynamic, 'dynamic content')
    is_ok(count, len(body), 'right length')
    is_ok(full, body, 'right content')

with subtest('Body'):
    res = Pyjo.Message.Response.new()
    res.body = b'hi there!'
    ok(not res.content.asset.is_file, 'stored in memory')
    ok(not res.content.asset.auto_upgrade, 'no upgrade')
    is_ok(res.body, b'hi there!', 'right content')
    res.body = b''
    is_ok(res.body, b'', 'no content')
    res.body = b'hi there!'
    is_ok(res.body, b'hi there!', 'right content')
    res.body = b'0'
    is_ok(res.body, b'0', 'right content')
    is_ok(res.set(body=b'hello!').body, b'hello!', 'right content')
    res.content = Pyjo.Content.MultiPart.new()
    res.body = b'hi!'
    is_ok(res.body, b'hi!', 'right content')

with subtest('Text'):
    res = Pyjo.Message.Response.new()
    snowman = encode('UTF-8', '☃')
    is_ok(res.set(body=snowman).text, '☃', 'right content')
    is_ok(res.set(body=snowman).dom().text, '☃', 'right text')
    res = Pyjo.Message.Response.new()
    yatta = encode('shift_jis', 'やった')
    is_ok(res.set(body=yatta).text, yatta.decode('latin-1'), 'right content')
    res.headers.content_type = 'text/plain;charset=shift_jis'
    is_ok(res.set(body=yatta).text, 'やった', 'right content')
    is_ok(res.set(body=yatta).dom().text, 'やった', 'right text')

with subtest('Body exceeding memory limit (no upgrade)'):
    os.environ['PYJO_MAX_MEMORY_SIZE'] = '8'
    try:
        res = Pyjo.Message.Response.new()
        res.body = b'hi there!'
        is_ok(res.body, b'hi there!', 'right content')
        is_ok(res.content.asset.max_memory_size, 8, 'right size')
        is_ok(res.content.asset.size, 9, 'right size')
        ok(not res.content.asset.is_file, 'stored in memory')
    finally:
        del os.environ['PYJO_MAX_MEMORY_SIZE']

with subtest('Parse response and extract JSON data'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0a')
    res.parse(b'Content-Type: application/json\x0a')
    res.parse(b'Content-Length: 27\x0a\x0a')
    res.parse(encode_json({'foo': 'bar', 'baz': [1, 2, 3]}))
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_deeply_ok(res.json(), {'foo': 'bar', 'baz': [1, 2, 3]}, 'right JSON data')
    is_ok(res.json('/foo'), 'bar', 'right result')
    is_ok(res.json('/baz/1'), 2, 'right result')
    is_deeply_ok(res.json('/baz'), [1, 2, 3], 'right result')
    res.json()['baz'][1] = 4
    is_deeply_ok(res.json('/baz'), [1, 4, 3], 'right result')

with subtest('Parse response and extract HTML'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0a')
    res.parse(b'Content-Type: text/html\x0a')
    res.parse(b'Content-Length: 51\x0a\x0a')
    res.parse(b'<p>foo<a href="/">bar</a><a href="/baz">baz</a></p>')
    ok(res.is_finished, 'response is finished')
    is_ok(res.code, 200, 'right status')
    is_ok(res.message, 'OK', 'right message')
    is_ok(res.version, '1.1', 'right version')
    is_ok(res.dom().at('p').text, 'foo', 'right value')
    is_ok(res.dom().at('p > a').text, 'bar', 'right value')
    is_ok(res.dom('p').first().text, 'foo', 'right value')
    is_deeply_ok(res.dom('p > a').map('text').to_list(), ['bar', 'baz'], 'right values')
    text = res.dom('a').map('content', 'yada').first().root.find('p > a').map('text').each()
    is_deeply_ok(text, ['yada', 'yada'], 'right values')
    is_deeply_ok(res.dom('p > a').map('text').to_list(), ['yada', 'yada'], 'right values')
    text = res.dom().find('a').map('content', 'test').first().root.find('p > a').map('text').each()
    is_deeply_ok(text, ['test', 'test'], 'right values')
    is_deeply_ok(res.dom().find('p > a').map('text').to_list(), ['test', 'test'], 'right values')

    dir = tempdir()
    file = dir.child('single.html')
    is_ok(res.save_to(file).body, b'<p>foo<a href="/">bar</a><a href="/baz">baz</a></p>', 'right content')
    is_ok(file.slurp(), b'<p>foo<a href="/">bar</a><a href="/baz">baz</a></p>', 'right content')

with subtest('Build DOM from response with charset'):
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.0 200 OK\x0a')
    res.parse(b'Content-Type: application/atom+xml; charset=UTF-8; type=feed\x0a')
    res.parse(b'\x0a')
    res.body = b'<p>foo <a href="/">bar</a><a href="/baz">baz</a></p>'
    ok(not res.is_finished, 'response is not finished')
    is_ok(res.headers.content_type, 'application/atom+xml; charset=UTF-8; type=feed', 'right "Content-Type" value')
    ok(res.dom(), 'dom built')
    count = 0

    def count_cb(e, num):
        global count
        count += 1

    res.dom('a').each(count_cb)
    is_ok(count, 2, 'all anchors found')

# Unlike Mojolicious: the encoding of the page, a byte order mark, the charset of Content-Type, a meta element and the
# default, where Mojo decodes with the charset or the default only
with subtest('Build DOM from response with the encoding of the page'):
    html = '<meta charset="windows-1250"><p>Zażółć</p>'.encode('windows-1250')
    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0d\x0aContent-Type: text/html\x0d\x0a')
    res.parse(b'Content-Length: %d\x0d\x0a\x0d\x0a' % len(html) + html)
    ok(res.is_finished, 'response is finished')
    is_ok(res.dom().at('p').text, 'Zażółć', 'encoding of the meta element')
    is_ok(res.text, html.decode('latin-1'), 'text without the encoding of the page')

    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0d\x0aContent-Type: text/html; charset=ISO-8859-2\x0d\x0a')
    body = '<meta charset="windows-1250"><p>Zażółć</p>'.encode('iso-8859-2')
    res.parse(b'Content-Length: %d\x0d\x0a\x0d\x0a' % len(body) + body)
    is_ok(res.dom().at('p').text, 'Zażółć', 'charset of Content-Type before the meta element')

    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 200 OK\x0d\x0aContent-Type: text/html; charset=ISO-8859-2\x0d\x0a')
    body = '\ufeff<p>Zażółć</p>'.encode('UTF-16LE')
    res.parse(b'Content-Length: %d\x0d\x0a\x0d\x0a' % len(body) + body)
    is_ok(res.dom().at('p').text, 'Zażółć', 'byte order mark before the charset of Content-Type')

    res = Pyjo.Message.Response.new()
    res.default_charset = 'windows-1250'
    res.parse(b'HTTP/1.1 200 OK\x0d\x0aContent-Type: text/html\x0d\x0a')
    body = '<p>Zażółć</p>'.encode('windows-1250')
    res.parse(b'Content-Length: %d\x0d\x0a\x0d\x0a' % len(body) + body)
    is_ok(res.dom().at('p').text, 'Zażółć', 'default charset')

# Not in Mojolicious: the response of a success, or an exception
with subtest('raise_for_status'):

    def error(res):
        try:
            res.raise_for_status()
        except Pyjo.Message.Response.Error as e:
            return e
        return None

    for code in 200, 204, 299:
        res = Pyjo.Message.Response.new(code=code)
        ok(res.raise_for_status() is res, f'{code} is a success')

    res = Pyjo.Message.Response.new()
    res.parse(b'HTTP/1.1 404 Nothing Here\x0d\x0aContent-Length: 4\x0d\x0a\x0d\x0aOops')
    e = error(res)
    is_ok(e.message, '404 Nothing Here', 'status without the body')
    ok(e.res is res, 'response')
    is_ok(e.res.text, 'Oops', 'body of the response')

    is_ok(error(Pyjo.Message.Response.new(code=503)).message, '503 Service Unavailable', 'default message')
    is_ok(error(Pyjo.Message.Response.new(code=599)).message, '599', 'status without a message')
    is_ok(error(Pyjo.Message.Response.new(code=302)).message, '302 Found', 'redirect')
    is_ok(error(Pyjo.Message.Response.new(code=101)).message, '101 Switching Protocols', 'information')
    is_ok(error(Pyjo.Message.Response.new()).message, 'No response', 'no status')

    res = Pyjo.Message.Response.new(code=200)
    res.error = {'message': 'Premature connection close'}
    is_ok(error(res).message, 'Premature connection close', 'error of the connection')
    res = Pyjo.Message.Response.new(code=500)
    res.error = {'message': 'Internal Server Error', 'code': 500}
    is_ok(error(res).message, '500 Internal Server Error', 'error of the status')

done_testing()
