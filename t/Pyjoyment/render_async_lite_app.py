"""
__DATA__

@@ news.html.ep
News: <%= items %>

@@ missing.html.ep
Missing: <%= missing %>

@@ static_news.html.ep
Static news

@@ show/news.html.ep
Controller: <%= items %>

@@ gone.html.ep
% gone()
Gone
"""

import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Test.Pyjo
import Pyjoyment.Controller

from Pyjo.Test import *
from Pyjoyment.Lite import *

import warnings


# Not in Mojolicious: the automatic rendering after an action that is a coroutine function waits for its end, where
# Mojolicious renders the template at the first await of an async sub, without the values that the action waits for

app.log.level = 'fatal'

events = []
app.helper('gone', lambda c: events.append('template'))


def wait():
    return Pyjo.Promise.timer(0.01)


@get('/stash', 'news')
async def stash_news(c):
    await wait()
    c.stash(items='fresh')


@get('/render', {'template': 'news'})
async def render_news(c):
    await wait()
    c.render(items='rendered')


@get('/text', {'template': 'static_news'})
async def text(c):
    await wait()
    c.render(text='Text')


@get('/later', {'template': 'static_news'})
async def later(c):
    c.render_later()
    await wait()
    Pyjo.IOLoop.timer(0.01, lambda loop: c.render(text='Later'))


# Without await, and with a value from before it
@get('/now', {'template': 'news'})
async def now(c):
    c.stash(items='now')


# A response before the end of the action, which works on
@get('/before', {'template': 'news'})
async def before(c):
    c.render(items='before')
    await wait()
    events.append('after')


@get('/write', {'template': 'static_news'})
async def write(c):
    await wait()
    for chunk in (b'one', b'two', b''):
        c.write_chunk(chunk)
        await wait()


@get('/broken', {'template': 'static_news'})
async def broken(c):
    if c.param('await'):
        await wait()
    raise ValueError('Broken action')


# A template that needs a value which the action has not set
@get('/missing')
async def missing(c):
    await wait()


# An action that returns what is not a response, with and without a template
@get('/returned/:type')
async def returned(c):
    await wait()
    return {'dict': {'a': 1}, 'list': [1], 'str': 'text', 'tuple': (1, 2)}[c.param('type')]


@get('/returned_template', {'template': 'static_news'})
async def returned_template(c):
    await wait()
    return {'a': 1}


# A callback that renders after the end of an action without a template
@get('/callback')
async def callback(c):
    await wait()
    Pyjo.IOLoop.timer(0.01, lambda loop: c.render(text='Callback'))


# A function that is not a coroutine function is not waited for, as in Mojolicious, also with the promise that it returns
# The test resolves the promise, as a timer could fire before the response arrives on a slow machine
returned_promise = Pyjo.Promise.new()


@get('/promise', {'template': 'static_news'})
def promise(c):
    return returned_promise.then(lambda: events.append('promise'))


@get('/function', {'template': 'news'})
def function(c):
    c.stash(items='function')


# The coroutine of a function that returns it
async def set_items(c):
    await wait()
    c.stash(items='fresh')


app.routes.get('/lambda', {'template': 'news'}).to(cb=lambda c: set_items(c))


class Show(Pyjoyment.Controller.object):
    async def news(self):
        await wait()
        self.stash(items='fresh')


app.routes.get('/controller').to('show#news', namespace='__main__')


with group():

    @under('/under')
    async def nested(c):
        await wait()
        return True

    @get('/', {'template': 'news'})
    async def nested_news(c):
        await wait()
        c.stash(items='nested')


# A hook that returns another value than the one of the action
@hook('around_action')
def around_action(next, c, action, last):
    value = next()
    return None if c.param('hook') else value


@get('/gone')
async def gone(c):
    if timeout := c.param('timeout'):
        c.request_timeout(float(timeout))
    try:
        await Pyjo.Promise.timer(0.3)
        events.append('end')
    finally:
        events.append('stopped')


@websocket('/ws', {'template': 'static_news'})
async def ws(c):
    ws = c.accept()
    while (message := await ws.receive_p()) is not None:
        await ws.send_p(f'echo: {message}')


t = Pyjo.Test.Pyjo.new()

# A request that nothing answers fails soon
t.ua.request_timeout = 5

with subtest('Template after the end of the action'):
    t.get_ok('/stash').status_is(200).content_is('News: fresh\n')
    t.get_ok('/now').status_is(200).content_is('News: now\n')
    t.get_ok('/lambda').status_is(200).content_is('News: fresh\n')
    t.get_ok('/controller').status_is(200).content_is('Controller: fresh\n')
    t.get_ok('/under').status_is(200).content_is('News: nested\n')
    t.get_ok('/stash?hook=1').status_is(200).content_is('News: fresh\n')
    t.head_ok('/stash').status_is(200).content_is('')

with subtest('Response of the action'):
    t.get_ok('/render').status_is(200).content_is('News: rendered\n')
    t.get_ok('/text').status_is(200).content_is('Text')
    t.get_ok('/later').status_is(200).content_is('Later')
    t.get_ok('/callback').status_is(200).content_is('Callback')
    t.get_ok('/write').status_is(200).content_is('onetwo')
    t.get_ok('/before').status_is(200).content_is('News: before\n')
    Pyjo.Promise.timer(0.05).wait()
    is_deeply_ok(events, ['after'], 'action has worked on')
    events.clear()

with subtest('Exceptions'):
    t.get_ok('/broken').status_is(500).content_like(r'Broken action')
    t.get_ok('/broken?await=1').status_is(500).content_like(r'Broken action')
    t.get_ok('/broken?hook=1').status_is(500).content_like(r'Broken action')
    t.get_ok('/missing').status_is(500).content_like(r"name 'missing' is not defined")

with subtest('Value that is not a response'):
    for name in ('dict', 'list', 'str', 'tuple'):
        t.get_ok(f'/returned/{name}').status_is(500)
        t.content_like(rf'Action returned a {name}, which is not a response')
    t.get_ok('/returned_template').status_is(200).content_is('Static news\n')

with subtest('Function that is not a coroutine function'):
    t.get_ok('/function').status_is(200).content_is('News: function\n')
    t.get_ok('/promise').status_is(200).content_is('Static news\n')
    is_deeply_ok(events, [], 'the promise is not waited for')
    returned_promise.resolve().wait()
    is_deeply_ok(events, ['promise'], 'fulfilled later')
    events.clear()

with subtest('Action that is cancelled'):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        t.get_ok('/gone?timeout=0.05').status_is(504)
        is_deeply_ok(events, ['stopped'], 'timeout of the request')
        events.clear()

        tx = t.ua.set(request_timeout=0.05).get('/gone')
        ok(tx.error, 'client that went away')
        t.ua.request_timeout = 5
        Pyjo.Promise.timer(0.4).wait()
        is_deeply_ok(events, ['stopped'], 'no template')
        events.clear()
    is_deeply_ok([str(w.message) for w in caught if 'Unhandled' in str(w.message)], [], 'no unhandled rejection')

with subtest('WebSocket'):
    t.websocket_ok('/ws').send_ok('hello').message_ok().message_is('echo: hello').finish_ok()

done_testing()
