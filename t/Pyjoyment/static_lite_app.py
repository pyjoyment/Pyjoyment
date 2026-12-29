"""
__DATA__
@@ hidden
Unreachable file.

@@ hidden.html.ep
Unreachable template.

@@ hidden.html+phone.ep
Unreachable template.

@@ hidden.en-US.ep
Unreachable template.

@@ some.dir+test/hidden.html+phone.ep
Unreachable template.

@@ some.dir+test/visible.txt
Reachable file.

@@ static.txt (base64)
dGVzdCAxMjMKbGFsYWxh

@@ static_utf8.txt
I ♥ Unicode
"""

import Pyjo.Asset.Memory
import Pyjo.Date
import Pyjo.Test.Pyjo

from Pyjo.File import curfile, tempdir
from Pyjo.Test import *
from Pyjoyment.Lite import get, hook, options, post

import os
import re


# Left out from Mojolicious: MOJO_REACTOR, as the tests run on the reactor of Pyjo.Reactor.detect()

# Not in Mojolicious: the files of the DATA section are in the docstring, as the requests come before the end of the
# script

hook('after_static', lambda c: c.app.log.debug('Static file served'))

get('/hello3.txt', lambda c: c.reply.static('hello2.txt'))


@post('/hello4.txt')
def hello4(c):
    c.res.headers.content_type = 'text/html'
    c.reply.static('hello2.txt')


options('/hello.txt', lambda c: c.render(text='Options!'))


@get('/etag')
def etag(c):
    if c.is_fresh(etag='abc'):
        c.rendered(304)
    else:
        c.render(text='I ♥ Mojolicious!')


@get('/etag_weak')
def etag_weak(c):
    if c.is_fresh(etag='W/"abc"'):
        c.rendered(304)
    else:
        c.render(text='I ♥ Mojolicious!')


@get('/asset')
def asset(c):
    mem = Pyjo.Asset.Memory.new().add_chunk(b'I <3 Assets!')
    c.reply.asset(mem)


get('/file', lambda c: c.reply.file(curfile().sibling('templates2', '42.html.ep')))


@get('/download/*name')
def download(c):
    c.reply.file(c.param('name'), directory=curfile().sibling('templates2'), download=c.param('as'))


t = Pyjo.Test.Pyjo.new()

with subtest('File from directory'):
    t.get_ok('/download/42.html.ep').status_is(200).content_like(r'The answer is')
    ok(not t.tx.res.headers.content_disposition, 'no "Content-Disposition" value')
    t.get_ok('/download/foo/yada.html.epl').status_is(200)
    t.get_ok('/download/foo/../42.html.ep').status_is(400)
    t.get_ok('/download/../templates2/42.html.ep').status_is(400)
    t.get_ok('/download/..%2Fstatic_lite_app.py').status_is(400)
    t.get_ok('/download/foo%5C..%5C..%5Cstatic_lite_app.py').status_is(404)
    t.get_ok('/download/42.html.ep%00').status_is(404)
    t.get_ok('/download/foo').status_is(404)
    t.get_ok('/download/missing.txt').status_is(404)
    t.get_ok('/download/%2Fetc%2Fpasswd').status_is(404)

with subtest('File download'):
    (
        t.get_ok('/download/42.html.ep?as=answer.txt')
        .status_is(200)
        .header_is('Content-Disposition', 'attachment; filename="answer.txt"')
        .content_like(r'The answer is')
    )
    (
        t.get_ok('/download/42.html.ep?as=ä "x".txt')
        .status_is(200)
        .header_is('Content-Disposition', """attachment; filename="_ _x_.txt"; filename*=UTF-8''%C3%A4%20%22x%22.txt""")
    )

