import Pyjo.Cookie.Response
import Pyjo.File
import Pyjo.Transaction.HTTP
import Pyjo.URL
import Pyjo.UserAgent.CookieJar

from Pyjo.File import curfile, tempdir
from Pyjo.Test import *

import os
import subprocess
import sys
import time


with subtest('Missing values'):
    jar = Pyjo.UserAgent.CookieJar.new()
    jar.add(Pyjo.Cookie.Response.new(domain='example.com'))
    jar.add(Pyjo.Cookie.Response.new(name='foo'))
    jar.add(Pyjo.Cookie.Response.new(name='foo', domain='example.com'))
    jar.add(Pyjo.Cookie.Response.new(domain='example.com', path='/'))
    is_deeply_ok(jar.all(), [], 'no cookies')

with subtest('Session cookie'):
    jar = Pyjo.UserAgent.CookieJar.new()
    jar.add(
        Pyjo.Cookie.Response.new(domain='example.com', path='/foo', name='foo', value='bar'),
        Pyjo.Cookie.Response.new(domain='example.com', path='/', name='just', value='works'),
    )
    cookies = jar.find(Pyjo.URL.new('http://example.com/foo'))
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'bar', 'right value')
    is_ok(cookies[1].name, 'just', 'right name')
    is_ok(cookies[1].value, 'works', 'right value')
    is_ok(len(cookies), 2, 'no third cookie')
    cookies = jar.find(Pyjo.URL.new('http://example.com/foo'))
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'bar', 'right value')
    is_ok(cookies[1].name, 'just', 'right name')
    is_ok(cookies[1].value, 'works', 'right value')
    is_ok(len(cookies), 2, 'no third cookie')
    cookies = jar.find(Pyjo.URL.new('http://example.com/foo'))
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'bar', 'right value')
    is_ok(cookies[1].name, 'just', 'right name')
    is_ok(cookies[1].value, 'works', 'right value')
    is_ok(len(cookies), 2, 'no third cookie')
    cookies = jar.find(Pyjo.URL.new('http://example.com/foo'))
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'bar', 'right value')
    is_ok(cookies[1].name, 'just', 'right name')
    is_ok(cookies[1].value, 'works', 'right value')
    is_ok(len(cookies), 2, 'no third cookie')
    cookies = jar.find(Pyjo.URL.new('http://example.com/foo'))
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'bar', 'right value')
    is_ok(cookies[1].name, 'just', 'right name')
    is_ok(cookies[1].value, 'works', 'right value')
    is_ok(len(cookies), 2, 'no third cookie')
    jar.empty()
    cookies = jar.find(Pyjo.URL.new('http://example.com/foo'))
    is_ok(len(cookies), 0, 'no cookies')

with subtest('"localhost"'):
    jar = Pyjo.UserAgent.CookieJar.new()
    jar.add(
        Pyjo.Cookie.Response.new(domain='localhost', path='/foo', name='foo', value='bar'),
        Pyjo.Cookie.Response.new(domain='foo.localhost', path='/foo', name='bar', value='baz'),
    )
    cookies = jar.find(Pyjo.URL.new('http://localhost/foo'))
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'bar', 'right value')
    is_ok(len(cookies), 1, 'no second cookie')
    cookies = jar.find(Pyjo.URL.new('http://foo.localhost/foo'))
    is_ok(cookies[0].name, 'bar', 'right name')
    is_ok(cookies[0].value, 'baz', 'right value')
    is_ok(cookies[1].name, 'foo', 'right name')
    is_ok(cookies[1].value, 'bar', 'right value')
    is_ok(len(cookies), 2, 'no third cookie')
    cookies = jar.find(Pyjo.URL.new('http://foo.bar.localhost/foo'))
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'bar', 'right value')
    is_ok(len(cookies), 1, 'no second cookie')
    cookies = jar.find(Pyjo.URL.new('http://bar.foo.localhost/foo'))
    is_ok(cookies[0].name, 'bar', 'right name')
    is_ok(cookies[0].value, 'baz', 'right value')
    is_ok(cookies[1].name, 'foo', 'right name')
    is_ok(cookies[1].value, 'bar', 'right value')
    is_ok(len(cookies), 2, 'no third cookie')

with subtest('Huge cookie'):
    jar = Pyjo.UserAgent.CookieJar.new()
    jar.max_cookie_size = 1024
    jar.add(
        Pyjo.Cookie.Response.new(domain='example.com', path='/foo', name='small', value='x'),
        Pyjo.Cookie.Response.new(domain='example.com', path='/foo', name='big', value='x' * 1024),
        Pyjo.Cookie.Response.new(domain='example.com', path='/foo', name='huge', value='x' * 1025),
    )
    cookies = jar.find(Pyjo.URL.new('http://example.com/foo'))
    is_ok(cookies[0].name, 'small', 'right name')
    is_ok(cookies[0].value, 'x', 'right value')
    is_ok(cookies[1].name, 'big', 'right name')
    is_ok(cookies[1].value, 'x' * 1024, 'right value')
    is_ok(len(cookies), 2, 'no second cookie')

