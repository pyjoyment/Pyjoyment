import Pyjo.IOLoop

from Pyjoyment.Lite import *

import contextvars


request_id = contextvars.ContextVar('request_id', default='-')


# Before each request, in the context of the request
@hook('before_dispatch')
def before_dispatch(c):
    request_id.set(c.req.headers.header('X-Request-ID') or c.req.request_id)


# Code that knows nothing of the controller
def message(text):
    return f'[{request_id.get()}] {text}'


@get('/timer')
def timer(c):
    Pyjo.IOLoop.timer(0.1, lambda loop: c.render(text=message('Later')))


@get('/await')
async def wait(c):
    tx = await c.ua().get_p('/timer', {'X-Request-ID': 'inner'})
    c.render(text=message(tx.result.text))


app.start()
