import Pyjo.IOLoop
import Pyjo.Promise
import Pyjo.Test.Pyjo
import Pyjoyment.Controller

from Pyjo.Test import *
from Pyjoyment.Lite import *


# Not in Mojolicious: a nested route whose callback is a coroutine function waits for it, and continues when it returns
# a true value, as mojo.js does, where the promise of an async sub of Mojo is true, so that the chain goes on at once

app.log.level = 'fatal'

reached = []


async def check(c):
    await Pyjo.Promise.timer(0.01)
    if c.param('ok'):
        return True
    c.render(text='Denied', status=401)
    return False


guarded = under('/guarded', check)


def inside(c):
    reached.append(c.req.url.path.to_str())
    c.render(text='Inside')


guarded.get('/', inside)


# Two levels of nested routes that wait
@guarded.under('/twice')
async def twice(c):
    await Pyjo.Promise.timer(0.01)
    c.stash(twice='twice')
    return c.param('twice') is not None


@twice.get('/')
def twice_inside(c):
    c.render(text=f'Inside {c.stash("twice")}')


# The coroutine of a nested route that continues itself, as with a timer, and returns no value
@under('/later')
async def later(c):
    await Pyjo.Promise.timer(0.01)
    Pyjo.IOLoop.next_tick(lambda loop: c.proceed())


@later.get('/')
def later_inside(c):
    reached.append(c.req.url.path.to_str())
    c.render(text='Later')


# The exception of a nested route after it awaits, and of the action after it
@under('/broken')
async def broken(c):
    await Pyjo.Promise.timer(0.01)
    if c.param('after'):
        return True
    raise ValueError('Broken nested route')


@broken.get('/')
def broken_inside(c):
    raise ValueError('Broken action')


# The action of a controller class that is a nested route
class Check(Pyjoyment.Controller.object):
    async def check(self):
        return await check(self)


app.routes.under('/controller').to('check#check', namespace='__main__').get('/').to(cb=inside)

t = Pyjo.Test.Pyjo.new()

with subtest('Nested route that waits and continues'):
    t.get_ok('/guarded?ok=1').status_is(200).content_is('Inside')
    is_deeply_ok(reached, ['/guarded'], 'action reached')

with subtest('Nested route that waits and stops'):
    reached.clear()
    t.get_ok('/guarded').status_is(401).content_is('Denied')
    is_deeply_ok(reached, [], 'action not reached')

with subtest('Two nested routes that wait'):
    t.get_ok('/guarded/twice?ok=1&twice=1').status_is(200).content_is('Inside twice')
    t.get_ok('/guarded/twice?twice=1').status_is(401).content_is('Denied')

with subtest('Nested route that continues itself'):
    reached.clear()
    t.get_ok('/later').status_is(200).content_is('Later')
    Pyjo.Promise.timer(0.05).wait()
    is_deeply_ok(reached, ['/later'], 'action reached once')

with subtest('Exceptions'):
    t.get_ok('/broken').status_is(500).content_like(r'Broken nested route')
    t.get_ok('/broken?after=1').status_is(500).content_like(r'Broken action')

with subtest('Controller class'):
    reached.clear()
    t.get_ok('/controller?ok=1').status_is(200).content_is('Inside')
    t.get_ok('/controller').status_is(401).content_is('Denied')
    is_deeply_ok(reached, ['/controller'], 'action reached once')

done_testing()