with subtest('Expired cookies'):
    jar = Pyjo.UserAgent.CookieJar.new()
    jar.add(
        Pyjo.Cookie.Response.new(domain='example.com', path='/foo', name='foo', value='bar'),
        Pyjo.Cookie.Response.new(domain='labs.example.com', path='/', name='baz', value='24', max_age=-1),
        Pyjo.Cookie.Response.new(domain='labs.example.com', path='/', name='qux', value='qux', max_age=0),
    )
    expired = Pyjo.Cookie.Response.new(domain='labs.example.com', path='/', name='baz', value='23')
    expired.expires = int(time.time()) - 1
    jar.add(expired)
    cookies = jar.find(Pyjo.URL.new('http://labs.example.com/foo'))
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'bar', 'right value')
    is_ok(len(cookies), 1, 'no second cookie')

with subtest('Replace cookie'):
    jar = Pyjo.UserAgent.CookieJar.new()
    jar.add(
        Pyjo.Cookie.Response.new(domain='example.com', path='/foo', name='foo', value='bar1'),
        Pyjo.Cookie.Response.new(domain='example.com', path='/foo', name='foo', value='bar2'),
    )
    cookies = jar.find(Pyjo.URL.new('http://example.com/foo'))
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'bar2', 'right value')
    is_ok(len(cookies), 1, 'no second cookie')

with subtest('Switch between secure and normal cookies'):
    jar = Pyjo.UserAgent.CookieJar.new()
    jar.add(Pyjo.Cookie.Response.new(domain='example.com', path='/foo', name='foo', value='foo', secure=True))
    cookies = jar.find(Pyjo.URL.new('https://example.com/foo'))
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'foo', 'right value')
    cookies = jar.find(Pyjo.URL.new('http://example.com/foo'))
    is_ok(len(cookies), 0, 'no insecure cookie')
    jar.add(Pyjo.Cookie.Response.new(domain='example.com', path='/foo', name='foo', value='bar'))
    cookies = jar.find(Pyjo.URL.new('http://example.com/foo'))
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'bar', 'right value')
    cookies = jar.find(Pyjo.URL.new('https://example.com/foo'))
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'bar', 'right value')
    is_ok(len(cookies), 1, 'no second cookie')

with subtest('"(" in path'):
    jar = Pyjo.UserAgent.CookieJar.new()
    jar.add(Pyjo.Cookie.Response.new(domain='example.com', path='/foo(bar', name='foo', value='bar'))
    cookies = jar.find(Pyjo.URL.new('http://example.com/foo(bar'))
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'bar', 'right value')
    is_ok(len(cookies), 1, 'no second cookie')
    cookies = jar.find(Pyjo.URL.new('http://example.com/foo(bar/baz'))
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'bar', 'right value')
    is_ok(len(cookies), 1, 'no second cookie')

with subtest('Gather and prepare cookies without domain and path'):
    jar = Pyjo.UserAgent.CookieJar.new()
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://mojolicious.org/perldoc/Mojolicious')
    tx.res.cookies(Pyjo.Cookie.Response.new(name='foo', value='without'))
    jar.collect(tx)
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://mojolicious.org/perldoc')
    jar.prepare(tx)
    is_ok(tx.req.cookie('foo').name, 'foo', 'right name')
    is_ok(tx.req.cookie('foo').value, 'without', 'right value')
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://mojolicious.org/perldoc')
    jar.prepare(tx)
    is_ok(tx.req.cookie('foo').name, 'foo', 'right name')
    is_ok(tx.req.cookie('foo').value, 'without', 'right value')
    is_ok(jar.all()[0].name, 'foo', 'right name')
    is_ok(jar.all()[0].value, 'without', 'right value')
    is_ok(jar.all()[0].domain, 'mojolicious.org', 'right domain')
    is_ok(len(jar.all()), 1, 'no second cookie')
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://www.mojolicious.org/perldoc')
    jar.prepare(tx)
    is_ok(tx.req.cookie('foo'), None, 'no cookie')
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://mojolicious.org/whatever')
    jar.prepare(tx)
    is_ok(tx.req.cookie('foo'), None, 'no cookie')
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://...many...dots...')
    jar.prepare(tx)
    is_ok(tx.req.cookie('foo'), None, 'no cookie')

