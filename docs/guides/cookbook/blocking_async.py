import Pyjo.IOLoop

from Pyjoyment.Lite import *

import time


# Operation that would block the event loop for 5 seconds
def operation(subprocess):
    time.sleep(5)
    return '♥', 'Pyjoyment'


@get('/')
async def index(c):
    heart, name = await Pyjo.IOLoop.subprocess().run_p(operation)
    c.render(text=f'I {heart} {name}!')


app.start()