with subtest('Freshness (Etag)'):
    c = t.app.build_controller()
    ok(not c.is_fresh(), 'content is stale')
    c.res.headers.etag = '"abc"'
    c.req.headers.if_none_match = '"abc"'
    ok(c.is_fresh(), 'content is fresh (strong If-None-Match + strong ETag)')
    c.res.headers.etag = 'W/"abc"'
    ok(c.is_fresh(), 'content is fresh (strong If-None-Match + weak ETag)')
    c.req.headers.if_none_match = 'W/"abc"'
    ok(c.is_fresh(), 'content is fresh (weak If-None-Match + weak ETag)')
    c.res.headers.etag = '"abc"'
    ok(c.is_fresh(), 'content is fresh (weak If-None-Match + strong ETag)')
    c.req.headers.if_none_match = 'W/"abcd"'
    ok(not c.is_fresh(), 'content is not fresh (weak If-None-Match + different strong ETag)')
    c.req.headers.if_none_match = '"fooie", W/"abc"'
    ok(c.is_fresh(), 'content is fresh (multiple If-None-Match + strong ETag)')
    c.res.headers.etag = 'W/"abc"'
    c.req.headers.if_none_match = 'W/"fooie", "abc"'
    ok(c.is_fresh(), 'content is fresh (multiple If-None-Match + weak ETag)')
    c.req.headers.if_none_match = 'W/"fooie", "bar"'
    ok(not c.is_fresh(), 'content is not fresh (multiple If-None-Match + weak ETag)')
    c.req.headers.if_none_match = '*'
    ok(c.is_fresh(), 'content is fresh (wildcard If-None-Match)')

with subtest('Freshness (Last-Modified)'):
    c = t.app.build_controller()
    date = Pyjo.Date.new(23)
    c.res.headers.last_modified = date
    c.req.headers.if_modified_since = date
    ok(c.is_fresh(), 'content is fresh')

with subtest('Freshness (Etag and Last-Modified)'):
    c = t.app.build_controller()
    date = Pyjo.Date.new(23)
    c.req.headers.if_none_match = '"abc"'
    c.req.headers.if_modified_since = date
    ok(c.is_fresh(etag='abc', last_modified=date.epoch), 'content is fresh')
    is_ok(c.res.headers.etag, '"abc"', 'right "ETag" value')
    is_ok(c.res.headers.last_modified, str(date), 'right "Last-Modified" value')

    c = t.app.build_controller()
    ok(not c.is_fresh(last_modified=date.epoch), 'content is stale')
    is_ok(c.res.headers.etag, None, 'no "ETag" value')
    is_ok(c.res.headers.last_modified, str(date), 'right "Last-Modified" value')

    c = t.app.build_controller()
    c.req.headers.if_none_match = '"abc"'
    c.req.headers.if_modified_since = Pyjo.Date.new(22)
    ok(c.is_fresh(etag='abc', last_modified=date.epoch), 'If-Modified-Since is ignored')
    c = t.app.build_controller()
    c.req.headers.if_none_match = '"cba"'
    c.req.headers.if_modified_since = date
    ok(not c.is_fresh(etag='abc', last_modified=date.epoch), 'If-Modified-Since is ignored')

with subtest('Freshness (multiple Etag values)'):
    c = t.app.build_controller()
    c.req.headers.if_none_match = '"cba", "abc"'
    ok(c.is_fresh(etag='abc'), 'content is fresh')
    c = t.app.build_controller()
    c.req.headers.if_none_match = '"abc", "cba"'
    ok(c.is_fresh(etag='abc'), 'content is fresh')
    c = t.app.build_controller()
    c.req.headers.if_none_match = ' "xyz" , "abc","cba" '
    ok(c.is_fresh(etag='abc'), 'content is fresh')
    c = t.app.build_controller()
    c.req.headers.if_none_match = '"cba", "abc"'
    ok(not c.is_fresh(etag='cab'), 'content is stale')

with subtest('Static file'):
    with t.app.log.capture('trace') as logs:
        (
            t.get_ok('/hello.txt')
            .status_is(200)
            .header_is('Server', 'Pyjoyment (Python)')
            .header_exists_not('Cache-Control')
            .header_is('Accept-Ranges', 'bytes')
            .header_is('Content-Length', '31')
            .content_is('Hello Mojo from a static file!\n')
        )
        like_ok(str(logs), r'Static file served', 'right message')
        unlike_ok(str(logs), r'200 OK', 'no status message')

with subtest('Static file (HEAD)'):
    (
        t.head_ok('/hello.txt')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Accept-Ranges', 'bytes')
        .header_is('Content-Length', '31')
        .content_is('')
    )

with subtest('Route for method other than GET and HEAD'):
    (
        t.options_ok('/hello.txt')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Content-Length', '8')
        .content_is('Options!')
    )