with subtest('Gather and prepare cookies with same name (with and without domain)'):
    jar = Pyjo.UserAgent.CookieJar.new()
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://example.com/test')
    tx.res.cookies(
        Pyjo.Cookie.Response.new(name='foo', value='without'),
        Pyjo.Cookie.Response.new(name='foo', value='with', domain='example.com'),
    )
    jar.collect(tx)
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://example.com/test')
    jar.prepare(tx)
    cookies = tx.req.every_cookie('foo')
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'with', 'right value')
    is_ok(len(cookies), 1, 'no second cookie')
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://www.example.com/test')
    jar.prepare(tx)
    cookies = tx.req.every_cookie('foo')
    is_ok(cookies[0].name, 'foo', 'right name')
    is_ok(cookies[0].value, 'with', 'right value')
    is_ok(len(cookies), 1, 'no second cookie')

with subtest('Cookies without domain are preserved for subdomains'):
    jar = Pyjo.UserAgent.CookieJar.new()
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://example.com/')
    tx.res.cookies({'name': 'foo', 'value': 'bar'})
    jar.collect(tx)
    is_deeply_ok(jar.find(Pyjo.URL.new('http://www.example.com/')), [], 'no cookies')
    is_deeply_ok([c.value for c in jar.find(Pyjo.URL.new('http://example.com/'))], ['bar'], 'right value')

with subtest('Host name too long'):
    jar = Pyjo.UserAgent.CookieJar.new()
    jar.add(Pyjo.Cookie.Response.new(name='foo', value='bar', domain='example.com', path='/'))
    url = Pyjo.URL.new('http://' + 'a.' * 122 + 'example.com/')
    is_deeply_ok([c.value for c in jar.find(url)], ['bar'], 'right value')
    is_deeply_ok(jar.find(Pyjo.URL.new('http://' + 'a.' * 123 + 'example.com/')), [], 'no cookies')

with subtest('Gather and prepare cookies for "localhost" (valid and invalid)'):
    jar = Pyjo.UserAgent.CookieJar.new()
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://localhost:3000')
    tx.res.cookies(
        Pyjo.Cookie.Response.new(name='foo', value='local', domain='localhost'),
        Pyjo.Cookie.Response.new(name='bar', value='local', domain='bar.localhost'),
    )
    jar.collect(tx)
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://localhost:8080')
    jar.prepare(tx)
    is_ok(tx.req.cookie('foo').name, 'foo', 'right name')
    is_ok(tx.req.cookie('foo').value, 'local', 'right value')
    is_ok(tx.req.cookie('bar'), None, 'no cookie')

with subtest('Gather and prepare cookies for top-level domain'):
    jar = Pyjo.UserAgent.CookieJar.new()
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://evil.com/foo')
    tx.res.cookies(
        Pyjo.Cookie.Response.new(domain='com', path='/', name='foo', value='bar'),
        Pyjo.Cookie.Response.new(domain='evil.com', path='/', name='bar', value='baz'),
    )
    jar.collect(tx)
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://evil.com/foo')
    jar.prepare(tx)
    is_ok(tx.req.cookie('foo'), None, 'no cookie')
    is_ok(tx.req.cookie('bar').value, 'baz', 'right value')
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://example.com/foo')
    jar.prepare(tx)
    is_ok(tx.req.cookie('foo'), None, 'no cookie')
    is_ok(tx.req.cookie('bar'), None, 'no cookie')

    with subtest('Trailing dot'):
        jar = Pyjo.UserAgent.CookieJar.new()
        tx = Pyjo.Transaction.HTTP.new()
        tx.req.url.parse('http://evil.com./foo')
        tx.res.cookies(Pyjo.Cookie.Response.new(domain='com.', path='/', name='foo', value='bar'))
        jar.collect(tx)
        tx = Pyjo.Transaction.HTTP.new()
        tx.req.url.parse('http://example.com./foo')
        jar.prepare(tx)
        is_ok(tx.req.cookie('foo'), None, 'no cookie')

with subtest('Gather and prepare cookies for unknown public suffix (with IDNA)'):
    jar = Pyjo.UserAgent.CookieJar.new()
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://bücher.co.uk/foo')
    tx.res.cookies(
        Pyjo.Cookie.Response.new(domain='co.uk', path='/foo', name='foo', value='bar'),
        Pyjo.Cookie.Response.new(domain='xn--bcher-kva.co.uk', path='/foo', name='bar', value='baz'),
    )
    jar.collect(tx)
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://bücher.co.uk/foo')
    jar.prepare(tx)
    is_ok(tx.req.cookie('foo').name, 'foo', 'right name')
    is_ok(tx.req.cookie('foo').value, 'bar', 'right value')
    is_ok(tx.req.cookie('bar').name, 'bar', 'right name')
    is_ok(tx.req.cookie('bar').value, 'baz', 'right value')

with subtest('Gather and prepare cookies for public suffix (with IDNA)'):
    jar = Pyjo.UserAgent.CookieJar.new()
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://bücher.co.uk/foo')
    tx.res.cookies(
        Pyjo.Cookie.Response.new(domain='co.uk', path='/foo', name='foo', value='bar'),
        Pyjo.Cookie.Response.new(domain='xn--bcher-kva.co.uk', path='/foo', name='bar', value='baz'),
    )
    jar.ignore = lambda cookie: cookie.domain == 'co.uk'
    jar.collect(tx)
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://bücher.co.uk/foo')
    jar.prepare(tx)
    is_ok(tx.req.cookie('foo'), None, 'no cookie')
    is_ok(tx.req.cookie('bar').name, 'bar', 'right name')
    is_ok(tx.req.cookie('bar').value, 'baz', 'right value')

with subtest('Gather and prepare cookies with domain and path'):
    jar = Pyjo.UserAgent.CookieJar.new()
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://LABS.bücher.Com/perldoc/Mojolicious')
    tx.res.cookies(
        Pyjo.Cookie.Response.new(name='foo', value='with', domain='labs.xn--bcher-kva.com', path='/perldoc'),
        Pyjo.Cookie.Response.new(name='bar', value='with', domain='xn--bcher-kva.com', path='/'),
        Pyjo.Cookie.Response.new(name='0', value='with', domain='.xn--bcher-kva.cOm', path='/%70erldoc/Mojolicious/'),
    )
    jar.collect(tx)
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://labs.bücher.COM/perldoc/Mojolicious/Lite')
    jar.prepare(tx)
    is_ok(tx.req.cookie('foo').name, 'foo', 'right name')
    is_ok(tx.req.cookie('foo').value, 'with', 'right value')
    is_ok(tx.req.cookie('bar').name, 'bar', 'right name')
    is_ok(tx.req.cookie('bar').value, 'with', 'right value')
    is_ok(tx.req.cookie('0').name, '0', 'right name')
    is_ok(tx.req.cookie('0').value, 'with', 'right value')
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://bücher.COM/perldoc/Mojolicious/Lite')
    jar.prepare(tx)
    is_ok(tx.req.cookie('foo'), None, 'no cookie')
    is_ok(tx.req.cookie('bar').name, 'bar', 'right name')
    is_ok(tx.req.cookie('bar').value, 'with', 'right value')
    is_ok(tx.req.cookie('0').name, '0', 'right name')
    is_ok(tx.req.cookie('0').value, 'with', 'right value')
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://labs.bücher.COM/Perldoc')
    jar.prepare(tx)
    is_ok(tx.req.cookie('foo'), None, 'no cookie')
    is_ok(tx.req.cookie('bar').name, 'bar', 'right name')
    is_ok(tx.req.cookie('bar').value, 'with', 'right value')

with subtest('Gather and prepare cookies with IP address'):
    jar = Pyjo.UserAgent.CookieJar.new()
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://213.133.102.53/perldoc/Mojolicious')
    tx.res.cookies(
        Pyjo.Cookie.Response.new(name='foo', value='valid', domain='213.133.102.53'),
        Pyjo.Cookie.Response.new(name='bar', value='too'),
    )
    jar.collect(tx)
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://213.133.102.53/perldoc/Mojolicious')
    jar.prepare(tx)
    is_ok(tx.req.cookie('foo').name, 'foo', 'right name')
    is_ok(tx.req.cookie('foo').value, 'valid', 'right value')
    is_ok(tx.req.cookie('bar').name, 'bar', 'right name')
    is_ok(tx.req.cookie('bar').value, 'too', 'right value')

with subtest('Gather cookies with invalid expiration'):
    jar = Pyjo.UserAgent.CookieJar.new()
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://example.com')
    tx.res.cookies(
        Pyjo.Cookie.Response.new(name='foo', value='bar', max_age='invalid'),
        Pyjo.Cookie.Response.new(name='bar', value='baz', max_age=86400),
    )
    jar.collect(tx)
    is_ok(jar.all()[0].name, 'foo', 'right name')
    is_ok(jar.all()[0].value, 'bar', 'right value')
    ok(not jar.all()[0].expires, 'does not expire')
    is_ok(jar.all()[1].name, 'bar', 'right name')
    is_ok(jar.all()[1].value, 'baz', 'right value')
    ok(jar.all()[1].expires, 'expires')

with subtest('Gather cookies with invalid domain'):
    jar = Pyjo.UserAgent.CookieJar.new()
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://labs.example.com/perldoc/Mojolicious')
    tx.res.cookies(
        Pyjo.Cookie.Response.new(name='foo', value='invalid', domain='a.s.example.com'),
        Pyjo.Cookie.Response.new(name='foo', value='invalid', domain='mojolicious.org'),
    )
    jar.collect(tx)
    is_deeply_ok(jar.all(), [], 'no cookies')