with subtest('Unknown method'):
    t.put_ok('/hello.txt').status_is(404).header_is('Server', 'Pyjoyment (Python)')

with subtest('Partial static file'):
    (
        t.get_ok('/hello.txt', {'Range': 'bytes=2-8'})
        .status_is(206)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_exists_not('Cache-Control')
        .header_is('Accept-Ranges', 'bytes')
        .header_is('Content-Length', '7')
        .header_is('Content-Range', 'bytes 2-8/31')
        .content_is('llo Moj')
    )

with subtest('Partial static file, no end'):
    (
        t.get_ok('/hello.txt', {'Range': 'bytes=8-'})
        .status_is(206)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Accept-Ranges', 'bytes')
        .header_is('Content-Length', '23')
        .header_is('Content-Range', 'bytes 8-30/31')
        .content_is('jo from a static file!\n')
    )

with subtest('Partial static file, no start'):
    (
        t.get_ok('/hello.txt', {'Range': 'bytes=-8'})
        .status_is(206)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Accept-Ranges', 'bytes')
        .header_is('Content-Length', '8')
        .header_is('Content-Range', 'bytes 23-30/31')
        .content_is('c file!\n')
    )

with subtest('Partial static file, suffix bigger than file'):
    (
        t.get_ok('/hello.txt', {'Range': 'bytes=-300'})
        .status_is(206)
        .header_is('Content-Length', '31')
        .header_is('Content-Range', 'bytes 0-30/31')
        .content_is('Hello Mojo from a static file!\n')
    )

with subtest('Partial static file, starting at first byte'):
    (
        t.get_ok('/hello.txt', {'Range': 'bytes=0-8'})
        .status_is(206)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Accept-Ranges', 'bytes')
        .header_is('Content-Length', '9')
        .header_is('Content-Range', 'bytes 0-8/31')
        .content_is('Hello Moj')
    )

with subtest('Partial static file, invalid range'):
    (
        t.get_ok('/hello.txt', {'Range': 'bytes=8-1'})
        .status_is(416)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Accept-Ranges', 'bytes')
        .header_is('Content-Range', 'bytes */31')
        .content_is('')
    )
    t.get_ok('/hello.txt', {'Range': 'bytes=31-'}).status_is(416).header_is('Content-Range', 'bytes */31')

with subtest('Partial static file, ranges that cannot be parsed are ignored'):
    (
        t.get_ok('/hello.txt', {'Range': 'bytes=-'})
        .status_is(200)
        .header_is('Content-Length', '31')
        .header_exists_not('Content-Range')
        .content_is('Hello Mojo from a static file!\n')
    )
    t.get_ok('/hello.txt', {'Range': 'foo'}).status_is(200).content_is('Hello Mojo from a static file!\n')

with subtest('Partial static file, first byte'):
    (
        t.get_ok('/hello.txt', {'Range': 'bytes=0-0'})
        .status_is(206)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Accept-Ranges', 'bytes')
        .header_is('Content-Length', '1')
        .header_is('Content-Range', 'bytes 0-0/31')
        .content_is('H')
    )

with subtest('Partial static file, end outside of range'):
    (
        t.get_ok('/hello.txt', {'Range': 'bytes=25-31'})
        .status_is(206)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Content-Length', '6')
        .header_is('Content-Range', 'bytes 25-30/31')
        .header_is('Accept-Ranges', 'bytes')
        .content_is('file!\n')
    )

with subtest('Partial static file, end way outside of range'):
    (
        t.get_ok('/hello.txt', {'Range': 'bytes=25-300'})
        .status_is(206)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Content-Length', '6')
        .header_is('Content-Range', 'bytes 25-30/31')
        .header_is('Accept-Ranges', 'bytes')
        .content_is('file!\n')
    )

with subtest('Partial static file, invalid range'):
    (
        t.get_ok('/hello.txt', {'Range': 'bytes=32-33'})
        .status_is(416)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Accept-Ranges', 'bytes')
        .content_is('')
    )

with subtest('Render single byte static file'):
    (
        t.get_ok('/hello3.txt')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Accept-Ranges', 'bytes')
        .header_is('Content-Length', '1')
        .content_is('X')
    )

with subtest('Render partial single byte static file'):
    (
        t.get_ok('/hello3.txt', {'Range': 'bytes=0-0'})
        .status_is(206)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Accept-Ranges', 'bytes')
        .header_is('Content-Length', '1')
        .header_is('Content-Range', 'bytes 0-0/1')
        .content_is('X')
    )

with subtest('Render static file with custom content type'):
    (
        t.post_ok('/hello4.txt')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .content_type_is('text/html')
        .header_is('Content-Length', '1')
        .content_is('X')
    )

with subtest('Fresh content'):
    (
        t.get_ok('/etag')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('ETag', '"abc"')
        .content_is('I ♥ Mojolicious!')
    )
    (
        t.get_ok('/etag_weak')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('ETag', 'W/"abc"')
        .content_is('I ♥ Mojolicious!')
    )
    (
        t.get_ok('/etag', {'If-None-Match': 'W/"abcd"'})
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('ETag', '"abc"')
        .content_is('I ♥ Mojolicious!')
    )

with subtest('Stale content'):
    (
        t.get_ok('/etag', {'If-None-Match': '"abc"'})
        .status_is(304)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('ETag', '"abc"')
        .content_is('')
    )
    (
        t.get_ok('/etag_weak', {'If-None-Match': '"abc"'})
        .status_is(304)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('ETag', 'W/"abc"')
        .content_is('')
    )
    (
        t.get_ok('/etag_weak', {'If-None-Match': 'W/"abc"'})
        .status_is(304)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('ETag', 'W/"abc"')
        .content_is('')
    )
    (
        t.get_ok('/etag', {'If-None-Match': 'W/"abc"'})
        .status_is(304)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('ETag', '"abc"')
        .content_is('')
    )

with subtest('Fresh asset'):
    t.get_ok('/asset').status_is(200).header_is('Server', 'Pyjoyment (Python)').content_is('I <3 Assets!')

with subtest('Stale asset'):
    etag = t.tx.res.headers.etag
    t.get_ok('/asset', {'If-None-Match': etag}).status_is(304).header_is('Server', 'Pyjoyment (Python)').content_is('')

with subtest('Partial asset'):
    (
        t.get_ok('/asset', {'Range': 'bytes=3-5'})
        .status_is(206)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_exists_not('Cache-Control')
        .content_is('3 A')
    )

with subtest('File'):
    (
        t.get_ok('/file', {'Range': 'bytes=4-9'})
        .status_is(206)
        .content_type_is('application/octet-stream')
        .header_is('Server', 'Pyjoyment (Python)')
        .content_is('answer')
    )

with subtest('Empty file'):
    t.get_ok('/hello4.txt').status_is(200).header_is('Server', 'Pyjoyment (Python)').content_is('')

with subtest('Partial empty file'):
    (
        t.get_ok('/hello4.txt', {'Range': 'bytes=0-0'})
        .status_is(416)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Accept-Ranges', 'bytes')
        .header_is('Content-Range', 'bytes */0')
        .content_is('')
    )

with subtest('Hidden inline file'):
    t.get_ok('/hidden').status_is(404).content_unlike(r'Unreachable file')

with subtest('Hidden inline templates'):
    t.get_ok('/hidden.html.ep').status_is(404).content_unlike(r'Unreachable template')
    t.get_ok('/hidden.html+phone.ep').status_is(404).content_unlike(r'Unreachable template')
    t.get_ok('/hidden.en-US.ep').status_is(404).content_unlike(r'Unreachable template')
    t.get_ok('/some.dir+test/hidden.html+phone.ep').status_is(404).content_unlike(r'Unreachable template')

with subtest('Inline file in a directory with dots'):
    t.get_ok('/some.dir+test/visible.txt').status_is(200).content_is('Reachable file.\n\n')

with subtest('Base64 static inline file, If-Modified-Since'):
    # The time the program started, as Perl's $^T
    modified = Pyjo.Date.new(Pyjo.Asset.Memory.MTIME - 1)
    (
        t.get_ok('/static.txt', {'If-Modified-Since': modified})
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Accept-Ranges', 'bytes')
        .content_is('test 123\nlalala')
    )
    modified = t.tx.res.headers.last_modified
    (
        t.get_ok('/static.txt', {'If-Modified-Since': modified})
        .status_is(304)
        .header_is('Server', 'Pyjoyment (Python)')
        .content_is('')
    )