with subtest('Gather cookies with invalid domain (IP address)'):
    jar = Pyjo.UserAgent.CookieJar.new()
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://213.133.102.53/perldoc/Mojolicious')
    tx.res.cookies(
        Pyjo.Cookie.Response.new(name='foo', value='valid', domain='213.133.102.53.'),
        Pyjo.Cookie.Response.new(name='foo', value='valid', domain='.133.102.53'),
        Pyjo.Cookie.Response.new(name='foo', value='invalid', domain='102.53'),
        Pyjo.Cookie.Response.new(name='foo', value='invalid', domain='53'),
    )
    jar.collect(tx)
    is_deeply_ok(jar.all(), [], 'no cookies')

with subtest('Gather cookies with invalid path'):
    jar = Pyjo.UserAgent.CookieJar.new()
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://labs.example.com/perldoc/Mojolicious')
    tx.res.cookies(
        Pyjo.Cookie.Response.new(name='foo', value='invalid', path='/perldoc/index.html'),
        Pyjo.Cookie.Response.new(name='foo', value='invalid', path='/perldocMojolicious'),
        Pyjo.Cookie.Response.new(name='foo', value='invalid', path='/perldoc.Mojolicious'),
    )
    jar.collect(tx)
    is_deeply_ok(jar.all(), [], 'no cookies')

with subtest('Too many cookies'):
    jar = Pyjo.UserAgent.CookieJar.new()

    with subtest('One response'):
        tx = Pyjo.Transaction.HTTP.new()
        tx.req.url.parse('http://example.com')
        tx.res.headers.set_cookie = ', '.join(f'a{i}=1' for i in range(1, 1001))
        jar.collect(tx)
        is_ok(len(jar.all()), 180, 'right number of cookies')

    with subtest('Oldest cookies are removed first'):
        for i in range(1, 6):
            jar.add(Pyjo.Cookie.Response.new(domain='example.com', path='/', name=f'b{i}', value='1'))
        jar.add(Pyjo.Cookie.Response.new(domain='example.org', path='/', name='c', value='1'))
        is_ok(len(jar.all()), 181, 'right number of cookies')
        names = [c.name for c in jar.find(Pyjo.URL.new('http://example.com'))]
        is_ok(names[0], 'a6', 'right name')
        is_ok(names[-1], 'b5', 'right name')
        is_ok(jar.find(Pyjo.URL.new('http://example.org'))[0].name, 'c', 'right name')

    with subtest('Custom limit'):
        jar = Pyjo.UserAgent.CookieJar.new(max_cookies=2)
        tx = Pyjo.Transaction.HTTP.new()
        tx.req.url.parse('http://example.com')
        tx.res.headers.set_cookie = 'a=1, b=1, c=1'
        jar.collect(tx)
        is_deeply_ok([c.name for c in jar.all()], ['a', 'b'], 'right cookies')
        jar.add(Pyjo.Cookie.Response.new(domain='example.com', path='/', name='d', value='1'))
        is_deeply_ok([c.name for c in jar.all()], ['b', 'd'], 'right cookies')

    with subtest('Secure cookies are removed last'):
        jar = Pyjo.UserAgent.CookieJar.new()

        def add(name, secure):
            jar.add(Pyjo.Cookie.Response.new(domain='example.com', path='/', name=name, value='1', secure=secure))

        add('a', True)
        for i in range(1, 181):
            add(f'b{i}', False)
        is_ok(len(jar.all()), 180, 'right number of cookies')
        is_deeply_ok([c.name for c in jar.all()[:2]], ['a', 'b2'], 'secure cookie has not been removed')
        for i in range(1, 181):
            add(f'c{i}', True)
        is_ok(len(jar.all()), 180, 'right number of cookies')
        is_deeply_ok([jar.all()[0].name, jar.all()[-1].name], ['c1', 'c180'], 'oldest secure cookie has been removed')

    with subtest('Total limit'):
        jar = Pyjo.UserAgent.CookieJar.new(max_total_cookies=3)

        def add_domain(domain, name, secure):
            jar.add(Pyjo.Cookie.Response.new(domain=domain, path='/', name=name, value='1', secure=secure))

        add_domain('example.com', 'a', True)
        add_domain('example.com', 'b', False)
        add_domain('example.org', 'c', False)
        is_deeply_ok([c.name for c in jar.all()], ['a', 'b', 'c'], 'right cookies')
        add_domain('example.net', 'd', False)
        is_deeply_ok([c.name for c in jar.all()], ['a', 'd', 'c'], 'cookie from largest domain has been removed')
        add_domain('example.net', 'e', False)
        is_deeply_ok([c.name for c in jar.all()], ['a', 'e', 'c'], 'oldest cookie has been removed')