with subtest('Base64 static inline file'):
    (
        t.get_ok('/static.txt')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Accept-Ranges', 'bytes')
        .content_is('test 123\nlalala')
    )

with subtest('Base64 static inline file, If-Modified-Since'):
    modified = Pyjo.Date.new(Pyjo.Asset.Memory.MTIME - 1)
    (
        t.get_ok('/static.txt', {'If-Modified-Since': modified})
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Accept-Ranges', 'bytes')
        .content_is('test 123\nlalala')
    )
    modified = t.tx.res.headers.last_modified
    (
        t.get_ok('/static.txt', {'If-Modified-Since': modified})
        .status_is(304)
        .header_is('Server', 'Pyjoyment (Python)')
        .content_is('')
    )

with subtest('Base64 partial inline file'):
    (
        t.get_ok('/static.txt', {'Range': 'bytes=2-5'})
        .status_is(206)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Accept-Ranges', 'bytes')
        .header_is('Content-Range', 'bytes 2-5/15')
        .header_is('Content-Length', '4')
        .content_is('st 1')
    )

with subtest('Base64 partial inline file, invalid range'):
    (
        t.get_ok('/static.txt', {'Range': 'bytes=45-50'})
        .status_is(416)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Accept-Ranges', 'bytes')
        .content_is('')
    )

with subtest('UTF-8 encoded inline file'):
    t.get_ok('/static_utf8.txt').status_is(200).header_is('Server', 'Pyjoyment (Python)').content_is('I ♥ Unicode\n')

with subtest('Assets'):
    c = t.app.build_controller()
    is_ok(c.url_for_asset('/unknown.css').path, '/assets/unknown.css', 'right asset path')
    is_ok(c.url_for_asset('foo.css').path, '/assets/foo.ab1234cd5678ef.css', 'right asset path')
    is_ok(c.url_for_asset('/foo.css').path, '/assets/foo.ab1234cd5678ef.css', 'right asset path')
    is_ok(c.url_for_asset('/foo.js').path, '/assets/foo.ab1234cd5678ef.js', 'right asset path')
    is_ok(c.url_for_asset('/foo/bar/baz.js').path, '/assets/foo/bar/baz.development.js', 'right asset path')
    is_ok(c.url_for_asset('/foo/bar.js').path, '/assets/foo/bar.321.js', 'right asset path')
    is_ok(
        c.url_for_asset('/foo/bar/test.min.js').path, '/assets/foo/bar/test.ab1234cd5678ef.min.js', 'right asset path'
    )
    is_ok(c.url_for_asset('/foo/bar/yada.css').path, '/assets/foo/bar/yada.css', 'right asset path')

    (
        t.get_ok('/assets/foo.ab1234cd5678ef.css')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Cache-Control', 'no-cache')
        .content_like(r'\* foo\.css asset')
    )
    (
        t.get_ok('/assets/foo.ab1234cd5678ef.js')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Cache-Control', 'no-cache')
        .content_like(r'\* foo\.js asset')
    )
    (
        t.get_ok('/assets/foo/bar.321.js')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Cache-Control', 'no-cache')
        .content_like(r'\* foo\/bar\.js asset')
    )
    (
        t.get_ok('/assets/foo/bar/baz.development.js')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Cache-Control', 'no-cache')
        .content_like(r'\* foo\/bar\/baz\.js development asset')
    )
    (
        t.get_ok('/assets/foo/bar/baz.123.js')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Cache-Control', 'no-cache')
        .content_like(r'\* foo\/bar\/baz\.js asset')
    )
    (
        t.get_ok('/assets/foo/bar/test.ab1234cd5678ef.min.js')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Cache-Control', 'no-cache')
        .content_like(r'\* foo\/bar\/test\.min\.js asset')
    )
    (
        t.get_ok('/assets/foo/bar/yada.css')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_is('Cache-Control', 'no-cache')
        .content_like(r'\* foo\/bar\/yada\.css asset')
    )

    t.app.mode = 'production'
    (
        t.get_ok('/assets/foo.ab1234cd5678ef.css')
        .status_is(200)
        .header_is('Server', 'Pyjoyment (Python)')
        .header_exists_not('Cache-Control')
        .content_like(r'\* foo\.css asset')
    )

with subtest('Assets rebuilt during development'):
    dir = tempdir()
    assets = dir.child('assets').make_path()
    t.app.static.paths.insert(0, dir.to_str())
    c = t.app.build_controller()

    t.app.mode = 'development'
    is_ok(c.url_for_asset('/rebuilt.js').path, '/assets/rebuilt.js', 'asset has not been built yet')
    assets.child('rebuilt.ab1234.js').spew('production')
    is_ok(c.url_for_asset('/rebuilt.js').path, '/assets/rebuilt.ab1234.js', 'new asset has been found')
    assets.child('rebuilt.development.js').spew('development')
    is_ok(c.url_for_asset('/rebuilt.js').path, '/assets/rebuilt.development.js', 'development asset has precedence')
    t.get_ok('/assets/rebuilt.development.js').status_is(200).content_is('development')

    t.app.mode = 'production'
    assets.child('other.ab1234.js').spew('production')
    is_ok(c.url_for_asset('/other.js').path, '/assets/other.js', 'assets are not rebuilt in production')

    t.app.static.paths.pop(0)
    t.app.static.warmup()


with subtest('File'):
    c = t.app.build_controller()
    is_ok(c.url_for_file('/unknown.css').path, '/unknown.css', 'right file path')
    is_ok(c.url_for_file('/foo/bar.css').path, '/foo/bar.css', 'right file path')