with subtest('Gather secure cookies from unencrypted response'):
    jar = Pyjo.UserAgent.CookieJar.new()

    def collect(url, *cookies):
        tx = Pyjo.Transaction.HTTP.new()
        tx.req.url.parse(url)
        tx.res.cookies(*(Pyjo.Cookie.Response.new(**cookie) for cookie in cookies))
        jar.collect(tx)
        return [f'{c.name}={c.value}' for c in jar.all()]

    foo = {'name': 'foo', 'value': 'bar', 'path': '/', 'secure': True}
    is_deeply_ok(collect('http://example.com', foo), [], 'no secure cookie')
    is_deeply_ok(collect('https://www.example.com', foo), ['foo=bar'], 'secure cookie')
    foo = {'name': 'foo', 'value': 'evil', 'path': '/'}
    is_deeply_ok(collect('http://www.example.com', foo), ['foo=bar'], 'secure cookie has not been replaced')
    is_deeply_ok(
        collect('http://www.example.com', {**foo, 'path': '/foo'}), ['foo=bar'], 'secure cookie has not been shadowed'
    )
    is_deeply_ok(
        collect('http://www.example.com', {**foo, 'domain': 'example.com'}),
        ['foo=bar'],
        'secure cookie has not been shadowed',
    )
    is_deeply_ok(collect('http://www.example.com', {**foo, 'name': 'baz'}), ['foo=bar', 'baz=evil'], 'different name')
    is_deeply_ok(collect('https://www.example.com', foo), ['baz=evil', 'foo=evil'], 'secure cookie has been replaced')

with subtest('Gather and prepare quoted cookie with semicolon'):
    jar = Pyjo.UserAgent.CookieJar.new()
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://example.com')
    tx.res.headers.set_cookie = 'theme="dark; admin=1; x="; Path=/'
    jar.collect(tx)
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.url.parse('http://example.com')
    jar.prepare(tx)
    is_ok(tx.req.headers.cookie, r'theme="\"dark"', 'right cookie')
    is_deeply_ok([c.name for c in tx.req.cookies()], ['theme'], 'no injected cookies')

with subtest('CONNECT requests'):
    jar = Pyjo.UserAgent.CookieJar.new()
    jar.add(Pyjo.Cookie.Response.new(domain='example.com', path='/', name='a', value='b', secure=True))
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.method = 'CONNECT'
    tx.req.url.parse('https://example.com')
    jar.prepare(tx)
    is_ok(tx.req.headers.cookie, None, 'no cookies')
    tx.res.cookies(Pyjo.Cookie.Response.new(name='c', value='d'))
    jar.collect(tx)
    is_deeply_ok([c.name for c in jar.all()], ['a'], 'no new cookies')

with subtest('Requests that do not use the cookie jar'):
    jar = Pyjo.UserAgent.CookieJar.new()
    jar.add(Pyjo.Cookie.Response.new(domain='example.com', path='/', name='a', value='b'))
    tx = Pyjo.Transaction.HTTP.new()
    tx.req.with_jar = False
    tx.req.url.parse('http://example.com')
    jar.prepare(tx)
    is_ok(tx.req.headers.cookie, None, 'no cookies')
    tx.res.cookies(Pyjo.Cookie.Response.new(name='c', value='d'))
    jar.collect(tx)
    is_deeply_ok([c.name for c in jar.all()], ['a'], 'no new cookies')