# Not in Mojolicious: the precompressed variants of a file
with subtest('Precompressed variants'):
    dir = tempdir()
    for name, content in (
        ('compressed.txt', 'Hello Variants!'),
        ('compressed.txt.br', 'br variant'),
        ('compressed.txt.zst', 'zstd variant'),
        ('compressed.txt.gz', 'gzip variant'),
        ('plain.txt', 'Hello Plain!'),
        ('stale.txt', 'Hello Stale!'),
        ('stale.txt.gz', 'stale variant'),
    ):
        file = dir.child(name).spew(content)
        mtime = 1000000000 if name != 'stale.txt.gz' else 999999999
        os.utime(file.to_str(), (mtime, mtime))
    t.app.static.paths.insert(0, dir.to_str())
    # The bodies of the variants as they are, without an Accept-Encoding of the user agent
    t.ua.transactor.compressed = False

    (
        t.get_ok('/compressed.txt', {'Accept-Encoding': 'br, zstd, gzip'})
        .status_is(200)
        .header_is('Content-Encoding', 'br')
        .header_is('Content-Type', 'text/plain;charset=UTF-8')
        .header_is('Content-Length', '10')
        .header_is('Vary', 'Accept-Encoding')
        .content_is('br variant')
    )
    etag = t.tx.res.headers.etag
    like_ok(etag, r'^"[0-9a-f]{32}"$', 'ETag of the variant')
    (
        t.get_ok('/compressed.txt', {'Accept-Encoding': 'gzip'})
        .status_is(200)
        .header_is('Content-Encoding', 'gzip')
        .header_is('Vary', 'Accept-Encoding')
        .content_is('gzip variant')
    )
    t.get_ok('/compressed.txt', {'Accept-Encoding': 'x-gzip'}).status_is(200).content_is('gzip variant')
    (
        t.get_ok('/compressed.txt', {'Accept-Encoding': 'zstd, gzip'})
        .status_is(200)
        .header_is('Content-Encoding', 'zstd')
        .content_is('zstd variant')
    )
    (
        t.get_ok('/compressed.txt', {'Accept-Encoding': 'br;q=0.5, gzip'})
        .status_is(200)
        .header_is('Content-Encoding', 'gzip')
        .content_is('gzip variant')
    )
    (
        t.head_ok('/compressed.txt', {'Accept-Encoding': 'gzip'})
        .status_is(200)
        .header_is('Content-Encoding', 'gzip')
        .header_is('Content-Length', '12')
        .content_is('')
    )
    t.get_ok('/compressed.txt', {'Accept-Encoding': '*'}).status_is(200).content_is('br variant')
    t.get_ok('/compressed.txt', {'Accept-Encoding': '*, br;q=0'}).status_is(200).content_is('zstd variant')
    for accept in ('identity', 'br;q=0, zstd;q=0, gzip;q=0', 'deflate', 'gzip;q=0.5, identity', 'gzip;q=2'):
        (
            t.get_ok('/compressed.txt', {'Accept-Encoding': accept})
            .status_is(200)
            .header_exists_not('Content-Encoding')
            .header_is('Vary', 'Accept-Encoding')
            .content_is('Hello Variants!')
        )
    (
        t.get_ok('/compressed.txt')
        .status_is(200)
        .header_exists_not('Content-Encoding')
        .header_is('Vary', 'Accept-Encoding')
        .content_is('Hello Variants!')
    )
    original = t.tx.res.headers.etag
    isnt_ok(original, etag, 'ETag of the file')
    (
        t.get_ok('/compressed.txt', {'Accept-Encoding': 'br', 'If-None-Match': original})
        .status_is(200)
        .header_is('Content-Encoding', 'br')
        .content_is('br variant')
    )
    t.get_ok('/compressed.txt', {'Accept-Encoding': 'br', 'If-None-Match': etag}).status_is(304).content_is('')
    t.get_ok('/compressed.txt', {'If-None-Match': etag}).status_is(200).content_is('Hello Variants!')
    (
        t.get_ok('/compressed.txt', {'Accept-Encoding': 'gzip', 'Range': 'bytes=0-4'})
        .status_is(206)
        .header_exists_not('Content-Encoding')
        .header_is('Vary', 'Accept-Encoding')
        .content_is('Hello')
    )
    (
        t.get_ok('/stale.txt', {'Accept-Encoding': 'gzip'})
        .status_is(200)
        .header_exists_not('Content-Encoding')
        .header_exists_not('Vary')
        .content_is('Hello Stale!')
    )
    (
        t.get_ok('/plain.txt', {'Accept-Encoding': 'gzip'})
        .status_is(200)
        .header_exists_not('Content-Encoding')
        .header_exists_not('Vary')
        .content_is('Hello Plain!')
    )
    (
        t.get_ok('/compressed.txt.gz', {'Accept-Encoding': 'gzip'})
        .status_is(200)
        .header_exists_not('Content-Encoding')
        .header_is('Content-Type', 'application/x-gzip')
        .content_is('gzip variant')
    )

    t.app.static.encodings = {}
    (
        t.get_ok('/compressed.txt', {'Accept-Encoding': 'br, zstd, gzip'})
        .status_is(200)
        .header_exists_not('Content-Encoding')
        .header_exists_not('Vary')
        .content_is('Hello Variants!')
    )
    t.app.static.encodings = {'gzip': '.gz'}
    t.get_ok('/compressed.txt', {'Accept-Encoding': 'br, zstd, gzip'}).status_is(200).content_is('gzip variant')

    t.app.static.encodings = {'br': '.br', 'zstd': '.zst', 'gzip': '.gz'}
    t.ua.transactor.compressed = True
    t.app.static.paths.pop(0)

# Not in Mojolicious: the Cache-Control of the files
with subtest('Cache-Control'):
    t.get_ok('/hello.txt').status_is(200).header_exists_not('Cache-Control')

    t.app.static.cache_control = 'public, max-age=60'
    t.get_ok('/hello.txt').status_is(200).header_is('Cache-Control', 'public, max-age=60')
    etag = t.tx.res.headers.etag
    (t.get_ok('/hello.txt', {'If-None-Match': etag}).status_is(304).header_is('Cache-Control', 'public, max-age=60'))
    t.get_ok('/hello3.txt').status_is(200).header_is('Cache-Control', 'public, max-age=60')
    t.get_ok('/static.txt').status_is(200).header_is('Cache-Control', 'public, max-age=60')
    t.get_ok('/favicon.ico').status_is(200).header_is('Cache-Control', 'public, max-age=60')
    t.get_ok('/asset').status_is(200).header_exists_not('Cache-Control')
    t.get_ok('/file').status_is(200).header_exists_not('Cache-Control')

    rels = []

    def cache_control(c, rel):
        rels.append(rel)
        return None if rel == 'hello2.txt' else f'private, max-age={len(rel)}'

    t.app.static.cache_control = cache_control
    t.get_ok('/hello.txt').status_is(200).header_is('Cache-Control', 'private, max-age=9')
    t.get_ok('/hello2.txt').status_is(200).header_exists_not('Cache-Control')
    t.get_ok('/assets/foo/bar/baz.123.js').status_is(200).header_is('Cache-Control', 'private, max-age=25')
    is_deeply_ok(rels, ['hello.txt', 'hello2.txt', 'assets/foo/bar/baz.123.js'], 'paths of the files')

    t.app.static.cache_control = 'public, max-age=60'
    t.app.static.immutable = r'^assets/.*\.[0-9a-f]{6,}\.'
    t.app.mode = 'production'
    (
        t.get_ok('/assets/foo.ab1234cd5678ef.css')
        .status_is(200)
        .header_is('Cache-Control', 'public, max-age=31536000, immutable')
    )
    t.get_ok('/assets/foo/bar/baz.123.js').status_is(200).header_is('Cache-Control', 'public, max-age=60')
    t.get_ok('/hello.txt').status_is(200).header_is('Cache-Control', 'public, max-age=60')
    t.app.static.immutable = re.compile(r'\.txt$')
    t.get_ok('/hello.txt').status_is(200).header_is('Cache-Control', 'public, max-age=31536000, immutable')

    # The assets of the development mode are not cached
    t.app.mode = 'development'
    t.app.static.immutable = r'^assets/'
    t.get_ok('/assets/foo.ab1234cd5678ef.css').status_is(200).header_is('Cache-Control', 'no-cache')

    # A Cache-Control of the action
    t.app.static.immutable = None

    @get('/no_store.txt')
    def no_store(c):
        c.res.headers.cache_control = 'no-store'
        c.reply.static('hello2.txt')

    t.get_ok('/no_store.txt').status_is(200).header_is('Cache-Control', 'no-store')

    t.app.static.cache_control = None

# Unlike Mojolicious: the ETag of the content, and no Last-Modified of an mtime of a build, as the 1980-01-01 of the
# files of a ZIP of generate lambda-zip
with subtest('ETag of the content'):
    dir = tempdir()
    for name, content in (('a.css', 'a {}'), ('b.js', 'b()')):
        file = dir.child(name).spew(content)
        os.utime(file.to_str(), (315532800, 315532800))
    t.app.static.paths.insert(0, dir.to_str())

    t.get_ok('/a.css').status_is(200).header_exists_not('Last-Modified').content_is('a {}')
    etag = t.tx.res.headers.etag
    is_ok(etag, '"3d1a83e550d58944e1302c48126c0872"', 'MD5 of the content')
    t.get_ok('/b.js').status_is(200).header_isnt('ETag', etag).header_exists_not('Last-Modified')
    t.get_ok('/b.js', {'If-None-Match': etag}).status_is(200).content_is('b()')
    t.get_ok('/b.js', {'If-Modified-Since': 'Tue, 01 Jan 1980 00:00:00 GMT'}).status_is(200).content_is('b()')
    t.get_ok('/a.css', {'If-None-Match': etag}).status_is(304).content_is('')

    # The same file of the next build, of the same size and mtime
    old = t.get_ok('/b.js').tx.res.headers.etag
    file = dir.child('b.js.new').spew('c()')
    os.utime(file.to_str(), (315532800, 315532800))
    os.replace(file.to_str(), dir.child('b.js').to_str())
    t.get_ok('/b.js', {'If-None-Match': old}).status_is(200).header_isnt('ETag', old).content_is('c()')

    t.app.static.min_last_modified = 0
    t.get_ok('/a.css').status_is(200).header_is('Last-Modified', 'Tue, 01 Jan 1980 00:00:00 GMT').header_is(
        'ETag', etag
    )
    t.app.static.min_last_modified = 631152000

    # A file larger than max_etag_size, which is not read for its ETag
    t.app.static.max_etag_size = 3
    t.get_ok('/a.css').status_is(200).header_is('ETag', f'"{315532800:x}-4"').content_is('a {}')
    # A file of the size of the limit is read
    t.get_ok('/b.js').status_is(200).header_like('ETag', r'^"[0-9a-f]{32}"$')
    t.get_ok('/a.css', {'If-None-Match': f'"{315532800:x}-4"'}).status_is(304).content_is('')
    t.app.static.max_etag_size = 10485760

    t.app.static.paths.pop(0)

done_testing()