with subtest('Load cookies from Netscape cookies.txt file'):
    # Unlike Mojolicious: the cookie files of the tests are in t/cookies, as the certificates are in t/certs
    cookies_dir = curfile().dirname().sibling('cookies')

    with subtest('Not configured'):
        jar = Pyjo.UserAgent.CookieJar.new()
        is_deeply_ok(jar.load().all(), [], 'no cookies')

    with subtest('Missing file'):
        jar = Pyjo.UserAgent.CookieJar.new()
        jar.file = cookies_dir.child('missing.txt').to_str()
        is_deeply_ok(jar.load().all(), [], 'no cookies')

    with subtest('Windows line endings'):
        tmp = tempdir()
        file = tmp.child('windows.txt').spew(b'example.com\tFALSE\t/\tFALSE\t0\ta\tb\x0d\x0a')
        jar = Pyjo.UserAgent.CookieJar.new(file=file.to_str()).load()
        is_ok(jar.all()[0].value, 'b', 'right value')

    with subtest('Load file created by curl'):
        jar = Pyjo.UserAgent.CookieJar.new()
        jar.file = cookies_dir.child('curl.txt').to_str()
        cookies = jar.load().all()

        is_ok(cookies[0].name, 'AEC', 'right name')
        is_ok(cookies[0].value, 'Ack', 'right value')
        is_ok(cookies[0].domain, 'google.com', 'right domain')
        is_ok(cookies[0].path, '/', 'right path')
        is_ok(cookies[0].expires, 4713964099, 'expires')
        is_ok(cookies[0].secure, True, 'is secure')
        is_ok(cookies[0].httponly, True, 'is HttpOnly')
        is_ok(cookies[0].host_only, False, 'allows subdomains')

        is_ok(cookies[1].name, '__Secure-ENID', 'right name')
        is_ok(cookies[1].value, '15.SE', 'right value')
        is_ok(cookies[1].domain, 'google.com', 'right domain')
        is_ok(cookies[1].path, '/', 'right path')
        is_ok(cookies[1].expires, 4732598797, 'expires')
        is_ok(cookies[1].secure, True, 'is secure')
        is_ok(cookies[1].httponly, True, 'is HttpOnly')
        is_ok(cookies[1].host_only, False, 'allows subdomains')

        is_ok(cookies[2].name, 'csv', 'right name')
        is_ok(cookies[2].value, '2', 'right value')
        is_ok(cookies[2].domain, 'reddit.com', 'right domain')
        is_ok(cookies[2].path, '/', 'right path')
        is_ok(cookies[2].expires, 4761486052, 'expires')
        is_ok(cookies[2].secure, True, 'is secure')
        is_ok(cookies[2].httponly, False, 'not HttpOnly')
        is_ok(cookies[2].host_only, False, 'allows subdomains')

        is_ok(cookies[3].name, 'csrf_token', 'right name')
        is_ok(cookies[3].value, '3329d93c563f6a017045f516c5c515fc', 'right value')
        is_ok(cookies[3].domain, 'reddit.com', 'right domain')
        is_ok(cookies[3].path, '/', 'right path')
        ok(not cookies[3].expires, 'does not expire')
        is_ok(cookies[3].secure, True, 'is secure')
        is_ok(cookies[3].httponly, False, 'not HttpOnly')
        is_ok(cookies[3].host_only, False, 'allows subdomains')

        is_ok(cookies[4].name, 'CONSENT', 'right name')
        is_ok(cookies[4].value, 'PENDING+648', 'right value')
        is_ok(cookies[4].domain, 'whatever.youtube.com', 'right domain')
        is_ok(cookies[4].path, '/about', 'right path')
        is_ok(cookies[4].expires, 4761484436, 'expires')
        is_ok(cookies[4].secure, True, 'is secure')
        is_ok(cookies[4].httponly, False, 'not HttpOnly')
        is_ok(cookies[4].host_only, False, 'allows subdomains')

        is_ok(cookies[5].name, 'susecom-cookie', 'right name')
        is_ok(cookies[5].value, '50fbf56aa575290e', 'right value')
        is_ok(cookies[5].domain, 'www.suse.com', 'right domain')
        is_ok(cookies[5].path, '/', 'right path')
        ok(not cookies[5].expires, 'does not expire')
        is_ok(cookies[5].secure, False, 'not secure')
        is_ok(cookies[5].httponly, False, 'not HttpOnly')
        is_ok(cookies[5].host_only, True, 'does not allow subdomains')

    with subtest('Load file without any other modules'):
        code = (
            'import sys, Pyjo.UserAgent.CookieJar as CookieJar; '
            'print(len(CookieJar.new(file=sys.argv[1]).load().all()), end="")'
        )
        result = subprocess.run(
            [sys.executable, '-c', code, cookies_dir.child('curl.txt').to_str()],
            env=dict(os.environ, PYTHONPATH=os.pathsep.join(path for path in sys.path if path)),
            capture_output=True,
            text=True,
        )
        is_ok(result.stdout, '6', 'right number of cookies')

with subtest('Save cookies to Netscape cookies.txt file'):
    tmp = tempdir()

    with subtest('Not configured'):
        jar = Pyjo.UserAgent.CookieJar.new()
        is_deeply_ok(jar.save().all(), [], 'no cookies')

    with subtest('Empty jar'):
        file = tmp.child('empty.txt')
        jar = Pyjo.UserAgent.CookieJar.new(file=file.to_str())

        ok(not os.path.exists(file), 'file does not exist')
        is_deeply_ok(jar.save().all(), [], 'no cookies')
        ok(os.path.exists(file), 'file exists')
        is_deeply_ok(jar.load().all(), [], 'no cookies')

        content = file.slurp('UTF-8')
        like_ok(content, r'# Netscape HTTP Cookie File', 'Netscape comment is present')
        # Unlike Mojolicious: the file says that Pyjoyment generated it
        like_ok(
            content, r'# This file was generated by Pyjoyment! Edit at your own risk.', 'warning comment is present'
        )

    with subtest('File permissions'):
        file = tmp.child('permissions.txt')
        jar = Pyjo.UserAgent.CookieJar.new(file=file.to_str())
        link = tmp.child('link.txt').spew('test')
        # Not in Mojolicious: Windows, where a symbolic link needs a privilege
        if sys.platform != 'win32':
            os.symlink(link, f'{file}.{os.getpid()}')
        umask = os.umask(0o022)
        jar.save()
        if sys.platform != 'win32':
            is_ok(file.stat().st_mode & 0o7777, 0o600, 'only accessible by the owner')
        file.chmod(0o640)
        jar.save()
        if sys.platform != 'win32':
            is_ok(file.stat().st_mode & 0o7777, 0o640, 'permissions have been preserved')
        os.umask(umask)
        is_ok(link.slurp(), b'test', 'symbolic link has not been followed')
        is_deeply_ok(
            sorted(name for name in os.listdir(tmp) if name != 'link.txt' and name != 'empty.txt'),
            ['permissions.txt'] + ([f'permissions.txt.{os.getpid()}'] if sys.platform != 'win32' else []),
            'no temporary files',
        )

    with subtest('Store standard cookies'):
        file = tmp.child('session.txt')
        jar = Pyjo.UserAgent.CookieJar.new(file=file.to_str())

        jar.add(Pyjo.Cookie.Response.new(domain='example.com', path='/foo', name='a', value='b'))

        ok(not os.path.exists(file), 'file does not exist')
        jar.save()
        ok(os.path.exists(file), 'file exists')
        content = file.slurp('UTF-8')

        like_ok(content, r'# Netscape HTTP Cookie File', 'Netscape comment is present')
        # Unlike Mojolicious: the file says that Pyjoyment generated it
        like_ok(
            content, r'# This file was generated by Pyjoyment! Edit at your own risk.', 'warning comment is present'
        )
        like_ok(content, r'example\.com\tTRUE\t\/foo\tFALSE\t0\ta\tb', 'cookie is present')

        jar2 = Pyjo.UserAgent.CookieJar.new(file=file.to_str()).load()
        cookies = jar2.all()
        is_ok(cookies[0].name, 'a', 'right name')
        is_ok(cookies[0].value, 'b', 'right value')
        is_ok(cookies[0].domain, 'example.com', 'right domain')
        is_ok(cookies[0].path, '/foo', 'right path')
        ok(not cookies[0].expires, 'does not expire')
        is_ok(len(cookies), 1, 'no more cookies')

        jar2.empty().add(Pyjo.Cookie.Response.new(domain='mojolicious.org', path='/', name='c', value='d')).save()

        jar3 = Pyjo.UserAgent.CookieJar.new(file=file.to_str()).load()
        cookies = jar3.all()
        is_ok(cookies[0].name, 'c', 'right name')
        is_ok(cookies[0].value, 'd', 'right value')
        is_ok(cookies[0].domain, 'mojolicious.org', 'right domain')
        is_ok(cookies[0].path, '/', 'right path')
        ok(not cookies[0].expires, 'does not expire')
        is_ok(len(cookies), 1, 'no more cookies')

    with subtest('Empty value'):
        file = tmp.child('empty_value.txt')
        jar = Pyjo.UserAgent.CookieJar.new(file=file.to_str())
        jar.add(Pyjo.Cookie.Response.new(domain='example.com', path='/', name='a', value='')).save()
        cookies = jar.empty().load().all()
        is_ok(cookies[0].name, 'a', 'right name')
        is_ok(cookies[0].value, '', 'right value')

with subtest('Stringify cookies in Netscape format'):
    with subtest('Session cookies'):
        jar = Pyjo.UserAgent.CookieJar.new()
        jar.add(
            Pyjo.Cookie.Response.new(domain='mojolicious.org', path='/', name='c', value='d'),
            Pyjo.Cookie.Response.new(domain='example.com', path='/foo', name='foo', value='bar'),
        )
        content = jar.to_str()
        like_ok(content, r'mojolicious\.org\tTRUE\t\/\tFALSE\t0\tc\td', 'first cookie')
        like_ok(content, r'example\.com\tTRUE\t\/foo\tFALSE\t0\tfoo\tbar', 'second cookie')

    with subtest('Secure cookies'):
        jar = Pyjo.UserAgent.CookieJar.new()
        jar.add(
            Pyjo.Cookie.Response.new(
                domain='www.mojolicious.org',
                path='/',
                secure=True,
                host_only=True,
                expires=4732598797,
                name='one',
                value='One',
            )
        )
        content = jar.to_str()
        like_ok(content, r'www.mojolicious.org\tFALSE\t\/\tTRUE\t4732598797\tone\tOne', 'first cookie')

done_testing()
